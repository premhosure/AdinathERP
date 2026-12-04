"""Business logic for customers, suppliers, credit limits (Q7), openings (Q9), and ledger."""

import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.modules.audit.service import AuditContext, record_audit_event
from app.modules.parties import repository
from app.modules.parties.models import (
    Customer,
    OpeningBalance,
    PartyLedgerEntry,
    Supplier,
)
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
from app.modules.settings import repository as settings_repository

MONEY_QUANT = Decimal("0.01")


def _normalize_optional_upper(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped.upper() if stripped else None


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


def create_customer(
    db: Session,
    payload: CustomerCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> CustomerRead:
    """Create a customer master record inside caller's transaction."""
    code = payload.code.strip().upper()
    if repository.get_customer_by_code(db, code) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Customer code '{code}' already exists.",
        )

    customer = Customer(
        code=code,
        name=payload.name.strip(),
        phone=_normalize_optional_text(payload.phone),
        email=_normalize_optional_text(payload.email),
        gstin=_normalize_optional_upper(payload.gstin),
        state_code=_normalize_optional_upper(payload.state_code),
        billing_address=_normalize_optional_text(payload.billing_address),
        credit_limit=payload.credit_limit.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP),
        credit_days=payload.credit_days,
        is_active=True,
    )
    db.add(customer)
    db.flush()
    result = CustomerRead.model_validate(customer)
    record_audit_event(
        db,
        action="CUSTOMER_CREATED",
        entity_type="customer",
        entity_id=customer.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def list_customers(
    db: Session, *, search: str | None = None, active_only: bool = False
) -> list[CustomerRead]:
    """List customer master records."""
    return [
        CustomerRead.model_validate(c)
        for c in repository.list_customers(db, search=search, active_only=active_only)
    ]


def update_customer(
    db: Session,
    *,
    customer_id: uuid.UUID,
    payload: CustomerUpdateRequest,
    audit_ctx: AuditContext | None = None,
) -> CustomerRead:
    """Update customer contact, credit terms, or active status."""
    customer = repository.get_customer_by_id(db, customer_id, for_update=True)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    before = CustomerRead.model_validate(customer).model_dump(mode="json")
    if payload.name is not None:
        customer.name = payload.name.strip()
    if payload.phone is not None:
        customer.phone = _normalize_optional_text(payload.phone)
    if payload.email is not None:
        customer.email = _normalize_optional_text(payload.email)
    if payload.gstin is not None:
        customer.gstin = _normalize_optional_upper(payload.gstin)
    if payload.state_code is not None:
        customer.state_code = _normalize_optional_upper(payload.state_code)
    if payload.billing_address is not None:
        customer.billing_address = _normalize_optional_text(payload.billing_address)
    if payload.credit_limit is not None:
        customer.credit_limit = payload.credit_limit.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    if payload.credit_days is not None:
        customer.credit_days = payload.credit_days
    if payload.is_active is not None:
        customer.is_active = payload.is_active

    db.flush()
    after = CustomerRead.model_validate(customer).model_dump(mode="json")
    record_audit_event(
        db,
        action="CUSTOMER_UPDATED",
        entity_type="customer",
        entity_id=customer.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        before_state=before,
        after_state=after,
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    db.commit()
    db.refresh(customer)
    return CustomerRead.model_validate(customer)


def create_supplier(
    db: Session,
    payload: SupplierCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> SupplierRead:
    """Create a supplier master record inside caller's transaction."""
    code = payload.code.strip().upper()
    if repository.get_supplier_by_code(db, code) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Supplier code '{code}' already exists.",
        )

    supplier = Supplier(
        code=code,
        name=payload.name.strip(),
        phone=_normalize_optional_text(payload.phone),
        email=_normalize_optional_text(payload.email),
        gstin=_normalize_optional_upper(payload.gstin),
        state_code=_normalize_optional_upper(payload.state_code),
        address=_normalize_optional_text(payload.address),
        payment_terms_days=payload.payment_terms_days,
        is_active=True,
    )
    db.add(supplier)
    db.flush()
    result = SupplierRead.model_validate(supplier)
    record_audit_event(
        db,
        action="SUPPLIER_CREATED",
        entity_type="supplier",
        entity_id=supplier.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def list_suppliers(
    db: Session, *, search: str | None = None, active_only: bool = False
) -> list[SupplierRead]:
    """List supplier master records."""
    return [
        SupplierRead.model_validate(s)
        for s in repository.list_suppliers(db, search=search, active_only=active_only)
    ]


def update_supplier(
    db: Session,
    *,
    supplier_id: uuid.UUID,
    payload: SupplierUpdateRequest,
    audit_ctx: AuditContext | None = None,
) -> SupplierRead:
    """Update supplier profile, payment terms, or active status."""
    supplier = repository.get_supplier_by_id(db, supplier_id, for_update=True)
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found.")

    before = SupplierRead.model_validate(supplier).model_dump(mode="json")
    if payload.name is not None:
        supplier.name = payload.name.strip()
    if payload.phone is not None:
        supplier.phone = _normalize_optional_text(payload.phone)
    if payload.email is not None:
        supplier.email = _normalize_optional_text(payload.email)
    if payload.gstin is not None:
        supplier.gstin = _normalize_optional_upper(payload.gstin)
    if payload.state_code is not None:
        supplier.state_code = _normalize_optional_upper(payload.state_code)
    if payload.address is not None:
        supplier.address = _normalize_optional_text(payload.address)
    if payload.payment_terms_days is not None:
        supplier.payment_terms_days = payload.payment_terms_days
    if payload.is_active is not None:
        supplier.is_active = payload.is_active

    db.flush()
    after = SupplierRead.model_validate(supplier).model_dump(mode="json")
    record_audit_event(
        db,
        action="SUPPLIER_UPDATED",
        entity_type="supplier",
        entity_id=supplier.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        before_state=before,
        after_state=after,
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    db.commit()
    db.refresh(supplier)
    return SupplierRead.model_validate(supplier)


def append_party_ledger_entry(
    db: Session,
    *,
    party_type: PartyType,
    party_id: uuid.UUID,
    financial_year_id: uuid.UUID,
    entry_date: date,
    source_type: str,
    source_id: uuid.UUID,
    debit_amount: Decimal = Decimal("0.00"),
    credit_amount: Decimal = Decimal("0.00"),
    reversal_of_entry_id: uuid.UUID | None = None,
    description: str | None = None,
    actor_user_id: uuid.UUID | None = None,
) -> PartyLedgerEntry:
    """Append a validated single-sided ledger entry into append-only party_ledger_entries."""
    dr = debit_amount.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    cr = credit_amount.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    if not ((dr > 0 and cr == 0) or (cr > 0 and dr == 0)):
        raise ValueError("Party ledger entry must have strictly one positive side (DR or CR).")

    entry = PartyLedgerEntry(
        party_type=party_type,
        party_id=party_id,
        financial_year_id=financial_year_id,
        entry_date=entry_date,
        source_type=source_type,
        source_id=source_id,
        debit_amount=dr,
        credit_amount=cr,
        reversal_of_entry_id=reversal_of_entry_id,
        description=_normalize_optional_text(description),
        created_by=actor_user_id,
    )
    db.add(entry)
    db.flush()
    return entry


def _resolve_party_exists(db: Session, *, party_type: PartyType, party_id: uuid.UUID) -> None:
    if party_type == "CUSTOMER":
        if repository.get_customer_by_id(db, party_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    elif repository.get_supplier_by_id(db, party_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found.")


def create_opening_balance(
    db: Session,
    payload: OpeningBalanceCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> OpeningBalanceRead:
    """Record an invoice-wise open bill or lump-sum cutover entry (Q9) and ledger posting."""
    _resolve_party_exists(db, party_type=payload.party_type, party_id=payload.party_id)

    business = settings_repository.get_primary_business(db)
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Primary business profile is not initialized.",
        )

    if payload.financial_year_id is not None:
        fy = settings_repository.get_financial_year_by_id(db, payload.financial_year_id)
    else:
        fy = settings_repository.get_active_financial_year(db, business_id=business.id)
    if fy is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Active financial year not found.",
        )
    if fy.is_closed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Cannot post opening balances into closed financial year '{fy.code}'.",
        )

    direction = payload.direction or ("DEBIT" if payload.party_type == "CUSTOMER" else "CREDIT")
    amount = payload.amount.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)

    ob = OpeningBalance(
        party_type=payload.party_type,
        party_id=payload.party_id,
        financial_year_id=fy.id,
        reference_no=_normalize_optional_upper(payload.reference_no),
        bill_date=payload.bill_date,
        due_date=payload.due_date,
        direction=direction,
        amount=amount,
        balance_due=amount,
        is_legacy_bill=payload.is_legacy_bill,
        notes=_normalize_optional_text(payload.notes),
        created_by=audit_ctx.actor_user_id if audit_ctx else None,
    )
    db.add(ob)
    db.flush()

    dr = amount if direction == "DEBIT" else Decimal("0.00")
    cr = amount if direction == "CREDIT" else Decimal("0.00")
    kind_label = "Legacy Open Bill" if ob.is_legacy_bill else "Lump-Sum Opening Balance"
    ref_suffix = f" ({ob.reference_no})" if ob.reference_no else ""
    append_party_ledger_entry(
        db,
        party_type=payload.party_type,
        party_id=payload.party_id,
        financial_year_id=fy.id,
        entry_date=payload.bill_date,
        source_type="OPENING_BALANCE",
        source_id=ob.id,
        debit_amount=dr,
        credit_amount=cr,
        description=f"{kind_label}{ref_suffix}",
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
    )

    result = OpeningBalanceRead.model_validate(ob)
    record_audit_event(
        db,
        action="OPENING_BALANCE_CREATED",
        entity_type="opening_balance",
        entity_id=ob.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def list_opening_balances(
    db: Session,
    *,
    party_type: PartyType | None = None,
    party_id: uuid.UUID | None = None,
) -> list[OpeningBalanceRead]:
    """List opening balances optionally filtered by party."""
    return [
        OpeningBalanceRead.model_validate(item)
        for item in repository.list_opening_balances(db, party_type=party_type, party_id=party_id)
    ]


def get_party_balance_summary(
    db: Session,
    *,
    party_type: PartyType,
    party_id: uuid.UUID,
) -> PartyBalanceSummaryRead:
    """Return authoritative aggregate totals computed from append-only party_ledger_entries."""
    _resolve_party_exists(db, party_type=party_type, party_id=party_id)
    total_dr, total_cr = repository.get_party_ledger_totals(
        db, party_type=party_type, party_id=party_id
    )
    diff = (total_dr - total_cr).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    if diff > 0:
        side = "DR"
        net = diff
    elif diff < 0:
        side = "CR"
        net = abs(diff)
    else:
        side = "SETTLED"
        net = Decimal("0.00")

    open_due = repository.get_open_opening_bills_due(db, party_type=party_type, party_id=party_id)
    return PartyBalanceSummaryRead(
        party_type=party_type,
        party_id=party_id,
        total_debit=total_dr.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP),
        total_credit=total_cr.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP),
        net_balance=net,
        balance_side=side,  # type: ignore[arg-type]
        open_opening_bills_due=open_due.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP),
    )


def list_party_ledger(
    db: Session,
    *,
    party_type: PartyType,
    party_id: uuid.UUID,
    limit: int = 200,
) -> list[PartyLedgerEntryRead]:
    """List immutable subledger history for a customer or supplier."""
    _resolve_party_exists(db, party_type=party_type, party_id=party_id)
    return [
        PartyLedgerEntryRead.model_validate(entry)
        for entry in repository.list_party_ledger_entries(
            db, party_type=party_type, party_id=party_id, limit=limit
        )
    ]


def get_customer_credit_status(
    db: Session,
    *,
    customer_id: uuid.UUID,
    as_of_date: date | None = None,
) -> CustomerCreditStatusRead:
    """Compute real-time customer credit exposure, overdue opening bills, and Q7 warning state."""
    customer = repository.get_customer_by_id(db, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    effective_date = as_of_date or datetime.now(UTC).date()
    total_dr, total_cr = repository.get_party_ledger_totals(
        db, party_type="CUSTOMER", party_id=customer.id
    )
    exposure = max(Decimal("0.00"), (total_dr - total_cr)).quantize(
        MONEY_QUANT, rounding=ROUND_HALF_UP
    )
    overdue = repository.get_open_opening_bills_due(
        db, party_type="CUSTOMER", party_id=customer.id, overdue_before=effective_date
    )

    if customer.credit_limit > 0:
        utilization = ((exposure / customer.credit_limit) * Decimal("100")).quantize(
            MONEY_QUANT, rounding=ROUND_HALF_UP
        )
        is_over_limit = exposure >= customer.credit_limit
    else:
        utilization = Decimal("100.00") if exposure > 0 else Decimal("0.00")
        is_over_limit = exposure > 0

    has_overdue = overdue > 0
    if is_over_limit or has_overdue:
        warning_level = "OVERRIDE_REQUIRED"
    elif exposure > Decimal("0.00"):
        warning_level = "SOFT_WARNING"
    else:
        warning_level = "NONE"

    return CustomerCreditStatusRead(
        customer_id=customer.id,
        customer_code=customer.code,
        customer_name=customer.name,
        credit_limit=customer.credit_limit,
        credit_days=customer.credit_days,
        current_exposure=exposure,
        overdue_amount=overdue,
        utilization_pct=utilization,
        is_over_limit=is_over_limit,
        has_overdue=has_overdue,
        warning_level=warning_level,  # type: ignore[arg-type]
    )


def assert_customer_credit_allowed(
    db: Session,
    *,
    customer_id: uuid.UUID,
    additional_credit_amount: Decimal,
    actor_permissions: set[str],
    override_reason: str | None = None,
    as_of_date: date | None = None,
    audit_ctx: AuditContext | None = None,
) -> CustomerCreditStatusRead:
    """Enforce Q7 credit limit & overdue override policy before posting a credit sale."""
    status_report = get_customer_credit_status(db, customer_id=customer_id, as_of_date=as_of_date)
    if additional_credit_amount <= Decimal("0.00"):
        return status_report

    projected_exposure = (status_report.current_exposure + additional_credit_amount).quantize(
        MONEY_QUANT, rounding=ROUND_HALF_UP
    )
    would_exceed = (
        status_report.credit_limit > 0 and projected_exposure > status_report.credit_limit
    ) or (status_report.credit_limit == 0 and projected_exposure > Decimal("0.00"))

    if not would_exceed and not status_report.has_overdue:
        return status_report

    reason_clean = _normalize_optional_text(override_reason)
    if (
        "parties:override_credit" not in actor_permissions
        or not reason_clean
        or len(reason_clean) < 5
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Customer credit limit exceeded or overdue bills present; Manager/Owner "
                "override authorization and reason (>=5 chars) required (Q7)."
            ),
        )

    record_audit_event(
        db,
        action="CREDIT_LIMIT_OVERRIDDEN",
        entity_type="customer",
        entity_id=customer_id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        reason=reason_clean,
        after_state={
            "current_exposure": str(status_report.current_exposure),
            "additional_credit": str(additional_credit_amount),
            "projected_exposure": str(projected_exposure),
            "credit_limit": str(status_report.credit_limit),
            "overdue_amount": str(status_report.overdue_amount),
        },
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return status_report
