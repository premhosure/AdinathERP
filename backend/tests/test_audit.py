"""Unit and PostgreSQL integration tests for immutable audit_logs and redaction."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.database import transactional_session
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.audit.sanitizer import REDACTED_VALUE, redact_sensitive_data, sanitize_text
from app.modules.audit.service import record_audit_event
from tests.test_database import _get_reachable_test_db_url
from tests.test_settings_locations import _setup_clean_phase0_db


def test_sanitizer_redacts_nested_secrets_and_tokens() -> None:
    """Verify sanitizer strips passwords, hashes, JWTs, cookies, API keys, and DSNs."""
    payload = {
        "username": "owner_admin",
        "password": "PlainPassword123",
        "password_hash": "$argon2id$v=19$...",
        "access_token": "eyJhbGciOiJIUzI1NiJ9.payload123456.sig123456",
        "refresh_token": "raw-refresh-token",
        "nested": {
            "session_id": str(uuid.uuid4()),
            "api_key": "sk_live_secret_123",
            "otp": "482910",
            "database_url": "postgresql+psycopg://erp_app:TopSecret@db.host:5432/postgres",
            "idempotency_key": "idem-keep-me",
            "token_version": 2,
        },
        "items": [{"pin": "9999", "note": "safe text"}],
    }

    cleaned = redact_sensitive_data(payload)

    assert cleaned["username"] == "owner_admin"
    assert cleaned["password"] == REDACTED_VALUE
    assert cleaned["password_hash"] == REDACTED_VALUE
    assert cleaned["access_token"] == REDACTED_VALUE
    assert cleaned["refresh_token"] == REDACTED_VALUE
    assert cleaned["nested"]["session_id"] == REDACTED_VALUE
    assert cleaned["nested"]["api_key"] == REDACTED_VALUE
    assert cleaned["nested"]["otp"] == REDACTED_VALUE
    assert cleaned["nested"]["database_url"] == REDACTED_VALUE
    assert cleaned["nested"]["idempotency_key"] == "idem-keep-me"
    assert cleaned["nested"]["token_version"] == 2
    assert cleaned["items"][0]["pin"] == REDACTED_VALUE
    assert cleaned["items"][0]["note"] == "safe text"


def test_sanitize_text_strips_inline_tokens_and_dsn_credentials() -> None:
    """Verify free-text sanitizer redacts Bearer tokens, raw JWTs, and DB DSNs."""
    raw = (
        "Failed auth Bearer secret.tok.123 using "
        "postgresql+psycopg://erp_app:MyPass@db.example.com:5432/erp and "
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.abcdefghijkl.mnopqrstuvwx"
    )
    cleaned = sanitize_text(raw)
    assert cleaned is not None
    assert "secret.tok.123" not in cleaned
    assert "MyPass" not in cleaned
    assert "abcdefghijkl" not in cleaned
    assert REDACTED_VALUE in cleaned


@pytest.mark.integration
def test_audit_logs_immutable_via_db_role_and_triggers() -> None:
    """Prove PostgreSQL role permissions and triggers block UPDATE/DELETE/TRUNCATE."""
    test_url = _get_reachable_test_db_url()
    _settings, engine, session_factory, _biz, _loc, _fy = _setup_clean_phase0_db(test_url)

    try:
        # 1. Insert sanitized audit entry
        with transactional_session(session_factory) as db:
            entry = record_audit_event(
                db,
                action="AUDIT_TEST_EVENT",
                entity_type="test_entity",
                entity_id="ent-1",
                reason="Check password=SecretValue123 redaction",
                after_state={"username": "staff", "password": "SecretValue123"},
            )
            entry_id = entry.id

        with transactional_session(session_factory) as db:
            persisted = db.scalar(select(AuditLog).where(AuditLog.id == entry_id))
            assert persisted is not None
            assert persisted.after_state == {
                "username": "staff",
                "password": REDACTED_VALUE,
            }
            assert "SecretValue123" not in (persisted.reason or "")

        # 2. Ordinary runtime role (erp_app_role) can SELECT & INSERT, never UPDATE/DELETE/TRUNCATE
        with engine.begin() as conn:
            conn.execute(text("SET LOCAL ROLE erp_app_role"))
            row_count = conn.execute(text("SELECT count(*) FROM audit_logs")).scalar_one()
            assert row_count >= 1
            conn.execute(
                text(
                    "INSERT INTO audit_logs "
                    "(id, action, entity_type, created_at) "
                    "VALUES (:id, 'ROLE_INSERT_OK', 'test_entity', now())"
                ),
                {"id": uuid.uuid4()},
            )

        for forbidden_sql in (
            "UPDATE audit_logs SET action = 'TAMPERED'",
            "DELETE FROM audit_logs",
            "TRUNCATE TABLE audit_logs",
        ):
            with pytest.raises(DBAPIError):
                with engine.begin() as conn:
                    conn.execute(text("SET LOCAL ROLE erp_app_role"))
                    conn.execute(text(forbidden_sql))

        # 3. Defensive triggers also block UPDATE/DELETE/TRUNCATE even for table owner
        for owner_sql in (
            "UPDATE audit_logs SET action = 'TAMPERED'",
            "DELETE FROM audit_logs",
            "TRUNCATE TABLE audit_logs",
        ):
            with pytest.raises(DBAPIError, match="append-only"):
                with engine.begin() as conn:
                    conn.execute(text(owner_sql))
    finally:
        engine.dispose()


@pytest.mark.integration
def test_audit_api_captures_events_and_restricts_read_access() -> None:
    """Verify Phase 0 events emit audit_logs and /audit/logs is restricted to audit:read."""
    test_url = _get_reachable_test_db_url()
    settings, engine, _session_factory, _biz, _loc, _fy = _setup_clean_phase0_db(test_url)

    try:
        with TestClient(create_app(settings)) as client:
            # Failed login is audited without leaking password
            bad_login = client.post(
                "/api/v1/auth/login",
                json={"username": "owner_admin", "password": "WrongPassword99"},
            )
            assert bad_login.status_code == 401

            owner_token = client.post(
                "/api/v1/auth/login",
                json={"username": "owner_admin", "password": "OwnerPass#2026"},
            ).json()["access_token"]
            manager_token = client.post(
                "/api/v1/auth/login",
                json={"username": "manager_user", "password": "ManagerPass#2026"},
            ).json()["access_token"]

            # Create location triggers LOCATION_CREATED audit entry
            loc_resp = client.post(
                "/api/v1/locations",
                json={"code": "GODOWN-A", "name": "Godown A", "location_type": "GODOWN"},
                headers={
                    "Authorization": f"Bearer {owner_token}",
                    "Idempotency-Key": str(uuid.uuid4()),
                },
            )
            assert loc_resp.status_code == 201

            # Non-owner (SHOP_MANAGER) receives 403 on /api/v1/audit/logs
            assert (
                client.get(
                    "/api/v1/audit/logs",
                    headers={"Authorization": f"Bearer {manager_token}"},
                ).status_code
                == 403
            )

            # Owner can query audit logs and zero secrets appear
            logs_resp = client.get(
                "/api/v1/audit/logs",
                headers={"Authorization": f"Bearer {owner_token}"},
            )
            assert logs_resp.status_code == 200
            actions = {item["action"] for item in logs_resp.json()}
            assert {"AUTH_LOGIN_FAILED", "AUTH_LOGIN_SUCCESS", "LOCATION_CREATED"} <= actions
            assert "WrongPassword99" not in logs_resp.text
            assert "OwnerPass#2026" not in logs_resp.text

            # Zero mutation endpoints exist for audit_logs
            assert (
                client.delete(
                    "/api/v1/audit/logs",
                    headers={"Authorization": f"Bearer {owner_token}"},
                ).status_code
                == 405
            )
    finally:
        engine.dispose()
