"""HTTP routes for business settings, financial years, and document sequences."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.idempotency import execute_idempotent
from app.modules.audit.service import AuditContext
from app.modules.auth.dependencies import require_non_readonly, require_permissions
from app.modules.auth.schemas import UserProfile
from app.modules.settings import service
from app.modules.settings.schemas import (
    BusinessRead,
    BusinessUpsertRequest,
    DocumentSequenceCreateRequest,
    DocumentSequenceRead,
    FinancialYearCreateRequest,
    FinancialYearRead,
)

settings_router = APIRouter(prefix="/settings", tags=["settings"])


@settings_router.get("/business", response_model=BusinessRead)
def get_business(
    _current_user: Annotated[UserProfile, Depends(require_permissions("settings:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> BusinessRead:
    """Get the primary business profile."""
    return service.get_business_profile(db)


@settings_router.put(
    "/business",
    response_model=BusinessRead,
    dependencies=[Depends(require_non_readonly)],
)
def upsert_business(
    payload: BusinessUpsertRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("settings:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> BusinessRead:
    """Create or update the primary business profile."""
    audit_ctx = AuditContext(
        actor_user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return service.upsert_business_profile(db, payload, audit_ctx=audit_ctx)


@settings_router.get("/financial-years", response_model=list[FinancialYearRead])
def list_financial_years(
    _current_user: Annotated[UserProfile, Depends(require_permissions("settings:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[FinancialYearRead]:
    """List configured financial years."""
    return service.list_financial_years(db)


@settings_router.post(
    "/financial-years",
    response_model=FinancialYearRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_financial_year(
    payload: FinancialYearCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("settings:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Create a financial year idempotently."""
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
        endpoint="POST:/api/v1/settings/financial-years",
        idempotency_key=idempotency_key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_financial_year(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@settings_router.post(
    "/financial-years/{fy_id}/activate",
    response_model=FinancialYearRead,
    dependencies=[Depends(require_non_readonly)],
)
def activate_financial_year(
    fy_id: uuid.UUID,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("settings:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> FinancialYearRead:
    """Activate a financial year and deactivate any previous active FY."""
    audit_ctx = AuditContext(
        actor_user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return service.activate_financial_year(db, fy_id=fy_id, audit_ctx=audit_ctx)


@settings_router.post(
    "/financial-years/{fy_id}/close",
    response_model=FinancialYearRead,
    dependencies=[Depends(require_non_readonly)],
)
def close_financial_year(
    fy_id: uuid.UUID,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("settings:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> FinancialYearRead:
    """Close a financial year, blocking further numbering in that period."""
    audit_ctx = AuditContext(
        actor_user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return service.close_financial_year(db, fy_id=fy_id, audit_ctx=audit_ctx)


@settings_router.get("/sequences", response_model=list[DocumentSequenceRead])
def list_sequences(
    _current_user: Annotated[UserProfile, Depends(require_permissions("settings:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[DocumentSequenceRead]:
    """List configured FY/location document numbering sequences."""
    return service.list_document_sequences(db)


@settings_router.post(
    "/sequences",
    response_model=DocumentSequenceRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_sequence(
    payload: DocumentSequenceCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("settings:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Configure a concurrency-safe document sequence idempotently."""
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
        endpoint="POST:/api/v1/settings/sequences",
        idempotency_key=idempotency_key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_document_sequence(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)
