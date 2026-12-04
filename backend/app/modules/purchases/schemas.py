"""Pydantic v2 schemas for purchase invoices, batch inwarding, reversals, and supplier returns."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.inventory.schemas import StockStatus


class PurchaseInvoiceLineInput(BaseModel):
    """Single purchase line with existing or new batch details."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    batch_number: str | None = Field(default=None, max_length=64)
    mfg_date: date | None = None
    expiry_date: date | None = None
    mrp: Decimal | None = Field(default=None, ge=Decimal("0"))
    unit_id: uuid.UUID
    quantity: Decimal = Field(gt=Decimal("0"))
    unit_cost: Decimal = Field(ge=Decimal("0"))
    line_discount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))

    @model_validator(mode="after")
    def validate_dates(self) -> "PurchaseInvoiceLineInput":
        """Reject expiry dates earlier than mfg date."""
        if self.mfg_date and self.expiry_date and self.expiry_date < self.mfg_date:
            raise ValueError("expiry_date cannot precede mfg_date.")
        return self


class PurchaseInvoiceCreateRequest(BaseModel):
    """Payload to record a purchase invoice and inward stock atomically."""

    model_config = ConfigDict(extra="forbid")

    location_id: uuid.UUID
    supplier_id: uuid.UUID
    financial_year_id: uuid.UUID | None = None
    supplier_invoice_no: str | None = Field(default=None, max_length=64)
    invoice_date: date
    due_date: date | None = None
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))
    notes: str | None = Field(default=None, max_length=500)
    items: list[PurchaseInvoiceLineInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_due_date(self) -> "PurchaseInvoiceLineInput | PurchaseInvoiceCreateRequest":
        """Ensure due_date does not precede invoice_date."""
        if self.due_date is not None and self.due_date < self.invoice_date:
            raise ValueError("due_date cannot precede invoice_date.")
        return self


class PurchaseInvoiceItemRead(BaseModel):
    """Purchase invoice item read schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None
    unit_id: uuid.UUID
    entered_quantity: Decimal
    base_quantity: Decimal
    unit_cost: Decimal
    line_discount: Decimal
    line_total: Decimal


class PurchaseInvoiceRead(BaseModel):
    """Purchase invoice read schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    location_id: uuid.UUID
    supplier_id: uuid.UUID
    financial_year_id: uuid.UUID
    document_number: str
    supplier_invoice_no: str | None
    invoice_date: date
    due_date: date | None
    status: str
    subtotal_amount: Decimal
    discount_amount: Decimal
    round_off_amount: Decimal
    total_amount: Decimal
    paid_amount: Decimal
    balance_due: Decimal
    reversal_reason: str | None
    reversed_at: datetime | None
    notes: str | None
    created_at: datetime
    items: list[PurchaseInvoiceItemRead] = Field(default_factory=list)


class DocumentReverseRequest(BaseModel):
    """Mandatory reason payload for reversing a posted document."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=5, max_length=500)


class PurchaseReturnLineInput(BaseModel):
    """Line item for returning stock to a supplier."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    unit_id: uuid.UUID
    quantity: Decimal = Field(gt=Decimal("0"))
    unit_cost: Decimal = Field(ge=Decimal("0"))


class PurchaseReturnCreateRequest(BaseModel):
    """Payload to record a supplier return / debit note (including Q4 expired returns)."""

    model_config = ConfigDict(extra="forbid")

    location_id: uuid.UUID
    supplier_id: uuid.UUID
    financial_year_id: uuid.UUID | None = None
    original_invoice_id: uuid.UUID | None = None
    return_date: date
    stock_status: StockStatus = "EXPIRED"
    reason: str = Field(min_length=5, max_length=500)
    items: list[PurchaseReturnLineInput] = Field(min_length=1)


class PurchaseReturnItemRead(BaseModel):
    """Purchase return line read schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None
    unit_id: uuid.UUID
    entered_quantity: Decimal
    base_quantity: Decimal
    unit_cost: Decimal
    line_total: Decimal


class PurchaseReturnRead(BaseModel):
    """Purchase return read schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    location_id: uuid.UUID
    supplier_id: uuid.UUID
    financial_year_id: uuid.UUID
    original_invoice_id: uuid.UUID | None
    document_number: str
    return_date: date
    stock_status: str
    status: str
    total_amount: Decimal
    reason: str
    reversal_reason: str | None
    reversed_at: datetime | None
    created_at: datetime
    items: list[PurchaseReturnItemRead] = Field(default_factory=list)
