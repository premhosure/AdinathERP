"""Atomic inventory engine, batch/expiry rules (Q4/Q10), and stock transfers."""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.service import AuditContext, record_audit_event
from app.modules.catalog import repository as catalog_repository
from app.modules.catalog.models import Product
from app.modules.catalog.service import convert_to_base_quantity
from app.modules.inventory import repository
from app.modules.inventory.models import (
    BatchBalance,
    ProductBatch,
    StockMovement,
    StockTransfer,
    StockTransferItem,
)
from app.modules.inventory.schemas import (
    BatchBalanceRead,
    InventoryReconciliationReport,
    NearExpiryAlertRead,
    ProductBatchCreateRequest,
    ProductBatchRead,
    StockAdjustmentRequest,
    StockMovementRead,
    StockStatusTransferRequest,
    StockTransferCreateRequest,
    StockTransferRead,
)
from app.modules.locations import repository as locations_repository
from app.modules.locations.models import Location

QTY_QUANT = Decimal("0.0001")
PRICE_QUANT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class MovementInstruction:
    """Single atomic stock movement specification processed by `apply_stock_movements`."""

    location_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None
    stock_status: str
    movement_type: str
    entered_unit_id: uuid.UUID
    entered_quantity: Decimal
    base_quantity_delta: Decimal
    reference_type: str
    reference_id: uuid.UUID | None = None
    paired_movement_group_id: uuid.UUID | None = None
    reversal_of_movement_id: uuid.UUID | None = None
    reason: str | None = None


def create_batch(
    db: Session,
    payload: ProductBatchCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> ProductBatchRead:
    """Register a product batch inside the caller's transaction."""
    product = catalog_repository.get_product_by_id(db, payload.product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    if not product.track_batches:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Batches cannot be created for a non-batch-tracked product.",
        )
    if product.track_expiry and payload.expiry_date is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="expiry_date is required for expiry-tracked products.",
        )

    batch_number = payload.batch_number.strip()
    if repository.get_batch_by_product_and_number(
        db, product_id=product.id, batch_number=batch_number
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Batch '{batch_number}' already exists for this product.",
        )

    batch = ProductBatch(
        product_id=product.id,
        batch_number=batch_number,
        mfg_date=payload.mfg_date,
        expiry_date=payload.expiry_date,
        purchase_cost_per_base_unit=payload.purchase_cost_per_base_unit.quantize(
            QTY_QUANT, rounding=ROUND_HALF_UP
        ),
        mrp=(
            payload.mrp.quantize(PRICE_QUANT, rounding=ROUND_HALF_UP)
            if payload.mrp is not None
            else None
        ),
    )
    db.add(batch)
    db.flush()
    result = ProductBatchRead.model_validate(batch)
    record_audit_event(
        db,
        action="BATCH_CREATED",
        entity_type="product_batch",
        entity_id=batch.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def list_batches(db: Session, *, product_id: uuid.UUID | None = None) -> list[ProductBatchRead]:
    """List registered product batches."""
    return [
        ProductBatchRead.model_validate(b)
        for b in repository.list_batches(db, product_id=product_id)
    ]


def assert_selling_price_meets_batch_cost(
    db: Session,
    *,
    product_id: uuid.UUID,
    unit_id: uuid.UUID,
    batch_id: uuid.UUID | None,
    unit_selling_price: Decimal,
) -> None:
    """Enforce Q10 hard block against batch purchase cost converted to selling unit."""
    if batch_id is None:
        return
    batch = repository.get_batch_by_id(db, batch_id)
    if batch is None or batch.product_id != product_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Batch not found.")

    base_units_per_selling_unit = convert_to_base_quantity(
        db,
        product_id=product_id,
        unit_id=unit_id,
        quantity=Decimal("1"),
    )
    batch_unit_cost = (batch.purchase_cost_per_base_unit * base_units_per_selling_unit).quantize(
        PRICE_QUANT, rounding=ROUND_HALF_UP
    )
    if unit_selling_price < batch_unit_cost:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Selling price {unit_selling_price} is below batch purchase cost "
                f"{batch_unit_cost} (Q10 hard block)."
            ),
        )


