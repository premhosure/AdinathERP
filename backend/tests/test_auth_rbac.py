"""Unit and PostgreSQL integration tests for auth, token rotation, RBAC, and idempotency."""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from alembic import command
from app.core.config import AppEnvironment, Settings
from app.core.database import create_db_engine, create_session_factory, transactional_session
from app.main import create_app
from app.modules.auth.models import IdempotencyKey, User
from app.modules.auth.schemas import UserCreateRequest
from app.modules.auth.security import (
    SlidingWindowRateLimiter,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.modules.auth.seed import seed_baseline_rbac
from app.modules.auth.service import create_user_account
from tests.test_database import _get_reachable_test_db_url

BACKEND_ROOT = Path(__file__).resolve().parent.parent
TEST_JWT_SECRET = "test-only-jwt-secret-key-at-least-32-characters-long"


def test_argon2id_hashing_and_verification() -> None:
    """Verify Argon2id hashing succeeds and rejects short/wrong passwords."""
    hashed = hash_password("StrongPass#2026")
    assert hashed.startswith("$argon2id$")
    assert verify_password("StrongPass#2026", hashed) is True
    assert verify_password("WrongPass", hashed) is False

    with pytest.raises(ValueError, match="between 8 and 128"):
        hash_password("short")


def test_jwt_access_token_roundtrip_and_tamper_rejection() -> None:
    """Verify JWT signing/decoding and rejection of tampered tokens."""
    settings = Settings(app_env=AppEnvironment.DEVELOPMENT, jwt_secret_key=TEST_JWT_SECRET)
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()

    token, expires_in = create_access_token(
        user_id=user_id,
        session_id=session_id,
        token_version=2,
        settings=settings,
    )
    assert expires_in == 900
    claims = decode_access_token(token, settings)
    assert claims["sub"] == str(user_id)
    assert claims["sid"] == str(session_id)
    assert claims["tv"] == 2

    tampered = f"{token[:-2]}xx"
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(tampered, settings)
    assert exc_info.value.status_code == 401


def test_staging_production_reject_default_jwt_and_insecure_cookie() -> None:
    """Ensure staging/production enforce explicit JWT secrets and Secure cookies."""
    with pytest.raises(ValueError, match="JWT_SECRET_KEY must be explicitly set"):
        Settings(
            app_env=AppEnvironment.PRODUCTION,
            cors_origins=["https://erp.example.com"],
            database_url="postgresql+psycopg://u:p@db.example.com:5432/postgres?sslmode=require",
        )

    with pytest.raises(ValueError, match="REFRESH_COOKIE_SECURE"):
        Settings(
            app_env=AppEnvironment.STAGING,
            cors_origins=["https://staging.example.com"],
            database_url="postgresql+psycopg://u:p@db.example.com:5432/postgres?sslmode=require",
            jwt_secret_key=TEST_JWT_SECRET,
            refresh_cookie_secure=False,
        )


def test_sliding_window_rate_limiter_blocks_after_limit() -> None:
    """Verify rate limiter returns 429 once max_attempts is exceeded."""
    limiter = SlidingWindowRateLimiter(window_seconds=60, max_attempts=2)
    limiter.check_and_record("ip:127.0.0.1")
    limiter.check_and_record("ip:127.0.0.1")
    with pytest.raises(HTTPException) as exc_info:
        limiter.check_and_record("ip:127.0.0.1")
    assert exc_info.value.status_code == 429


def _setup_clean_auth_db(test_url: str) -> tuple[Settings, object, object]:
    """Reset disposable test DB to Alembic head and seed baseline system roles/permissions."""
    alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", test_url)
    command.upgrade(alembic_cfg, "head")

    settings = Settings(
        app_env=AppEnvironment.DEVELOPMENT,
        cors_origins=["http://localhost:5173"],
        database_url=test_url,
        jwt_secret_key=TEST_JWT_SECRET,
        auth_max_failed_attempts=3,
        auth_lockout_minutes=15,
        auth_rate_limit_max_attempts=50,
    )
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)

    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE idempotency_keys, refresh_tokens, user_sessions, "
                "user_roles, role_permissions, users, permissions, roles CASCADE"
            )
        )

    with transactional_session(session_factory) as db:
        seed_baseline_rbac(db)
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
                username="billing_user",
                full_name="Counter Staff",
                password="StaffPass#2026",
                role_codes=["BILLING_STAFF"],
            ),
        )
        create_user_account(
            db,
            UserCreateRequest(
                username="ca_auditor",
                full_name="Chartered Accountant",
                password="CaPass#2026",
                role_codes=["CA"],
                ca_financial_year_scope="2026-27",
            ),
        )

    return settings, engine, session_factory


