"""Secret-redaction sanitizer ensuring credentials and tokens never enter audit_logs."""

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

REDACTED_VALUE = "[REDACTED]"

_EXACT_SENSITIVE_KEYS = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "secret",
        "token",
        "jwt",
        "session_id",
        "sid",
        "cookie",
        "cookies",
        "authorization",
        "otp",
        "pin",
        "dsn",
        "database_url",
        "private_key",
        "api_key",
        "apikey",
        "service_role",
    }
)

_SUBSTRING_SENSITIVE_MARKERS = (
    "password",
    "passwd",
    "secret",
    "token_hash",
    "access_token",
    "refresh_token",
    "jwt",
    "session_id",
    "api_key",
    "apikey",
    "private_key",
    "credential",
    "service_role",
    "database_url",
    "connection_string",
)

_SUFFIX_SENSITIVE_MARKERS = (
    "_token",
    "_secret",
    "_key",
    "_password",
    "_pin",
    "_otp",
)

_SAFE_KEY_EXCEPTIONS = frozenset({"idempotency_key", "token_version"})

_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_DSN_CREDS_RE = re.compile(r"(?i)(postgres(?:ql)?(?:\+\w+)?://)([^/\s@]+)@")
_KV_SECRET_RE = re.compile(
    r"(?i)\b(password|passwd|secret|token|access_token|refresh_token|api_key|otp|pin)"
    r"\s*([=:])\s*([^\s,;]+)"
)


def is_sensitive_key(key: str) -> bool:
    """Return True if a mapping key represents a secret, token, credential, or session ID."""
    normalized = key.strip().lower()
    if normalized in _SAFE_KEY_EXCEPTIONS:
        return False
    if normalized in _EXACT_SENSITIVE_KEYS:
        return True
    if any(marker in normalized for marker in _SUBSTRING_SENSITIVE_MARKERS):
        return True
    return normalized.endswith(_SUFFIX_SENSITIVE_MARKERS)


def sanitize_text(value: str | None) -> str | None:
    """Strip inline Bearer tokens, JWTs, DB URL credentials, and key=secret pairs."""
    if value is None:
        return None
    cleaned = _BEARER_RE.sub(f"Bearer {REDACTED_VALUE}", value)
    cleaned = _JWT_RE.sub(REDACTED_VALUE, cleaned)
    cleaned = _DSN_CREDS_RE.sub(rf"\1{REDACTED_VALUE}@", cleaned)
    cleaned = _KV_SECRET_RE.sub(rf"\1\2{REDACTED_VALUE}", cleaned)
    return cleaned


def redact_sensitive_data(value: Any, *, _depth: int = 0) -> Any:
    """Recursively sanitize dicts/lists/scalars into JSON-safe redacted structures."""
    if _depth > 20:
        return "[TRUNCATED]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if is_sensitive_key(key_str):
                sanitized[key_str] = REDACTED_VALUE
            else:
                sanitized[key_str] = redact_sensitive_data(v, _depth=_depth + 1)
        return sanitized
    if isinstance(value, (list, tuple, set)):
        return [redact_sensitive_data(item, _depth=_depth + 1) for item in value]
    return sanitize_text(str(value))
