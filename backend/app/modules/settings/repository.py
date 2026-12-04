"""Database repository primitives for business settings, FYs, and sequences."""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.settings.models import Business, DocumentSequence, FinancialYear


def get_primary_business(db: Session, *, for_update: bool = False) -> Business | None:
    """Fetch the singleton business profile."""
    stmt = select(Business).where(Business.is_singleton.is_(True))
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def list_financial_years(db: Session, *, business_id: uuid.UUID) -> list[FinancialYear]:
    """List financial years ordered chronologically descending."""
    stmt = (
        select(FinancialYear)
        .where(FinancialYear.business_id == business_id)
        .order_by(FinancialYear.start_date.desc())
    )
    return list(db.scalars(stmt).all())


def get_financial_year_by_id(
    db: Session,
    fy_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> FinancialYear | None:
    """Fetch a financial year by ID."""
    stmt = select(FinancialYear).where(FinancialYear.id == fy_id)
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_active_financial_year(db: Session, *, business_id: uuid.UUID) -> FinancialYear | None:
    """Fetch the currently active open financial year for the business."""
    return db.scalar(
        select(FinancialYear).where(
            FinancialYear.business_id == business_id,
            FinancialYear.is_active.is_(True),
        )
    )


def get_financial_year_by_code(
    db: Session,
    *,
    business_id: uuid.UUID,
    code: str,
) -> FinancialYear | None:
    """Fetch a financial year by code."""
    return db.scalar(
        select(FinancialYear).where(
            FinancialYear.business_id == business_id,
            FinancialYear.code == code.strip(),
        )
    )


def find_overlapping_financial_year(
    db: Session,
    *,
    business_id: uuid.UUID,
    start_date: date,
    end_date: date,
) -> FinancialYear | None:
    """Return any existing financial year whose date range overlaps [start_date, end_date]."""
    return db.scalar(
        select(FinancialYear).where(
            FinancialYear.business_id == business_id,
            FinancialYear.start_date <= end_date,
            FinancialYear.end_date >= start_date,
        )
    )


def clear_active_financial_year(db: Session, *, business_id: uuid.UUID) -> None:
    """Lock and deactivate the currently active financial year for the business."""
    active_fys = db.scalars(
        select(FinancialYear)
        .where(FinancialYear.business_id == business_id, FinancialYear.is_active.is_(True))
        .with_for_update()
    ).all()
    for fy in active_fys:
        fy.is_active = False
    db.flush()


def list_document_sequences(db: Session, *, business_id: uuid.UUID) -> list[DocumentSequence]:
    """List all configured document sequences for a business."""
    stmt = (
        select(DocumentSequence)
        .where(DocumentSequence.business_id == business_id)
        .order_by(DocumentSequence.document_type.asc(), DocumentSequence.prefix.asc())
    )
    return list(db.scalars(stmt).all())


def lock_document_sequence(
    db: Session,
    *,
    business_id: uuid.UUID,
    financial_year_id: uuid.UUID,
    document_type: str,
    location_id: uuid.UUID | None,
) -> DocumentSequence | None:
    """Acquire an exclusive row lock on a document sequence for atomic numbering."""
    stmt = (
        select(DocumentSequence)
        .where(
            DocumentSequence.business_id == business_id,
            DocumentSequence.financial_year_id == financial_year_id,
            DocumentSequence.document_type == document_type,
            DocumentSequence.location_id.is_not_distinct_from(location_id),
        )
        .with_for_update()
    )
    return db.scalar(stmt)
