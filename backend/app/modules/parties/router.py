"""HTTP endpoints for customers, suppliers, credit status, opening balances, and ledgers."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.idempotency import execute_idempotent
from app.modules.audit.service import AuditContext
from app.modules.auth.dependencies import require_non_readonly, require_permissions
from app.modules.auth.schemas import UserProfile
from app.modules.parties import service
from app.modules.parties.schemas import (
    CustomerCreateRequest,
    CustomerCreditStatusRead,
    CustomerRead,
    CustomerUpdateRequest,
    OpeningBalanceCreateRequest,
    OpeningBalanceRead,
    PartyBalanceSummaryRead,
    PartyLedgerEntryRead,
    PartyType,
    SupplierCreateRequest,
    SupplierRead,
    SupplierUpdateRequest,
)

parties_router = APIRouter(prefix="/parties", tags=["parties"])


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


@parties_router.get("/customers", response_model=list[CustomerRead])
def list_customers(
    _current_user: Annotated[UserProfile, Depends(require_permissions("parties:read"))],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = None,
    active_only: bool = False,
) -> list[CustomerRead]:
    """List customer master records."""
    return service.list_customers(db, search=search, active_only=active_only)


@parties_router.post(
    "/customers",
    response_model=CustomerRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_customer(
    payload: CustomerCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("parties:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Create a customer idempotently."""
    key = _require_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/parties/customers",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_customer(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@parties_router.patch(
    "/customers/{customer_id}",
    response_model=CustomerRead,
    dependencies=[Depends(require_non_readonly)],
)
def update_customer(
    customer_id: uuid.UUID,
    payload: CustomerUpdateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("parties:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerRead:
    """Update a customer profile or credit settings."""
    return service.update_customer(
        db,
        customer_id=customer_id,
        payload=payload,
        audit_ctx=_audit_ctx(current_user, request),
    )


@parties_router.get(
    "/customers/{customer_id}/credit-status",
    response_model=CustomerCreditStatusRead,
)
def get_customer_credit_status(
    customer_id: uuid.UUID,
    _current_user: Annotated[UserProfile, Depends(require_permissions("parties:read"))],
    db: Annotated[Session, Depends(get_db)],
    as_of_date: date | None = None,
) -> CustomerCreditStatusRead:
    """Inspect real-time customer credit exposure, overdue bills, and Q7 warning state."""
    return service.get_customer_credit_status(db, customer_id=customer_id, as_of_date=as_of_date)


@parties_router.get("/suppliers", response_model=list[SupplierRead])
def list_suppliers(
    _current_user: Annotated[UserProfile, Depends(require_permissions("parties:read"))],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = None,
    active_only: bool = False,
) -> list[SupplierRead]:
    """List supplier master records."""
    return service.list_suppliers(db, search=search, active_only=active_only)


@parties_router.post(
    "/suppliers",
    response_model=SupplierRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_supplier(
    payload: SupplierCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("parties:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Create a supplier idempotently."""
    key = _require_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/parties/suppliers",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_supplier(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@parties_router.patch(
    "/suppliers/{supplier_id}",
    response_model=SupplierRead,
    dependencies=[Depends(require_non_readonly)],
)
def update_supplier(
    supplier_id: uuid.UUID,
    payload: SupplierUpdateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("parties:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> SupplierRead:
    """Update supplier contact or payment terms."""
    return service.update_supplier(
        db,
        supplier_id=supplier_id,
        payload=payload,
        audit_ctx=_audit_ctx(current_user, request),
    )


@parties_router.get("/opening-balances", response_model=list[OpeningBalanceRead])
def list_opening_balances(
    _current_user: Annotated[UserProfile, Depends(require_permissions("parties:read"))],
    db: Annotated[Session, Depends(get_db)],
    party_type: PartyType | None = None,
    party_id: uuid.UUID | None = None,
) -> list[OpeningBalanceRead]:
    """List invoice-wise open bills and lump-sum cutover opening balances."""
    return service.list_opening_balances(db, party_type=party_type, party_id=party_id)


@parties_router.post(
    "/opening-balances",
    response_model=OpeningBalanceRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_opening_balance(
    payload: OpeningBalanceCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("parties:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Record an opening balance (invoice-wise or lump sum) and append ledger entry."""
    key = _require_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/parties/opening-balances",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_opening_balance(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@parties_router.get(
    "/{party_type}/{party_id}/ledger",
    response_model=list[PartyLedgerEntryRead],
)
def list_party_ledger(
    party_type: PartyType,
    party_id: uuid.UUID,
    _current_user: Annotated[UserProfile, Depends(require_permissions("parties:read"))],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[PartyLedgerEntryRead]:
    """List append-only subledger entries for a customer or supplier."""
    return service.list_party_ledger(db, party_type=party_type, party_id=party_id, limit=limit)


@parties_router.get(
    "/{party_type}/{party_id}/summary",
    response_model=PartyBalanceSummaryRead,
)
def get_party_summary(
    party_type: PartyType,
    party_id: uuid.UUID,
    _current_user: Annotated[UserProfile, Depends(require_permissions("parties:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> PartyBalanceSummaryRead:
    """Return aggregate DR/CR balance summary computed from party_ledger_entries."""
    return service.get_party_balance_summary(db, party_type=party_type, party_id=party_id)
