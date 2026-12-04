"""Database repository primitives for auth, sessions, refresh tokens, and RBAC."""

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.modules.auth.models import (
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    User,
    UserRole,
    UserSession,
)


def get_user_by_username(db: Session, username: str, *, for_update: bool = False) -> User | None:
    """Fetch a user by normalized lowercase username."""
    stmt = (
        select(User)
        .options(
            selectinload(User.user_roles)
            .selectinload(UserRole.role)
            .selectinload(Role.role_permissions)
            .selectinload(RolePermission.permission)
        )
        .where(User.username == username.strip().lower())
    )
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_user_by_id(db: Session, user_id: uuid.UUID, *, for_update: bool = False) -> User | None:
    """Fetch a user with roles and permissions by ID."""
    stmt = (
        select(User)
        .options(
            selectinload(User.user_roles)
            .selectinload(UserRole.role)
            .selectinload(Role.role_permissions)
            .selectinload(RolePermission.permission)
        )
        .where(User.id == user_id)
    )
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_session_by_id(db: Session, session_id: uuid.UUID) -> UserSession | None:
    """Fetch a user session by ID."""
    return db.scalar(select(UserSession).where(UserSession.id == session_id))


def lock_refresh_token_by_hash(db: Session, token_hash: str) -> RefreshToken | None:
    """Acquire row lock on a RefreshToken by SHA-256 token hash."""
    stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    return db.scalar(stmt)


def lock_session_by_id(db: Session, session_id: uuid.UUID) -> UserSession | None:
    """Acquire row lock on a UserSession by ID."""
    stmt = select(UserSession).where(UserSession.id == session_id).with_for_update()
    return db.scalar(stmt)


def revoke_session_and_tokens(
    db: Session, *, session: UserSession, revoked_at: datetime, reason: str
) -> None:
    """Mark a session and all its unrevoked refresh tokens as revoked."""
    if session.revoked_at is None:
        session.revoked_at = revoked_at
        session.revoked_reason = reason
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.session_id == session.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=revoked_at)
    )


def revoke_all_sessions_for_user(
    db: Session, *, user: User, revoked_at: datetime, reason: str
) -> int:
    """Increment user token_version and revoke every active session and refresh token."""
    user.token_version += 1

    active_sessions = db.scalars(
        select(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .with_for_update()
    ).all()

    for session in active_sessions:
        revoke_session_and_tokens(db, session=session, revoked_at=revoked_at, reason=reason)

    return len(active_sessions)


def list_roles(db: Session) -> list[Role]:
    """Return all RBAC roles ordered by code."""
    return list(db.scalars(select(Role).order_by(Role.code)).all())


def get_roles_by_codes(db: Session, codes: list[str]) -> list[Role]:
    """Fetch Role rows matching the provided role codes."""
    normalized = [code.strip().upper() for code in codes]
    return list(db.scalars(select(Role).where(Role.code.in_(normalized))).all())


def get_permissions_by_codes(db: Session, codes: list[str]) -> list[Permission]:
    """Fetch Permission rows matching the provided permission codes."""
    return list(db.scalars(select(Permission).where(Permission.code.in_(codes))).all())
