"""HTTP routes for batches, stock balances, movements, adjustments, and transfers."""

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
from app.modules.inventory import service
from app.modules.inventory.schemas import (
    BatchBalanceRead,
    InventoryReconciliationReport,
    NearExpiryAlertRead,
    ProductBatchCreateRequest,
    ProductBatchRead,
    StockAdjustmentRequest,
    StockMovementRead,
    StockStatusTransferRequest,
    StockTransferCreateRequest,
    StockTransferRead,
)

inventory_router = APIRouter(prefix="/inventory", tags=["inventory"])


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


@inventory_router.get("/batches", response_model=list[ProductBatchRead])
def list_batches(
    _current_user: Annotated[UserProfile, Depends(require_permissions("inventory:read"))],
    db: Annotated[Session, Depends(get_db)],
    product_id: uuid.UUID | None = None,
) -> list[ProductBatchRead]:
    """List product batches."""
    return service.list_batches(db, product_id=product_id)


@inventory_router.post(
    "/batches",
    response_model=ProductBatchRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_batch(
    payload: ProductBatchCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("inventory:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Register a product batch idempotently."""
    key = _require_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/inventory/batches",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_batch(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@inventory_router.get("/balances", response_model=list[BatchBalanceRead])
def list_balances(
    _current_user: Annotated[UserProfile, Depends(require_permissions("inventory:read"))],
    db: Annotated[Session, Depends(get_db)],
    location_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    stock_status: str | None = None,
) -> list[BatchBalanceRead]:
    """List current stock balance projections."""
    return service.list_balances(
        db, location_id=location_id, product_id=product_id, stock_status=stock_status
    )


@inventory_router.get("/movements", response_model=list[StockMovementRead])
def list_movements(
    _current_user: Annotated[UserProfile, Depends(require_permissions("inventory:read"))],
    db: Annotated[Session, Depends(get_db)],
    location_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[StockMovementRead]:
    """List immutable stock movement history."""
    return service.list_movements(db, location_id=location_id, product_id=product_id, limit=limit)


@inventory_router.post(
    "/adjustments",
    response_model=StockMovementRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def record_adjustment(
    payload: StockAdjustmentRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("inventory:adjust"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Record opening stock, manual receipt/adjustment, or Q4 expired/damaged write-off."""
    key = _require_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/inventory/adjustments",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.record_stock_adjustment(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@inventory_router.post(
    "/status-transfers",
    response_model=list[StockMovementRead],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def transfer_status(
    payload: StockStatusTransferRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("inventory:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Move stock between SELLABLE, QUARANTINE, DAMAGED, and EXPIRED preserving quantity."""
    key = _require_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/inventory/status-transfers",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: [
            item.model_dump(mode="json")
            for item in service.transfer_stock_status(session, payload, audit_ctx=audit_ctx)
        ],
    )
    return JSONResponse(status_code=code, content=body)


@inventory_router.get("/transfers", response_model=list[StockTransferRead])
def list_transfers(
    _current_user: Annotated[UserProfile, Depends(require_permissions("inventory:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[StockTransferRead]:
    """List inter-location stock transfers."""
    return service.list_transfers(db)


@inventory_router.post(
    "/transfers",
    response_model=StockTransferRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_transfer(
    payload: StockTransferCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("inventory:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Create and dispatch (or auto-receive) an inter-location stock transfer."""
    key = _require_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/inventory/transfers",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_stock_transfer(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@inventory_router.post(
    "/transfers/{transfer_id}/receive",
    response_model=StockTransferRead,
    dependencies=[Depends(require_non_readonly)],
)
def receive_transfer(
    transfer_id: uuid.UUID,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("inventory:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> StockTransferRead:
    """Receive an in-transit DISPATCHED stock transfer at destination."""
    return service.receive_stock_transfer(
        db,
        transfer_id=transfer_id,
        audit_ctx=_audit_ctx(current_user, request),
    )


@inventory_router.get("/alerts/near-expiry", response_model=list[NearExpiryAlertRead])
def list_near_expiry_alerts(
    _current_user: Annotated[UserProfile, Depends(require_permissions("inventory:read"))],
    db: Annotated[Session, Depends(get_db)],
    as_of_date: date | None = None,
    max_days: Annotated[int, Query(ge=0, le=3650)] = 90,
) -> list[NearExpiryAlertRead]:
    """Return non-zero batches classified into EXPIRED, 30-, 60-, and 90-day buckets."""
    return service.list_near_expiry_alerts(db, as_of_date=as_of_date, max_days=max_days)


@inventory_router.get("/reconciliation", response_model=InventoryReconciliationReport)
def reconcile_inventory(
    _current_user: Annotated[UserProfile, Depends(require_permissions("inventory:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> InventoryReconciliationReport:
    """Verify stock_movements vs batch_balances and paired status-transfer invariants."""
    return service.verify_inventory_reconciliation(db)
