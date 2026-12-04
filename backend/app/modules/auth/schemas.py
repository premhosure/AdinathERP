"""Pydantic v2 schemas for authentication, sessions, and RBAC."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    """Credentials payload for backend-managed login."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class RoleSummary(BaseModel):
    """Public role summary returned with user profile and RBAC listings."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    description: str | None = None
    default_max_discount_pct: Decimal
    is_read_only: bool


class UserProfile(BaseModel):
    """Authenticated user profile with effective roles, permissions, and limits."""

    id: uuid.UUID
    username: str
    email: str | None
    full_name: str
    is_active: bool
    is_read_only: bool
    effective_max_discount_pct: Decimal
    roles: list[str]
    permissions: list[str]
    ca_financial_year_scopes: list[str]
    created_at: datetime


class TokenResponse(BaseModel):
    """Access token response (refresh token is issued via HttpOnly cookie)."""

    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int
    user: UserProfile


class UserCreateRequest(BaseModel):
    """Admin payload to provision a new ERP user with assigned roles."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: str | None = Field(default=None, max_length=255)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role_codes: list[str] = Field(min_length=1)
    max_discount_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"))
    ca_financial_year_scope: str | None = Field(default=None, max_length=32)


class RevokeSessionsRequest(BaseModel):
    """Request to revoke all active sessions for a user (or current user if omitted)."""

    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID | None = None
    reason: str = Field(default="admin_revoked", min_length=3, max_length=120)


class RevokeSessionsResponse(BaseModel):
    """Summary of revoked sessions."""

    user_id: uuid.UUID
    revoked_sessions_count: int
    reason: str
