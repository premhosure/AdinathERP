"""Database repository primitives for append-only audit logs."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditLog


def insert_audit_log(db: Session, entry: AuditLog) -> AuditLog:
    """Append an audit log row inside the active database transaction."""
    db.add(entry)
    db.flush()
    return entry


def list_audit_logs(
    db: Session,
    *,
    action: str | None = None,
    entity_type: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[AuditLog]:
    """Query audit logs ordered newest-first with optional filters."""
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action.strip())
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type.strip())
    if actor_user_id is not None:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)

    stmt = stmt.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit)
    return list(db.scalars(stmt).all())