def _validate_movement_rules(
    db: Session,
    item: MovementInstruction,
    *,
    as_of_date: date,
) -> None:
    """Validate location, product batch/expiry rules, Q4 expired rules, and movement math."""
    location = locations_repository.get_location_by_id(db, item.location_id)
    if location is None or not location.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Active location not found.",
        )

    product = catalog_repository.get_product_by_id(db, item.product_id)
    if product is None or not product.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Active product not found.",
        )

    if product.track_batches and item.batch_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Product '{product.sku}' requires a batch_id.",
        )
    if not product.track_batches and item.batch_id is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Product '{product.sku}' does not track batches; batch_id must be omitted.",
        )

    batch: ProductBatch | None = None
    if item.batch_id is not None:
        batch = repository.get_batch_by_id(db, item.batch_id)
        if batch is None or batch.product_id != product.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Batch does not belong to the specified product.",
            )
        if product.track_expiry and batch.expiry_date is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Expiry-tracked batch must have an expiry_date.",
            )

    if item.movement_type == "SALE_OUT":
        if item.stock_status != "SELLABLE":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Sales can only deduct SELLABLE stock.",
            )
        if batch is not None:
            if batch.is_blocked:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Blocked batch cannot be sold.",
                )
            if batch.expiry_date is not None and batch.expiry_date <= as_of_date:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        f"Batch '{batch.batch_number}' is expired; normal sales are blocked "
                        "and stock may exit only via EXPIRED write-off or supplier return (Q4)."
                    ),
                )

    if item.movement_type == "EXPIRED_WRITE_OFF" and item.stock_status != "EXPIRED":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="EXPIRED_WRITE_OFF must deduct from EXPIRED stock status.",
        )
    if item.movement_type == "DAMAGED_WRITE_OFF" and item.stock_status != "DAMAGED":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="DAMAGED_WRITE_OFF must deduct from DAMAGED stock status.",
        )


def apply_stock_movements(
    db: Session,
    instructions: list[MovementInstruction],
    *,
    actor_user_id: uuid.UUID | None = None,
    as_of_date: date | None = None,
) -> list[StockMovement]:
    """Execute one or more stock movements atomically with deterministic row locking."""
    if not instructions:
        return []

    now = datetime.now(UTC)
    effective_date = as_of_date or now.date()

    for item in instructions:
        _validate_movement_rules(db, item, as_of_date=effective_date)

    # Deterministic sorted lock acquisition prevents multi-line deadlocks.
    unique_keys = sorted(
        {
            (item.location_id, item.product_id, item.batch_id, item.stock_status)
            for item in instructions
        },
        key=lambda k: (str(k[0]), str(k[1]), str(k[2]) if k[2] is not None else "", k[3]),
    )

    locked_balances: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID | None, str], BatchBalance] = {}
    for loc_id, prod_id, batch_id, status_val in unique_keys:
        locked_balances[(loc_id, prod_id, batch_id, status_val)] = (
            repository.ensure_and_lock_batch_balance(
                db,
                location_id=loc_id,
                product_id=prod_id,
                batch_id=batch_id,
                stock_status=status_val,
                now=now,
            )
        )

    created_movements: list[StockMovement] = []
    for item in instructions:
        key = (item.location_id, item.product_id, item.batch_id, item.stock_status)
        balance = locked_balances[key]
        delta = item.base_quantity_delta.quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
        next_qty = (balance.quantity_on_hand + delta).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
        if next_qty < Decimal("0.0000"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Insufficient {item.stock_status} stock on hand "
                    f"(available: {balance.quantity_on_hand}, requested delta: {delta})."
                ),
            )

        balance.quantity_on_hand = next_qty
        balance.updated_at = now

        movement = StockMovement(
            location_id=item.location_id,
            product_id=item.product_id,
            batch_id=item.batch_id,
            stock_status=item.stock_status,
            movement_type=item.movement_type,
            entered_unit_id=item.entered_unit_id,
            entered_quantity=item.entered_quantity.quantize(QTY_QUANT, rounding=ROUND_HALF_UP),
            base_quantity_delta=delta,
            paired_movement_group_id=item.paired_movement_group_id,
            reversal_of_movement_id=item.reversal_of_movement_id,
            reference_type=item.reference_type,
            reference_id=item.reference_id,
            reason=item.reason,
            created_by=actor_user_id,
            created_at=now,
        )
        db.add(movement)
        created_movements.append(movement)

    db.flush()
    return created_movements


