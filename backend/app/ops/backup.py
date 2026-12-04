"""Encrypted pg_dump backup, S3/local off-site storage, and Staging restore verifier."""

import base64
import hashlib
import json
import os
import shutil
import subprocess  # noqa: S404
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs, unquote, urlparse

import boto3
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import create_engine, text

from app.core.config import Settings

MAGIC_HEADER = b"ADINATH1"
NONCE_SIZE = 12
EXPECTED_ALEMBIC_HEAD = "0004_audit_logs"
PHASE0_TABLES: tuple[str, ...] = (
    "alembic_version",
    "roles",
    "permissions",
    "role_permissions",
    "users",
    "user_roles",
    "user_sessions",
    "refresh_tokens",
    "idempotency_keys",
    "businesses",
    "locations",
    "financial_years",
    "document_sequences",
    "audit_logs",
)


@dataclass(frozen=True, slots=True)
class ParsedPostgresTarget:
    """Parsed PostgreSQL connection parameters without exposing raw passwords in logs."""

    host: str
    port: int
    user: str
    password: str
    database: str
    sslmode: str | None


@dataclass(frozen=True, slots=True)
class BackupManifest:
    """Metadata and integrity checksums recorded for each encrypted backup artifact."""

    backup_id: str
    environment: str
    created_at_utc: str
    alembic_revision: str
    plaintext_size_bytes: int
    encrypted_size_bytes: int
    plaintext_sha256: str
    encrypted_sha256: str
    artifact_key: str
    manifest_key: str
    backup_seconds: float
    upload_seconds: float


@dataclass(frozen=True, slots=True)
class RestoreDrillReport:
    """Observed metrics and verification results from a Staging/test restore drill."""

    backup_id: str
    target_environment: str
    alembic_revision: str
    tables_verified: list[str]
    table_row_counts: dict[str, int]
    audit_triggers_verified: bool
    plaintext_sha256: str
    encrypted_sha256: str
    encrypted_size_bytes: int
    download_seconds: float
    decrypt_seconds: float
    restore_seconds: float
    verify_seconds: float
    rto_observed_seconds: float


class BackupStorage(Protocol):
    """Storage abstraction portable across local directories and S3-compatible buckets."""

    def put_bytes(self, key: str, data: bytes) -> None:
        """Persist raw bytes under `key`."""

    def get_bytes(self, key: str) -> bytes:
        """Retrieve raw bytes stored at `key`."""


class LocalBackupStorage:
    """Filesystem-backed backup storage for local Development drills and tests."""

    def __init__(self, root_dir: str | Path) -> None:
        self._root = Path(root_dir).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        candidate = (self._root / key).resolve()
        if not str(candidate).startswith(str(self._root)):
            raise ValueError("Invalid backup object key outside storage root.")
        return candidate

    def put_bytes(self, key: str, data: bytes) -> None:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get_bytes(self, key: str) -> bytes:
        path = self._resolve(key)
        if not path.is_file():
            raise FileNotFoundError(f"Backup object not found: {key}")
        return path.read_bytes()


class S3BackupStorage:
    """S3-compatible off-site backup storage (Cloudflare R2, Backblaze B2, AWS S3, etc.)."""

    def __init__(
        self,
        *,
        bucket: str,
        region: str = "auto",
        endpoint_url: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
    ) -> None:
        self._bucket = bucket
        self._client = boto3.client(
            "s3",
            region_name=region,
            endpoint_url=endpoint_url or None,
            aws_access_key_id=access_key_id or None,
            aws_secret_access_key=secret_access_key or None,
        )

    def put_bytes(self, key: str, data: bytes) -> None:
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType="application/octet-stream",
        )

    def get_bytes(self, key: str) -> bytes:
        resp = self._client.get_object(Bucket=self._bucket, Key=key)
        return resp["Body"].read()


def generate_backup_key() -> str:
    """Generate a URL-safe base64 256-bit key for AES-256-GCM backup encryption."""
    return base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")


