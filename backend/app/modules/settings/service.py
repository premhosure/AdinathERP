"""Authoritative business logic for business profile, FY lifecycle, and sequences."""

import uuid
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.modules.audit.service import AuditContext, record_audit_event
from app.modules.locations import repository as locations_repository
from app.modules.locations.models import Location
from app.modules.settings import repository
from app.modules.settings.models import Business, DocumentSequence, FinancialYear
from app.modules.settings.schemas import (
    BusinessRead,
    BusinessUpsertRequest,
    DocumentSequenceCreateRequest,
    DocumentSequenceRead,
    FinancialYearCreateRequest,
    FinancialYearRead,
)


def get_business_profile(db: Session) -> BusinessRead:
    """Return the singleton business profile or 404 if not yet initialized."""
    business = repository.get_primary_business(db)
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Business profile has not been initialized yet.",
        )
    return BusinessRead.model_validate(business)


def upsert_business_profile(
    db: Session,
    payload: BusinessUpsertRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> BusinessRead:
    """Create or update the primary business profile."""
    business = repository.get_primary_business(db, for_update=True)
    before = BusinessRead.model_validate(business).model_dump(mode="json") if business else None
    action = "BUSINESS_CREATED" if business is None else "BUSINESS_UPDATED"
    normalized_gstin = payload.gstin.strip().upper() if payload.gstin else None
    normalized_state = payload.state_code.strip().upper() if payload.state_code else None
    normalized_currency = payload.base_currency.strip().upper()

    if business is None:
        business = Business(
            legal_name=payload.legal_name.strip(),
            trade_name=payload.trade_name.strip(),
            state_code=normalized_state,
            gstin=normalized_gstin,
            base_currency=normalized_currency,
            settings_json=payload.settings_json,
            is_singleton=True,
        )
        db.add(business)
    else:
        business.legal_name = payload.legal_name.strip()
        business.trade_name = payload.trade_name.strip()
        business.state_code = normalized_state
        business.gstin = normalized_gstin
        business.base_currency = normalized_currency
        business.settings_json = payload.settings_json

    db.flush()
    after = BusinessRead.model_validate(business).model_dump(mode="json")
    record_audit_event(
        db,
        action=action,
        entity_type="business",
        entity_id=business.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        before_state=before,
        after_state=after,
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    db.commit()
    db.refresh(business)
    return BusinessRead.model_validate(business)


def list_financial_years(db: Session) -> list[FinancialYearRead]:
    """List financial years for the primary business."""
    business = repository.get_primary_business(db)
    if business is None:
        return []
    return [
        FinancialYearRead.model_validate(fy)
        for fy in repository.list_financial_years(db, business_id=business.id)
    ]


def create_financial_year(
    db: Session,
    payload: FinancialYearCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> FinancialYearRead:
    """Create a non-overlapping financial year inside the caller's transaction."""
    business = repository.get_primary_business(db, for_update=True)
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Business profile must be configured before creating financial years.",
        )

    code = payload.code.strip()
    if repository.get_financial_year_by_code(db, business_id=business.id, code=code):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Financial year '{code}' already exists.",
        )

    overlap = repository.find_overlapping_financial_year(
        db,
        business_id=business.id,
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    if overlap is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Date range overlaps existing financial year '{overlap.code}'.",
        )

    if payload.is_active:
        repository.clear_active_financial_year(db, business_id=business.id)

    fy = FinancialYear(
        business_id=business.id,
        code=code,
        start_date=payload.start_date,
        end_date=payload.end_date,
        is_active=payload.is_active,
        is_closed=False,
    )
    db.add(fy)
    db.flush()
    result = FinancialYearRead.model_validate(fy)
    record_audit_event(
        db,
        action="FY_CREATED",
        entity_type="financial_year",
        entity_id=fy.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def activate_financial_year(
    db: Session,
    *,
    fy_id: uuid.UUID,
    audit_ctx: AuditContext | None = None,
) -> FinancialYearRead:
    """Set a non-closed financial year as the single active FY."""
    fy = repository.get_financial_year_by_id(db, fy_id, for_update=True)
    if fy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Financial year not found.",
        )
    if fy.is_closed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Closed financial years cannot be activated.",
        )

    before = FinancialYearRead.model_validate(fy).model_dump(mode="json")
    if not fy.is_active:
        repository.clear_active_financial_year(db, business_id=fy.business_id)
        fy.is_active = True
        db.flush()
        record_audit_event(
            db,
            action="FY_ACTIVATED",
            entity_type="financial_year",
            entity_id=fy.id,
            actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
            before_state=before,
            after_state=FinancialYearRead.model_validate(fy).model_dump(mode="json"),
            ip_address=audit_ctx.ip_address if audit_ctx else None,
            user_agent=audit_ctx.user_agent if audit_ctx else None,
        )

    db.commit()
    db.refresh(fy)
    return FinancialYearRead.model_validate(fy)


