"""Business logic for purchase invoices, batch inwarding, reversals, and supplier returns."""

import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.modules.audit.service import AuditContext, record_audit_event
from app.modules.catalog import repository as catalog_repository
from app.modules.catalog.service import convert_to_base_quantity
from app.modules.inventory import repository as inventory_repository
from app.modules.inventory.models import ProductBatch
from app.modules.inventory.service import MovementInstruction, apply_stock_movements
from app.modules.locations import repository as locations_repository
from app.modules.parties import repository as parties_repository
from app.modules.parties.service import append_party_ledger_entry
from app.modules.purchases import repository
from app.modules.purchases.models import (
    PurchaseInvoice,
    PurchaseInvoiceItem,
    PurchaseReturn,
    PurchaseReturnItem,
)
from app.modules.purchases.schemas import (
    PurchaseInvoiceCreateRequest,
    PurchaseInvoiceRead,
    PurchaseReturnCreateRequest,
    PurchaseReturnRead,
)
from app.modules.settings import repository as settings_repository
from app.modules.settings.service import allocate_or_default_document_number

MONEY_QUANT = Decimal("0.01")
QTY_QUANT = Decimal("0.0001")


def _compute_round_off(amount: Decimal, *, enable_rounding: bool) -> tuple[Decimal, Decimal]:
    if not enable_rounding:
        exact = amount.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        return Decimal("0.00"), exact
    rounded = amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP).quantize(MONEY_QUANT)
    diff = (rounded - amount).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    return diff, rounded


def _resolve_active_open_fy(db: Session, financial_year_id: uuid.UUID | None):
    business = settings_repository.get_primary_business(db)
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Primary business profile is not initialized.",
        )
    if financial_year_id is not None:
        fy = settings_repository.get_financial_year_by_id(db, financial_year_id)
    else:
        fy = settings_repository.get_active_financial_year(db, business_id=business.id)
    if fy is None or fy.business_id != business.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Financial year not found.",
        )
    if fy.is_closed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Financial year '{fy.code}' is closed.",
        )
    return business, fy


def _resolve_or_create_batch(
    db: Session,
    *,
    product,
    line,
    base_qty: Decimal,
    line_total: Decimal,
) -> uuid.UUID | None:
    cost_per_base = (line_total / base_qty).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)

    if not product.track_batches:
        if line.batch_id is not None or (line.batch_number and line.batch_number.strip()):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Product '{product.sku}' does not track batches.",
            )
        return None

    if line.batch_id is not None:
        batch = inventory_repository.get_batch_by_id(db, line.batch_id)
        if batch is None or batch.product_id != product.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Specified batch_id does not match the product.",
            )
        if batch.purchase_cost_per_base_unit == Decimal("0.0000") and cost_per_base > 0:
            batch.purchase_cost_per_base_unit = cost_per_base
        return batch.id

    batch_no = line.batch_number.strip() if line.batch_number else ""
    if not batch_no:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"batch_number is required for batch-tracked product '{product.sku}'.",
        )

    existing = inventory_repository.get_batch_by_product_and_number(
        db, product_id=product.id, batch_number=batch_no
    )
    if existing is not None:
        if existing.purchase_cost_per_base_unit == Decimal("0.0000") and cost_per_base > 0:
            existing.purchase_cost_per_base_unit = cost_per_base
        return existing.id

    if product.track_expiry and line.expiry_date is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"expiry_date is required for expiry-tracked product '{product.sku}'.",
        )

    batch = ProductBatch(
        product_id=product.id,
        batch_number=batch_no,
        mfg_date=line.mfg_date,
        expiry_date=line.expiry_date,
        purchase_cost_per_base_unit=cost_per_base,
        mrp=line.mrp.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        if line.mrp is not None
        else None,
        is_blocked=False,
    )
    db.add(batch)
    db.flush()
    return batch.id


