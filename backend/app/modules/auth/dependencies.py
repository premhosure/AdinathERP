"""FastAPI authentication and RBAC permission dependency guards."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.modules.auth import repository
from app.modules.auth.schemas import UserProfile
from app.modules.auth.security import decode_access_token
from app.modules.auth.service import build_user_profile

_bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> UserProfile:
    """Validate Bearer JWT, confirm active user/session/token_version, and return profile."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized

    payload = decode_access_token(credentials.credentials, settings)
    try:
        user_id = uuid.UUID(str(payload["sub"]))
        session_id = uuid.UUID(str(payload["sid"]))
        token_version = int(payload["tv"])
    except (KeyError, ValueError) as exc:
        raise unauthorized from exc

    user = repository.get_user_by_id(db, user_id)
    session = repository.get_session_by_id(db, session_id)
    now = datetime.now(UTC)

    if (
        user is None
        or not user.is_active
        or user.token_version != token_version
        or session is None
        or session.user_id != user.id
        or session.revoked_at is not None
        or session.expires_at <= now
    ):
        raise unauthorized

    return build_user_profile(user)


def require_permissions(*required_permissions: str) -> Callable[[UserProfile], UserProfile]:
    """Require the authenticated user to hold every listed permission."""

    def dependency(
        current_user: Annotated[UserProfile, Depends(get_current_user)],
    ) -> UserProfile:
        user_perms = set(current_user.permissions)
        missing = [perm for perm in required_permissions if perm not in user_perms]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this operation.",
            )
        return current_user

    return dependency


def require_non_readonly(
    current_user: Annotated[UserProfile, Depends(get_current_user)],
) -> UserProfile:
    """Block strictly read-only roles (such as CA) from mutating operations."""
    if current_user.is_read_only:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Read-only accounts cannot perform write operations.",
        )
    return current_user