def close_financial_year(
    db: Session,
    *,
    fy_id: uuid.UUID,
    audit_ctx: AuditContext | None = None,
) -> FinancialYearRead:
    """Mark a financial year as closed and inactive."""
    fy = repository.get_financial_year_by_id(db, fy_id, for_update=True)
    if fy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Financial year not found.",
        )

    before = FinancialYearRead.model_validate(fy).model_dump(mode="json")
    fy.is_closed = True
    fy.is_active = False
    db.flush()
    record_audit_event(
        db,
        action="FY_CLOSED",
        entity_type="financial_year",
        entity_id=fy.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        before_state=before,
        after_state=FinancialYearRead.model_validate(fy).model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    db.commit()
    db.refresh(fy)
    return FinancialYearRead.model_validate(fy)


def list_document_sequences(db: Session) -> list[DocumentSequenceRead]:
    """List configured document sequences for the primary business."""
    business = repository.get_primary_business(db)
    if business is None:
        return []
    return [
        DocumentSequenceRead.model_validate(seq)
        for seq in repository.list_document_sequences(db, business_id=business.id)
    ]


def create_document_sequence(
    db: Session,
    payload: DocumentSequenceCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> DocumentSequenceRead:
    """Create a document numbering sequence scoped by FY and optional location."""
    business = repository.get_primary_business(db, for_update=True)
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Business profile must be configured first.",
        )

    fy = repository.get_financial_year_by_id(db, payload.financial_year_id)
    if fy is None or fy.business_id != business.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Financial year not found for this business.",
        )

    if payload.location_id is not None:
        location = locations_repository.get_location_by_id(db, payload.location_id)
        if location is None or location.business_id != business.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Location not found for this business.",
            )

    existing = repository.lock_document_sequence(
        db,
        business_id=business.id,
        financial_year_id=payload.financial_year_id,
        document_type=payload.document_type,
        location_id=payload.location_id,
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A sequence already exists for this FY, document type, and location scope.",
        )

    sequence = DocumentSequence(
        business_id=business.id,
        financial_year_id=payload.financial_year_id,
        location_id=payload.location_id,
        document_type=payload.document_type,
        prefix=payload.prefix.strip(),
        current_number=payload.starting_number,
        padding_length=payload.padding_length,
    )
    db.add(sequence)
    db.flush()
    result = DocumentSequenceRead.model_validate(sequence)
    record_audit_event(
        db,
        action="SEQUENCE_CREATED",
        entity_type="document_sequence",
        entity_id=sequence.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def allocate_next_document_number(
    db: Session,
    *,
    business_id: uuid.UUID,
    financial_year_id: uuid.UUID,
    document_type: str,
    location_id: uuid.UUID | None = None,
) -> tuple[int, str]:
    """Atomically increment and format the next document number inside the caller's txn."""
    fy = repository.get_financial_year_by_id(db, financial_year_id)
    if fy is None or fy.business_id != business_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Financial year not found for this business.",
        )
    if fy.is_closed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Financial year '{fy.code}' is closed; document numbering is locked.",
        )

    if location_id is not None:
        location = locations_repository.get_location_by_id(db, location_id)
        if location is None or location.business_id != business_id or not location.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Active location not found for this business.",
            )

    sequence = repository.lock_document_sequence(
        db,
        business_id=business_id,
        financial_year_id=financial_year_id,
        document_type=document_type,
        location_id=location_id,
    )
    if sequence is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document sequence not configured for {document_type}.",
        )

    sequence.current_number += 1
    db.flush()
    formatted = f"{sequence.prefix}{sequence.current_number:0{sequence.padding_length}d}"
    return sequence.current_number, formatted


def allocate_or_default_document_number(
    db: Session,
    *,
    business_id: uuid.UUID,
    financial_year_id: uuid.UUID,
    document_type: str,
    default_prefix_code: str,
    location_id: uuid.UUID | None = None,
    padding_length: int = 4,
) -> tuple[int, str]:
    """Allocate the next FY document number, lazily creating a default FY series if unconfigured."""
    sequence = repository.lock_document_sequence(
        db,
        business_id=business_id,
        financial_year_id=financial_year_id,
        document_type=document_type,
        location_id=location_id,
    )
    if sequence is None:
        fy = repository.get_financial_year_by_id(db, financial_year_id)
        if fy is None or fy.business_id != business_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Financial year not found for this business.",
            )
        if fy.is_closed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Financial year '{fy.code}' is closed; document numbering is locked.",
            )
        sequence = DocumentSequence(
            business_id=business_id,
            financial_year_id=financial_year_id,
            location_id=location_id,
            document_type=document_type,
            prefix=f"{default_prefix_code}/{fy.code}/",
            current_number=0,
            padding_length=padding_length,
        )
        db.add(sequence)
        db.flush()

    return allocate_next_document_number(
        db,
        business_id=business_id,
        financial_year_id=financial_year_id,
        document_type=document_type,
        location_id=location_id,
    )


def ensure_default_business_setup(
    db: Session,
    *,
    legal_name: str = "Adinath Agri Services",
    trade_name: str = "Adinath Agri Services",
    default_location_code: str = "MAIN-SHOP",
    default_location_name: str = "Main Shop & Godown",
    fy_code: str = "2026-27",
    fy_start: date = date(2026, 4, 1),
    fy_end: date = date(2027, 3, 31),
) -> tuple[Business, Location, FinancialYear]:
    """Idempotently initialize the singleton business, default location, and initial FY."""
    business = repository.get_primary_business(db, for_update=True)
    if business is None:
        business = Business(
            legal_name=legal_name,
            trade_name=trade_name,
            base_currency="INR",
            settings_json={},
            is_singleton=True,
        )
        db.add(business)
        db.flush()

    locations = locations_repository.list_locations(db, business_id=business.id)
    if not locations:
        default_location = Location(
            business_id=business.id,
            code=default_location_code,
            name=default_location_name,
            location_type="SHOP",
            is_default=True,
            is_active=True,
        )
        db.add(default_location)
        db.flush()
    else:
        default_location = next((loc for loc in locations if loc.is_default), locations[0])

    fys = repository.list_financial_years(db, business_id=business.id)
    if not fys:
        active_fy = FinancialYear(
            business_id=business.id,
            code=fy_code,
            start_date=fy_start,
            end_date=fy_end,
            is_active=True,
            is_closed=False,
        )
        db.add(active_fy)
        db.flush()
    else:
        active_fy = next((fy for fy in fys if fy.is_active), fys[0])

    return business, default_location, active_fy