def create_purchase_invoice(
    db: Session,
    payload: PurchaseInvoiceCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> PurchaseInvoiceRead:
    """Create and post a purchase invoice with atomic batch inwarding and supplier AP ledger."""
    business, fy = _resolve_active_open_fy(db, payload.financial_year_id)

    location = locations_repository.get_location_by_id(db, payload.location_id)
    if location is None or not location.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Active receiving location not found.",
        )

    supplier = parties_repository.get_supplier_by_id(db, payload.supplier_id)
    if supplier is None or not supplier.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Active supplier not found.",
        )

    _, doc_number = allocate_or_default_document_number(
        db,
        business_id=business.id,
        financial_year_id=fy.id,
        document_type="PURCHASE_INVOICE",
        default_prefix_code="PI",
        location_id=None,
    )

    invoice = PurchaseInvoice(
        location_id=location.id,
        supplier_id=supplier.id,
        financial_year_id=fy.id,
        document_number=doc_number,
        supplier_invoice_no=(
            payload.supplier_invoice_no.strip().upper()
            if payload.supplier_invoice_no and payload.supplier_invoice_no.strip()
            else None
        ),
        invoice_date=payload.invoice_date,
        due_date=payload.due_date,
        status="POSTED",
        subtotal_amount=Decimal("0.00"),
        discount_amount=payload.discount_amount.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP),
        round_off_amount=Decimal("0.00"),
        total_amount=Decimal("0.00"),
        paid_amount=Decimal("0.00"),
        balance_due=Decimal("0.00"),
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
        created_by=audit_ctx.actor_user_id if audit_ctx else None,
    )
    db.add(invoice)
    db.flush()

    subtotal = Decimal("0.00")
    movement_instructions: list[MovementInstruction] = []

    for line in payload.items:
        product = catalog_repository.get_product_by_id(db, line.product_id)
        if product is None or not product.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Active product not found.",
            )

        base_qty = convert_to_base_quantity(
            db, product_id=product.id, unit_id=line.unit_id, quantity=line.quantity
        )
        gross_line = (line.quantity * line.unit_cost).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        line_disc = line.line_discount.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        if line_disc > gross_line:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Line discount cannot exceed line gross amount.",
            )
        line_total = (gross_line - line_disc).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        subtotal += line_total

        batch_id = _resolve_or_create_batch(
            db, product=product, line=line, base_qty=base_qty, line_total=line_total
        )

        db.add(
            PurchaseInvoiceItem(
                purchase_invoice_id=invoice.id,
                product_id=product.id,
                batch_id=batch_id,
                unit_id=line.unit_id,
                entered_quantity=line.quantity.quantize(QTY_QUANT, rounding=ROUND_HALF_UP),
                base_quantity=base_qty,
                unit_cost=line.unit_cost.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP),
                line_discount=line_disc,
                line_total=line_total,
            )
        )
        movement_instructions.append(
            MovementInstruction(
                location_id=location.id,
                product_id=product.id,
                batch_id=batch_id,
                stock_status="SELLABLE",
                movement_type="PURCHASE_IN",
                entered_unit_id=line.unit_id,
                entered_quantity=line.quantity,
                base_quantity_delta=base_qty,
                reference_type="PURCHASE_INVOICE",
                reference_id=invoice.id,
                reason=f"Purchase {doc_number}",
            )
        )

    if invoice.discount_amount > subtotal:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invoice discount cannot exceed subtotal.",
        )

    enable_rounding = bool(business.settings_json.get("invoice_rounding", True))
    round_off, total_amount = _compute_round_off(
        subtotal - invoice.discount_amount, enable_rounding=enable_rounding
    )
    invoice.subtotal_amount = subtotal.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    invoice.round_off_amount = round_off
    invoice.total_amount = total_amount
    invoice.balance_due = total_amount
    db.flush()

    apply_stock_movements(
        db,
        movement_instructions,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        as_of_date=payload.invoice_date,
    )

    if total_amount > Decimal("0.00"):
        append_party_ledger_entry(
            db,
            party_type="SUPPLIER",
            party_id=supplier.id,
            financial_year_id=fy.id,
            entry_date=payload.invoice_date,
            source_type="PURCHASE_INVOICE",
            source_id=invoice.id,
            credit_amount=total_amount,
            description=f"Purchase Invoice {doc_number}",
            actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        )

    loaded = repository.get_purchase_invoice_by_id(db, invoice.id)
    if loaded is None:
        raise RuntimeError("Failed to reload created purchase invoice.")
    result = PurchaseInvoiceRead.model_validate(loaded)
    record_audit_event(
        db,
        action="PURCHASE_INVOICE_POSTED",
        entity_type="purchase_invoice",
        entity_id=invoice.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def reverse_purchase_invoice(
    db: Session,
    *,
    invoice_id: uuid.UUID,
    reason: str,
    audit_ctx: AuditContext | None = None,
) -> PurchaseInvoiceRead:
    """Reverse a POSTED purchase invoice via compensating inventory and AP ledger rows."""
    invoice = repository.get_purchase_invoice_by_id(db, invoice_id, for_update=True)
    if invoice is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Purchase invoice not found."
        )
    if invoice.status == "REVERSED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Purchase invoice is already reversed.",
        )
    if invoice.paid_amount > Decimal("0.00"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot reverse a purchase invoice that already has linked payments.",
        )
    if repository.has_active_returns_for_invoice(db, invoice_id=invoice.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Reverse linked purchase returns before reversing this purchase invoice.",
        )

    before = PurchaseInvoiceRead.model_validate(invoice).model_dump(mode="json")

    orig_movements = repository.list_document_stock_movements(
        db, reference_type="PURCHASE_INVOICE", reference_id=invoice.id
    )
    reversal_instructions = [
        MovementInstruction(
            location_id=m.location_id,
            product_id=m.product_id,
            batch_id=m.batch_id,
            stock_status=m.stock_status,
            movement_type="REVERSAL",
            entered_unit_id=m.entered_unit_id,
            entered_quantity=m.entered_quantity,
            base_quantity_delta=-m.base_quantity_delta,
            reference_type="PURCHASE_INVOICE_REVERSAL",
            reference_id=invoice.id,
            reversal_of_movement_id=m.id,
            reason=reason.strip(),
        )
        for m in orig_movements
    ]
    apply_stock_movements(
        db,
        reversal_instructions,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
    )

    orig_ledger = repository.get_document_ledger_entry(
        db, source_type="PURCHASE_INVOICE", source_id=invoice.id
    )
    if orig_ledger is not None:
        append_party_ledger_entry(
            db,
            party_type="SUPPLIER",
            party_id=invoice.supplier_id,
            financial_year_id=invoice.financial_year_id,
            entry_date=datetime.now(UTC).date(),
            source_type="REVERSAL",
            source_id=invoice.id,
            debit_amount=orig_ledger.credit_amount,
            reversal_of_entry_id=orig_ledger.id,
            description=f"Reversal of Purchase {invoice.document_number}: {reason.strip()}",
            actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        )

    invoice.status = "REVERSED"
    invoice.balance_due = Decimal("0.00")
    invoice.reversal_reason = reason.strip()
    invoice.reversed_at = datetime.now(UTC)
    invoice.reversed_by = audit_ctx.actor_user_id if audit_ctx else None
    db.flush()

    after = PurchaseInvoiceRead.model_validate(invoice).model_dump(mode="json")
    record_audit_event(
        db,
        action="PURCHASE_INVOICE_REVERSED",
        entity_type="purchase_invoice",
        entity_id=invoice.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        reason=reason.strip(),
        before_state=before,
        after_state=after,
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    db.commit()
    db.refresh(invoice)
    return PurchaseInvoiceRead.model_validate(invoice)


def create_purchase_return(
    db: Session,
    payload: PurchaseReturnCreateRequest,
    *,
    actor_permissions: set[str],
    audit_ctx: AuditContext | None = None,
) -> PurchaseReturnRead:
    """Post a supplier return / debit note (including Q4 expired-batch exits)."""
    if payload.original_invoice_id is None and "purchases:reverse" not in actor_permissions:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unlinked supplier return requires Manager/Owner purchases:reverse permission.",
        )

    business, fy = _resolve_active_open_fy(db, payload.financial_year_id)
    location = locations_repository.get_location_by_id(db, payload.location_id)
    if location is None or not location.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Active return location not found.",
        )

    supplier = parties_repository.get_supplier_by_id(db, payload.supplier_id)
    if supplier is None or not supplier.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Active supplier not found.",
        )

    original_invoice: PurchaseInvoice | None = None
    if payload.original_invoice_id is not None:
        original_invoice = repository.get_purchase_invoice_by_id(
            db, payload.original_invoice_id, for_update=True
        )
        if original_invoice is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Original invoice not found."
            )
        if original_invoice.status != "POSTED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot return against a reversed purchase invoice.",
            )
        if original_invoice.supplier_id != supplier.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Supplier does not match original purchase invoice.",
            )

    _, doc_number = allocate_or_default_document_number(
        db,
        business_id=business.id,
        financial_year_id=fy.id,
        document_type="PURCHASE_RETURN",
        default_prefix_code="PR",
        location_id=None,
    )

    pr = PurchaseReturn(
        location_id=location.id,
        supplier_id=supplier.id,
        financial_year_id=fy.id,
        original_invoice_id=original_invoice.id if original_invoice else None,
        document_number=doc_number,
        return_date=payload.return_date,
        stock_status=payload.stock_status,
        status="POSTED",
        total_amount=Decimal("0.00"),
        reason=payload.reason.strip(),
        created_by=audit_ctx.actor_user_id if audit_ctx else None,
    )
    db.add(pr)
    db.flush()

    total_amount = Decimal("0.00")
    instructions: list[MovementInstruction] = []

    for line in payload.items:
        product = catalog_repository.get_product_by_id(db, line.product_id)
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Product not found."
            )
        base_qty = convert_to_base_quantity(
            db, product_id=product.id, unit_id=line.unit_id, quantity=line.quantity
        )
        line_total = (line.quantity * line.unit_cost).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
        total_amount += line_total

        db.add(
            PurchaseReturnItem(
                purchase_return_id=pr.id,
                product_id=product.id,
                batch_id=line.batch_id,
                unit_id=line.unit_id,
                entered_quantity=line.quantity.quantize(QTY_QUANT, rounding=ROUND_HALF_UP),
                base_quantity=base_qty,
                unit_cost=line.unit_cost.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP),
                line_total=line_total,
            )
        )
        instructions.append(
            MovementInstruction(
                location_id=location.id,
                product_id=product.id,
                batch_id=line.batch_id,
                stock_status=payload.stock_status,
                movement_type="PURCHASE_RETURN_OUT",
                entered_unit_id=line.unit_id,
                entered_quantity=line.quantity,
                base_quantity_delta=-base_qty,
                reference_type="PURCHASE_RETURN",
                reference_id=pr.id,
                reason=payload.reason.strip(),
            )
        )

    pr.total_amount = total_amount.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    db.flush()

    apply_stock_movements(
        db,
        instructions,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        as_of_date=payload.return_date,
    )

    if pr.total_amount > Decimal("0.00"):
        append_party_ledger_entry(
            db,
            party_type="SUPPLIER",
            party_id=supplier.id,
            financial_year_id=fy.id,
            entry_date=payload.return_date,
            source_type="PURCHASE_RETURN",
            source_id=pr.id,
            debit_amount=pr.total_amount,
            description=f"Purchase Return {doc_number}: {pr.reason}",
            actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        )
        if original_invoice is not None and original_invoice.balance_due > Decimal("0.00"):
            reduction = min(original_invoice.balance_due, pr.total_amount)
            original_invoice.balance_due = (original_invoice.balance_due - reduction).quantize(
                MONEY_QUANT, rounding=ROUND_HALF_UP
            )
            db.flush()

    loaded = repository.get_purchase_return_by_id(db, pr.id)
    if loaded is None:
        raise RuntimeError("Failed to reload purchase return.")
    result = PurchaseReturnRead.model_validate(loaded)
    record_audit_event(
        db,
        action="PURCHASE_RETURN_POSTED",
        entity_type="purchase_return",
        entity_id=pr.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def reverse_purchase_return(
    db: Session,
    *,
    return_id: uuid.UUID,
    reason: str,
    audit_ctx: AuditContext | None = None,
) -> PurchaseReturnRead:
    """Reverse a posted supplier return, restoring stock and supplier AP ledger."""
    pr = repository.get_purchase_return_by_id(db, return_id, for_update=True)
    if pr is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Purchase return not found."
        )
    if pr.status == "REVERSED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Purchase return is already reversed."
        )

    before = PurchaseReturnRead.model_validate(pr).model_dump(mode="json")

    orig_movements = repository.list_document_stock_movements(
        db, reference_type="PURCHASE_RETURN", reference_id=pr.id
    )
    reversal_instructions = [
        MovementInstruction(
            location_id=m.location_id,
            product_id=m.product_id,
            batch_id=m.batch_id,
            stock_status=m.stock_status,
            movement_type="REVERSAL",
            entered_unit_id=m.entered_unit_id,
            entered_quantity=m.entered_quantity,
            base_quantity_delta=-m.base_quantity_delta,
            reference_type="PURCHASE_RETURN_REVERSAL",
            reference_id=pr.id,
            reversal_of_movement_id=m.id,
            reason=reason.strip(),
        )
        for m in orig_movements
    ]
    apply_stock_movements(
        db,
        reversal_instructions,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
    )

    orig_ledger = repository.get_document_ledger_entry(
        db, source_type="PURCHASE_RETURN", source_id=pr.id
    )
    if orig_ledger is not None:
        append_party_ledger_entry(
            db,
            party_type="SUPPLIER",
            party_id=pr.supplier_id,
            financial_year_id=pr.financial_year_id,
            entry_date=datetime.now(UTC).date(),
            source_type="REVERSAL",
            source_id=pr.id,
            credit_amount=orig_ledger.debit_amount,
            reversal_of_entry_id=orig_ledger.id,
            description=f"Reversal of Return {pr.document_number}: {reason.strip()}",
            actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        )

    if pr.original_invoice_id is not None:
        orig_inv = repository.get_purchase_invoice_by_id(
            db, pr.original_invoice_id, for_update=True
        )
        if orig_inv is not None and orig_inv.status == "POSTED":
            max_due = orig_inv.total_amount - orig_inv.paid_amount
            orig_inv.balance_due = min(max_due, orig_inv.balance_due + pr.total_amount).quantize(
                MONEY_QUANT, rounding=ROUND_HALF_UP
            )

    pr.status = "REVERSED"
    pr.reversal_reason = reason.strip()
    pr.reversed_at = datetime.now(UTC)
    pr.reversed_by = audit_ctx.actor_user_id if audit_ctx else None
    db.flush()

    after = PurchaseReturnRead.model_validate(pr).model_dump(mode="json")
    record_audit_event(
        db,
        action="PURCHASE_RETURN_REVERSED",
        entity_type="purchase_return",
        entity_id=pr.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        reason=reason.strip(),
        before_state=before,
        after_state=after,
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    db.commit()
    db.refresh(pr)
    return PurchaseReturnRead.model_validate(pr)


def list_purchase_invoices(
    db: Session,
    *,
    supplier_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
) -> list[PurchaseInvoiceRead]:
    """List purchase invoices."""
    return [
        PurchaseInvoiceRead.model_validate(inv)
        for inv in repository.list_purchase_invoices(
            db, supplier_id=supplier_id, location_id=location_id
        )
    ]


def list_purchase_returns(
    db: Session, *, supplier_id: uuid.UUID | None = None
) -> list[PurchaseReturnRead]:
    """List supplier returns."""
    return [
        PurchaseReturnRead.model_validate(ret)
        for ret in repository.list_purchase_returns(db, supplier_id=supplier_id)
    ]
