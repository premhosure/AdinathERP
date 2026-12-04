"""Read-only HTTP routes for viewing immutable audit logs."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.audit import service
from app.modules.audit.schemas import AuditLogRead
from app.modules.auth.dependencies import require_permissions
from app.modules.auth.schemas import UserProfile

audit_router = APIRouter(prefix="/audit", tags=["audit"])


@audit_router.get("/logs", response_model=list[AuditLogRead])
def list_audit_logs(
    _current_user: Annotated[UserProfile, Depends(require_permissions("audit:read"))],
    db: Annotated[Session, Depends(get_db)],
    action: Annotated[str | None, Query(max_length=80)] = None,
    entity_type: Annotated[str | None, Query(max_length=80)] = None,
    actor_user_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AuditLogRead]:
    """View immutable audit log records (strictly restricted to audit:read permission)."""
    return service.query_audit_logs(
        db,
        action=action,
        entity_type=entity_type,
        actor_user_id=actor_user_id,
        limit=limit,
        offset=offset,
    )
