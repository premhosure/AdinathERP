"""Pydantic v2 schemas for batches, stock movements, balances, status moves, and transfers."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

StockStatus = Literal["SELLABLE", "QUARANTINE", "DAMAGED", "EXPIRED"]
AdjustmentType = Literal[
    "OPENING_STOCK",
    "PURCHASE_IN",
    "ADJUSTMENT_IN",
    "ADJUSTMENT_OUT",
    "EXPIRED_WRITE_OFF",
    "DAMAGED_WRITE_OFF",
]


class ProductBatchCreateRequest(BaseModel):
    """Payload to register a product batch."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    batch_number: str = Field(min_length=1, max_length=64)
    mfg_date: date | None = None
    expiry_date: date | None = None
    purchase_cost_per_base_unit: Decimal = Field(default=Decimal("0.0000"), ge=Decimal("0"))
    mrp: Decimal | None = Field(default=None, ge=Decimal("0"))

    @model_validator(mode="after")
    def validate_dates(self) -> "ProductBatchCreateRequest":
        """Ensure expiry_date is not earlier than mfg_date."""
        if self.mfg_date and self.expiry_date and self.expiry_date < self.mfg_date:
            raise ValueError("expiry_date cannot precede mfg_date.")
        return self


class ProductBatchRead(BaseModel):
    """Public representation of a product batch."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    batch_number: str
    mfg_date: date | None
    expiry_date: date | None
    purchase_cost_per_base_unit: Decimal
    mrp: Decimal | None
    is_blocked: bool
    created_at: datetime


class StockAdjustmentRequest(BaseModel):
    """Payload to record opening stock, inward receipt, adjustment, or write-off."""

    model_config = ConfigDict(extra="forbid")

    location_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    stock_status: StockStatus = "SELLABLE"
    adjustment_type: AdjustmentType
    unit_id: uuid.UUID
    quantity: Decimal = Field(gt=Decimal("0"))
    reason: str = Field(min_length=3, max_length=500)


class StockStatusTransferRequest(BaseModel):
    """Payload to move stock between statuses (e.g. SELLABLE <-> QUARANTINE/DAMAGED/EXPIRED)."""

    model_config = ConfigDict(extra="forbid")

    location_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    from_status: StockStatus
    to_status: StockStatus
    unit_id: uuid.UUID
    quantity: Decimal = Field(gt=Decimal("0"))
    reason: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def validate_distinct_statuses(self) -> "StockStatusTransferRequest":
        """Ensure source and target statuses differ."""
        if self.from_status == self.to_status:
            raise ValueError("from_status and to_status must be different.")
        return self


class StockMovementRead(BaseModel):
    """Immutable stock movement read schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    location_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None
    stock_status: str
    movement_type: str
    entered_unit_id: uuid.UUID
    entered_quantity: Decimal
    base_quantity_delta: Decimal
    paired_movement_group_id: uuid.UUID | None
    reference_type: str
    reference_id: uuid.UUID | None
    reason: str | None
    created_by: uuid.UUID | None
    created_at: datetime


class BatchBalanceRead(BaseModel):
    """Current stock balance projection per (location, product, batch, status)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    location_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None
    stock_status: str
    quantity_on_hand: Decimal
    updated_at: datetime


class StockTransferLineInput(BaseModel):
    """Line item for an inter-location stock transfer."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    stock_status: StockStatus = "SELLABLE"
    unit_id: uuid.UUID
    quantity: Decimal = Field(gt=Decimal("0"))


class StockTransferCreateRequest(BaseModel):
    """Payload to dispatch (and optionally immediately receive) an inter-location transfer."""

    model_config = ConfigDict(extra="forbid")

    from_location_id: uuid.UUID
    to_location_id: uuid.UUID
    auto_receive: bool = True
    notes: str | None = Field(default=None, max_length=500)
    items: list[StockTransferLineInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_distinct_locations(self) -> "StockTransferCreateRequest":
        """Ensure transfer source and destination locations differ."""
        if self.from_location_id == self.to_location_id:
            raise ValueError("from_location_id and to_location_id must be different.")
        return self


class StockTransferItemRead(BaseModel):
    """Read schema for stock transfer line items."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None
    stock_status: str
    entered_unit_id: uuid.UUID
    entered_quantity: Decimal
    base_quantity: Decimal


class StockTransferRead(BaseModel):
    """Read schema for inter-location stock transfers."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    transfer_number: str | None
    from_location_id: uuid.UUID
    to_location_id: uuid.UUID
    status: str
    notes: str | None
    dispatched_at: datetime | None
    received_at: datetime | None
    created_at: datetime
    items: list[StockTransferItemRead] = Field(default_factory=list)


class NearExpiryAlertRead(BaseModel):
    """Batch near-expiry / expired alert bucket."""

    location_id: uuid.UUID
    location_code: str
    product_id: uuid.UUID
    sku: str
    product_name: str
    batch_id: uuid.UUID
    batch_number: str
    expiry_date: date
    days_to_expiry: int
    alert_bucket: Literal["EXPIRED", "EXPIRY_30", "EXPIRY_60", "EXPIRY_90"]
    stock_status: str
    quantity_on_hand: Decimal


class InventoryReconciliationReport(BaseModel):
    """Two-level reconciliation result between stock_movements and batch_balances."""

    is_reconciled: bool
    balance_mismatches: int
    unbalanced_status_transfer_groups: int
