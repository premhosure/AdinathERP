"""Pydantic v2 schemas for multi-location management."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LocationType = Literal["SHOP", "WAREHOUSE", "GODOWN"]


class LocationCreateRequest(BaseModel):
    """Payload to create a shop, warehouse, or godown."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=2, max_length=150)
    location_type: LocationType = "SHOP"
    is_default: bool = False
    is_active: bool = True
    address: str | None = Field(default=None, max_length=500)


class LocationUpdateRequest(BaseModel):
    """Payload to update an existing location."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=150)
    location_type: LocationType | None = None
    is_default: bool | None = None
    is_active: bool | None = None
    address: str | None = Field(default=None, max_length=500)


class LocationRead(BaseModel):
    """Public representation of a location."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    code: str
    name: str
    location_type: str
    is_default: bool
    is_active: bool
    address: str | None
    created_at: datetime
    updated_at: datetime