def _decode_aes256_key(encoded_key: str) -> bytes:
    raw = base64.urlsafe_b64decode(encoded_key.strip().encode("ascii"))
    if len(raw) != 32:
        raise ValueError("BACKUP_ENCRYPTION_KEY must decode to exactly 32 bytes (256 bits).")
    return raw


def compute_sha256(data: bytes) -> str:
    """Return hex SHA-256 digest for `data`."""
    return hashlib.sha256(data).hexdigest()


def encrypt_backup_bytes(plaintext: bytes, *, encoded_key: str, aad: bytes = b"") -> bytes:
    """Encrypt backup bytes with AES-256-GCM (`ADINATH1` + 12-byte nonce + ciphertext)."""
    key = _decode_aes256_key(encoded_key)
    nonce = os.urandom(NONCE_SIZE)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
    return MAGIC_HEADER + nonce + ciphertext


def decrypt_backup_bytes(encrypted: bytes, *, encoded_key: str, aad: bytes = b"") -> bytes:
    """Decrypt and authenticate an AES-256-GCM backup artifact."""
    min_len = len(MAGIC_HEADER) + NONCE_SIZE + 16
    if len(encrypted) < min_len or not encrypted.startswith(MAGIC_HEADER):
        raise ValueError("Invalid encrypted backup artifact header.")

    key = _decode_aes256_key(encoded_key)
    nonce_start = len(MAGIC_HEADER)
    nonce_end = nonce_start + NONCE_SIZE
    nonce = encrypted[nonce_start:nonce_end]
    ciphertext = encrypted[nonce_end:]
    return AESGCM(key).decrypt(nonce, ciphertext, aad)


def parse_postgres_url(database_url: str) -> ParsedPostgresTarget:
    """Parse a SQLAlchemy/libpq PostgreSQL URL into structured connection fields."""
    normalized = database_url.strip()
    if normalized.startswith("postgresql+psycopg://"):
        normalized = "postgresql://" + normalized.removeprefix("postgresql+psycopg://")

    parsed = urlparse(normalized)
    if parsed.scheme not in {"postgresql", "postgres"} or not parsed.hostname:
        raise ValueError("Invalid PostgreSQL database URL.")

    query = parse_qs(parsed.query)
    sslmode = (query.get("sslmode") or [None])[0]
    return ParsedPostgresTarget(
        host=parsed.hostname,
        port=parsed.port or 5432,
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        database=parsed.path.lstrip("/"),
        sslmode=sslmode,
    )


def build_storage_from_settings(settings: Settings) -> BackupStorage:
    """Build the configured off-site storage backend from Settings."""
    if settings.backup_storage_provider == "s3":
        if not settings.backup_s3_bucket:
            raise ValueError("BACKUP_S3_BUCKET is required when BACKUP_STORAGE_PROVIDER=s3.")
        return S3BackupStorage(
            bucket=settings.backup_s3_bucket,
            region=settings.backup_s3_region,
            endpoint_url=settings.backup_s3_endpoint_url,
            access_key_id=settings.backup_s3_access_key_id,
            secret_access_key=settings.backup_s3_secret_access_key,
        )
    return LocalBackupStorage(settings.backup_local_dir)


