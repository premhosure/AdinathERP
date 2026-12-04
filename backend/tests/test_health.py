"""Tests for /health DB connectivity reporting and Dev/Staging/Prod config rules."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import AppEnvironment, Settings
from app.main import create_app


def test_health_returns_503_when_database_not_configured() -> None:
    """Verify /health reports degraded 503 when DATABASE_URL is unset."""
    settings = Settings(
        app_env=AppEnvironment.DEVELOPMENT,
        cors_origins=["http://localhost:5173"],
        database_url=None,
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "service": "Adinath Agri Services ERP API",
        "environment": "development",
        "database": "not_configured",
    }


def test_health_returns_503_without_leaking_credentials_when_db_unreachable() -> None:
    """Verify /health sanitizes DB connection errors and never leaks credentials."""
    settings = Settings(
        app_env=AppEnvironment.DEVELOPMENT,
        cors_origins=["http://localhost:5173"],
        database_url="postgresql+psycopg://erp_dev:super_secret_pw@127.0.0.1:59999/erp_test?connect_timeout=1",
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["database"] == "unavailable"
    assert "super_secret_pw" not in response.text
    assert "127.0.0.1" not in response.text


def test_wildcard_cors_origin_is_rejected() -> None:
    """Ensure wildcard '*' CORS origin is rejected across all environments."""
    with pytest.raises(ValueError, match="Wildcard"):
        Settings(app_env=AppEnvironment.DEVELOPMENT, cors_origins="*")


def test_staging_requires_explicit_cors_origins() -> None:
    """Ensure staging/production reject empty CORS origin lists."""
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(
            app_env=AppEnvironment.STAGING,
            cors_origins="",
            database_url="postgresql+psycopg://user:pw@db.example.com:5432/postgres?sslmode=require",
            jwt_secret_key="test-only-jwt-secret-key-at-least-32-characters-long",
        )


def test_invalid_database_scheme_is_rejected() -> None:
    """Ensure non-psycopg PostgreSQL schemes are rejected."""
    with pytest.raises(ValueError, match="postgresql\\+psycopg://"):
        Settings(
            app_env=AppEnvironment.DEVELOPMENT,
            database_url="sqlite:///./local.db",
        )


def test_staging_and_production_require_database_url_and_tls() -> None:
    """Ensure staging/production require DATABASE_URL with strict TLS sslmode."""
    with pytest.raises(ValueError, match="DATABASE_URL is required"):
        Settings(
            app_env=AppEnvironment.STAGING,
            cors_origins=["https://staging.example.com"],
            database_url=None,
            jwt_secret_key="test-only-jwt-secret-key-at-least-32-characters-long",
        )

    with pytest.raises(ValueError, match="TLS is required"):
        Settings(
            app_env=AppEnvironment.PRODUCTION,
            cors_origins=["https://erp.example.com"],
            database_url="postgresql+psycopg://user:pw@db.example.com:5432/postgres",
            jwt_secret_key="test-only-jwt-secret-key-at-least-32-characters-long",
        )


def test_production_disables_openapi_docs() -> None:
    """Ensure /docs is disabled in production mode."""
    settings = Settings(
        app_env=AppEnvironment.PRODUCTION,
        cors_origins=["https://erp.example.com"],
        database_url="postgresql+psycopg://user:pw@db.example.com:5432/postgres?sslmode=require",
        jwt_secret_key="test-only-jwt-secret-key-at-least-32-characters-long",
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/docs").status_code == 404


def test_dotenv_parses_comma_separated_cors_origins(tmp_path: Path) -> None:
    """Ensure comma-separated CORS_ORIGINS in a .env file loads without JSONDecodeError."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_ENV=development\n"
        "CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173\n"
        "DATABASE_URL=postgresql+psycopg://erp_dev:pw@localhost:5432/adinath_erp_dev\n",
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_file)
    assert settings.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]
