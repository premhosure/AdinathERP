"""HTTP routes for managing multi-location master sites."""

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
from app.modules.locations import service
from app.modules.locations.schemas import (
    LocationCreateRequest,
    LocationRead,
    LocationUpdateRequest,
)

locations_router = APIRouter(prefix="/locations", tags=["locations"])


@locations_router.get("", response_model=list[LocationRead])
def list_locations(
    _current_user: Annotated[UserProfile, Depends(require_permissions("settings:read"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[LocationRead]:
    """List all configured business locations."""
    return service.list_business_locations(db)


@locations_router.post(
    "",
    response_model=LocationRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_non_readonly)],
)
def create_location(
    payload: LocationCreateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("settings:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    x_request_timestamp: Annotated[str | None, Header(alias="X-Request-Timestamp")] = None,
) -> JSONResponse:
    """Create a shop, warehouse, or godown idempotently."""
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
        endpoint="POST:/api/v1/locations",
        idempotency_key=idempotency_key,
        request_payload=payload.model_dump(mode="json"),
        ttl_days=settings.idempotency_ttl_days,
        status_code_on_create=status.HTTP_201_CREATED,
        request_timestamp=x_request_timestamp,
        operation=lambda session: service.create_location(
            session, payload, audit_ctx=audit_ctx
        ).model_dump(mode="json"),
    )
    return JSONResponse(status_code=code, content=body)


@locations_router.patch(
    "/{location_id}",
    response_model=LocationRead,
    dependencies=[Depends(require_non_readonly)],
)
def update_location(
    location_id: uuid.UUID,
    payload: LocationUpdateRequest,
    request: Request,
    current_user: Annotated[UserProfile, Depends(require_permissions("settings:write"))],
    db: Annotated[Session, Depends(get_db)],
) -> LocationRead:
    """Update a location's metadata, active state, or default status."""
    audit_ctx = AuditContext(
        actor_user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return service.update_location(
        db, location_id=location_id, payload=payload, audit_ctx=audit_ctx
    )