def record_stock_adjustment(
    db: Session,
    payload: StockAdjustmentRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> StockMovementRead:
    """Record opening stock, receipt, adjustment, or Q4 write-off inside caller's txn."""
    base_qty = convert_to_base_quantity(
        db,
        product_id=payload.product_id,
        unit_id=payload.unit_id,
        quantity=payload.quantity,
    )

    if payload.adjustment_type in {"OPENING_STOCK", "PURCHASE_IN", "ADJUSTMENT_IN"}:
        movement_type = (
            "ADJUSTMENT" if payload.adjustment_type == "ADJUSTMENT_IN" else payload.adjustment_type
        )
        delta = base_qty
    else:
        movement_type = (
            "ADJUSTMENT" if payload.adjustment_type == "ADJUSTMENT_OUT" else payload.adjustment_type
        )
        delta = -base_qty

    movements = apply_stock_movements(
        db,
        [
            MovementInstruction(
                location_id=payload.location_id,
                product_id=payload.product_id,
                batch_id=payload.batch_id,
                stock_status=payload.stock_status,
                movement_type=movement_type,
                entered_unit_id=payload.unit_id,
                entered_quantity=payload.quantity,
                base_quantity_delta=delta,
                reference_type=payload.adjustment_type,
                reason=payload.reason.strip(),
            )
        ],
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
    )
    result = StockMovementRead.model_validate(movements[0])
    record_audit_event(
        db,
        action=f"STOCK_{payload.adjustment_type}",
        entity_type="stock_movement",
        entity_id=movements[0].id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        reason=payload.reason,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def transfer_stock_status(
    db: Session,
    payload: StockStatusTransferRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> list[StockMovementRead]:
    """Move stock between statuses preserving total physical quantity (sum delta == 0)."""
    base_qty = convert_to_base_quantity(
        db,
        product_id=payload.product_id,
        unit_id=payload.unit_id,
        quantity=payload.quantity,
    )
    group_id = uuid.uuid4()
    reason = payload.reason.strip()

    movements = apply_stock_movements(
        db,
        [
            MovementInstruction(
                location_id=payload.location_id,
                product_id=payload.product_id,
                batch_id=payload.batch_id,
                stock_status=payload.from_status,
                movement_type="STATUS_TRANSFER_OUT",
                entered_unit_id=payload.unit_id,
                entered_quantity=payload.quantity,
                base_quantity_delta=-base_qty,
                paired_movement_group_id=group_id,
                reference_type="STATUS_TRANSFER",
                reason=reason,
            ),
            MovementInstruction(
                location_id=payload.location_id,
                product_id=payload.product_id,
                batch_id=payload.batch_id,
                stock_status=payload.to_status,
                movement_type="STATUS_TRANSFER_IN",
                entered_unit_id=payload.unit_id,
                entered_quantity=payload.quantity,
                base_quantity_delta=base_qty,
                paired_movement_group_id=group_id,
                reference_type="STATUS_TRANSFER",
                reason=reason,
            ),
        ],
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
    )
    results = [StockMovementRead.model_validate(m) for m in movements]
    record_audit_event(
        db,
        action="STOCK_STATUS_TRANSFER",
        entity_type="stock_movement_group",
        entity_id=group_id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        reason=reason,
        after_state={
            "from_status": payload.from_status,
            "to_status": payload.to_status,
            "base_quantity": str(base_qty),
        },
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return results


def create_stock_transfer(
    db: Session,
    payload: StockTransferCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> StockTransferRead:
    """Create and dispatch (and optionally receive) an inter-location stock transfer."""
    from_loc = locations_repository.get_location_by_id(db, payload.from_location_id)
    to_loc = locations_repository.get_location_by_id(db, payload.to_location_id)
    if from_loc is None or not from_loc.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Active source location not found."
        )
    if to_loc is None or not to_loc.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active destination location not found.",
        )

    now = datetime.now(UTC)
    transfer_id = uuid.uuid4()
    transfer = StockTransfer(
        id=transfer_id,
        transfer_number=f"TRF-{str(transfer_id)[:8].upper()}",
        from_location_id=from_loc.id,
        to_location_id=to_loc.id,
        status="RECEIVED" if payload.auto_receive else "DISPATCHED",
        notes=payload.notes.strip() if payload.notes else None,
        created_by=audit_ctx.actor_user_id if audit_ctx else None,
        dispatched_at=now,
        received_at=now if payload.auto_receive else None,
    )
    db.add(transfer)
    db.flush()

    instructions: list[MovementInstruction] = []
    for line in payload.items:
        base_qty = convert_to_base_quantity(
            db,
            product_id=line.product_id,
            unit_id=line.unit_id,
            quantity=line.quantity,
        )
        db.add(
            StockTransferItem(
                transfer_id=transfer.id,
                product_id=line.product_id,
                batch_id=line.batch_id,
                stock_status=line.stock_status,
                entered_unit_id=line.unit_id,
                entered_quantity=line.quantity.quantize(QTY_QUANT, rounding=ROUND_HALF_UP),
                base_quantity=base_qty,
            )
        )
        instructions.append(
            MovementInstruction(
                location_id=from_loc.id,
                product_id=line.product_id,
                batch_id=line.batch_id,
                stock_status=line.stock_status,
                movement_type="TRANSFER_OUT",
                entered_unit_id=line.unit_id,
                entered_quantity=line.quantity,
                base_quantity_delta=-base_qty,
                reference_type="STOCK_TRANSFER",
                reference_id=transfer.id,
                reason=payload.notes,
            )
        )
        if payload.auto_receive:
            instructions.append(
                MovementInstruction(
                    location_id=to_loc.id,
                    product_id=line.product_id,
                    batch_id=line.batch_id,
                    stock_status=line.stock_status,
                    movement_type="TRANSFER_IN",
                    entered_unit_id=line.unit_id,
                    entered_quantity=line.quantity,
                    base_quantity_delta=base_qty,
                    reference_type="STOCK_TRANSFER",
                    reference_id=transfer.id,
                    reason=payload.notes,
                )
            )

    db.flush()
    apply_stock_movements(
        db,
        instructions,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
    )

    loaded = repository.get_transfer_by_id(db, transfer.id)
    if loaded is None:
        raise RuntimeError("Failed to reload stock transfer.")
    result = StockTransferRead.model_validate(loaded)
    record_audit_event(
        db,
        action="STOCK_TRANSFER_CREATED",
        entity_type="stock_transfer",
        entity_id=transfer.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def receive_stock_transfer(
    db: Session,
    *,
    transfer_id: uuid.UUID,
    audit_ctx: AuditContext | None = None,
) -> StockTransferRead:
    """Receive an in-transit DISPATCHED stock transfer at its destination location."""
    transfer = repository.get_transfer_by_id(db, transfer_id, for_update=True)
    if transfer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer not found.")
    if transfer.status != "DISPATCHED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Only DISPATCHED transfers can be received (current status: {transfer.status})."
            ),
        )

    instructions = [
        MovementInstruction(
            location_id=transfer.to_location_id,
            product_id=item.product_id,
            batch_id=item.batch_id,
            stock_status=item.stock_status,
            movement_type="TRANSFER_IN",
            entered_unit_id=item.entered_unit_id,
            entered_quantity=item.entered_quantity,
            base_quantity_delta=item.base_quantity,
            reference_type="STOCK_TRANSFER",
            reference_id=transfer.id,
            reason=transfer.notes,
        )
        for item in transfer.items
    ]
    apply_stock_movements(
        db,
        instructions,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
    )

    transfer.status = "RECEIVED"
    transfer.received_at = datetime.now(UTC)
    db.flush()
    result = StockTransferRead.model_validate(transfer)
    record_audit_event(
        db,
        action="STOCK_TRANSFER_RECEIVED",
        entity_type="stock_transfer",
        entity_id=transfer.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    db.commit()
    db.refresh(transfer)
    return StockTransferRead.model_validate(transfer)


def list_balances(
    db: Session,
    *,
    location_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    stock_status: str | None = None,
) -> list[BatchBalanceRead]:
    """Return current stock balance projections."""
    return [
        BatchBalanceRead.model_validate(b)
        for b in repository.list_balances(
            db,
            location_id=location_id,
            product_id=product_id,
            stock_status=stock_status,
        )
    ]


def list_movements(
    db: Session,
    *,
    location_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    limit: int = 100,
) -> list[StockMovementRead]:
    """Return immutable stock movement history."""
    return [
        StockMovementRead.model_validate(m)
        for m in repository.list_stock_movements(
            db, location_id=location_id, product_id=product_id, limit=limit
        )
    ]


def list_transfers(db: Session) -> list[StockTransferRead]:
    """Return inter-location stock transfers."""
    return [StockTransferRead.model_validate(t) for t in repository.list_transfers(db)]


def list_near_expiry_alerts(
    db: Session,
    *,
    as_of_date: date | None = None,
    max_days: int = 90,
) -> list[NearExpiryAlertRead]:
    """Classify non-zero stock batches into EXPIRED, EXPIRY_30, EXPIRY_60, and EXPIRY_90."""
    effective_date = as_of_date or datetime.now(UTC).date()
    stmt = (
        select(BatchBalance, ProductBatch, Product, Location)
        .join(ProductBatch, BatchBalance.batch_id == ProductBatch.id)
        .join(Product, BatchBalance.product_id == Product.id)
        .join(Location, BatchBalance.location_id == Location.id)
        .where(
            BatchBalance.quantity_on_hand > 0,
            ProductBatch.expiry_date.is_not(None),
        )
        .order_by(ProductBatch.expiry_date.asc())
    )
    alerts: list[NearExpiryAlertRead] = []
    for balance, batch, product, location in db.execute(stmt).all():
        if batch.expiry_date is None:
            continue
        days = (batch.expiry_date - effective_date).days
        if days > max_days:
            continue
        if days <= 0:
            bucket = "EXPIRED"
        elif days <= 30:
            bucket = "EXPIRY_30"
        elif days <= 60:
            bucket = "EXPIRY_60"
        else:
            bucket = "EXPIRY_90"

        alerts.append(
            NearExpiryAlertRead(
                location_id=location.id,
                location_code=location.code,
                product_id=product.id,
                sku=product.sku,
                product_name=product.name,
                batch_id=batch.id,
                batch_number=batch.batch_number,
                expiry_date=batch.expiry_date,
                days_to_expiry=days,
                alert_bucket=bucket,  # type: ignore[arg-type]
                stock_status=balance.stock_status,
                quantity_on_hand=balance.quantity_on_hand,
            )
        )
    return alerts


def verify_inventory_reconciliation(db: Session) -> InventoryReconciliationReport:
    """Verify two-level movement-to-balance and zero-sum status-transfer invariants."""
    movement_sums = repository.compute_movement_sums_by_key(db)
    balances = repository.list_balances(db)
    balance_map = {
        (b.location_id, b.product_id, b.batch_id, b.stock_status): b.quantity_on_hand
        for b in balances
    }

    all_keys = set(movement_sums.keys()) | set(balance_map.keys())
    mismatches = sum(
        1
        for key in all_keys
        if movement_sums.get(key, Decimal("0.0000")) != balance_map.get(key, Decimal("0.0000"))
    )
    unbalanced_groups = repository.count_unbalanced_status_transfer_groups(db)
    return InventoryReconciliationReport(
        is_reconciled=(mismatches == 0 and unbalanced_groups == 0),
        balance_mismatches=mismatches,
        unbalanced_status_transfer_groups=unbalanced_groups,
    )
