"""Database repository helpers for locations."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.locations.models import Location


def list_locations(db: Session, *, business_id: uuid.UUID) -> list[Location]:
    """Return all locations for a business ordered by default flag then code."""
    stmt = (
        select(Location)
        .where(Location.business_id == business_id)
        .order_by(Location.is_default.desc(), Location.code.asc())
    )
    return list(db.scalars(stmt).all())


def get_location_by_id(
    db: Session,
    location_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> Location | None:
    """Fetch a location by ID."""
    stmt = select(Location).where(Location.id == location_id)
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_location_by_code(
    db: Session,
    *,
    business_id: uuid.UUID,
    code: str,
) -> Location | None:
    """Fetch a location by normalized uppercase code."""
    return db.scalar(
        select(Location).where(
            Location.business_id == business_id,
            Location.code == code.strip().upper(),
        )
    )


def clear_default_location(db: Session, *, business_id: uuid.UUID) -> None:
    """Lock and clear is_default on any existing default location for the business."""
    defaults = db.scalars(
        select(Location)
        .where(Location.business_id == business_id, Location.is_default.is_(True))
        .with_for_update()
    ).all()
    for loc in defaults:
        loc.is_default = False
    db.flush()