def _run_pg_tool(
    *,
    tool_name: str,
    target: ParsedPostgresTarget,
    args: list[str],
    stdin_bytes: bytes | None = None,
    docker_container: str = "adinath_erp_postgres",
) -> bytes:
    """Execute pg_dump or pg_restore via native binary or Docker postgres:16-alpine fallback."""
    native = shutil.which(tool_name)
    if native:
        env = os.environ.copy()
        env["PGPASSWORD"] = target.password
        if target.sslmode:
            env["PGSSLMODE"] = target.sslmode
        cmd = [
            native,
            "-h",
            target.host,
            "-p",
            str(target.port),
            "-U",
            target.user,
            *args,
        ]
        proc = subprocess.run(  # noqa: S603
            cmd,
            input=stdin_bytes,
            capture_output=True,
            env=env,
            check=False,
        )
    else:
        docker_bin = shutil.which("docker")
        if not docker_bin:
            raise RuntimeError(f"Neither '{tool_name}' nor 'docker' CLI is available on PATH.")

        if target.host in {"localhost", "127.0.0.1", "::1"}:
            cmd = [
                docker_bin,
                "exec",
                "-i",
                "-e",
                f"PGPASSWORD={target.password}",
                docker_container,
                tool_name,
                "-h",
                "127.0.0.1",
                "-p",
                "5432",
                "-U",
                target.user,
                *args,
            ]
        else:
            cmd = [
                docker_bin,
                "run",
                "--rm",
                "-i",
                "-e",
                f"PGPASSWORD={target.password}",
                *(["-e", f"PGSSLMODE={target.sslmode}"] if target.sslmode else []),
                "postgres:16-alpine",
                tool_name,
                "-h",
                target.host,
                "-p",
                str(target.port),
                "-U",
                target.user,
                *args,
            ]
        proc = subprocess.run(  # noqa: S603
            cmd,
            input=stdin_bytes,
            capture_output=True,
            check=False,
        )

    if proc.returncode != 0:
        err_text = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"{tool_name} failed (exit {proc.returncode}): {err_text}")
    return proc.stdout


def create_and_upload_backup(
    *,
    source_database_url: str,
    environment: str,
    encryption_key: str,
    storage: BackupStorage,
    prefix: str = "adinath-erp/backups",
) -> BackupManifest:
    """Dump source PostgreSQL DB, encrypt with AES-256-GCM, checksum, and upload off-site."""
    target = parse_postgres_url(source_database_url)
    now = datetime.now(UTC)
    backup_id = f"{environment}-{now.strftime('%Y%m%dT%H%M%SZ')}"

    engine = create_engine(source_database_url)
    try:
        with engine.connect() as conn:
            alembic_rev = (
                conn.execute(text("SELECT version_num FROM alembic_version")).scalar() or "unknown"
            )
    finally:
        engine.dispose()

    dump_start = time.monotonic()
    dump_bytes = _run_pg_tool(
        tool_name="pg_dump",
        target=target,
        args=["-d", target.database, "--format=custom", "--compress=9", "--no-owner", "--no-acl"],
    )
    backup_seconds = round(time.monotonic() - dump_start, 3)

    plaintext_sha256 = compute_sha256(dump_bytes)
    encrypted_bytes = encrypt_backup_bytes(
        dump_bytes,
        encoded_key=encryption_key,
        aad=backup_id.encode("utf-8"),
    )
    encrypted_sha256 = compute_sha256(encrypted_bytes)

    clean_prefix = prefix.strip("/")
    artifact_key = f"{clean_prefix}/{backup_id}.dump.enc"
    manifest_key = f"{clean_prefix}/{backup_id}.manifest.json"

    manifest = BackupManifest(
        backup_id=backup_id,
        environment=environment,
        created_at_utc=now.isoformat(),
        alembic_revision=str(alembic_rev),
        plaintext_size_bytes=len(dump_bytes),
        encrypted_size_bytes=len(encrypted_bytes),
        plaintext_sha256=plaintext_sha256,
        encrypted_sha256=encrypted_sha256,
        artifact_key=artifact_key,
        manifest_key=manifest_key,
        backup_seconds=backup_seconds,
        upload_seconds=0.0,
    )

    upload_start = time.monotonic()
    storage.put_bytes(artifact_key, encrypted_bytes)
    upload_seconds = round(time.monotonic() - upload_start, 3)

    manifest = BackupManifest(**{**asdict(manifest), "upload_seconds": upload_seconds})
    storage.put_bytes(manifest_key, json.dumps(asdict(manifest), indent=2).encode("utf-8"))
    return manifest


