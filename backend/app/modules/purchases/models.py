"""SQLAlchemy 2.x models for purchase invoices, invoice items, returns, and return items."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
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
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.auth.models import utc_now


class PurchaseInvoice(Base):
    """Supplier purchase bill posting atomic inward inventory and AP ledger entries."""

    __tablename__ = "purchase_invoices"
    __table_args__ = (
        UniqueConstraint(
            "financial_year_id",
            "document_number",
            name="uq_purchase_invoices_fy_doc_number",
        ),
        CheckConstraint("status IN ('POSTED', 'REVERSED')", name="purchase_invoice_status_valid"),
        CheckConstraint(
            "subtotal_amount >= 0 AND discount_amount >= 0 AND total_amount >= 0",
            name="purchase_invoice_amounts_non_negative",
        ),
        CheckConstraint(
            "paid_amount >= 0 AND balance_due >= 0 AND balance_due <= total_amount",
            name="purchase_invoice_balance_bounded",
        ),
        Index("ix_purchase_invoices_supplier_date", "supplier_id", "invoice_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    financial_year_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financial_years.id", ondelete="RESTRICT"),
        nullable=False,
    )
    document_number: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_invoice_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="POSTED")
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    round_off_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    balance_due: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    reversal_of_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_invoices.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    items: Mapped[list["PurchaseInvoiceItem"]] = relationship(
        back_populates="purchase_invoice",
        cascade="all, delete-orphan",
    )


class PurchaseInvoiceItem(Base):
    """Line item belonging to a purchase invoice."""

    __tablename__ = "purchase_invoice_items"
    __table_args__ = (
        CheckConstraint(
            "entered_quantity > 0 AND base_quantity > 0",
            name="purchase_item_qty_positive",
        ),
        CheckConstraint(
            "unit_cost >= 0 AND line_discount >= 0 AND line_total >= 0",
            name="purchase_item_amounts_non_negative",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    purchase_invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_invoices.id", ondelete="CASCADE"),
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
    unit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("units.id", ondelete="RESTRICT"),
        nullable=False,
    )
    entered_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    base_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_discount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    purchase_invoice: Mapped[PurchaseInvoice] = relationship(back_populates="items")


class PurchaseReturn(Base):
    """Supplier return / debit note (supports Q4 expired stock returns)."""

    __tablename__ = "purchase_returns"
    __table_args__ = (
        UniqueConstraint(
            "financial_year_id",
            "document_number",
            name="uq_purchase_returns_fy_doc_number",
        ),
        CheckConstraint(
            "stock_status IN ('SELLABLE', 'QUARANTINE', 'DAMAGED', 'EXPIRED')",
            name="purchase_return_stock_status_valid",
        ),
        CheckConstraint("status IN ('POSTED', 'REVERSED')", name="purchase_return_status_valid"),
        CheckConstraint("total_amount >= 0", name="purchase_return_total_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    financial_year_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financial_years.id", ondelete="RESTRICT"),
        nullable=False,
    )
    original_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_invoices.id", ondelete="RESTRICT"),
        nullable=True,
    )
    document_number: Mapped[str] = mapped_column(String(64), nullable=False)
    return_date: Mapped[date] = mapped_column(Date, nullable=False)
    stock_status: Mapped[str] = mapped_column(String(20), nullable=False, default="EXPIRED")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="POSTED")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    reversal_of_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_returns.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    items: Mapped[list["PurchaseReturnItem"]] = relationship(
        back_populates="purchase_return",
        cascade="all, delete-orphan",
    )


class PurchaseReturnItem(Base):
    """Line item returned to a supplier."""

    __tablename__ = "purchase_return_items"
    __table_args__ = (
        CheckConstraint(
            "entered_quantity > 0 AND base_quantity > 0",
            name="purchase_return_item_qty_positive",
        ),
        CheckConstraint(
            "unit_cost >= 0 AND line_total >= 0",
            name="purchase_return_item_amounts_non_negative",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    purchase_return_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_returns.id", ondelete="CASCADE"),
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
    unit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("units.id", ondelete="RESTRICT"),
        nullable=False,
    )
    entered_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    base_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    purchase_return: Mapped[PurchaseReturn] = relationship(back_populates="items")
