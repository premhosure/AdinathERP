"""SQLAlchemy 2.x models for product_batches, stock_movements, batch_balances, and transfers."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.auth.models import utc_now

STOCK_STATUSES: tuple[str, ...] = ("SELLABLE", "QUARANTINE", "DAMAGED", "EXPIRED")
MOVEMENT_TYPES: tuple[str, ...] = (
    "OPENING_STOCK",
    "PURCHASE_IN",
    "SALE_OUT",
    "SALES_RETURN_IN",
    "PURCHASE_RETURN_OUT",
    "TRANSFER_OUT",
    "TRANSFER_IN",
    "STATUS_TRANSFER_OUT",
    "STATUS_TRANSFER_IN",
    "ADJUSTMENT",
    "EXPIRED_WRITE_OFF",
    "DAMAGED_WRITE_OFF",
    "REVERSAL",
)


class ProductBatch(Base):
    """Batch master tracking manufacturing/expiry dates and batch purchase cost."""

    __tablename__ = "product_batches"
    __table_args__ = (
        UniqueConstraint("product_id", "batch_number", name="uq_product_batches_product_batch"),
        CheckConstraint("purchase_cost_per_base_unit >= 0", name="purchase_cost_non_negative"),
        CheckConstraint("mrp IS NULL OR mrp >= 0", name="batch_mrp_non_negative"),
        CheckConstraint(
            "mfg_date IS NULL OR expiry_date IS NULL OR expiry_date >= mfg_date",
            name="expiry_after_mfg_date",
        ),
        Index("ix_product_batches_expiry_date", "expiry_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_number: Mapped[str] = mapped_column(String(64), nullable=False)
    mfg_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    purchase_cost_per_base_unit: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0.0000")
    )
    mrp: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    is_blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class StockMovement(Base):
    """Immutable, append-only source of truth for every physical stock quantity change."""

    __tablename__ = "stock_movements"
    __table_args__ = (
        CheckConstraint(
            "stock_status IN ('SELLABLE', 'QUARANTINE', 'DAMAGED', 'EXPIRED')",
            name="stock_movement_status_valid",
        ),
        CheckConstraint(
            "movement_type IN ("
            "'OPENING_STOCK', 'PURCHASE_IN', 'SALE_OUT', 'SALES_RETURN_IN', "
            "'PURCHASE_RETURN_OUT', 'TRANSFER_OUT', 'TRANSFER_IN', "
            "'STATUS_TRANSFER_OUT', 'STATUS_TRANSFER_IN', 'ADJUSTMENT', "
            "'EXPIRED_WRITE_OFF', 'DAMAGED_WRITE_OFF', 'REVERSAL')",
            name="stock_movement_type_valid",
        ),
        CheckConstraint("entered_quantity > 0", name="entered_quantity_positive"),
        CheckConstraint("base_quantity_delta != 0", name="base_quantity_delta_nonzero"),
        CheckConstraint(
            "(movement_type NOT IN ('STATUS_TRANSFER_OUT', 'STATUS_TRANSFER_IN')) "
            "OR paired_movement_group_id IS NOT NULL",
            name="status_transfer_requires_paired_group",
        ),
        Index(
            "uq_stock_movements_reversal_of",
            "reversal_of_movement_id",
            unique=True,
            postgresql_where=text("reversal_of_movement_id IS NOT NULL"),
        ),
        Index(
            "ix_stock_movements_balance_key",
            "location_id",
            "product_id",
            "batch_id",
            "stock_status",
        ),
        Index("ix_stock_movements_paired_group", "paired_movement_group_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("product_batches.id", ondelete="RESTRICT"),
        nullable=True,
    )
    stock_status: Mapped[str] = mapped_column(String(20), nullable=False)
    movement_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entered_unit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("units.id", ondelete="RESTRICT"),
        nullable=False,
    )
    entered_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    base_quantity_delta: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    paired_movement_group_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    reference_type: Mapped[str] = mapped_column(String(40), nullable=False)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reversal_of_movement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_movements.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class BatchBalance(Base):
    """Transactional stock projection keyed uniquely by (location, product, batch, status)."""

    __tablename__ = "batch_balances"
    __table_args__ = (
        UniqueConstraint(
            "location_id",
            "product_id",
            "batch_id",
            "stock_status",
            name="uq_batch_balances_key",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint(
            "stock_status IN ('SELLABLE', 'QUARANTINE', 'DAMAGED', 'EXPIRED')",
            name="batch_balance_status_valid",
        ),
        CheckConstraint("quantity_on_hand >= 0", name="quantity_on_hand_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("product_batches.id", ondelete="RESTRICT"),
        nullable=True,
    )
    stock_status: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity_on_hand: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0.0000")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class StockTransfer(Base):
    """Inter-location stock transfer header."""

    __tablename__ = "stock_transfers"
    __table_args__ = (
        CheckConstraint(
            "from_location_id != to_location_id",
            name="transfer_distinct_locations",
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'DISPATCHED', 'RECEIVED', 'CANCELLED')",
            name="transfer_status_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    transfer_number: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    from_location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    to_location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    items: Mapped[list["StockTransferItem"]] = relationship(
        back_populates="transfer", cascade="all, delete-orphan"
    )


class StockTransferItem(Base):
    """Line item belonging to an inter-location stock transfer."""

    __tablename__ = "stock_transfer_items"
    __table_args__ = (
        CheckConstraint(
            "stock_status IN ('SELLABLE', 'QUARANTINE', 'DAMAGED', 'EXPIRED')",
            name="transfer_item_status_valid",
        ),
        CheckConstraint("entered_quantity > 0", name="transfer_entered_qty_positive"),
        CheckConstraint("base_quantity > 0", name="transfer_base_qty_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    transfer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_transfers.id", ondelete="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("product_batches.id", ondelete="RESTRICT"),
        nullable=True,
    )
    stock_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SELLABLE")
    entered_unit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("units.id", ondelete="RESTRICT"),
        nullable=False,
    )
    entered_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    base_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)

    transfer: Mapped["StockTransfer"] = relationship(back_populates="items")
