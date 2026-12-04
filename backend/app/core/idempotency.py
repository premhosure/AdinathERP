"""Transactional idempotency key engine for critical mutating endpoints."""

import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.modules.auth.models import IdempotencyKey


def compute_request_hash(payload: Any) -> str:
    """Compute a deterministic SHA-256 hash of a canonical JSON request payload."""
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def validate_request_timestamp(raw_timestamp: str | None, ttl_days: int) -> None:
    """Reject requests bearing stale X-Request-Timestamp older than the retention window."""
    if raw_timestamp is None:
        return
    try:
        parsed = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid X-Request-Timestamp header format; expected ISO-8601 UTC.",
        ) from exc

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)

    cutoff = datetime.now(UTC) - timedelta(days=ttl_days)
    if parsed < cutoff:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Stale request timestamp is outside the idempotency retention window.",
        )


def execute_idempotent(
    db: Session,
    *,
    user_id: uuid.UUID,
    endpoint: str,
    idempotency_key: str,
    request_payload: Any,
    ttl_days: int,
    status_code_on_create: int,
    operation: Callable[[Session], dict[str, Any] | list[Any]],
    request_timestamp: str | None = None,
) -> tuple[int, dict[str, Any] | list[Any], bool]:
    """Execute an operation once per (user_id, endpoint, idempotency_key) inside one ACID txn.

    Returns `(http_status_code, response_body, was_replayed)`.
    """
    cleaned_key = idempotency_key.strip()
    if not cleaned_key or len(cleaned_key) > 128:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Idempotency-Key header must be 1 to 128 characters.",
        )

    validate_request_timestamp(request_timestamp, ttl_days)

    now = datetime.now(UTC)
    request_hash = compute_request_hash(request_payload)
    expires_at = now + timedelta(days=ttl_days)

    record = IdempotencyKey(
        user_id=user_id,
        endpoint=endpoint,
        idempotency_key=cleaned_key,
        request_hash=request_hash,
        status="IN_PROGRESS",
        expires_at=expires_at,
    )

    try:
        with db.begin_nested():
            db.add(record)
            db.flush()
    except IntegrityError:
        existing = _lock_existing_key(db, user_id=user_id, endpoint=endpoint, key=cleaned_key)
        if existing is None or existing.status == "IN_PROGRESS":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency-In-Progress: a matching request is currently executing.",
            ) from None
        if existing.expires_at <= now:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency-Key has expired and cannot be replayed.",
            ) from None
        if existing.request_hash != request_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency-Key conflict: payload does not match the original request.",
            ) from None
        return (
            existing.response_code or status_code_on_create,
            existing.response_body if existing.response_body is not None else {},
            True,
        )

    result_body = operation(db)
    record.status = "COMPLETED"
    record.response_code = status_code_on_create
    record.response_body = result_body
    db.flush()
    db.commit()
    return status_code_on_create, result_body, False


def _lock_existing_key(
    db: Session, *, user_id: uuid.UUID, endpoint: str, key: str
) -> IdempotencyKey | None:
    """Lock an existing idempotency row briefly; return None if locked by an in-flight writer."""
    stmt = (
        select(IdempotencyKey)
        .where(
            IdempotencyKey.user_id == user_id,
            IdempotencyKey.endpoint == endpoint,
            IdempotencyKey.idempotency_key == key,
        )
        .with_for_update()
    )
    try:
        with db.begin_nested():
            db.execute(text("SET LOCAL lock_timeout = '1500ms'"))
            return db.scalar(stmt)
    except OperationalError:
        return None
