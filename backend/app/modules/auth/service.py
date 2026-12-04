"""Authoritative business logic for authentication, token rotation, and RBAC."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.audit.service import AuditContext, record_audit_event
from app.modules.auth import repository
from app.modules.auth.models import RefreshToken, User, UserRole, UserSession
from app.modules.auth.schemas import (
    RevokeSessionsResponse,
    RoleSummary,
    UserCreateRequest,
    UserProfile,
)
from app.modules.auth.security import (
    SlidingWindowRateLimiter,
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    password_needs_rehash,
    verify_dummy_password,
    verify_password,
)


def build_user_profile(user: User) -> UserProfile:
    """Compute effective roles, permissions, read-only status, and discount limit."""
    role_codes: list[str] = []
    perm_codes: set[str] = set()
    fy_scopes: list[str] = []
    role_discount_caps: list[Decimal] = []
    has_non_readonly_role = False

    for assignment in user.user_roles:
        role = assignment.role
        role_codes.append(role.code)
        role_discount_caps.append(role.default_max_discount_pct)
        if not role.is_read_only:
            has_non_readonly_role = True
        if assignment.ca_financial_year_scope:
            fy_scopes.append(assignment.ca_financial_year_scope)
        for rp in role.role_permissions:
            perm_codes.add(rp.permission.code)

    is_read_only = bool(role_codes) and not has_non_readonly_role
    if user.max_discount_pct is not None:
        effective_discount = user.max_discount_pct
    elif role_discount_caps:
        effective_discount = max(role_discount_caps)
    else:
        effective_discount = Decimal("0.00")

    return UserProfile(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        is_read_only=is_read_only,
        effective_max_discount_pct=effective_discount,
        roles=sorted(role_codes),
        permissions=sorted(perm_codes),
        ca_financial_year_scopes=sorted(set(fy_scopes)),
        created_at=user.created_at,
    )


def authenticate_user(
    db: Session,
    *,
    username: str,
    password: str,
    settings: Settings,
    rate_limiter: SlidingWindowRateLimiter,
    ip_address: str | None,
    user_agent: str | None,
) -> tuple[str, int, str, UserProfile]:
    """Authenticate credentials, create session + refresh token, and return tokens + profile."""
    normalized_username = username.strip().lower()
    rate_limiter.check_and_record(f"ip:{ip_address or 'unknown'}")
    rate_limiter.check_and_record(f"user:{normalized_username}")

    now = datetime.now(UTC)
    user = repository.get_user_by_username(db, normalized_username, for_update=True)

    if user is None:
        verify_dummy_password(password)
        record_audit_event(
            db,
            action="AUTH_LOGIN_FAILED",
            entity_type="user",
            reason="invalid_credentials",
            after_state={"username": normalized_username},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    if not user.is_active:
        record_audit_event(
            db,
            action="AUTH_LOGIN_FAILED",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            reason="account_inactive",
            after_state={"username": user.username},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is inactive.",
        )

    if user.locked_until is not None and user.locked_until > now:
        record_audit_event(
            db,
            action="AUTH_LOGIN_FAILED",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            reason="account_locked",
            after_state={"username": user.username, "locked_until": user.locked_until},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Account is temporarily locked due to repeated failed login attempts.",
        )

    if not verify_password(password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.auth_max_failed_attempts:
            user.locked_until = now + timedelta(minutes=settings.auth_lockout_minutes)
        record_audit_event(
            db,
            action="AUTH_LOGIN_FAILED",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            reason="invalid_password",
            after_state={
                "username": user.username,
                "failed_login_attempts": user.failed_login_attempts,
                "locked": user.locked_until is not None,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    user.failed_login_attempts = 0
    user.locked_until = None

    refresh_expiry = now + timedelta(days=settings.refresh_token_expire_days)
    session = UserSession(
        user_id=user.id,
        ip_address=ip_address[:64] if ip_address else None,
        user_agent=user_agent[:512] if user_agent else None,
        created_at=now,
        last_used_at=now,
        expires_at=refresh_expiry,
    )
    db.add(session)
    db.flush()

    raw_refresh = generate_refresh_token()
    refresh_record = RefreshToken(
        session_id=session.id,
        token_hash=hash_refresh_token(raw_refresh),
        created_at=now,
        expires_at=refresh_expiry,
    )
    db.add(refresh_record)
    record_audit_event(
        db,
        action="AUTH_LOGIN_SUCCESS",
        entity_type="user_session",
        entity_id=session.id,
        actor_user_id=user.id,
        after_state={"username": user.username},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.commit()

    access_token, expires_in = create_access_token(
        user_id=user.id,
        session_id=session.id,
        token_version=user.token_version,
        settings=settings,
    )
    return access_token, expires_in, raw_refresh, build_user_profile(user)


def refresh_user_session(
    db: Session,
    *,
    raw_refresh_token: str | None,
    settings: Settings,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, int, str, UserProfile]:
    """Rotate a refresh token atomically; revoke the entire token family on reuse."""
    if not raw_refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh token.",
        )

    now = datetime.now(UTC)
    token_hash = hash_refresh_token(raw_refresh_token)
    token_row = repository.lock_refresh_token_by_hash(db, token_hash)
    if token_row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
        )

    session = repository.lock_session_by_id(db, token_row.session_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session.",
        )

    # Reuse detection: if a previously consumed or revoked refresh token is presented,
    # immediately revoke the entire session/token family.
    if token_row.used_at is not None or token_row.revoked_at is not None:
        repository.revoke_session_and_tokens(
            db,
            session=session,
            revoked_at=now,
            reason="refresh_token_reuse_detected",
        )
        record_audit_event(
            db,
            action="AUTH_REFRESH_REUSE_DETECTED",
            entity_type="user_session",
            entity_id=session.id,
            actor_user_id=session.user_id,
            reason="refresh_token_reuse_detected",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token reuse detected; session has been revoked.",
        )

    user = repository.get_user_by_id(db, session.user_id, for_update=True)
    if (
        user is None
        or not user.is_active
        or session.revoked_at is not None
        or session.expires_at <= now
        or token_row.expires_at <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or revoked.",
        )

    new_raw_refresh = generate_refresh_token()
    new_refresh_expiry = min(
        session.expires_at,
        now + timedelta(days=settings.refresh_token_expire_days),
    )
    new_token_row = RefreshToken(
        session_id=session.id,
        token_hash=hash_refresh_token(new_raw_refresh),
        created_at=now,
        expires_at=new_refresh_expiry,
    )
    db.add(new_token_row)
    db.flush()

    token_row.used_at = now
    token_row.replaced_by_token_id = new_token_row.id
    session.last_used_at = now
    db.commit()

    access_token, expires_in = create_access_token(
        user_id=user.id,
        session_id=session.id,
        token_version=user.token_version,
        settings=settings,
    )
    return access_token, expires_in, new_raw_refresh, build_user_profile(user)


def logout_by_refresh_token(
    db: Session,
    *,
    raw_refresh_token: str | None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Revoke the session associated with the provided refresh cookie if present."""
    if not raw_refresh_token:
        return

    token_row = repository.lock_refresh_token_by_hash(db, hash_refresh_token(raw_refresh_token))
    if token_row is None:
        return

    session = repository.lock_session_by_id(db, token_row.session_id)
    if session is None:
        return

    repository.revoke_session_and_tokens(
        db,
        session=session,
        revoked_at=datetime.now(UTC),
        reason="user_logout",
    )
    record_audit_event(
        db,
        action="AUTH_LOGOUT",
        entity_type="user_session",
        entity_id=session.id,
        actor_user_id=session.user_id,
        reason="user_logout",
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.commit()


def revoke_user_sessions(
    db: Session,
    *,
    target_user_id: uuid.UUID,
    reason: str,
    audit_ctx: AuditContext | None = None,
) -> RevokeSessionsResponse:
    """Immediately revoke all sessions and invalidate active access tokens for a user."""
    user = repository.get_user_by_id(db, target_user_id, for_update=True)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target user not found.",
        )

    revoked_count = repository.revoke_all_sessions_for_user(
        db,
        user=user,
        revoked_at=datetime.now(UTC),
        reason=reason,
    )
    record_audit_event(
        db,
        action="AUTH_REVOKE_ALL",
        entity_type="user",
        entity_id=user.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else user.id,
        reason=reason,
        after_state={"revoked_sessions_count": revoked_count},
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    db.commit()
    return RevokeSessionsResponse(
        user_id=user.id,
        revoked_sessions_count=revoked_count,
        reason=reason,
    )


def create_user_account(
    db: Session,
    payload: UserCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> UserProfile:
    """Create a user account and assign requested roles inside the caller's transaction."""
    normalized_username = payload.username.strip().lower()
    if repository.get_user_by_username(db, normalized_username) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists.",
        )

    roles = repository.get_roles_by_codes(db, payload.role_codes)
    found_codes = {role.code for role in roles}
    requested_codes = {code.strip().upper() for code in payload.role_codes}
    missing = sorted(requested_codes - found_codes)
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unknown role code(s): {', '.join(missing)}",
        )

    user = User(
        username=normalized_username,
        email=payload.email.strip().lower() if payload.email else None,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        is_active=True,
        max_discount_pct=payload.max_discount_pct,
    )
    db.add(user)
    db.flush()

    for role in roles:
        db.add(
            UserRole(
                user_id=user.id,
                role_id=role.id,
                ca_financial_year_scope=(
                    payload.ca_financial_year_scope.strip()
                    if role.code == "CA" and payload.ca_financial_year_scope
                    else None
                ),
            )
        )
    db.flush()

    loaded = repository.get_user_by_id(db, user.id)
    if loaded is None:
        raise RuntimeError("Failed to reload newly created user.")
    profile = build_user_profile(loaded)
    record_audit_event(
        db,
        action="USER_CREATED",
        entity_type="user",
        entity_id=user.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=profile.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return profile


def list_all_roles(db: Session) -> list[RoleSummary]:
    """Return all configured RBAC roles."""
    return [RoleSummary.model_validate(role) for role in repository.list_roles(db)]
