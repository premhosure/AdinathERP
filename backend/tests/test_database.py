"""Database engine, transaction helper, and PostgreSQL/Alembic integration tests."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from alembic import command
from app.core.config import AppEnvironment, Settings
from app.core.database import (
    create_db_engine,
    create_session_factory,
    get_db,
    transactional_session,
)
from app.main import create_app

DEFAULT_TEST_DB_URL = (
    "postgresql+psycopg://erp_dev:erp_dev_password@localhost:5432/adinath_erp_test"
)
BACKEND_ROOT = Path(__file__).resolve().parent.parent


class _FakeSession:
    """Minimal session spy for verifying commit/rollback/close control flow."""

    def __init__(self) -> None:
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True


def test_transactional_session_commits_and_closes() -> None:
    """Verify transactional_session commits on clean exit and always closes."""
    fake = _FakeSession()

    with transactional_session(lambda: fake) as session:
        assert session is fake

    assert fake.committed is True
    assert fake.rolled_back is False
    assert fake.closed is True


def test_transactional_session_rolls_back_on_exception() -> None:
    """Verify transactional_session rolls back on exception and closes."""
    fake = _FakeSession()

    with pytest.raises(RuntimeError, match="boom"):
        with transactional_session(lambda: fake):
            raise RuntimeError("boom")

    assert fake.committed is False
    assert fake.rolled_back is True
    assert fake.closed is True


def test_get_db_returns_503_when_session_factory_missing() -> None:
    """Verify get_db returns 503 if DB session factory is not initialized."""
    app = FastAPI()

    @app.get("/db-check")
    def db_check(_db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
        return {"ok": "true"}

    with TestClient(app) as client:
        response = client.get("/db-check")

    assert response.status_code == 503


@lru_cache(maxsize=1)
def _probe_test_db_url() -> tuple[str, str | None]:
    """Probe TEST_DATABASE_URL once with a short timeout."""
    test_url = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DB_URL)
    engine = create_engine(test_url, connect_args={"connect_timeout": 2})
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return test_url, None
    except SQLAlchemyError as exc:
        return test_url, str(exc)
    finally:
        engine.dispose()


def _get_reachable_test_db_url() -> str:
    """Return TEST_DATABASE_URL if reachable; skip unless REQUIRE_PG_TESTS=1."""
    test_url, error = _probe_test_db_url()
    if error is None:
        return test_url

    if os.environ.get("REQUIRE_PG_TESTS") == "1":
        pytest.fail(f"PostgreSQL test database is unreachable ({test_url}): {error}")
    pytest.skip(f"Local Docker PostgreSQL not running ({test_url}); skipping PG integration test.")


@pytest.mark.integration
def test_postgres_health_and_pooling() -> None:
    """Verify /health succeeds against live PostgreSQL with pooled connections."""
    test_url = _get_reachable_test_db_url()
    settings = Settings(
        app_env=AppEnvironment.DEVELOPMENT,
        cors_origins=["http://localhost:5173"],
        database_url=test_url,
        db_pool_size=2,
        db_max_overflow=2,
    )

    with TestClient(create_app(settings)) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Adinath Agri Services ERP API",
        "environment": "development",
        "database": "connected",
    }


@pytest.mark.integration
def test_postgres_transactional_rollback_helper() -> None:
    """Verify transactional_session commits and rolls back real PostgreSQL writes."""
    test_url = _get_reachable_test_db_url()
    settings = Settings(app_env=AppEnvironment.DEVELOPMENT, database_url=test_url)
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)

    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS _phase0_tx_probe "
                    "(id INTEGER PRIMARY KEY, note TEXT NOT NULL)"
                )
            )
            conn.execute(text("TRUNCATE TABLE _phase0_tx_probe"))

        with transactional_session(session_factory) as session:
            session.execute(text("INSERT INTO _phase0_tx_probe (id, note) VALUES (1, 'committed')"))

        with pytest.raises(RuntimeError, match="force rollback"):
            with transactional_session(session_factory) as session:
                session.execute(
                    text("INSERT INTO _phase0_tx_probe (id, note) VALUES (2, 'rolled_back')")
                )
                raise RuntimeError("force rollback")

        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT id, note FROM _phase0_tx_probe ORDER BY id")
            ).fetchall()
        assert rows == [(1, "committed")]
    finally:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS _phase0_tx_probe"))
        engine.dispose()


@pytest.mark.integration
def test_alembic_upgrade_downgrade_roundtrip() -> None:
    """Verify Alembic upgrade head -> downgrade base -> upgrade head on disposable DB."""
    test_url = _get_reachable_test_db_url()
    alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", test_url)

    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")

    expected_head = ScriptDirectory.from_config(alembic_cfg).get_current_head()
    engine = create_db_engine(Settings(app_env=AppEnvironment.DEVELOPMENT, database_url=test_url))
    try:
        with engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == expected_head
    finally:
        engine.dispose()
