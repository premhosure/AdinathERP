"""Authoritative business logic for managing locations."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.modules.audit.service import AuditContext, record_audit_event
from app.modules.locations import repository
from app.modules.locations.models import Location
from app.modules.locations.schemas import (
    LocationCreateRequest,
    LocationRead,
    LocationUpdateRequest,
)
from app.modules.settings import repository as settings_repository


def list_business_locations(db: Session) -> list[LocationRead]:
    """List locations for the primary business (empty list if business not initialized)."""
    business = settings_repository.get_primary_business(db)
    if business is None:
        return []
    return [
        LocationRead.model_validate(loc)
        for loc in repository.list_locations(db, business_id=business.id)
    ]


def create_location(
    db: Session,
    payload: LocationCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> LocationRead:
    """Create a location inside the caller's transaction."""
    business = settings_repository.get_primary_business(db, for_update=True)
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Business profile must be configured before creating locations.",
        )

    normalized_code = payload.code.strip().upper()
    if repository.get_location_by_code(db, business_id=business.id, code=normalized_code):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Location code '{normalized_code}' already exists.",
        )

    if payload.is_default and not payload.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Default location must be active.",
        )

    existing = repository.list_locations(db, business_id=business.id)
    should_be_default = payload.is_default or (len(existing) == 0 and payload.is_active)
    if should_be_default:
        repository.clear_default_location(db, business_id=business.id)

    location = Location(
        business_id=business.id,
        code=normalized_code,
        name=payload.name.strip(),
        location_type=payload.location_type,
        is_default=should_be_default,
        is_active=payload.is_active,
        address=payload.address.strip() if payload.address else None,
    )
    db.add(location)
    db.flush()
    result = LocationRead.model_validate(location)
    record_audit_event(
        db,
        action="LOCATION_CREATED",
        entity_type="location",
        entity_id=location.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def update_location(
    db: Session,
    *,
    location_id: uuid.UUID,
    payload: LocationUpdateRequest,
    audit_ctx: AuditContext | None = None,
) -> LocationRead:
    """Update an existing location safely preserving active-default invariants."""
    location = repository.get_location_by_id(db, location_id, for_update=True)
    if location is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Location not found.",
        )

    before = LocationRead.model_validate(location).model_dump(mode="json")

    new_is_active = payload.is_active if payload.is_active is not None else location.is_active
    new_is_default = payload.is_default if payload.is_default is not None else location.is_default

    if new_is_default and not new_is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Default location cannot be inactive.",
        )
    if location.is_default and payload.is_default is False:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Promote another active location to default instead of unsetting directly.",
        )

    if payload.is_default is True and not location.is_default:
        repository.clear_default_location(db, business_id=location.business_id)

    if payload.name is not None:
        location.name = payload.name.strip()
    if payload.location_type is not None:
        location.location_type = payload.location_type
    if payload.address is not None:
        location.address = payload.address.strip() or None
    location.is_active = new_is_active
    location.is_default = new_is_default
    db.flush()
    after = LocationRead.model_validate(location).model_dump(mode="json")
    record_audit_event(
        db,
        action="LOCATION_UPDATED",
        entity_type="location",
        entity_id=location.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        before_state=before,
        after_state=after,
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )

    db.commit()
    db.refresh(location)
    return LocationRead.model_validate(location)
