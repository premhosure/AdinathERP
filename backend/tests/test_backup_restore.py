"""Unit and live PostgreSQL integration tests for encrypted backup and restore drills."""

import json
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.ops.backup import (
    LocalBackupStorage,
    create_and_upload_backup,
    decrypt_backup_bytes,
    encrypt_backup_bytes,
    generate_backup_key,
    parse_postgres_url,
    run_restore_drill,
)
from tests.test_database import _get_reachable_test_db_url
from tests.test_settings_locations import _setup_clean_phase0_db


def test_aes256_gcm_backup_encryption_and_tamper_detection() -> None:
    """Verify AES-256-GCM round-trip, wrong-key failure, and AAD/ciphertext integrity."""
    key_1 = generate_backup_key()
    key_2 = generate_backup_key()
    payload = b"PGDMP-synthetic-custom-dump-payload"

    encrypted = encrypt_backup_bytes(payload, encoded_key=key_1, aad=b"staging-1")
    assert payload not in encrypted
    assert decrypt_backup_bytes(encrypted, encoded_key=key_1, aad=b"staging-1") == payload

    with pytest.raises(InvalidTag):
        decrypt_backup_bytes(encrypted, encoded_key=key_2, aad=b"staging-1")

    with pytest.raises(InvalidTag):
        decrypt_backup_bytes(encrypted, encoded_key=key_1, aad=b"wrong-aad")

    corrupted = encrypted[:-1] + bytes([encrypted[-1] ^ 0xFF])
    with pytest.raises(InvalidTag):
        decrypt_backup_bytes(corrupted, encoded_key=key_1, aad=b"staging-1")


def test_restore_drill_blocks_production_and_checksum_mismatch(tmp_path: Path) -> None:
    """Verify restore drill refuses production target and aborts on SHA-256 mismatch."""
    key = generate_backup_key()
    storage = LocalBackupStorage(tmp_path)
    encrypted = encrypt_backup_bytes(b"dummy-dump", encoded_key=key, aad=b"b1")
    storage.put_bytes("backups/b1.dump.enc", encrypted)
    storage.put_bytes(
        "backups/b1.manifest.json",
        json.dumps(
            {
                "backup_id": "b1",
                "alembic_revision": "0004_audit_logs",
                "artifact_key": "backups/b1.dump.enc",
                "plaintext_sha256": "0" * 64,
                "encrypted_sha256": "f" * 64,
            }
        ).encode("utf-8"),
    )

    with pytest.raises(ValueError, match="production"):
        run_restore_drill(
            manifest_key="backups/b1.manifest.json",
            target_database_url="postgresql+psycopg://u:p@db:5432/prod?sslmode=require",
            target_environment="production",
            encryption_key=key,
            storage=storage,
        )

    with pytest.raises(RuntimeError, match="SHA-256 checksum mismatch"):
        run_restore_drill(
            manifest_key="backups/b1.manifest.json",
            target_database_url="postgresql+psycopg://u:p@db:5432/staging?sslmode=require",
            target_environment="staging",
            encryption_key=key,
            storage=storage,
        )


def test_parse_postgres_url_handles_psycopg_scheme_and_sslmode() -> None:
    """Verify PostgreSQL URL parsing extracts host, port, credentials, DB, and sslmode."""
    parsed = parse_postgres_url(
        "postgresql+psycopg://erp_app:p%40ss@db.example.com:6543/postgres?sslmode=require"
    )
    assert parsed.host == "db.example.com"
    assert parsed.port == 6543
    assert parsed.user == "erp_app"
    assert parsed.password == "p@ss"
    assert parsed.database == "postgres"
    assert parsed.sslmode == "require"


@pytest.mark.integration
def test_phase0_backup_and_restore_drill_on_postgres(tmp_path: Path) -> None:
    """Execute end-to-end encrypted pg_dump -> checksum -> decrypt -> pg_restore -> verify."""
    source_url = _get_reachable_test_db_url()
    _settings, engine, _session_factory, _biz, _loc, _fy = _setup_clean_phase0_db(source_url)

    parsed_src = parse_postgres_url(source_url)
    restore_db_name = "adinath_erp_restore_drill"
    base_admin_url = source_url.rsplit("/", 1)[0] + "/postgres"
    restore_url = source_url.rsplit("/", 1)[0] + f"/{restore_db_name}"

    admin_engine = create_engine(base_admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            conn.execute(text("DROP DATABASE IF EXISTS adinath_erp_restore_drill"))
            conn.execute(
                text(f"CREATE DATABASE adinath_erp_restore_drill OWNER {parsed_src.user}")  # noqa: S608
            )

        key = generate_backup_key()
        storage = LocalBackupStorage(tmp_path / "offsite_bucket")

        manifest = create_and_upload_backup(
            source_database_url=source_url,
            environment="staging-drill",
            encryption_key=key,
            storage=storage,
            prefix="phase0-drills",
        )
        assert manifest.alembic_revision.startswith("000")
        assert manifest.encrypted_size_bytes > 0

        report = run_restore_drill(
            manifest_key=manifest.manifest_key,
            target_database_url=restore_url,
            target_environment="staging",
            encryption_key=key,
            storage=storage,
        )

        assert report.alembic_revision == manifest.alembic_revision
        assert report.audit_triggers_verified is True
        assert report.table_row_counts["roles"] == 5
        assert report.table_row_counts["users"] == 2
        assert report.table_row_counts["locations"] == 1
        assert report.table_row_counts["financial_years"] == 1
        assert report.table_row_counts["audit_logs"] >= 1

        # Confirm restored database triggers still enforce audit_logs immutability
        restored_engine = create_engine(restore_url)
        try:
            with pytest.raises(DBAPIError, match="append-only"):
                with restored_engine.begin() as conn:
                    conn.execute(text("DELETE FROM audit_logs"))
        finally:
            restored_engine.dispose()
    finally:
        engine.dispose()
        with admin_engine.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db_name AND pid <> pg_backend_pid()"
                ),
                {"db_name": restore_db_name},
            )
            conn.execute(text("DROP DATABASE IF EXISTS adinath_erp_restore_drill"))
        admin_engine.dispose()
