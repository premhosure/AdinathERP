"""PostgreSQL integration and concurrency tests for settings, locations, FYs, and sequences."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.core.config import AppEnvironment, Settings
from app.core.database import create_db_engine, create_session_factory, transactional_session
from app.main import create_app
from app.modules.auth.schemas import UserCreateRequest
from app.modules.auth.seed import seed_baseline_rbac
from app.modules.auth.service import create_user_account
from app.modules.locations.models import Location
from app.modules.settings.models import Business, DocumentSequence, FinancialYear
from app.modules.settings.service import (
    allocate_next_document_number,
    ensure_default_business_setup,
)
from tests.test_database import _get_reachable_test_db_url

BACKEND_ROOT = Path(__file__).resolve().parent.parent
TEST_JWT_SECRET = "test-only-jwt-secret-key-at-least-32-characters-long"


def _setup_clean_phase0_db(
    test_url: str,
) -> tuple[Settings, object, object, Business, Location, FinancialYear]:
    """Reset disposable DB to Alembic head and seed RBAC, owner/CA users, and default setup."""
    alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", test_url)
    command.upgrade(alembic_cfg, "head")

    settings = Settings(
        app_env=AppEnvironment.DEVELOPMENT,
        cors_origins=["http://localhost:5173"],
        database_url=test_url,
        jwt_secret_key=TEST_JWT_SECRET,
        auth_rate_limit_max_attempts=100,
    )
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)

    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE document_sequences, financial_years, locations, businesses, "
                "idempotency_keys, refresh_tokens, user_sessions, user_roles, "
                "role_permissions, users, permissions, roles CASCADE"
            )
        )

    with transactional_session(session_factory) as db:
        seed_baseline_rbac(db)
        business, default_loc, active_fy = ensure_default_business_setup(db)
        create_user_account(
            db,
            UserCreateRequest(
                username="owner_admin",
                full_name="Adinath Owner",
                password="OwnerPass#2026",
                role_codes=["OWNER"],
            ),
        )
        create_user_account(
            db,
            UserCreateRequest(
                username="manager_user",
                full_name="Shop Manager",
                password="ManagerPass#2026",
                role_codes=["SHOP_MANAGER"],
            ),
        )

    return settings, engine, session_factory, business, default_loc, active_fy


@pytest.mark.integration
def test_locations_fy_and_sequences_db_constraints() -> None:
    """Verify PostgreSQL partial unique indexes, NULLS NOT DISTINCT, and closed FY guards."""
    test_url = _get_reachable_test_db_url()
    _settings, engine, session_factory, business, _default_loc, active_fy = _setup_clean_phase0_db(
        test_url
    )

    try:
        # 1. Partial unique index prevents two default locations for the same business
        with pytest.raises(IntegrityError):
            with transactional_session(session_factory) as db:
                db.add(
                    Location(
                        business_id=business.id,
                        code="SECOND-DEFAULT",
                        name="Invalid Second Default",
                        location_type="GODOWN",
                        is_default=True,
                        is_active=True,
                    )
                )

        # 2. Partial unique index prevents two active financial years
        with pytest.raises(IntegrityError):
            with transactional_session(session_factory) as db:
                db.add(
                    FinancialYear(
                        business_id=business.id,
                        code="2027-28",
                        start_date=date(2027, 4, 1),
                        end_date=date(2028, 3, 31),
                        is_active=True,
                        is_closed=False,
                    )
                )

        # 3. UNIQUE NULLS NOT DISTINCT prevents duplicate business-wide (location_id=None) sequences
        with transactional_session(session_factory) as db:
            db.add(
                DocumentSequence(
                    business_id=business.id,
                    financial_year_id=active_fy.id,
                    location_id=None,
                    document_type="SALES_INVOICE",
                    prefix="AAS/26-27/",
                    current_number=0,
                    padding_length=4,
                )
            )

        with pytest.raises(IntegrityError):
            with transactional_session(session_factory) as db:
                db.add(
                    DocumentSequence(
                        business_id=business.id,
                        financial_year_id=active_fy.id,
                        location_id=None,
                        document_type="SALES_INVOICE",
                        prefix="DUP/26-27/",
                        current_number=0,
                        padding_length=4,
                    )
                )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_document_sequence_concurrency_produces_unique_gapless_numbers() -> None:
    """Prove parallel PostgreSQL transactions allocate strictly unique sequential numbers."""
    test_url = _get_reachable_test_db_url()
    _settings, engine, session_factory, business, default_loc, active_fy = _setup_clean_phase0_db(
        test_url
    )

    try:
        with transactional_session(session_factory) as db:
            # Business-wide sequence (location_id=None)
            db.add(
                DocumentSequence(
                    business_id=business.id,
                    financial_year_id=active_fy.id,
                    location_id=None,
                    document_type="SALES_INVOICE",
                    prefix="AAS/26-27/",
                    current_number=0,
                    padding_length=4,
                )
            )
            # Per-location sequence for the same document_type (independent counter)
            db.add(
                DocumentSequence(
                    business_id=business.id,
                    financial_year_id=active_fy.id,
                    location_id=default_loc.id,
                    document_type="SALES_INVOICE",
                    prefix="MAIN/26-27/",
                    current_number=0,
                    padding_length=4,
                )
            )

        def allocate_business_wide(_idx: int) -> tuple[int, str]:
            with transactional_session(session_factory) as db:
                return allocate_next_document_number(
                    db,
                    business_id=business.id,
                    financial_year_id=active_fy.id,
                    document_type="SALES_INVOICE",
                    location_id=None,
                )

        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(allocate_business_wide, range(10)))

        numbers = sorted(num for num, _formatted in results)
        formatted = sorted(fmt for _num, fmt in results)
        assert numbers == list(range(1, 11))
        assert formatted == [f"AAS/26-27/{i:04d}" for i in range(1, 11)]

        # Location-scoped sequence stays independent and starts at 1
        with transactional_session(session_factory) as db:
            loc_num, loc_fmt = allocate_next_document_number(
                db,
                business_id=business.id,
                financial_year_id=active_fy.id,
                document_type="SALES_INVOICE",
                location_id=default_loc.id,
            )
        assert loc_num == 1
        assert loc_fmt == "MAIN/26-27/0001"
    finally:
        engine.dispose()


@pytest.mark.integration
def test_settings_and_locations_api_endpoints() -> None:
    """Verify HTTP CRUD, RBAC permissions, idempotency, and closed FY lock."""
    test_url = _get_reachable_test_db_url()
    settings, engine, session_factory, business, _default_loc, active_fy = _setup_clean_phase0_db(
        test_url
    )

    try:
        with TestClient(create_app(settings)) as client:
            owner_token = client.post(
                "/api/v1/auth/login",
                json={"username": "owner_admin", "password": "OwnerPass#2026"},
            ).json()["access_token"]
            manager_token = client.post(
                "/api/v1/auth/login",
                json={"username": "manager_user", "password": "ManagerPass#2026"},
            ).json()["access_token"]

            owner_headers = {"Authorization": f"Bearer {owner_token}"}
            manager_headers = {"Authorization": f"Bearer {manager_token}"}

            # Manager has settings:read, not settings:write
            assert client.get("/api/v1/locations", headers=manager_headers).status_code == 200
            assert (
                client.post(
                    "/api/v1/locations",
                    json={"code": "G-1", "name": "Blocked Godown", "location_type": "GODOWN"},
                    headers={**manager_headers, "Idempotency-Key": str(uuid.uuid4())},
                ).status_code
                == 403
            )

            # Owner creates second location idempotently and promotes it to default
            loc_key = str(uuid.uuid4())
            loc_resp = client.post(
                "/api/v1/locations",
                json={
                    "code": "godown-1",
                    "name": "North Fertilizer Godown",
                    "location_type": "GODOWN",
                    "is_default": True,
                },
                headers={**owner_headers, "Idempotency-Key": loc_key},
            )
            assert loc_resp.status_code == 201
            new_loc_id = loc_resp.json()["id"]
            assert loc_resp.json()["code"] == "GODOWN-1"
            assert loc_resp.json()["is_default"] is True

            # Idempotent replay returns same location ID
            loc_replay = client.post(
                "/api/v1/locations",
                json={
                    "code": "godown-1",
                    "name": "North Fertilizer Godown",
                    "location_type": "GODOWN",
                    "is_default": True,
                },
                headers={**owner_headers, "Idempotency-Key": loc_key},
            )
            assert loc_replay.status_code == 201
            assert loc_replay.json()["id"] == new_loc_id

            # Only one default location exists
            all_locs = client.get("/api/v1/locations", headers=owner_headers).json()
            assert sum(1 for item in all_locs if item["is_default"]) == 1

            # Create sequence, then close FY and confirm numbering is blocked
            seq_resp = client.post(
                "/api/v1/settings/sequences",
                json={
                    "financial_year_id": str(active_fy.id),
                    "document_type": "SALES_INVOICE",
                    "prefix": "AAS/26-27/",
                },
                headers={**owner_headers, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert seq_resp.status_code == 201

            close_resp = client.post(
                f"/api/v1/settings/financial-years/{active_fy.id}/close",
                headers=owner_headers,
            )
            assert close_resp.status_code == 200
            assert close_resp.json()["is_closed"] is True
            assert close_resp.json()["is_active"] is False

            with pytest.raises(HTTPException) as exc_info:
                with transactional_session(session_factory) as db:
                    allocate_next_document_number(
                        db,
                        business_id=business.id,
                        financial_year_id=active_fy.id,
                        document_type="SALES_INVOICE",
                    )
            assert exc_info.value.status_code == 409
    finally:
        engine.dispose()
