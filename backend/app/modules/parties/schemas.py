"""Pydantic v2 schemas for customers, suppliers, credit status, opening balances, and ledger."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

PartyType = Literal["CUSTOMER", "SUPPLIER"]
LedgerDirection = Literal["DEBIT", "CREDIT"]
CreditWarningLevel = Literal["NONE", "SOFT_WARNING", "OVERRIDE_REQUIRED"]
BalanceSide = Literal["DR", "CR", "SETTLED"]


class CustomerCreateRequest(BaseModel):
    """Payload to create a customer master record."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    gstin: str | None = Field(default=None, max_length=15)
    state_code: str | None = Field(default=None, max_length=10)
    billing_address: str | None = Field(default=None, max_length=1000)
    credit_limit: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))
    credit_days: int = Field(default=0, ge=0, le=3650)


class CustomerUpdateRequest(BaseModel):
    """Payload to update a customer profile or credit settings."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    gstin: str | None = Field(default=None, max_length=15)
    state_code: str | None = Field(default=None, max_length=10)
    billing_address: str | None = Field(default=None, max_length=1000)
    credit_limit: Decimal | None = Field(default=None, ge=Decimal("0"))
    credit_days: int | None = Field(default=None, ge=0, le=3650)
    is_active: bool | None = None


class CustomerRead(BaseModel):
    """Customer public schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    phone: str | None
    email: str | None
    gstin: str | None
    state_code: str | None
    billing_address: str | None
    credit_limit: Decimal
    credit_days: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CustomerCreditStatusRead(BaseModel):
    """Real-time customer credit exposure and Q7 override requirement check."""

    customer_id: uuid.UUID
    customer_code: str
    customer_name: str
    credit_limit: Decimal
    credit_days: int
    current_exposure: Decimal
    overdue_amount: Decimal
    utilization_pct: Decimal
    is_over_limit: bool
    has_overdue: bool
    warning_level: CreditWarningLevel


class SupplierCreateRequest(BaseModel):
    """Payload to create a supplier master record."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    gstin: str | None = Field(default=None, max_length=15)
    state_code: str | None = Field(default=None, max_length=10)
    address: str | None = Field(default=None, max_length=1000)
    payment_terms_days: int = Field(default=0, ge=0, le=3650)


class SupplierUpdateRequest(BaseModel):
    """Payload to update supplier profile or payment terms."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    gstin: str | None = Field(default=None, max_length=15)
    state_code: str | None = Field(default=None, max_length=10)
    address: str | None = Field(default=None, max_length=1000)
    payment_terms_days: int | None = Field(default=None, ge=0, le=3650)
    is_active: bool | None = None


class SupplierRead(BaseModel):
    """Supplier public schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    phone: str | None
    email: str | None
    gstin: str | None
    state_code: str | None
    address: str | None
    payment_terms_days: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class OpeningBalanceCreateRequest(BaseModel):
    """Payload to record an invoice-wise open bill or lump-sum cutover balance (Q9)."""

    model_config = ConfigDict(extra="forbid")

    party_type: PartyType
    party_id: uuid.UUID
    financial_year_id: uuid.UUID | None = None
    reference_no: str | None = Field(default=None, max_length=64)
    bill_date: date
    due_date: date | None = None
    direction: LedgerDirection | None = None
    amount: Decimal = Field(gt=Decimal("0"))
    is_legacy_bill: bool = False
    notes: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_bill_dates(self) -> "OpeningBalanceCreateRequest":
        """Ensure due_date is not before bill_date and legacy bills carry a reference."""
        if self.due_date is not None and self.due_date < self.bill_date:
            raise ValueError("due_date cannot precede bill_date.")
        if self.is_legacy_bill and not (self.reference_no and self.reference_no.strip()):
            raise ValueError("reference_no is required for invoice-wise legacy open bills.")
        return self


class OpeningBalanceRead(BaseModel):
    """Opening balance entry read schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    party_type: str
    party_id: uuid.UUID
    financial_year_id: uuid.UUID
    reference_no: str | None
    bill_date: date
    due_date: date | None
    direction: str
    amount: Decimal
    balance_due: Decimal
    is_legacy_bill: bool
    notes: str | None
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class PartyLedgerEntryRead(BaseModel):
    """Append-only party subledger line read schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    party_type: str
    party_id: uuid.UUID
    financial_year_id: uuid.UUID
    entry_date: date
    source_type: str
    source_id: uuid.UUID
    debit_amount: Decimal
    credit_amount: Decimal
    reversal_of_entry_id: uuid.UUID | None
    description: str | None
    created_by: uuid.UUID | None
    created_at: datetime


class PartyBalanceSummaryRead(BaseModel):
    """Single-source-of-truth party ledger aggregate balance summary."""

    party_type: PartyType
    party_id: uuid.UUID
    total_debit: Decimal
    total_credit: Decimal
    net_balance: Decimal
    balance_side: BalanceSide
    open_opening_bills_due: Decimal
