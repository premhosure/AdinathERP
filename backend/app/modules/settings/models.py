"""SQLAlchemy 2.x models for businesses, financial_years, and document_sequences."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.auth.models import utc_now

DOCUMENT_TYPES: tuple[str, ...] = (
    "SALES_INVOICE",
    "BILL_OF_SUPPLY",
    "CREDIT_NOTE",
    "DEBIT_NOTE",
    "PURCHASE_INVOICE",
    "PURCHASE_RETURN",
    "PAYMENT_RECEIPT",
    "PAYMENT_PAYOUT",
    "STOCK_TRANSFER",
)


class Business(Base):
    """Primary business profile and operational settings."""

    __tablename__ = "businesses"
    __table_args__ = (
        CheckConstraint("is_singleton = true", name="business_singleton_only"),
        UniqueConstraint("is_singleton", name="uq_businesses_singleton"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    trade_name: Mapped[str] = mapped_column(String(200), nullable=False)
    state_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    base_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    settings_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    is_singleton: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class FinancialYear(Base):
    """Financial year lifecycle and numbering scope."""

    __tablename__ = "financial_years"
    __table_args__ = (
        UniqueConstraint("business_id", "code", name="uq_financial_years_business_code"),
        CheckConstraint("end_date > start_date", name="end_date_after_start_date"),
        CheckConstraint("NOT (is_closed AND is_active)", name="closed_fy_cannot_be_active"),
        Index(
            "uq_financial_years_single_active",
            "business_id",
            unique=True,
            postgresql_where=text("is_active IS TRUE"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class DocumentSequence(Base):
    """Concurrency-safe FY/location-scoped sequential document counter."""

    __tablename__ = "document_sequences"
    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "financial_year_id",
            "document_type",
            "location_id",
            name="uq_document_sequences_scope",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint(
            "document_type IN ("
            "'SALES_INVOICE', 'BILL_OF_SUPPLY', 'CREDIT_NOTE', 'DEBIT_NOTE', "
            "'PURCHASE_INVOICE', 'PURCHASE_RETURN', 'PAYMENT_RECEIPT', "
            "'PAYMENT_PAYOUT', 'STOCK_TRANSFER')",
            name="document_type_valid",
        ),
        CheckConstraint("current_number >= 0", name="current_number_non_negative"),
        CheckConstraint(
            "padding_length >= 1 AND padding_length <= 10",
            name="padding_length_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
    )
    financial_year_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financial_years.id", ondelete="CASCADE"),
        nullable=False,
    )
    location_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
        nullable=True,
    )
    document_type: Mapped[str] = mapped_column(String(32), nullable=False)
    prefix: Mapped[str] = mapped_column(String(32), nullable=False)
    current_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    padding_length: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
