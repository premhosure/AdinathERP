"""Audit logging service enforcing secret redaction before persistence."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.modules.audit import repository
from app.modules.audit.models import AuditLog
from app.modules.audit.sanitizer import redact_sensitive_data, sanitize_text
from app.modules.audit.schemas import AuditLogRead


@dataclass(frozen=True, slots=True)
class AuditContext:
    """Request metadata captured for audit attribution."""

    actor_user_id: uuid.UUID | None = None
    ip_address: str | None = None
    user_agent: str | None = None


def record_audit_event(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: str | uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    reason: str | None = None,
    before_state: Any = None,
    after_state: Any = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuditLog:
    """Sanitize payloads and insert an immutable audit_logs row in the caller's txn."""
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action.strip(),
        entity_type=entity_type.strip(),
        entity_id=str(entity_id) if entity_id is not None else None,
        reason=sanitize_text(reason),
        before_state=redact_sensitive_data(before_state) if before_state is not None else None,
        after_state=redact_sensitive_data(after_state) if after_state is not None else None,
        ip_address=ip_address[:64] if ip_address else None,
        user_agent=sanitize_text(user_agent[:512]) if user_agent else None,
    )
    return repository.insert_audit_log(db, entry)


def query_audit_logs(
    db: Session,
    *,
    action: str | None = None,
    entity_type: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[AuditLogRead]:
    """Return read-only audit log entries for authorized audit viewers."""
    entries = repository.list_audit_logs(
        db,
        action=action,
        entity_type=entity_type,
        actor_user_id=actor_user_id,
        limit=limit,
        offset=offset,
    )
    return [AuditLogRead.model_validate(entry) for entry in entries]
