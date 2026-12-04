"""Unit and PostgreSQL tests for inventory, batches, Q4/Q10 rules, and stock transfers."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.database import transactional_session
from app.main import create_app
from app.modules.auth.schemas import UserCreateRequest
from app.modules.auth.service import create_user_account
from app.modules.inventory.schemas import ProductBatchCreateRequest
from app.modules.inventory.service import (
    MovementInstruction,
    apply_stock_movements,
    assert_selling_price_meets_batch_cost,
    create_batch,
    verify_inventory_reconciliation,
)
from tests.test_database import _get_reachable_test_db_url
from tests.test_settings_locations import _setup_clean_phase0_db


def _bootstrap_product_and_units(client: TestClient, headers: dict[str, str]) -> dict[str, str]:
    """Create sample Fertilizers category, KG/BAG units, and batch+expiry tracked Urea product."""
    cat_id = client.post(
        "/api/v1/catalog/categories",
        json={
            "code": "FERT",
            "name": "Fertilizers",
            "default_track_batches": True,
            "default_track_expiry": True,
        },
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    ).json()["id"]

    kg_id = client.post(
        "/api/v1/catalog/units",
        json={"code": "KG", "name": "Kilogram", "is_fractional_allowed": True},
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    ).json()["id"]

    bag_id = client.post(
        "/api/v1/catalog/units",
        json={"code": "BAG", "name": "50kg Bag", "is_fractional_allowed": False},
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    ).json()["id"]

    prod_resp = client.post(
        "/api/v1/catalog/products",
        json={
            "sku": "UREA-50",
            "name": "Neem Coated Urea 50kg",
            "category_id": cat_id,
            "base_unit_id": kg_id,
            "track_batches": True,
            "track_expiry": True,
            "near_expiry_alert_days": 90,
        },
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert prod_resp.status_code == 201
    product_id = prod_resp.json()["id"]

    conv_resp = client.put(
        f"/api/v1/catalog/products/{product_id}/conversions",
        json={"from_unit_id": bag_id, "conversion_factor": "50.0000"},
        headers=headers,
    )
    assert conv_resp.status_code == 200

    return {"product_id": product_id, "kg_id": kg_id, "bag_id": bag_id}


@pytest.mark.integration
def test_stock_movements_immutability_and_q10_batch_cost_floor() -> None:
    """Verify append-only DB triggers on stock_movements and Q10 batch cost-floor hard block."""
    test_url = _get_reachable_test_db_url()
    settings, engine, session_factory, _biz, default_loc, _fy = _setup_clean_phase0_db(test_url)

    try:
        with TestClient(create_app(settings)) as client:
            token = client.post(
                "/api/v1/auth/login",
                json={"username": "owner_admin", "password": "OwnerPass#2026"},
            ).json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            meta = _bootstrap_product_and_units(client, headers)

        product_id = uuid.UUID(meta["product_id"])
        bag_id = uuid.UUID(meta["bag_id"])

        with transactional_session(session_factory) as db:
            batch = create_batch(
                db,
                ProductBatchCreateRequest(
                    product_id=product_id,
                    batch_number="BATCH-Q10-1",
                    mfg_date=date(2026, 1, 1),
                    expiry_date=date(2027, 12, 31),
                    purchase_cost_per_base_unit=Decimal("5.0000"),
                    mrp=Decimal("320.00"),
                ),
            )
            movements = apply_stock_movements(
                db,
                [
                    MovementInstruction(
                        location_id=default_loc.id,
                        product_id=product_id,
                        batch_id=batch.id,
                        stock_status="SELLABLE",
                        movement_type="OPENING_STOCK",
                        entered_unit_id=bag_id,
                        entered_quantity=Decimal("2"),
                        base_quantity_delta=Decimal("100.0000"),
                        reference_type="OPENING_STOCK",
                        reason="Initial seed",
                    )
                ],
            )
            movement_id = movements[0].id

            # Q10 hard block: 5.0000/kg * 50 kg = 250.00 per BAG
            with pytest.raises(HTTPException) as exc_info:
                assert_selling_price_meets_batch_cost(
                    db,
                    product_id=product_id,
                    unit_id=bag_id,
                    batch_id=batch.id,
                    unit_selling_price=Decimal("249.99"),
                )
            assert exc_info.value.status_code == 422

            # At exact batch cost passes cleanly
            assert_selling_price_meets_batch_cost(
                db,
                product_id=product_id,
                unit_id=bag_id,
                batch_id=batch.id,
                unit_selling_price=Decimal("250.00"),
            )

        # Immutability triggers reject UPDATE, DELETE, and TRUNCATE on stock_movements
        with pytest.raises(DBAPIError):
            with transactional_session(session_factory) as db:
                db.execute(
                    text("UPDATE stock_movements SET reason = 'tampered' WHERE id = :id"),
                    {"id": movement_id},
                )

        with pytest.raises(DBAPIError):
            with transactional_session(session_factory) as db:
                db.execute(
                    text("DELETE FROM stock_movements WHERE id = :id"),
                    {"id": movement_id},
                )

        with pytest.raises(DBAPIError):
            with transactional_session(session_factory) as db:
                db.execute(text("TRUNCATE TABLE stock_movements"))
    finally:
        engine.dispose()


@pytest.mark.integration
def test_concurrent_initial_row_oversell_and_deadlock_prevention() -> None:
    """Verify initial-row race, last-5-bags oversell race, and sorted-lock deadlock safety."""
    test_url = _get_reachable_test_db_url()
    settings, engine, session_factory, _biz, default_loc, _fy = _setup_clean_phase0_db(test_url)

    try:
        with TestClient(create_app(settings)) as client:
            token = client.post(
                "/api/v1/auth/login",
                json={"username": "owner_admin", "password": "OwnerPass#2026"},
            ).json()["access_token"]
            meta = _bootstrap_product_and_units(client, {"Authorization": f"Bearer {token}"})

        product_id = uuid.UUID(meta["product_id"])
        bag_id = uuid.UUID(meta["bag_id"])

        with transactional_session(session_factory) as db:
            batch_a = create_batch(
                db,
                ProductBatchCreateRequest(
                    product_id=product_id,
                    batch_number="CONC-A",
                    expiry_date=date(2028, 12, 31),
                    purchase_cost_per_base_unit=Decimal("5.0000"),
                ),
            )
            batch_b = create_batch(
                db,
                ProductBatchCreateRequest(
                    product_id=product_id,
                    batch_number="CONC-B",
                    expiry_date=date(2028, 12, 31),
                    purchase_cost_per_base_unit=Decimal("5.0000"),
                ),
            )
            batch_race = create_batch(
                db,
                ProductBatchCreateRequest(
                    product_id=product_id,
                    batch_number="CONC-RACE",
                    expiry_date=date(2028, 12, 31),
                    purchase_cost_per_base_unit=Decimal("5.0000"),
                ),
            )
            # Seed batch_race with 5 BAG (250 KG) and batch_b with 5 BAG (250 KG)
            apply_stock_movements(
                db,
                [
                    MovementInstruction(
                        location_id=default_loc.id,
                        product_id=product_id,
                        batch_id=batch_race.id,
                        stock_status="SELLABLE",
                        movement_type="OPENING_STOCK",
                        entered_unit_id=bag_id,
                        entered_quantity=Decimal("5"),
                        base_quantity_delta=Decimal("250.0000"),
                        reference_type="OPENING_STOCK",
                    ),
                    MovementInstruction(
                        location_id=default_loc.id,
                        product_id=product_id,
                        batch_id=batch_b.id,
                        stock_status="SELLABLE",
                        movement_type="OPENING_STOCK",
                        entered_unit_id=bag_id,
                        entered_quantity=Decimal("5"),
                        base_quantity_delta=Decimal("250.0000"),
                        reference_type="OPENING_STOCK",
                    ),
                ],
            )

        # 1. Initial-row creation race: 8 concurrent receipts on brand-new balance row
        init_barrier = threading.Barrier(8)

        def _receive_one_bag() -> None:
            init_barrier.wait(timeout=10)
            with transactional_session(session_factory) as db:
                apply_stock_movements(
                    db,
                    [
                        MovementInstruction(
                            location_id=default_loc.id,
                            product_id=product_id,
                            batch_id=batch_a.id,
                            stock_status="SELLABLE",
                            movement_type="PURCHASE_IN",
                            entered_unit_id=bag_id,
                            entered_quantity=Decimal("1"),
                            base_quantity_delta=Decimal("50.0000"),
                            reference_type="CONCURRENT_INIT_TEST",
                        )
                    ],
                )

        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(_receive_one_bag) for _ in range(8)]
            for fut in futures:
                fut.result()

        # 2. Last-5-bags oversell race: two concurrent SALE_OUT of 3 BAG each -> 1 ok, 1 conflict
        sell_barrier = threading.Barrier(2)

        def _attempt_sell_three_bags() -> str:
            sell_barrier.wait(timeout=10)
            try:
                with transactional_session(session_factory) as db:
                    apply_stock_movements(
                        db,
                        [
                            MovementInstruction(
                                location_id=default_loc.id,
                                product_id=product_id,
                                batch_id=batch_race.id,
                                stock_status="SELLABLE",
                                movement_type="SALE_OUT",
                                entered_unit_id=bag_id,
                                entered_quantity=Decimal("3"),
                                base_quantity_delta=Decimal("-150.0000"),
                                reference_type="RACE_SALE_TEST",
                            )
                        ],
                        as_of_date=date(2026, 6, 15),
                    )
                return "ok"
            except HTTPException as exc:
                assert exc.status_code == 409
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = sorted(
                fut.result() for fut in [pool.submit(_attempt_sell_three_bags) for _ in range(2)]
            )
        assert results == ["conflict", "ok"]

        # 3. Deadlock prevention: opposite instruction ordering (A then B vs B then A)
        dl_barrier = threading.Barrier(2)

        def _deduct_pair(first_batch: uuid.UUID, second_batch: uuid.UUID) -> None:
            dl_barrier.wait(timeout=10)
            with transactional_session(session_factory) as db:
                apply_stock_movements(
                    db,
                    [
                        MovementInstruction(
                            location_id=default_loc.id,
                            product_id=product_id,
                            batch_id=first_batch,
                            stock_status="SELLABLE",
                            movement_type="SALE_OUT",
                            entered_unit_id=bag_id,
                            entered_quantity=Decimal("1"),
                            base_quantity_delta=Decimal("-50.0000"),
                            reference_type="DEADLOCK_TEST",
                        ),
                        MovementInstruction(
                            location_id=default_loc.id,
                            product_id=product_id,
                            batch_id=second_batch,
                            stock_status="SELLABLE",
                            movement_type="SALE_OUT",
                            entered_unit_id=bag_id,
                            entered_quantity=Decimal("1"),
                            base_quantity_delta=Decimal("-50.0000"),
                            reference_type="DEADLOCK_TEST",
                        ),
                    ],
                    as_of_date=date(2026, 6, 15),
                )

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_deduct_pair, batch_a.id, batch_b.id)
            f2 = pool.submit(_deduct_pair, batch_b.id, batch_a.id)
            f1.result()
            f2.result()

        with transactional_session(session_factory) as db:
            report = verify_inventory_reconciliation(db)
            assert report.is_reconciled is True
            assert report.balance_mismatches == 0
            assert report.unbalanced_status_transfer_groups == 0
    finally:
        engine.dispose()


@pytest.mark.integration
def test_inventory_api_q4_expired_blocks_alerts_transfers_and_rbac() -> None:
    """Verify Q4 expired write-off vs sale block, expiry buckets, transfers, and RBAC."""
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
            create_user_account(
                db,
                UserCreateRequest(
                    username="counter_staff",
                    full_name="Billing Staff",
                    password="StaffPass#2026",
                    role_codes=["BILLING_STAFF"],
                ),
            )

        with TestClient(create_app(settings)) as client:
            owner_token = client.post(
                "/api/v1/auth/login",
                json={"username": "owner_admin", "password": "OwnerPass#2026"},
            ).json()["access_token"]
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
            staff_token = client.post(
                "/api/v1/auth/login",
                json={"username": "counter_staff", "password": "StaffPass#2026"},
            ).json()["access_token"]

            owner_headers = {"Authorization": f"Bearer {owner_token}"}
            manager_headers = {"Authorization": f"Bearer {manager_token}"}
            clerk_headers = {"Authorization": f"Bearer {clerk_token}"}
            ca_headers = {"Authorization": f"Bearer {ca_token}"}
            staff_headers = {"Authorization": f"Bearer {staff_token}"}

            meta = _bootstrap_product_and_units(client, owner_headers)
            product_id = meta["product_id"]
            bag_id = meta["bag_id"]

            # Create secondary GODOWN-1 location
            godown_resp = client.post(
                "/api/v1/locations",
                json={
                    "code": "GODOWN-1",
                    "name": "Main Fertilizer Godown",
                    "location_type": "GODOWN",
                    "is_default": False,
                },
                headers={**owner_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert godown_resp.status_code == 201
            godown_id = godown_resp.json()["id"]

            # RBAC: CA cannot write, BILLING_STAFF cannot create batches or adjust stock
            ca_write = client.post(
                "/api/v1/inventory/batches",
                json={
                    "product_id": product_id,
                    "batch_number": "CA-BLOCKED",
                    "expiry_date": "2027-01-01",
                },
                headers={**ca_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert ca_write.status_code == 403

            staff_write = client.post(
                "/api/v1/inventory/batches",
                json={
                    "product_id": product_id,
                    "batch_number": "STAFF-BLOCKED",
                    "expiry_date": "2027-01-01",
                },
                headers={**staff_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert staff_write.status_code == 403

            # GODOWN_CLERK cannot perform direct manual adjustments without inventory:adjust
            clerk_adjust = client.post(
                "/api/v1/inventory/adjustments",
                json={
                    "location_id": str(default_loc.id),
                    "product_id": product_id,
                    "batch_id": None,
                    "stock_status": "SELLABLE",
                    "adjustment_type": "PURCHASE_IN",
                    "unit_id": bag_id,
                    "quantity": "1",
                    "reason": "Unauthorized clerk adjust attempt",
                },
                headers={**clerk_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert clerk_adjust.status_code == 403

            # Create batches spanning EXPIRED, 30d, 60d, 90d, and >90d as of 2026-06-15
            batch_specs = [
                ("EXP-OLD", "2026-06-01"),
                ("EXP-30D", "2026-07-05"),
                ("EXP-60D", "2026-08-01"),
                ("EXP-90D", "2026-09-01"),
                ("FRESH-140D", "2026-11-01"),
            ]
            batch_ids: dict[str, str] = {}
            for code, exp_str in batch_specs:
                b_resp = client.post(
                    "/api/v1/inventory/batches",
                    json={
                        "product_id": product_id,
                        "batch_number": code,
                        "expiry_date": exp_str,
                        "purchase_cost_per_base_unit": "5.0000",
                    },
                    headers={**clerk_headers, "Idempotency-Key": str(uuid.uuid4())},
                )
                assert b_resp.status_code == 201
                batch_ids[code] = b_resp.json()["id"]

                adj_resp = client.post(
                    "/api/v1/inventory/adjustments",
                    json={
                        "location_id": str(default_loc.id),
                        "product_id": product_id,
                        "batch_id": batch_ids[code],
                        "stock_status": "SELLABLE",
                        "adjustment_type": "PURCHASE_IN",
                        "unit_id": bag_id,
                        "quantity": "10",
                        "reason": f"Opening receipt for {code}",
                    },
                    headers={**manager_headers, "Idempotency-Key": str(uuid.uuid4())},
                )
                assert adj_resp.status_code == 201

            # Check 90/60/30 near-expiry alerts (FRESH-140D excluded)
            alerts_resp = client.get(
                "/api/v1/inventory/alerts/near-expiry?as_of_date=2026-06-15&max_days=90",
                headers=ca_headers,
            )
            assert alerts_resp.status_code == 200
            bucket_by_batch = {
                row["batch_number"]: row["alert_bucket"] for row in alerts_resp.json()
            }
            assert bucket_by_batch == {
                "EXP-OLD": "EXPIRED",
                "EXP-30D": "EXPIRY_30",
                "EXP-60D": "EXPIRY_60",
                "EXP-90D": "EXPIRY_90",
            }

            # Move 2 BAG of EXP-OLD from SELLABLE -> EXPIRED and 1 BAG of EXP-30D -> QUARANTINE
            exp_transfer = client.post(
                "/api/v1/inventory/status-transfers",
                json={
                    "location_id": str(default_loc.id),
                    "product_id": product_id,
                    "batch_id": batch_ids["EXP-OLD"],
                    "from_status": "SELLABLE",
                    "to_status": "EXPIRED",
                    "unit_id": bag_id,
                    "quantity": "2",
                    "reason": "Expired stock segregated per Q4",
                },
                headers={**clerk_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert exp_transfer.status_code == 201
            assert len(exp_transfer.json()) == 2
            assert (
                exp_transfer.json()[0]["paired_movement_group_id"]
                == exp_transfer.json()[1]["paired_movement_group_id"]
            )

            quarantine_transfer = client.post(
                "/api/v1/inventory/status-transfers",
                json={
                    "location_id": str(default_loc.id),
                    "product_id": product_id,
                    "batch_id": batch_ids["EXP-30D"],
                    "from_status": "SELLABLE",
                    "to_status": "QUARANTINE",
                    "unit_id": bag_id,
                    "quantity": "1",
                    "reason": "Sample hold in quarantine",
                },
                headers={**clerk_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert quarantine_transfer.status_code == 201

            # Expired batch cannot be sold (Q4), and QUARANTINE cannot be sold
            with transactional_session(session_factory) as db:
                with pytest.raises(HTTPException) as q4_exc:
                    apply_stock_movements(
                        db,
                        [
                            MovementInstruction(
                                location_id=default_loc.id,
                                product_id=uuid.UUID(product_id),
                                batch_id=uuid.UUID(batch_ids["EXP-OLD"]),
                                stock_status="SELLABLE",
                                movement_type="SALE_OUT",
                                entered_unit_id=uuid.UUID(bag_id),
                                entered_quantity=Decimal("1"),
                                base_quantity_delta=Decimal("-50.0000"),
                                reference_type="TEST_SALE",
                            )
                        ],
                        as_of_date=date(2026, 6, 15),
                    )
                assert q4_exc.value.status_code == 422

                with pytest.raises(HTTPException) as quarantine_exc:
                    apply_stock_movements(
                        db,
                        [
                            MovementInstruction(
                                location_id=default_loc.id,
                                product_id=uuid.UUID(product_id),
                                batch_id=uuid.UUID(batch_ids["EXP-30D"]),
                                stock_status="QUARANTINE",
                                movement_type="SALE_OUT",
                                entered_unit_id=uuid.UUID(bag_id),
                                entered_quantity=Decimal("1"),
                                base_quantity_delta=Decimal("-50.0000"),
                                reference_type="TEST_SALE",
                            )
                        ],
                        as_of_date=date(2026, 6, 15),
                    )
                assert quarantine_exc.value.status_code == 422

            # EXPIRED_WRITE_OFF removes stock from EXPIRED status cleanly
            write_off = client.post(
                "/api/v1/inventory/adjustments",
                json={
                    "location_id": str(default_loc.id),
                    "product_id": product_id,
                    "batch_id": batch_ids["EXP-OLD"],
                    "stock_status": "EXPIRED",
                    "adjustment_type": "EXPIRED_WRITE_OFF",
                    "unit_id": bag_id,
                    "quantity": "2",
                    "reason": "Authorized Q4 expired disposal",
                },
                headers={**owner_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert write_off.status_code == 201

            # Inter-location dispatch + receive workflow (MAIN-SHOP -> GODOWN-1)
            transfer_create = client.post(
                "/api/v1/inventory/transfers",
                json={
                    "from_location_id": str(default_loc.id),
                    "to_location_id": godown_id,
                    "auto_receive": False,
                    "notes": "Shift 4 bags to Godown-1",
                    "items": [
                        {
                            "product_id": product_id,
                            "batch_id": batch_ids["FRESH-140D"],
                            "stock_status": "SELLABLE",
                            "unit_id": bag_id,
                            "quantity": "4",
                        }
                    ],
                },
                headers={**clerk_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert transfer_create.status_code == 201
            transfer_data = transfer_create.json()
            assert transfer_data["status"] == "DISPATCHED"
            transfer_id = transfer_data["id"]

            # Before receipt, GODOWN-1 has 0 balance for FRESH-140D
            godown_balances_pre = client.get(
                f"/api/v1/inventory/balances?location_id={godown_id}&product_id={product_id}",
                headers=ca_headers,
            ).json()
            assert godown_balances_pre == []

            # Receive transfer at destination
            receive_resp = client.post(
                f"/api/v1/inventory/transfers/{transfer_id}/receive",
                headers=clerk_headers,
            )
            assert receive_resp.status_code == 200
            assert receive_resp.json()["status"] == "RECEIVED"

            # Double-receive fails cleanly with 409
            double_receive = client.post(
                f"/api/v1/inventory/transfers/{transfer_id}/receive",
                headers=clerk_headers,
            )
            assert double_receive.status_code == 409

            godown_balances_post = client.get(
                f"/api/v1/inventory/balances?location_id={godown_id}&product_id={product_id}",
                headers=ca_headers,
            ).json()
            assert len(godown_balances_post) == 1
            assert Decimal(godown_balances_post[0]["quantity_on_hand"]) == Decimal("200.0000")

            # Two-level reconciliation must be 100% green
            recon_resp = client.get("/api/v1/inventory/reconciliation", headers=ca_headers)
            assert recon_resp.status_code == 200
            assert recon_resp.json() == {
                "is_reconciled": True,
                "balance_mismatches": 0,
                "unbalanced_status_transfer_groups": 0,
            }
    finally:
        engine.dispose()
