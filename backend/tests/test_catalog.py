"""Unit and PostgreSQL integration tests for catalog, unit conversions, and Q10 cost floor."""

import uuid
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.database import transactional_session
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.auth.schemas import UserCreateRequest
from app.modules.auth.service import create_user_account
from app.modules.catalog.models import ProductUnitPrice
from app.modules.catalog.service import convert_to_base_quantity
from tests.test_database import _get_reachable_test_db_url
from tests.test_settings_locations import _setup_clean_phase0_db


@pytest.mark.integration
def test_catalog_unit_conversion_q10_hard_block_and_rbac() -> None:
    """Verify exact Decimal conversions, Q10 cost-floor hard block, RBAC, and idempotency."""
    test_url = _get_reachable_test_db_url()
    settings, engine, session_factory, _biz, _loc, _fy = _setup_clean_phase0_db(test_url)

    try:
        with transactional_session(session_factory) as db:
            create_user_account(
                db,
                UserCreateRequest(
                    username="counter_staff",
                    full_name="Counter Staff",
                    password="StaffPass#2026",
                    role_codes=["BILLING_STAFF"],
                ),
            )

        with TestClient(create_app(settings)) as client:
            owner_token = client.post(
                "/api/v1/auth/login",
                json={"username": "owner_admin", "password": "OwnerPass#2026"},
            ).json()["access_token"]
            staff_token = client.post(
                "/api/v1/auth/login",
                json={"username": "counter_staff", "password": "StaffPass#2026"},
            ).json()["access_token"]

            owner_headers = {"Authorization": f"Bearer {owner_token}"}
            staff_headers = {"Authorization": f"Bearer {staff_token}"}

            # 1. Create Category, Brand, Units (KG fractional, BAG non-fractional)
            cat_resp = client.post(
                "/api/v1/catalog/categories",
                json={
                    "code": "FERT",
                    "name": "Fertilizers",
                    "default_track_batches": True,
                    "default_track_expiry": True,
                },
                headers={**owner_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert cat_resp.status_code == 201
            category_id = cat_resp.json()["id"]

            brand_resp = client.post(
                "/api/v1/catalog/brands",
                json={"code": "IFFCO", "name": "IFFCO"},
                headers={**owner_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert brand_resp.status_code == 201
            brand_id = brand_resp.json()["id"]

            kg_resp = client.post(
                "/api/v1/catalog/units",
                json={"code": "KG", "name": "Kilogram", "is_fractional_allowed": True},
                headers={**owner_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert kg_resp.status_code == 201
            kg_id = kg_resp.json()["id"]

            bag_resp = client.post(
                "/api/v1/catalog/units",
                json={"code": "BAG", "name": "50kg Bag", "is_fractional_allowed": False},
                headers={**owner_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert bag_resp.status_code == 201
            bag_id = bag_resp.json()["id"]

            # 2. expiry without batch tracking is rejected
            bad_prod = client.post(
                "/api/v1/catalog/products",
                json={
                    "sku": "BAD-1",
                    "name": "Bad Product",
                    "category_id": category_id,
                    "base_unit_id": kg_id,
                    "track_batches": False,
                    "track_expiry": True,
                },
                headers={**owner_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert bad_prod.status_code == 422

            # 3. Create Product idempotently
            prod_key = str(uuid.uuid4())
            prod_payload = {
                "sku": "urea-50",
                "barcode": "8901234567890",
                "name": "Neem Coated Urea",
                "category_id": category_id,
                "brand_id": brand_id,
                "base_unit_id": kg_id,
                "track_batches": True,
                "track_expiry": True,
                "near_expiry_alert_days": 90,
                "min_stock_alert_qty": "250.0000",
            }
            prod_resp = client.post(
                "/api/v1/catalog/products",
                json=prod_payload,
                headers={**owner_headers, "Idempotency-Key": prod_key},
            )
            assert prod_resp.status_code == 201
            product_id = prod_resp.json()["id"]
            assert prod_resp.json()["sku"] == "UREA-50"

            prod_replay = client.post(
                "/api/v1/catalog/products",
                json=prod_payload,
                headers={**owner_headers, "Idempotency-Key": prod_key},
            )
            assert prod_replay.status_code == 201
            assert prod_replay.json()["id"] == product_id

            # 4. Configure BAG -> KG conversion (1 BAG = 50.0000 KG)
            conv_resp = client.put(
                f"/api/v1/catalog/products/{product_id}/conversions",
                json={"from_unit_id": bag_id, "conversion_factor": "50.0000"},
                headers=owner_headers,
            )
            assert conv_resp.status_code == 200
            assert Decimal(conv_resp.json()["conversion_factor"]) == Decimal("50.0000")

            # 5. Q10 Hard Block: selling below cost floor is rejected at API & DB level
            below_cost = client.put(
                f"/api/v1/catalog/products/{product_id}/prices",
                json={
                    "unit_id": bag_id,
                    "mrp": "300.00",
                    "default_selling_price": "240.00",
                    "cost_floor_per_unit": "250.00",
                    "tax_inclusive_flag": True,
                },
                headers=owner_headers,
            )
            assert below_cost.status_code == 422

            valid_price = client.put(
                f"/api/v1/catalog/products/{product_id}/prices",
                json={
                    "unit_id": bag_id,
                    "mrp": "300.00",
                    "default_selling_price": "266.50",
                    "cost_floor_per_unit": "250.00",
                    "tax_inclusive_flag": True,
                },
                headers=owner_headers,
            )
            assert valid_price.status_code == 200

            # DB CHECK constraint also blocks selling below cost_floor_per_unit directly
            with pytest.raises(IntegrityError):
                with transactional_session(session_factory) as db:
                    db.add(
                        ProductUnitPrice(
                            product_id=uuid.UUID(product_id),
                            unit_id=uuid.UUID(kg_id),
                            default_selling_price=Decimal("4.90"),
                            cost_floor_per_unit=Decimal("5.00"),
                            tax_inclusive_flag=True,
                        )
                    )

            # 6. Exact Decimal unit conversions & fractional unit guard
            with transactional_session(session_factory) as db:
                assert convert_to_base_quantity(
                    db,
                    product_id=uuid.UUID(product_id),
                    unit_id=uuid.UUID(bag_id),
                    quantity=Decimal("2"),
                ) == Decimal("100.0000")

                assert convert_to_base_quantity(
                    db,
                    product_id=uuid.UUID(product_id),
                    unit_id=uuid.UUID(kg_id),
                    quantity=Decimal("1.25"),
                ) == Decimal("1.2500")

                with pytest.raises(HTTPException) as exc_info:
                    convert_to_base_quantity(
                        db,
                        product_id=uuid.UUID(product_id),
                        unit_id=uuid.UUID(bag_id),
                        quantity=Decimal("1.5"),
                    )
                assert exc_info.value.status_code == 422

            # 7. RBAC: Billing staff can read products, blocked (403) from creating
            staff_list = client.get(
                "/api/v1/catalog/products?search=Urea",
                headers=staff_headers,
            )
            assert staff_list.status_code == 200
            assert len(staff_list.json()) == 1

            staff_create = client.post(
                "/api/v1/catalog/brands",
                json={"code": "TEST", "name": "Blocked Brand"},
                headers={**staff_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert staff_create.status_code == 403

            # 8. Audit logs captured catalog mutations
            with transactional_session(session_factory) as db:
                actions = set(db.scalars(select(AuditLog.action)).all())
                assert {"CATEGORY_CREATED", "PRODUCT_CREATED", "PRODUCT_PRICE_SAVED"} <= actions
    finally:
        engine.dispose()
