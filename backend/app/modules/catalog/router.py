"""HTTP routes for categories, brands, units, products, conversions, and pricing."""

import uuid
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
from app.modules.catalog import service
from app.modules.catalog.schemas import (
    BrandCreateRequest,
    BrandRead,
    CategoryCreateRequest,
    CategoryRead,
    ProductCreateRequest,
    ProductRead,
    ProductUnitPriceRead,
    ProductUnitPriceUpsertRequest,
    UnitConversionRead,
    UnitConversionUpsertRequest,
    UnitCreateRequest,
    UnitRead,
)

catalog_router = APIRouter(prefix="/catalog", tags=["catalog"])


def _audit_ctx(current_user: UserProfile, request: Request) -> AuditContext:
    return AuditContext(
        actor_user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _require_idempotency_key(idempotency_key: str | None) -> str:
    if not idempotency_key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Idempotency-Key header is required.",
        )
    return idempotency_key


@catalog_router.get("/categories", response_model=list[CategoryRead])
def list_categories(
    _current_user: Annotated[UserProfile, Depends(require_permissions("catalog:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[CategoryRead]:
    """List product categories."""
    return service.list_categories(db)


@catalog_router.post(
    "/categories",
    response_model=CategoryRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_category(
    payload: CategoryCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("catalog:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Create a product category idempotently."""
    key = _require_idempotency_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/catalog/categories",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_category(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@catalog_router.get("/brands", response_model=list[BrandRead])
def list_brands(
    _current_user: Annotated[UserProfile, Depends(require_permissions("catalog:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[BrandRead]:
    """List brands."""
    return service.list_brands(db)


@catalog_router.post(
    "/brands",
    response_model=BrandRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_brand(
    payload: BrandCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("catalog:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Create a brand idempotently."""
    key = _require_idempotency_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/catalog/brands",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_brand(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@catalog_router.get("/units", response_model=list[UnitRead])
def list_units(
    _current_user: Annotated[UserProfile, Depends(require_permissions("catalog:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[UnitRead]:
    """List measurement units."""
    return service.list_units(db)


@catalog_router.post(
    "/units",
    response_model=UnitRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_unit(
    payload: UnitCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("catalog:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Create a measurement unit idempotently."""
    key = _require_idempotency_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/catalog/units",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_unit(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@catalog_router.get("/products", response_model=list[ProductRead])
def list_products(
    _current_user: Annotated[UserProfile, Depends(require_permissions("catalog:read"))],
    db: Annotated[Session, Depends(get_db)],
    search: Annotated[str | None, Query(max_length=100)] = None,
) -> list[ProductRead]:
    """List products with unit conversions and multi-unit pricing."""
    return service.list_products(db, search=search)


@catalog_router.post(
    "/products",
    response_model=ProductRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_product(
    payload: ProductCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("catalog:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Create a catalog product idempotently."""
    key = _require_idempotency_key(idempotency_key)
    audit_ctx = _audit_ctx(current_user, request)
    code, body, _replayed = execute_idempotent(
        db,
        user_id=current_user.id,
        endpoint="POST:/api/v1/catalog/products",
        idempotency_key=key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_product(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@catalog_router.put(
    "/products/{product_id}/conversions",
    response_model=UnitConversionRead,
    dependencies=[Depends(require_non_readonly)],
)
def upsert_conversion(
    product_id: uuid.UUID,
    payload: UnitConversionUpsertRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("catalog:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> UnitConversionRead:
    """Create or update a product unit conversion multiplier."""
    return service.upsert_unit_conversion(
        db,
        product_id=product_id,
        payload=payload,
        audit_ctx=_audit_ctx(current_user, request),
    )


@catalog_router.put(
    "/products/{product_id}/prices",
    response_model=ProductUnitPriceRead,
    dependencies=[Depends(require_non_readonly)],
)
def upsert_price(
    product_id: uuid.UUID,
    payload: ProductUnitPriceUpsertRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("catalog:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> ProductUnitPriceRead:
    """Create or update per-unit selling price (enforces Q10 hard-block cost floor)."""
    return service.upsert_product_unit_price(
        db,
        product_id=product_id,
        payload=payload,
        audit_ctx=_audit_ctx(current_user, request),
    )
