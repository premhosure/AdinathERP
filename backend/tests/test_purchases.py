"""PostgreSQL tests for purchase invoices, batch inwarding, Q3 rounding, Q4 returns, reversals."""

import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.database import transactional_session
from app.main import create_app
from app.modules.auth.schemas import UserCreateRequest
from app.modules.auth.service import create_user_account
from app.modules.inventory.service import verify_inventory_reconciliation
from tests.test_database import _get_reachable_test_db_url
from tests.test_inventory import _bootstrap_product_and_units
from tests.test_settings_locations import _setup_clean_phase0_db


@pytest.mark.integration
def test_purchases_inwarding_q3_rounding_q4_returns_reversals_and_rbac() -> None:
    """Verify purchase batch inwarding, Q3 round-off, Q4 expired returns, reversals, and RBAC."""
    test_url = _get_reachable_test_db_url()
    settings, engine, session_factory, _biz, default_loc, _fy = _setup_clean_phase0_db(test_url)

    try:
        with transactional_session(session_factory) as db:
            create_user_account(
                db,
                UserCreateRequest(
                    username="godown_clerk",
                    full_name="Godown Clerk",
                    password="ClerkPass#2026",
                    role_codes=["GODOWN_CLERK"],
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
            clerk_token = client.post(
                "/api/v1/auth/login",
                json={"username": "godown_clerk", "password": "ClerkPass#2026"},
            ).json()["access_token"]
            ca_token = client.post(
                "/api/v1/auth/login",
                json={"username": "audit_ca", "password": "CaPass#2026"},
            ).json()["access_token"]

            manager_headers = {"Authorization": f"Bearer {manager_token}"}
            clerk_headers = {"Authorization": f"Bearer {clerk_token}"}
            ca_headers = {"Authorization": f"Bearer {ca_token}"}

            meta = _bootstrap_product_and_units(client, manager_headers)
            product_id = meta["product_id"]
            bag_id = meta["bag_id"]

            sup_resp = client.post(
                "/api/v1/parties/suppliers",
                json={"code": "SUP-CORO", "name": "Coromandel Fertilizers"},
                headers={**manager_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert sup_resp.status_code == 201
            supplier_id = sup_resp.json()["id"]

            # CA cannot create purchases
            ca_blocked = client.post(
                "/api/v1/purchases/invoices",
                json={
                    "location_id": str(default_loc.id),
                    "supplier_id": supplier_id,
                    "invoice_date": "2026-06-15",
                    "items": [
                        {
                            "product_id": product_id,
                            "batch_number": "NOPE",
                            "expiry_date": "2027-01-01",
                            "unit_id": bag_id,
                            "quantity": "1",
                            "unit_cost": "250.00",
                        }
                    ],
                },
                headers={**ca_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert ca_blocked.status_code == 403

            # 1. Post Purchase Invoice with auto-batch creation and Q3 nearest-rupee rounding
            # 3 bags @ 250.20 = 750.60 -> rounds to 751.00 (round_off +0.40)
            pi_key = str(uuid.uuid4())
            pi_payload = {
                "location_id": str(default_loc.id),
                "supplier_id": supplier_id,
                "supplier_invoice_no": "CORO-8821",
                "invoice_date": "2026-06-15",
                "due_date": "2026-07-15",
                "items": [
                    {
                        "product_id": product_id,
                        "batch_number": "BATCH-PUR-1",
                        "mfg_date": "2026-01-01",
                        "expiry_date": "2026-06-01",
                        "mrp": "320.00",
                        "unit_id": bag_id,
                        "quantity": "3",
                        "unit_cost": "250.20",
                    }
                ],
            }
            pi_resp = client.post(
                "/api/v1/purchases/invoices",
                json=pi_payload,
                headers={**clerk_headers, "Idempotency-Key": pi_key},
            )
            assert pi_resp.status_code == 201
            pi_data = pi_resp.json()
            pi_id = pi_data["id"]
            assert pi_data["document_number"] == "PI/2026-27/0001"
            assert Decimal(pi_data["subtotal_amount"]) == Decimal("750.60")
            assert Decimal(pi_data["round_off_amount"]) == Decimal("0.40")
            assert Decimal(pi_data["total_amount"]) == Decimal("751.00")
            batch_id = pi_data["items"][0]["batch_id"]
            assert batch_id is not None

            # Idempotent replay returns same invoice
            pi_replay = client.post(
                "/api/v1/purchases/invoices",
                json=pi_payload,
                headers={**clerk_headers, "Idempotency-Key": pi_key},
            )
            assert pi_replay.status_code == 201
            assert pi_replay.json()["id"] == pi_id

            # Verify batch cost floor calculated (~750.60 / 150 kg = 5.0040/kg)
            batches = client.get("/api/v1/inventory/batches", headers=ca_headers).json()
            assert len(batches) == 1
            assert Decimal(batches[0]["purchase_cost_per_base_unit"]) == Decimal("5.0040")

            # Verify supplier ledger balance = 751.00 CR
            sup_sum = client.get(
                f"/api/v1/parties/SUPPLIER/{supplier_id}/summary",
                headers=ca_headers,
            ).json()
            assert sup_sum["balance_side"] == "CR"
            assert Decimal(sup_sum["net_balance"]) == Decimal("751.00")

            # 2. Move 1 expired bag SELLABLE -> EXPIRED, then return it via Q4 Supplier Return
            st_move = client.post(
                "/api/v1/inventory/status-transfers",
                json={
                    "location_id": str(default_loc.id),
                    "product_id": product_id,
                    "batch_id": batch_id,
                    "from_status": "SELLABLE",
                    "to_status": "EXPIRED",
                    "unit_id": bag_id,
                    "quantity": "1",
                    "reason": "Batch past expiry date",
                },
                headers={**clerk_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert st_move.status_code == 201

            # GODOWN_CLERK blocked on unlinked legacy return (purchases:reverse required)
            unlinked_block = client.post(
                "/api/v1/purchases/returns",
                json={
                    "location_id": str(default_loc.id),
                    "supplier_id": supplier_id,
                    "return_date": "2026-06-16",
                    "stock_status": "EXPIRED",
                    "reason": "Unlinked legacy supplier debit note",
                    "items": [
                        {
                            "product_id": product_id,
                            "batch_id": batch_id,
                            "unit_id": bag_id,
                            "quantity": "1",
                            "unit_cost": "250.00",
                        }
                    ],
                },
                headers={**clerk_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert unlinked_block.status_code == 403

            # Invoice-linked EXPIRED supplier return succeeds for GODOWN_CLERK
            pr_resp = client.post(
                "/api/v1/purchases/returns",
                json={
                    "location_id": str(default_loc.id),
                    "supplier_id": supplier_id,
                    "original_invoice_id": pi_id,
                    "return_date": "2026-06-16",
                    "stock_status": "EXPIRED",
                    "reason": "Returning 1 expired bag to supplier per Q4",
                    "items": [
                        {
                            "product_id": product_id,
                            "batch_id": batch_id,
                            "unit_id": bag_id,
                            "quantity": "1",
                            "unit_cost": "250.20",
                        }
                    ],
                },
                headers={**clerk_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert pr_resp.status_code == 201
            pr_id = pr_resp.json()["id"]
            assert pr_resp.json()["document_number"] == "PR/2026-27/0001"

            # Reversing Purchase Invoice blocked while active linked return exists
            pi_rev_blocked = client.post(
                f"/api/v1/purchases/invoices/{pi_id}/reverse",
                json={"reason": "Attempt while return is open"},
                headers=manager_headers,
            )
            assert pi_rev_blocked.status_code == 409

            # Reverse Purchase Return, move EXPIRED -> SELLABLE back, then Reverse Purchase Invoice
            pr_rev = client.post(
                f"/api/v1/purchases/returns/{pr_id}/reverse",
                json={"reason": "Supplier rejected credit note claim"},
                headers=manager_headers,
            )
            assert pr_rev.status_code == 200
            assert pr_rev.json()["status"] == "REVERSED"

            # Move 1 bag EXPIRED -> SELLABLE so full 3 bags can be reversed off invoice
            st_back = client.post(
                "/api/v1/inventory/status-transfers",
                json={
                    "location_id": str(default_loc.id),
                    "product_id": product_id,
                    "batch_id": batch_id,
                    "from_status": "EXPIRED",
                    "to_status": "SELLABLE",
                    "unit_id": bag_id,
                    "quantity": "1",
                    "reason": "Restoring bag for full invoice reversal",
                },
                headers={**clerk_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert st_back.status_code == 201

            pi_rev = client.post(
                f"/api/v1/purchases/invoices/{pi_id}/reverse",
                json={"reason": "Duplicate vendor entry entered by mistake"},
                headers=manager_headers,
            )
            assert pi_rev.status_code == 200
            assert pi_rev.json()["status"] == "REVERSED"
            assert Decimal(pi_rev.json()["balance_due"]) == Decimal("0.00")

            # Duplicate reversal blocked with 409
            pi_rev_dup = client.post(
                f"/api/v1/purchases/invoices/{pi_id}/reverse",
                json={"reason": "Second reversal attempt"},
                headers=manager_headers,
            )
            assert pi_rev_dup.status_code == 409

            # Supplier net balance is SETTLED (0.00) and inventory reconciles 100%
            final_sup = client.get(
                f"/api/v1/parties/SUPPLIER/{supplier_id}/summary",
                headers=ca_headers,
            ).json()
            assert final_sup["balance_side"] == "SETTLED"
            assert Decimal(final_sup["net_balance"]) == Decimal("0.00")

        with transactional_session(session_factory) as db:
            report = verify_inventory_reconciliation(db)
            assert report.is_reconciled is True
            assert report.balance_mismatches == 0
            assert report.unbalanced_status_transfer_groups == 0
    finally:
        engine.dispose()