@pytest.mark.integration
def test_auth_login_refresh_reuse_detection_and_revocation() -> None:
    """Verify login, HttpOnly refresh rotation, reuse detection, logout, and revoke-all."""
    test_url = _get_reachable_test_db_url()
    settings, engine, _session_factory = _setup_clean_auth_db(test_url)

    try:
        with TestClient(create_app(settings)) as client:
            # 1. Unauthenticated access returns 401
            assert client.get("/api/v1/auth/me").status_code == 401

            # 2. Login issues access JWT + HttpOnly refresh cookie
            login_resp = client.post(
                "/api/v1/auth/login",
                json={"username": "owner_admin", "password": "OwnerPass#2026"},
            )
            assert login_resp.status_code == 200
            token_1 = login_resp.json()["access_token"]
            cookie_1 = login_resp.cookies.get(settings.refresh_cookie_name)
            assert cookie_1

            # 3. Access protected endpoint
            me_resp = client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token_1}"},
            )
            assert me_resp.status_code == 200
            assert "OWNER" in me_resp.json()["roles"]

            # 4. Refresh rotates cookie (cookie_1 -> cookie_2)
            client.cookies.set(settings.refresh_cookie_name, cookie_1)
            refresh_resp = client.post("/api/v1/auth/refresh")
            assert refresh_resp.status_code == 200
            cookie_2 = refresh_resp.cookies.get(settings.refresh_cookie_name)
            assert cookie_2 and cookie_2 != cookie_1

            # 5. Reusing stale cookie_1 triggers reuse detection and revokes whole family
            client.cookies.set(settings.refresh_cookie_name, cookie_1)
            reuse_resp = client.post("/api/v1/auth/refresh")
            assert reuse_resp.status_code == 401

            # Subsequent attempt with cookie_2 now also fails because the session was revoked
            client.cookies.set(settings.refresh_cookie_name, cookie_2)
            post_revoke_refresh = client.post("/api/v1/auth/refresh")
            assert post_revoke_refresh.status_code == 401

            # Existing access token tied to that revoked session also fails immediately
            assert (
                client.get(
                    "/api/v1/auth/me",
                    headers={"Authorization": f"Bearer {token_1}"},
                ).status_code
                == 401
            )

            # 6. Re-login and verify /auth/revoke-all immediately invalidates access JWT
            login_2 = client.post(
                "/api/v1/auth/login",
                json={"username": "owner_admin", "password": "OwnerPass#2026"},
            )
            assert login_2.status_code == 200
            token_2 = login_2.json()["access_token"]

            revoke_resp = client.post(
                "/api/v1/auth/revoke-all",
                json={"reason": "lost_tablet_test"},
                headers={"Authorization": f"Bearer {token_2}"},
            )
            assert revoke_resp.status_code == 200
            assert revoke_resp.json()["revoked_sessions_count"] == 1

            assert (
                client.get(
                    "/api/v1/auth/me",
                    headers={"Authorization": f"Bearer {token_2}"},
                ).status_code
                == 401
            )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_rbac_enforcement_and_lockout() -> None:
    """Verify RBAC 401/403 enforcement, CA read-only scoping, and brute-force lockout."""
    test_url = _get_reachable_test_db_url()
    settings, engine, _session_factory = _setup_clean_auth_db(test_url)

    try:
        with TestClient(create_app(settings)) as client:
            staff_login = client.post(
                "/api/v1/auth/login",
                json={"username": "billing_user", "password": "StaffPass#2026"},
            )
            staff_token = staff_login.json()["access_token"]

            ca_login = client.post(
                "/api/v1/auth/login",
                json={"username": "ca_auditor", "password": "CaPass#2026"},
            )
            assert ca_login.status_code == 200
            ca_data = ca_login.json()
            assert ca_data["user"]["is_read_only"] is True
            assert ca_data["user"]["ca_financial_year_scopes"] == ["2026-27"]
            ca_token = ca_data["access_token"]

            # Billing staff & CA are blocked (403) from admin RBAC routes
            assert (
                client.get(
                    "/api/v1/rbac/roles",
                    headers={"Authorization": f"Bearer {staff_token}"},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    "/api/v1/rbac/users",
                    json={
                        "username": "x_user",
                        "full_name": "Blocked User",
                        "password": "Password123",
                        "role_codes": ["BILLING_STAFF"],
                    },
                    headers={
                        "Authorization": f"Bearer {ca_token}",
                        "Idempotency-Key": "ca-blocked-1",
                    },
                ).status_code
                == 403
            )

            # Owner can list roles
            owner_login = client.post(
                "/api/v1/auth/login",
                json={"username": "owner_admin", "password": "OwnerPass#2026"},
            )
            owner_token = owner_login.json()["access_token"]
            roles_resp = client.get(
                "/api/v1/rbac/roles",
                headers={"Authorization": f"Bearer {owner_token}"},
            )
            assert roles_resp.status_code == 200
            assert {r["code"] for r in roles_resp.json()} == {
                "OWNER",
                "SHOP_MANAGER",
                "BILLING_STAFF",
                "GODOWN_CLERK",
                "CA",
            }

            # 3 wrong attempts lock billing_user (auth_max_failed_attempts=3)
            for _ in range(3):
                bad = client.post(
                    "/api/v1/auth/login",
                    json={"username": "billing_user", "password": "WrongPassword"},
                )
                assert bad.status_code == 401

            locked = client.post(
                "/api/v1/auth/login",
                json={"username": "billing_user", "password": "StaffPass#2026"},
            )
            assert locked.status_code == 429
    finally:
        engine.dispose()


