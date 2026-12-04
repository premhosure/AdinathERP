"""Pydantic v2 read schema for immutable audit log entries."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditLogRead(BaseModel):
    """Read-only representation of an audit log record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: str | None
    reason: str | None
    before_state: dict[str, Any] | list[Any] | None
    after_state: dict[str, Any] | list[Any] | None
    ip_address: str | None
    user_agent: str | None
    created_at: datetime
