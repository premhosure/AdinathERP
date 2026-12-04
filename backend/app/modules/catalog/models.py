"""SQLAlchemy 2.x models for categories, brands, units, conversions, products, and pricing."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.auth.models import utc_now


class Category(Base):
    """Product category with default batch/expiry tracking flags."""

    __tablename__ = "categories"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    default_track_batches: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    default_track_expiry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class Brand(Base):
    """Product manufacturer or brand master."""

    __tablename__ = "brands"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class Unit(Base):
    """Measurement unit (BAG, KG, L, ML, PKT, PCS) with fractional rules."""

    __tablename__ = "units"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    is_fractional_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class Product(Base):
    """Sellable or stocked agricultural product."""

    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(
            "NOT (track_expiry AND NOT track_batches)",
            name="expiry_requires_batch_tracking",
        ),
        CheckConstraint("near_expiry_alert_days > 0", name="near_expiry_alert_days_positive"),
        CheckConstraint("min_stock_alert_qty >= 0", name="min_stock_alert_qty_non_negative"),
        Index("ix_products_name", "name"),
        Index("ix_products_category_id", "category_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sku: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
    )
    brand_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("brands.id", ondelete="RESTRICT"),
        nullable=True,
    )
    base_unit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("units.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # HSN/SAC placeholder only (tax logic gated on Phase 3 CA-approved GST spec per ADR-007).
    hsn_sac_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    track_batches: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    track_expiry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    near_expiry_alert_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    min_stock_alert_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0.0000")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    category: Mapped["Category"] = relationship()
    brand: Mapped["Brand | None"] = relationship()
    base_unit: Mapped["Unit"] = relationship()
    conversions: Mapped[list["UnitConversion"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )
    unit_prices: Mapped[list["ProductUnitPrice"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )


class UnitConversion(Base):
    """Exact fixed-point conversion multiplier from a selling/purchase unit to base unit."""

    __tablename__ = "unit_conversions"
    __table_args__ = (
        UniqueConstraint("product_id", "from_unit_id", name="uq_unit_conversions_product_from"),
        CheckConstraint("conversion_factor > 0", name="conversion_factor_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_unit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("units.id", ondelete="RESTRICT"),
        nullable=False,
    )
    to_base_unit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("units.id", ondelete="RESTRICT"),
        nullable=False,
    )
    conversion_factor: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    product: Mapped["Product"] = relationship(back_populates="conversions")
    from_unit: Mapped["Unit"] = relationship(foreign_keys=[from_unit_id])
    to_base_unit: Mapped["Unit"] = relationship(foreign_keys=[to_base_unit_id])


class ProductUnitPrice(Base):
    """Per-unit selling price and hard-block cost floor (Q10)."""

    __tablename__ = "product_unit_prices"
    __table_args__ = (
        UniqueConstraint("product_id", "unit_id", name="uq_product_unit_prices_product_unit"),
        CheckConstraint("mrp IS NULL OR mrp >= 0", name="mrp_non_negative"),
        CheckConstraint(
            "default_selling_price >= 0",
            name="default_selling_price_non_negative",
        ),
        CheckConstraint(
            "cost_floor_per_unit IS NULL OR cost_floor_per_unit >= 0",
            name="cost_floor_non_negative",
        ),
        # Q10 Hard Block: never allow selling price below cost floor.
        CheckConstraint(
            "cost_floor_per_unit IS NULL OR default_selling_price >= cost_floor_per_unit",
            name="selling_price_meets_cost_floor",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
    )
    unit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("units.id", ondelete="RESTRICT"),
        nullable=False,
    )
    mrp: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    default_selling_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    cost_floor_per_unit: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    tax_inclusive_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    product: Mapped["Product"] = relationship(back_populates="unit_prices")
    unit: Mapped["Unit"] = relationship()