@pytest.mark.integration
def test_idempotency_key_persistence_replay_conflict_and_rollback() -> None:
    """Verify idempotency replay, payload mismatch conflict, expiry, and error rollback."""
    test_url = _get_reachable_test_db_url()
    settings, engine, session_factory = _setup_clean_auth_db(test_url)

    try:
        with TestClient(create_app(settings)) as client:
            owner_token = client.post(
                "/api/v1/auth/login",
                json={"username": "owner_admin", "password": "OwnerPass#2026"},
            ).json()["access_token"]
            auth_headers = {"Authorization": f"Bearer {owner_token}"}

            payload = {
                "username": "godown_1",
                "full_name": "Godown Clerk One",
                "password": "ClerkPass#2026",
                "role_codes": ["GODOWN_CLERK"],
            }

            # 1. First request executes and persists idempotency record
            resp_1 = client.post(
                "/api/v1/rbac/users",
                json=payload,
                headers={**auth_headers, "Idempotency-Key": "create-clerk-1"},
            )
            assert resp_1.status_code == 201
            created_id = resp_1.json()["id"]

            # 2. Identical retry replays cached 201 without duplicate insert
            resp_2 = client.post(
                "/api/v1/rbac/users",
                json=payload,
                headers={**auth_headers, "Idempotency-Key": "create-clerk-1"},
            )
            assert resp_2.status_code == 201
            assert resp_2.json()["id"] == created_id

            # 3. Same key + different payload is rejected with 409 Conflict
            conflict_resp = client.post(
                "/api/v1/rbac/users",
                json={**payload, "full_name": "Different Name"},
                headers={**auth_headers, "Idempotency-Key": "create-clerk-1"},
            )
            assert conflict_resp.status_code == 409

            # 4. Failed mutation rolls back idempotency_keys so retry with corrected input works
            failed_resp = client.post(
                "/api/v1/rbac/users",
                json={**payload, "username": "godown_2", "role_codes": ["NO_SUCH_ROLE"]},
                headers={**auth_headers, "Idempotency-Key": "create-clerk-2"},
            )
            assert failed_resp.status_code == 422

            with transactional_session(session_factory) as db:
                phantom = db.scalar(
                    select(IdempotencyKey).where(IdempotencyKey.idempotency_key == "create-clerk-2")
                )
                assert phantom is None

            retry_fixed = client.post(
                "/api/v1/rbac/users",
                json={**payload, "username": "godown_2"},
                headers={**auth_headers, "Idempotency-Key": "create-clerk-2"},
            )
            assert retry_fixed.status_code == 201

            # 5. Stale X-Request-Timestamp outside retention window is rejected
            stale_ts = (datetime.now(UTC) - timedelta(days=30)).isoformat()
            stale_resp = client.post(
                "/api/v1/rbac/users",
                json={**payload, "username": "godown_3"},
                headers={
                    **auth_headers,
                    "Idempotency-Key": "create-clerk-3",
                    "X-Request-Timestamp": stale_ts,
                },
            )
            assert stale_resp.status_code == 422

            # 6. Expired key in DB cannot be replayed
            with transactional_session(session_factory) as db:
                key_row = db.scalar(
                    select(IdempotencyKey).where(IdempotencyKey.idempotency_key == "create-clerk-1")
                )
                assert key_row is not None
                key_row.expires_at = datetime.now(UTC) - timedelta(minutes=1)

            expired_replay = client.post(
                "/api/v1/rbac/users",
                json=payload,
                headers={**auth_headers, "Idempotency-Key": "create-clerk-1"},
            )
            assert expired_replay.status_code == 409

            # Confirm exactly 1 godown_1 user exists
            with transactional_session(session_factory) as db:
                count = db.scalars(select(User).where(User.username == "godown_1")).all()
                assert len(count) == 1
    finally:
        engine.dispose()
