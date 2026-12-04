"""Cryptographic helpers (Argon2id, JWT, refresh tokens) and login rate limiting."""

import hashlib
import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from threading import Lock

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, status
from jwt import InvalidTokenError

from app.core.config import Settings

_PASSWORD_HASHER = PasswordHasher()
# Constant dummy Argon2id hash used to prevent timing-based username enumeration.
_DUMMY_PASSWORD_HASH = _PASSWORD_HASHER.hash("timing-protection-dummy-secret")


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    if len(plain_password) < 8 or len(plain_password) > 128:
        raise ValueError("Password must be between 8 and 128 characters.")
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _PASSWORD_HASHER.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Run constant-work Argon2id verification when a username does not exist."""
    verify_password(plain_password, _DUMMY_PASSWORD_HASH)


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if stored Argon2id parameters should be upgraded."""
    return _PASSWORD_HASHER.check_needs_rehash(password_hash)


def generate_refresh_token() -> str:
    """Generate a high-entropy opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw_token: str) -> str:
    """Hash an opaque refresh token using SHA-256 for database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    token_version: int,
    settings: Settings,
) -> tuple[str, int]:
    """Create a signed short-lived JWT access token and return `(token, expires_in_seconds)`."""
    now = datetime.now(UTC)
    expires_delta = timedelta(minutes=settings.access_token_expire_minutes)
    exp = now + expires_delta
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "tv": token_version,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, int(expires_delta.total_seconds())


def decode_access_token(token: str, settings: Settings) -> dict:
    """Validate and decode a JWT access token or raise 401."""
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired access token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "sid", "tv", "type", "exp"]},
        )
    except InvalidTokenError as exc:
        raise credentials_error from exc

    if payload.get("type") != "access":
        raise credentials_error
    return payload


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter for login attempts."""

    def __init__(self, window_seconds: int, max_attempts: int) -> None:
        self._window_seconds = window_seconds
        self._max_attempts = max_attempts
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check_and_record(self, key: str) -> None:
        """Record an attempt for `key` and raise 429 if limit is exceeded."""
        now = time.monotonic()
        cutoff = now - self._window_seconds

        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_attempts:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many login attempts. Please wait and try again.",
                )
            bucket.append(now)

    def clear(self) -> None:
        """Clear all recorded rate-limit buckets (for tests)."""
        with self._lock:
            self._hits.clear()
