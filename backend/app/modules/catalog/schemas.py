"""Pydantic v2 schemas for categories, brands, units, products, conversions, and prices."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CategoryCreateRequest(BaseModel):
    """Payload to create a product category."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=2, max_length=120)
    default_track_batches: bool = False
    default_track_expiry: bool = False

    @model_validator(mode="after")
    def validate_tracking_flags(self) -> "CategoryCreateRequest":
        """Ensure expiry tracking implies batch tracking."""
        if self.default_track_expiry and not self.default_track_batches:
            raise ValueError("default_track_expiry requires default_track_batches to be true.")
        return self


class CategoryRead(BaseModel):
    """Public category representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    default_track_batches: bool
    default_track_expiry: bool
    is_active: bool
    created_at: datetime


class BrandCreateRequest(BaseModel):
    """Payload to create a brand."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=2, max_length=120)


class BrandRead(BaseModel):
    """Public brand representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    is_active: bool
    created_at: datetime


class UnitCreateRequest(BaseModel):
    """Payload to create a measurement unit."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=16, pattern=r"^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=1, max_length=64)
    is_fractional_allowed: bool = False


class UnitRead(BaseModel):
    """Public measurement unit representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    is_fractional_allowed: bool
    is_active: bool
    created_at: datetime


class ProductCreateRequest(BaseModel):
    """Payload to create a catalog product."""

    model_config = ConfigDict(extra="forbid")

    sku: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    barcode: str | None = Field(default=None, min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=200)
    category_id: uuid.UUID
    brand_id: uuid.UUID | None = None
    base_unit_id: uuid.UUID
    hsn_sac_code: str | None = Field(default=None, max_length=16)
    track_batches: bool = False
    track_expiry: bool = False
    near_expiry_alert_days: int = Field(default=90, ge=1, le=3650)
    min_stock_alert_qty: Decimal = Field(default=Decimal("0.0000"), ge=Decimal("0"))

    @model_validator(mode="after")
    def validate_tracking_flags(self) -> "ProductCreateRequest":
        """Ensure expiry tracking implies batch tracking."""
        if self.track_expiry and not self.track_batches:
            raise ValueError("track_expiry requires track_batches to be true.")
        return self


class UnitConversionUpsertRequest(BaseModel):
    """Payload to configure conversion multiplier from selling/purchase unit to base unit."""

    model_config = ConfigDict(extra="forbid")

    from_unit_id: uuid.UUID
    conversion_factor: Decimal = Field(gt=Decimal("0"))


class UnitConversionRead(BaseModel):
    """Public unit conversion representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    from_unit_id: uuid.UUID
    to_base_unit_id: uuid.UUID
    conversion_factor: Decimal
    is_active: bool


class ProductUnitPriceUpsertRequest(BaseModel):
    """Payload to configure per-unit selling price with Q10 hard-block cost floor."""

    model_config = ConfigDict(extra="forbid")

    unit_id: uuid.UUID
    mrp: Decimal | None = Field(default=None, ge=Decimal("0"))
    default_selling_price: Decimal = Field(ge=Decimal("0"))
    cost_floor_per_unit: Decimal | None = Field(default=None, ge=Decimal("0"))
    tax_inclusive_flag: bool = True

    @model_validator(mode="after")
    def validate_q10_cost_floor(self) -> "ProductUnitPriceUpsertRequest":
        """Enforce Q10 hard block: selling price cannot be below cost floor."""
        if (
            self.cost_floor_per_unit is not None
            and self.default_selling_price < self.cost_floor_per_unit
        ):
            raise ValueError("Selling price cannot be below unit cost floor (Q10 hard block).")
        return self


class ProductUnitPriceRead(BaseModel):
    """Public per-unit pricing representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    unit_id: uuid.UUID
    mrp: Decimal | None
    default_selling_price: Decimal
    cost_floor_per_unit: Decimal | None
    tax_inclusive_flag: bool
    is_active: bool


class ProductRead(BaseModel):
    """Public product representation including conversions and unit pricing."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sku: str
    barcode: str | None
    name: str
    category_id: uuid.UUID
    brand_id: uuid.UUID | None
    base_unit_id: uuid.UUID
    hsn_sac_code: str | None
    track_batches: bool
    track_expiry: bool
    near_expiry_alert_days: int
    min_stock_alert_qty: Decimal
    is_active: bool
    created_at: datetime
    updated_at: datetime
    conversions: list[UnitConversionRead] = Field(default_factory=list)
    unit_prices: list[ProductUnitPriceRead] = Field(default_factory=list)
