"""HTTP routes for authentication, session lifecycle, and RBAC management."""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.idempotency import execute_idempotent
from app.modules.audit.service import AuditContext
from app.modules.auth import service
from app.modules.auth.dependencies import (
    get_current_user,
    require_non_readonly,
    require_permissions,
)
from app.modules.auth.schemas import (
    LoginRequest,
    RevokeSessionsRequest,
    RevokeSessionsResponse,
    RoleSummary,
    TokenResponse,
    UserCreateRequest,
    UserProfile,
)
from app.modules.auth.security import SlidingWindowRateLimiter

auth_router = APIRouter(prefix="/auth", tags=["auth"])
rbac_router = APIRouter(prefix="/rbac", tags=["rbac"])


def _get_rate_limiter(request: Request, settings: Settings) -> SlidingWindowRateLimiter:
    limiter: SlidingWindowRateLimiter | None = getattr(
        request.app.state, "login_rate_limiter", None
    )
    if limiter is None:
        limiter = SlidingWindowRateLimiter(
            window_seconds=settings.auth_rate_limit_window_seconds,
            max_attempts=settings.auth_rate_limit_max_attempts,
        )
        request.app.state.login_rate_limiter = limiter
    return limiter


def _set_refresh_cookie(response: Response, raw_refresh_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=raw_refresh_token,
        httponly=True,
        secure=settings.is_refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        path=f"{settings.api_v1_prefix}/auth",
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        httponly=True,
        secure=settings.is_refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,
        path=f"{settings.api_v1_prefix}/auth",
    )


@auth_router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Authenticate username/password and issue short-lived JWT + HttpOnly refresh cookie."""
    limiter = _get_rate_limiter(request, settings)
    client_host = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    access_token, expires_in, raw_refresh, profile = service.authenticate_user(
        db,
        username=payload.username,
        password=payload.password,
        settings=settings,
        rate_limiter=limiter,
        ip_address=client_host,
        user_agent=user_agent,
    )
    _set_refresh_cookie(response, raw_refresh, settings)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=profile,
    )


@auth_router.post("/refresh", response_model=TokenResponse)
def refresh_token(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Rotate the HttpOnly refresh cookie and issue a fresh short-lived JWT access token."""
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    client_host = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    try:
        access_token, expires_in, new_raw_refresh, profile = service.refresh_user_session(
            db,
            raw_refresh_token=raw_refresh,
            settings=settings,
            ip_address=client_host,
            user_agent=user_agent,
        )
    except HTTPException:
        _clear_refresh_cookie(response, settings)
        raise

    _set_refresh_cookie(response, new_raw_refresh, settings)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=profile,
    )


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    _refresh_cookie: Annotated[str | None, Cookie(include_in_schema=False)] = None,
) -> Response:
    """Revoke the current session (if present) and clear the HttpOnly refresh cookie."""
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    service.logout_by_refresh_token(
        db,
        raw_refresh_token=raw_refresh,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    _clear_refresh_cookie(response, settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@auth_router.post("/revoke-all", response_model=RevokeSessionsResponse)
def revoke_all_sessions(
    payload: RevokeSessionsRequest,
    request: Request,
    response: Response,
    current_user: Annotated[UserProfile, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RevokeSessionsResponse:
    """Revoke all active sessions for self or (with auth:revoke_sessions) another user."""
    target_user_id = payload.user_id or current_user.id
    if target_user_id != current_user.id and "auth:revoke_sessions" not in current_user.permissions:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to revoke another user's sessions.",
        )

    audit_ctx = AuditContext(
        actor_user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    result = service.revoke_user_sessions(
        db,
        target_user_id=target_user_id,
        reason=payload.reason,
        audit_ctx=audit_ctx,
    )
    if target_user_id == current_user.id:
        _clear_refresh_cookie(response, settings)
    return result


@auth_router.get("/me", response_model=UserProfile)
def read_current_user(
    current_user: Annotated[UserProfile, Depends(get_current_user)],
) -> UserProfile:
    """Return the authenticated user's profile, roles, permissions, and limits."""
    return current_user


@rbac_router.get("/roles", response_model=list[RoleSummary])
def list_roles(
    _current_user: Annotated[UserProfile, Depends(require_permissions("roles:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[RoleSummary]:
    """List configured RBAC roles (requires roles:read)."""
    return service.list_all_roles(db)


@rbac_router.post(
    "/users",
    response_model=UserProfile,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_user(
    payload: UserCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("users:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Provision a user account idempotently (requires users:write and Idempotency-Key)."""
    if not idempotency_key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Idempotency-Key header is required.",
        )

    audit_ctx = AuditContext(
        actor_user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/rbac/users",
        idempotency_key=idempotency_key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_user_account(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)
