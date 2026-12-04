"""Unit and PostgreSQL tests for customers, suppliers, Q7 credit checks, Q9 openings, and ledger."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.database import transactional_session
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.audit.service import AuditContext
from app.modules.auth.schemas import UserCreateRequest
from app.modules.auth.service import create_user_account
from app.modules.parties.service import assert_customer_credit_allowed
from tests.test_database import _get_reachable_test_db_url
from tests.test_settings_locations import _setup_clean_phase0_db


@pytest.mark.integration
def test_parties_q7_credit_q9_openings_ledger_immutability_and_rbac() -> None:
    """Verify Q7 credit enforcement, Q9 opening balances, append-only ledger triggers, and RBAC."""
    test_url = _get_reachable_test_db_url()
    settings, engine, session_factory, _biz, _loc, _fy = _setup_clean_phase0_db(test_url)

    try:
        with transactional_session(session_factory) as db:
            create_user_account(
                db,
                UserCreateRequest(
                    username="counter_staff",
                    full_name="Billing Staff",
                    password="StaffPass#2026",
                    role_codes=["BILLING_STAFF"],
                ),
            )
            create_user_account(
                db,
                UserCreateRequest(
                    username="audit_ca",
                    full_name="External CA",
                    password="CaPass#2026",
                    role_codes=["CA"],
                ),
            )

        with TestClient(create_app(settings)) as client:
            manager_token = client.post(
                "/api/v1/auth/login",
                json={"username": "manager_user", "password": "ManagerPass#2026"},
            ).json()["access_token"]
            staff_token = client.post(
                "/api/v1/auth/login",
                json={"username": "counter_staff", "password": "StaffPass#2026"},
            ).json()["access_token"]
            ca_token = client.post(
                "/api/v1/auth/login",
                json={"username": "audit_ca", "password": "CaPass#2026"},
            ).json()["access_token"]

            manager_headers = {"Authorization": f"Bearer {manager_token}"}
            staff_headers = {"Authorization": f"Bearer {staff_token}"}
            ca_headers = {"Authorization": f"Bearer {ca_token}"}

            # 1. Create Customer with credit_limit 10000.00 idempotently
            cust_key = str(uuid.uuid4())
            cust_payload = {
                "code": "cust-patil",
                "name": "Patil Agro Farm",
                "phone": "9876543210",
                "credit_limit": "10000.00",
                "credit_days": 30,
            }
            cust_resp = client.post(
                "/api/v1/parties/customers",
                json=cust_payload,
                headers={**staff_headers, "Idempotency-Key": cust_key},
            )
            assert cust_resp.status_code == 201
            customer_id = cust_resp.json()["id"]
            assert cust_resp.json()["code"] == "CUST-PATIL"

            # Replay with same key returns same customer without 409
            cust_replay = client.post(
                "/api/v1/parties/customers",
                json=cust_payload,
                headers={**staff_headers, "Idempotency-Key": cust_key},
            )
            assert cust_replay.status_code == 201
            assert cust_replay.json()["id"] == customer_id

            # CA cannot create customer or supplier
            ca_block = client.post(
                "/api/v1/parties/suppliers",
                json={"code": "SUP-IFFCO", "name": "IFFCO Wholesale"},
                headers={**ca_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert ca_block.status_code == 403

            # 2. Create Supplier
            sup_resp = client.post(
                "/api/v1/parties/suppliers",
                json={
                    "code": "sup-iffco",
                    "name": "IFFCO Cooperative",
                    "gstin": "27AAACI1234F1Z5",
                    "state_code": "MH",
                    "payment_terms_days": 45,
                },
                headers={**manager_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert sup_resp.status_code == 201
            supplier_id = sup_resp.json()["id"]

            # 3. Initial customer credit status: NONE
            st_none = client.get(
                f"/api/v1/parties/customers/{customer_id}/credit-status",
                headers=ca_headers,
            ).json()
            assert st_none["warning_level"] == "NONE"
            assert Decimal(st_none["current_exposure"]) == Decimal("0.00")

            # 4. Q9 Invoice-wise legacy open bill for customer (6000.00) -> SOFT_WARNING
            bad_legacy = client.post(
                "/api/v1/parties/opening-balances",
                json={
                    "party_type": "CUSTOMER",
                    "party_id": customer_id,
                    "bill_date": "2026-04-01",
                    "due_date": "2026-05-01",
                    "amount": "6000.00",
                    "is_legacy_bill": True,
                },
                headers={**staff_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert bad_legacy.status_code == 422

            ob_bill = client.post(
                "/api/v1/parties/opening-balances",
                json={
                    "party_type": "CUSTOMER",
                    "party_id": customer_id,
                    "reference_no": "OLD-SI-108",
                    "bill_date": "2026-04-01",
                    "due_date": "2026-07-01",
                    "amount": "6000.00",
                    "is_legacy_bill": True,
                    "notes": "Cutover open credit bill",
                },
                headers={**staff_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert ob_bill.status_code == 201

            st_soft = client.get(
                f"/api/v1/parties/customers/{customer_id}/credit-status?as_of_date=2026-06-15",
                headers=ca_headers,
            ).json()
            assert st_soft["warning_level"] == "SOFT_WARNING"
            assert Decimal(st_soft["utilization_pct"]) == Decimal("60.00")

            # Q9 Lump-sum supplier opening payable (25000.00 CR)
            ob_sup = client.post(
                "/api/v1/parties/opening-balances",
                json={
                    "party_type": "SUPPLIER",
                    "party_id": supplier_id,
                    "bill_date": "2026-04-01",
                    "amount": "25000.00",
                    "is_legacy_bill": False,
                    "notes": "FY opening payable",
                },
                headers={**manager_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert ob_sup.status_code == 201

            sup_summary = client.get(
                f"/api/v1/parties/SUPPLIER/{supplier_id}/summary",
                headers=ca_headers,
            ).json()
            assert sup_summary["balance_side"] == "CR"
            assert Decimal(sup_summary["net_balance"]) == Decimal("25000.00")

            # 5. Q7 Overdue bill or over-limit enforcement
            with transactional_session(session_factory) as db:
                # 6000 + 3000 = 9000 <= 10000 and not overdue as of 2026-06-15 -> allowed for staff
                assert_customer_credit_allowed(
                    db,
                    customer_id=uuid.UUID(customer_id),
                    additional_credit_amount=Decimal("3000.00"),
                    actor_permissions={"parties:read", "parties:write"},
                    as_of_date=date(2026, 6, 15),
                )

                # 6000 + 5000 = 11000 > 10000 -> staff cannot override
                with pytest.raises(HTTPException) as staff_exc:
                    assert_customer_credit_allowed(
                        db,
                        customer_id=uuid.UUID(customer_id),
                        additional_credit_amount=Decimal("5000.00"),
                        actor_permissions={"parties:read", "parties:write"},
                        override_reason="Farmer needs urea urgently",
                        as_of_date=date(2026, 6, 15),
                    )
                assert staff_exc.value.status_code == 422

                # Manager with override permission but missing reason fails
                with pytest.raises(HTTPException) as reason_exc:
                    assert_customer_credit_allowed(
                        db,
                        customer_id=uuid.UUID(customer_id),
                        additional_credit_amount=Decimal("5000.00"),
                        actor_permissions={"parties:override_credit"},
                        override_reason="ok",
                        as_of_date=date(2026, 6, 15),
                    )
                assert reason_exc.value.status_code == 422

                # Manager with valid override reason passes & writes audit_logs
                assert_customer_credit_allowed(
                    db,
                    customer_id=uuid.UUID(customer_id),
                    additional_credit_amount=Decimal("5000.00"),
                    actor_permissions={"parties:override_credit"},
                    override_reason="Seasonal harvest settlement approved by manager",
                    as_of_date=date(2026, 6, 15),
                    audit_ctx=AuditContext(actor_user_id=None, ip_address="127.0.0.1"),
                )

            with transactional_session(session_factory) as db:
                override_audit = db.scalar(
                    select(AuditLog).where(AuditLog.action == "CREDIT_LIMIT_OVERRIDDEN")
                )
                assert override_audit is not None
                assert "Seasonal harvest" in (override_audit.reason or "")

            # Verify ledger read endpoint & immutability triggers
            ledger_rows = client.get(
                f"/api/v1/parties/CUSTOMER/{customer_id}/ledger",
                headers=ca_headers,
            ).json()
            assert len(ledger_rows) == 1
            entry_id = ledger_rows[0]["id"]

        with pytest.raises(DBAPIError):
            with transactional_session(session_factory) as db:
                db.execute(
                    text("UPDATE party_ledger_entries SET debit_amount = 1 WHERE id = :id"),
                    {"id": uuid.UUID(entry_id)},
                )

        with pytest.raises(DBAPIError):
            with transactional_session(session_factory) as db:
                db.execute(
                    text("DELETE FROM party_ledger_entries WHERE id = :id"),
                    {"id": uuid.UUID(entry_id)},
                )

        with pytest.raises(DBAPIError):
            with transactional_session(session_factory) as db:
                db.execute(text("TRUNCATE TABLE party_ledger_entries"))
    finally:
        engine.dispose()
