"""Application configuration with strict Development, Staging, and Production rules."""

import json
import secrets
from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ALLOWED_SSL_MODES = {"require", "verify-ca", "verify-full"}


class AppEnvironment(StrEnum):
    """Supported deployment environments."""

    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class Settings(BaseSettings):
    """12-factor backend settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Adinath Agri Services ERP API"
    app_env: AppEnvironment = AppEnvironment.DEVELOPMENT
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # Comma-separated or JSON-list origins allowed for browser requests.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    # PostgreSQL 15+ connection & pool configuration.
    database_url: str | None = None
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout: int = Field(default=30, ge=1, le=120)
    db_pool_recycle: int = Field(default=1800, ge=60, le=7200)
    db_echo: bool = False
    db_require_tls: bool = False

    # Backend-Managed Auth (ADR-008: Argon2id + short-lived JWT + HttpOnly refresh cookies).
    jwt_secret_key: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    jwt_algorithm: Literal["HS256"] = "HS256"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_expire_days: int = Field(default=14, ge=1, le=90)
    refresh_cookie_name: str = "adinath_refresh_token"
    refresh_cookie_samesite: Literal["lax", "strict"] = "lax"
    refresh_cookie_secure: bool | None = None

    # Brute-force & rate-limit protections.
    auth_max_failed_attempts: int = Field(default=5, ge=1, le=20)
    auth_lockout_minutes: int = Field(default=15, ge=1, le=1440)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=5, le=3600)
    auth_rate_limit_max_attempts: int = Field(default=15, ge=1, le=200)

    # Idempotency key retention window.
    idempotency_ttl_days: int = Field(default=14, ge=1, le=90)

    # Off-site encrypted backup & recovery settings (Sub-Milestone 0.7).
    backup_encryption_key: str | None = None
    backup_storage_provider: Literal["local", "s3"] = "local"
    backup_local_dir: str = "./backups"
    backup_s3_bucket: str | None = None
    backup_s3_endpoint_url: str | None = None
    backup_s3_region: str = "auto"
    backup_s3_access_key_id: str | None = None
    backup_s3_secret_access_key: str | None = None
    backup_s3_prefix: str = "adinath-erp/backups"

    @property
    def is_refresh_cookie_secure(self) -> bool:
        """Return whether refresh cookies require HTTPS (always True outside development)."""
        if self.refresh_cookie_secure is not None:
            return self.refresh_cookie_secure
        return self.app_env != AppEnvironment.DEVELOPMENT

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        """Parse comma-separated or JSON-array CORS origins from env strings."""
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list of strings.")
                return [str(origin).strip() for origin in parsed if str(origin).strip()]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        return value

    @field_validator("database_url")
    @classmethod
    def validate_database_scheme(cls, value: str | None) -> str | None:
        """Ensure DATABASE_URL targets PostgreSQL via psycopg3 when configured."""
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not cleaned.startswith("postgresql+psycopg://"):
            raise ValueError(
                "DATABASE_URL must use the 'postgresql+psycopg://' PostgreSQL driver scheme."
            )
        return cleaned

    @model_validator(mode="after")
    def validate_security_boundaries(self) -> "Settings":
        """Enforce environment-specific security, auth secret, and TLS boundaries."""
        if "*" in self.cors_origins:
            raise ValueError("Wildcard '*' is forbidden in CORS_ORIGINS; specify explicit origins.")
        if self.app_env != AppEnvironment.DEVELOPMENT and not self.cors_origins:
            raise ValueError(
                "CORS_ORIGINS must specify at least one explicit origin in staging/production."
            )

        if len(self.jwt_secret_key.strip()) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters long.")

        if self.app_env != AppEnvironment.DEVELOPMENT:
            if "jwt_secret_key" not in self.model_fields_set or (
                "CHANGE_ME" in self.jwt_secret_key.upper()
                or "DEV-ONLY" in self.jwt_secret_key.upper()
            ):
                raise ValueError(
                    "JWT_SECRET_KEY must be explicitly set to a strong secret "
                    "in staging/production."
                )
            if self.refresh_cookie_secure is False:
                raise ValueError("REFRESH_COOKIE_SECURE cannot be false in staging and production.")

        tls_required = self.db_require_tls or self.app_env != AppEnvironment.DEVELOPMENT
        if self.app_env != AppEnvironment.DEVELOPMENT and not self.database_url:
            raise ValueError("DATABASE_URL is required in staging and production environments.")

        if self.database_url and tls_required:
            query_params = parse_qs(urlparse(self.database_url).query)
            sslmode = (query_params.get("sslmode") or [""])[0].lower()
            if sslmode not in ALLOWED_SSL_MODES:
                raise ValueError(
                    "TLS is required for DATABASE_URL "
                    "(set sslmode=require, verify-ca, or verify-full)."
                )

        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
