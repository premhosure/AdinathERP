"""Pydantic v2 schemas for business settings, financial years, and document sequences."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DocumentType = Literal[
    "SALES_INVOICE",
    "BILL_OF_SUPPLY",
    "CREDIT_NOTE",
    "DEBIT_NOTE",
    "PURCHASE_INVOICE",
    "PURCHASE_RETURN",
    "PAYMENT_RECEIPT",
    "PAYMENT_PAYOUT",
    "STOCK_TRANSFER",
]


class BusinessUpsertRequest(BaseModel):
    """Payload to create or update the primary business profile."""

    model_config = ConfigDict(extra="forbid")

    legal_name: str = Field(min_length=2, max_length=200)
    trade_name: str = Field(min_length=2, max_length=200)
    state_code: str | None = Field(default=None, min_length=1, max_length=10)
    gstin: str | None = Field(default=None, min_length=15, max_length=15)
    base_currency: str = Field(default="INR", min_length=3, max_length=3)
    settings_json: dict[str, Any] = Field(default_factory=dict)


class BusinessRead(BaseModel):
    """Public business profile schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    legal_name: str
    trade_name: str
    state_code: str | None
    gstin: str | None
    base_currency: str
    settings_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class FinancialYearCreateRequest(BaseModel):
    """Payload to create a financial year."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=4, max_length=16, pattern=r"^[a-zA-Z0-9_-]+$")
    start_date: date
    end_date: date
    is_active: bool = False

    @model_validator(mode="after")
    def validate_date_order(self) -> "FinancialYearCreateRequest":
        """Ensure end_date strictly follows start_date."""
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date.")
        return self


class FinancialYearRead(BaseModel):
    """Public financial year representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    code: str
    start_date: date
    end_date: date
    is_active: bool
    is_closed: bool
    created_at: datetime
    updated_at: datetime


class DocumentSequenceCreateRequest(BaseModel):
    """Payload to configure an FY-scoped (and optionally location-scoped) sequence."""

    model_config = ConfigDict(extra="forbid")

    financial_year_id: uuid.UUID
    location_id: uuid.UUID | None = None
    document_type: DocumentType
    prefix: str = Field(min_length=1, max_length=32)
    starting_number: int = Field(default=0, ge=0)
    padding_length: int = Field(default=4, ge=1, le=10)


class DocumentSequenceRead(BaseModel):
    """Public document sequence representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    financial_year_id: uuid.UUID
    location_id: uuid.UUID | None
    document_type: str
    prefix: str
    current_number: int
    padding_length: int
    created_at: datetime
    updated_at: datetime