def verify_phase0_restored_db(
    *,
    target_database_url: str,
    expected_alembic_revision: str = EXPECTED_ALEMBIC_HEAD,
) -> tuple[str, dict[str, int], bool]:
    """Verify Alembic head, all Phase 0 tables, and audit_logs immutability triggers."""
    engine = create_engine(target_database_url)
    try:
        with engine.connect() as conn:
            alembic_rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            if alembic_rev != expected_alembic_revision:
                raise RuntimeError(
                    f"Restored alembic_version '{alembic_rev}' != '{expected_alembic_revision}'."
                )

            existing_tables = set(
                conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
                .scalars()
                .all()
            )
            missing = [tbl for tbl in PHASE0_TABLES if tbl not in existing_tables]
            if missing:
                raise RuntimeError(f"Restored database missing Phase 0 tables: {missing}")

            row_counts: dict[str, int] = {}
            for tbl in PHASE0_TABLES:
                count = conn.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one()  # noqa: S608
                row_counts[tbl] = int(count)

            triggers = set(
                conn.execute(
                    text(
                        "SELECT tgname FROM pg_trigger "
                        "WHERE tgrelid = 'audit_logs'::regclass AND NOT tgisinternal"
                    )
                )
                .scalars()
                .all()
            )
            triggers_ok = {
                "trg_audit_logs_no_update_delete",
                "trg_audit_logs_no_truncate",
            } <= triggers
            if not triggers_ok:
                raise RuntimeError(
                    f"Restored audit_logs missing expected immutability triggers: {triggers}"
                )

        return str(alembic_rev), row_counts, triggers_ok
    finally:
        engine.dispose()


def run_restore_drill(
    *,
    manifest_key: str,
    target_database_url: str,
    target_environment: str,
    encryption_key: str,
    storage: BackupStorage,
) -> RestoreDrillReport:
    """Download, verify SHA-256, decrypt, restore to Staging/test DB, and verify integrity."""
    if target_environment.strip().lower() == "production":
        raise ValueError("Automated restore drills are forbidden against 'production'.")

    drill_start = time.monotonic()

    dl_start = time.monotonic()
    manifest_data: dict[str, Any] = json.loads(storage.get_bytes(manifest_key).decode("utf-8"))
    encrypted_bytes = storage.get_bytes(manifest_data["artifact_key"])
    download_seconds = round(time.monotonic() - dl_start, 3)

    observed_encrypted_sha = compute_sha256(encrypted_bytes)
    if observed_encrypted_sha != manifest_data["encrypted_sha256"]:
        raise RuntimeError("Encrypted backup SHA-256 checksum mismatch after download!")

    dec_start = time.monotonic()
    dump_bytes = decrypt_backup_bytes(
        encrypted_bytes,
        encoded_key=encryption_key,
        aad=str(manifest_data["backup_id"]).encode("utf-8"),
    )
    observed_plain_sha = compute_sha256(dump_bytes)
    if observed_plain_sha != manifest_data["plaintext_sha256"]:
        raise RuntimeError("Plaintext dump SHA-256 checksum mismatch after decryption!")
    decrypt_seconds = round(time.monotonic() - dec_start, 3)

    target = parse_postgres_url(target_database_url)
    restore_start = time.monotonic()
    _run_pg_tool(
        tool_name="pg_restore",
        target=target,
        args=[
            "-d",
            target.database,
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-acl",
            "--single-transaction",
            "--exit-on-error",
        ],
        stdin_bytes=dump_bytes,
    )
    restore_seconds = round(time.monotonic() - restore_start, 3)

    verify_start = time.monotonic()
    alembic_rev, row_counts, triggers_ok = verify_phase0_restored_db(
        target_database_url=target_database_url,
        expected_alembic_revision=str(manifest_data["alembic_revision"]),
    )
    verify_seconds = round(time.monotonic() - verify_start, 3)

    return RestoreDrillReport(
        backup_id=str(manifest_data["backup_id"]),
        target_environment=target_environment,
        alembic_revision=alembic_rev,
        tables_verified=list(PHASE0_TABLES),
        table_row_counts=row_counts,
        audit_triggers_verified=triggers_ok,
        plaintext_sha256=observed_plain_sha,
        encrypted_sha256=observed_encrypted_sha,
        encrypted_size_bytes=len(encrypted_bytes),
        download_seconds=download_seconds,
        decrypt_seconds=decrypt_seconds,
        restore_seconds=restore_seconds,
        verify_seconds=verify_seconds,
        rto_observed_seconds=round(time.monotonic() - drill_start, 3),
    )
