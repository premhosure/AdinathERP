"""Database persistence queries for customers, suppliers, opening balances, and subledger."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.parties.models import (
    Customer,
    OpeningBalance,
    PartyLedgerEntry,
    Supplier,
)


def get_customer_by_id(
    db: Session, customer_id: uuid.UUID, *, for_update: bool = False
) -> Customer | None:
    """Fetch a customer by UUID, optionally locking the row FOR UPDATE."""
    stmt = select(Customer).where(Customer.id == customer_id)
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_customer_by_code(db: Session, code: str) -> Customer | None:
    """Fetch a customer by unique uppercase code."""
    return db.scalar(select(Customer).where(Customer.code == code.strip().upper()))


def list_customers(
    db: Session,
    *,
    search: str | None = None,
    active_only: bool = False,
) -> list[Customer]:
    """List customers filtered by search text or active status."""
    stmt = select(Customer).order_by(Customer.name.asc(), Customer.code.asc())
    if active_only:
        stmt = stmt.where(Customer.is_active.is_(True))
    if search and search.strip():
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Customer.code.ilike(term),
                Customer.name.ilike(term),
                Customer.phone.ilike(term),
            )
        )
    return list(db.scalars(stmt).all())


def get_supplier_by_id(
    db: Session, supplier_id: uuid.UUID, *, for_update: bool = False
) -> Supplier | None:
    """Fetch a supplier by UUID, optionally locking the row FOR UPDATE."""
    stmt = select(Supplier).where(Supplier.id == supplier_id)
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_supplier_by_code(db: Session, code: str) -> Supplier | None:
    """Fetch a supplier by unique uppercase code."""
    return db.scalar(select(Supplier).where(Supplier.code == code.strip().upper()))


def list_suppliers(
    db: Session,
    *,
    search: str | None = None,
    active_only: bool = False,
) -> list[Supplier]:
    """List suppliers filtered by search text or active status."""
    stmt = select(Supplier).order_by(Supplier.name.asc(), Supplier.code.asc())
    if active_only:
        stmt = stmt.where(Supplier.is_active.is_(True))
    if search and search.strip():
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Supplier.code.ilike(term),
                Supplier.name.ilike(term),
                Supplier.phone.ilike(term),
            )
        )
    return list(db.scalars(stmt).all())


def get_opening_balance_by_id(
    db: Session, opening_balance_id: uuid.UUID, *, for_update: bool = False
) -> OpeningBalance | None:
    """Fetch an opening balance record by UUID."""
    stmt = select(OpeningBalance).where(OpeningBalance.id == opening_balance_id)
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def list_opening_balances(
    db: Session,
    *,
    party_type: str | None = None,
    party_id: uuid.UUID | None = None,
) -> list[OpeningBalance]:
    """List opening balances optionally filtered by party."""
    stmt = select(OpeningBalance).order_by(
        OpeningBalance.bill_date.asc(), OpeningBalance.created_at.asc()
    )
    if party_type is not None:
        stmt = stmt.where(OpeningBalance.party_type == party_type)
    if party_id is not None:
        stmt = stmt.where(OpeningBalance.party_id == party_id)
    return list(db.scalars(stmt).all())


def get_party_ledger_totals(
    db: Session,
    *,
    party_type: str,
    party_id: uuid.UUID,
) -> tuple[Decimal, Decimal]:
    """Return `(total_debit, total_credit)` directly from append-only party_ledger_entries."""
    row = db.execute(
        select(
            func.coalesce(func.sum(PartyLedgerEntry.debit_amount), Decimal("0.00")),
            func.coalesce(func.sum(PartyLedgerEntry.credit_amount), Decimal("0.00")),
        ).where(
            PartyLedgerEntry.party_type == party_type,
            PartyLedgerEntry.party_id == party_id,
        )
    ).one()
    return Decimal(str(row[0])), Decimal(str(row[1]))


def get_open_opening_bills_due(
    db: Session,
    *,
    party_type: str,
    party_id: uuid.UUID,
    overdue_before: date | None = None,
) -> Decimal:
    """Sum remaining `balance_due` across opening balance rows (optionally overdue only)."""
    stmt = select(func.coalesce(func.sum(OpeningBalance.balance_due), Decimal("0.00"))).where(
        OpeningBalance.party_type == party_type,
        OpeningBalance.party_id == party_id,
        OpeningBalance.balance_due > 0,
    )
    if overdue_before is not None:
        stmt = stmt.where(
            OpeningBalance.due_date.is_not(None),
            OpeningBalance.due_date < overdue_before,
        )
    value = db.scalar(stmt)
    return Decimal(str(value or "0.00"))


def list_party_ledger_entries(
    db: Session,
    *,
    party_type: str,
    party_id: uuid.UUID,
    limit: int = 200,
) -> list[PartyLedgerEntry]:
    """Return chronological party subledger entries."""
    stmt = (
        select(PartyLedgerEntry)
        .where(
            PartyLedgerEntry.party_type == party_type,
            PartyLedgerEntry.party_id == party_id,
        )
        .order_by(PartyLedgerEntry.entry_date.desc(), PartyLedgerEntry.created_at.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).all())
