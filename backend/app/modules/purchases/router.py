"""HTTP endpoints for purchase invoices, reversals, and supplier returns."""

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
from app.modules.purchases import service
from app.modules.purchases.schemas import (
    DocumentReverseRequest,
    PurchaseInvoiceCreateRequest,
    PurchaseInvoiceRead,
    PurchaseReturnCreateRequest,
    PurchaseReturnRead,
)

purchases_router = APIRouter(prefix="/purchases", tags=["purchases"])


def _audit_ctx(current_user: UserProfile, request: Request) -> AuditContext:
    return AuditContext(
        actor_user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _require_key(idempotency_key: str | None) -> str:
    if not idempotency_key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Idempotency-Key header is required.",
        )
    return idempotency_key


@purchases_router.get("/invoices", response_model=list[PurchaseInvoiceRead])
def list_purchase_invoices(
    _current_user: Annotated[UserProfile, Depends(require_permissions("purchases:read"))],
    db: Annotated[Session, Depends(get_db)],
    supplier_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
) -> list[PurchaseInvoiceRead]:
    """List purchase invoices."""
    return service.list_purchase_invoices(db, supplier_id=supplier_id, location_id=location_id)


@purchases_router.post(
    "/invoices",
    response_model=PurchaseInvoiceRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_purchase_invoice(
    payload: PurchaseInvoiceCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("purchases:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Create and post a purchase invoice idempotently with atomic inward stock and AP entry."""
    key = _require_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/purchases/invoices",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_purchase_invoice(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@purchases_router.post(
    "/invoices/{invoice_id}/reverse",
    response_model=PurchaseInvoiceRead,
    dependencies=[Depends(require_non_readonly)],
)
def reverse_purchase_invoice(
    invoice_id: uuid.UUID,
    payload: DocumentReverseRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("purchases:reverse"))],
    db: Annotated[Session, Depends(get_db)],
) -> PurchaseInvoiceRead:
    """Reverse a POSTED purchase invoice with compensating inventory & ledger rows."""
    return service.reverse_purchase_invoice(
        db,
        invoice_id=invoice_id,
        reason=payload.reason,
        audit_ctx=_audit_ctx(current_user, request),
    )


@purchases_router.get("/returns", response_model=list[PurchaseReturnRead])
def list_purchase_returns(
    _current_user: Annotated[UserProfile, Depends(require_permissions("purchases:read"))],
    db: Annotated[Session, Depends(get_db)],
    supplier_id: uuid.UUID | None = None,
) -> list[PurchaseReturnRead]:
    """List supplier returns."""
    return service.list_purchase_returns(db, supplier_id=supplier_id)


@purchases_router.post(
    "/returns",
    response_model=PurchaseReturnRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_purchase_return(
    payload: PurchaseReturnCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("purchases:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Create a supplier return / debit note (supports Q4 expired stock returns)."""
    key = _require_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    actor_permissions = set(current_user.permissions or [])
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/purchases/returns",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_purchase_return(
            session,
            payload,
            actor_permissions=actor_permissions,
            audit_ctx=audit_ctx,
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@purchases_router.post(
    "/returns/{return_id}/reverse",
    response_model=PurchaseReturnRead,
    dependencies=[Depends(require_non_readonly)],
)
def reverse_purchase_return(
    return_id: uuid.UUID,
    payload: DocumentReverseRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("purchases:reverse"))],
    db: Annotated[Session, Depends(get_db)],
) -> PurchaseReturnRead:
    """Reverse a posted supplier return."""
    return service.reverse_purchase_return(
        db,
        return_id=return_id,
        reason=payload.reason,
        audit_ctx=_audit_ctx(current_user, request),
    )
