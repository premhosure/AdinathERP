"""SQLAlchemy 2.x model for multi-location master (`locations`)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.auth.models import utc_now


class Location(Base):
    """Physical or logical stock-holding site (`SHOP`, `WAREHOUSE`, `GODOWN`)."""

    __tablename__ = "locations"
    __table_args__ = (
        UniqueConstraint("business_id", "code", name="uq_locations_business_code"),
        CheckConstraint(
            "location_type IN ('SHOP', 'WAREHOUSE', 'GODOWN')",
            name="location_type_valid",
        ),
        CheckConstraint(
            "NOT (is_default AND NOT is_active)",
            name="default_location_must_be_active",
        ),
        Index(
            "uq_locations_single_default",
            "business_id",
            unique=True,
            postgresql_where=text("is_default IS TRUE"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    location_type: Mapped[str] = mapped_column(String(20), nullable=False, default="SHOP")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
