"""Database repository primitives for batches, atomic balance locks, and transfers."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from app.modules.inventory.models import (
    BatchBalance,
    ProductBatch,
    StockMovement,
    StockTransfer,
)


def list_batches(db: Session, *, product_id: uuid.UUID | None = None) -> list[ProductBatch]:
    """List batches optionally filtered by product."""
    stmt = select(ProductBatch).order_by(
        ProductBatch.expiry_date.asc().nulls_last(),
        ProductBatch.batch_number.asc(),
    )
    if product_id is not None:
        stmt = stmt.where(ProductBatch.product_id == product_id)
    return list(db.scalars(stmt).all())


def get_batch_by_id(db: Session, batch_id: uuid.UUID) -> ProductBatch | None:
    """Fetch a batch by ID."""
    return db.scalar(select(ProductBatch).where(ProductBatch.id == batch_id))


def get_batch_by_product_and_number(
    db: Session, *, product_id: uuid.UUID, batch_number: str
) -> ProductBatch | None:
    """Fetch a batch by `(product_id, batch_number)`."""
    return db.scalar(
        select(ProductBatch).where(
            ProductBatch.product_id == product_id,
            ProductBatch.batch_number == batch_number,
        )
    )


def ensure_and_lock_batch_balance(
    db: Session,
    *,
    location_id: uuid.UUID,
    product_id: uuid.UUID,
    batch_id: uuid.UUID | None,
    stock_status: str,
    now: datetime,
) -> BatchBalance:
    """Atomically initialize batch_balances if absent and acquire SELECT ... FOR UPDATE."""
    stmt = (
        pg_insert(BatchBalance)
        .values(
            id=uuid.uuid4(),
            location_id=location_id,
            product_id=product_id,
            batch_id=batch_id,
            stock_status=stock_status,
            quantity_on_hand=Decimal("0.0000"),
            updated_at=now,
        )
        .on_conflict_do_nothing(constraint="uq_batch_balances_key")
    )
    db.execute(stmt)

    lock_stmt = (
        select(BatchBalance)
        .where(
            BatchBalance.location_id == location_id,
            BatchBalance.product_id == product_id,
            BatchBalance.batch_id.is_not_distinct_from(batch_id),
            BatchBalance.stock_status == stock_status,
        )
        .with_for_update()
    )
    balance = db.scalar(lock_stmt)
    if balance is None:
        raise RuntimeError("Failed to lock initialized batch_balances row.")
    return balance


def list_balances(
    db: Session,
    *,
    location_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    stock_status: str | None = None,
) -> list[BatchBalance]:
    """List current non-zero (or all matching) stock balance projections."""
    stmt = select(BatchBalance).order_by(BatchBalance.updated_at.desc())
    if location_id is not None:
        stmt = stmt.where(BatchBalance.location_id == location_id)
    if product_id is not None:
        stmt = stmt.where(BatchBalance.product_id == product_id)
    if stock_status is not None:
        stmt = stmt.where(BatchBalance.stock_status == stock_status)
    return list(db.scalars(stmt).all())


def list_stock_movements(
    db: Session,
    *,
    location_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    limit: int = 100,
) -> list[StockMovement]:
    """List immutable stock movements newest-first."""
    stmt = select(StockMovement).order_by(StockMovement.created_at.desc()).limit(limit)
    if location_id is not None:
        stmt = stmt.where(StockMovement.location_id == location_id)
    if product_id is not None:
        stmt = stmt.where(StockMovement.product_id == product_id)
    return list(db.scalars(stmt).all())


def get_transfer_by_id(
    db: Session,
    transfer_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> StockTransfer | None:
    """Fetch a stock transfer with its line items."""
    stmt = (
        select(StockTransfer)
        .options(selectinload(StockTransfer.items))
        .where(StockTransfer.id == transfer_id)
    )
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def list_transfers(db: Session) -> list[StockTransfer]:
    """List stock transfers newest-first."""
    stmt = (
        select(StockTransfer)
        .options(selectinload(StockTransfer.items))
        .order_by(StockTransfer.created_at.desc())
    )
    return list(db.scalars(stmt).all())


def compute_movement_sums_by_key(
    db: Session,
) -> dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID | None, str], Decimal]:
    """Aggregate SUM(base_quantity_delta) across stock_movements per balance key."""
    rows = db.execute(
        select(
            StockMovement.location_id,
            StockMovement.product_id,
            StockMovement.batch_id,
            StockMovement.stock_status,
            func.coalesce(func.sum(StockMovement.base_quantity_delta), 0),
        ).group_by(
            StockMovement.location_id,
            StockMovement.product_id,
            StockMovement.batch_id,
            StockMovement.stock_status,
        )
    ).all()
    return {
        (loc, prod, batch, status): Decimal(str(total)) for loc, prod, batch, status, total in rows
    }


def count_unbalanced_status_transfer_groups(db: Session) -> int:
    """Count paired_movement_group_id groups whose net delta across statuses != 0."""
    rows = db.execute(
        select(
            StockMovement.paired_movement_group_id,
            func.sum(StockMovement.base_quantity_delta).label("net_delta"),
        )
        .where(StockMovement.paired_movement_group_id.is_not(None))
        .group_by(StockMovement.paired_movement_group_id)
        .having(func.sum(StockMovement.base_quantity_delta) != 0)
    ).all()
    return len(rows)
