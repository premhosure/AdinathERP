"""FastAPI application entrypoint for Adinath Agri Services ERP."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.database import (
    check_database_health,
    create_db_engine,
    create_session_factory,
)
from app.modules.audit.router import audit_router
from app.modules.auth.router import auth_router, rbac_router
from app.modules.auth.security import SlidingWindowRateLimiter
from app.modules.catalog.router import catalog_router
from app.modules.inventory.router import inventory_router
from app.modules.locations.router import locations_router
from app.modules.parties.router import parties_router
from app.modules.purchases.router import purchases_router
from app.modules.settings.router import settings_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI modular monolith application."""
    active_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_db_engine(active_settings) if active_settings.database_url else None
        app.state.db_engine = engine
        app.state.session_factory = create_session_factory(engine) if engine is not None else None
        app.state.login_rate_limiter = SlidingWindowRateLimiter(
            window_seconds=active_settings.auth_rate_limit_window_seconds,
            max_attempts=active_settings.auth_rate_limit_max_attempts,
        )
        try:
            yield
        finally:
            if engine is not None:
                engine.dispose()

    application = FastAPI(
        title=active_settings.app_name,
        version="0.4.0",
        docs_url="/docs" if active_settings.app_env.value != "production" else None,
        redoc_url="/redoc" if active_settings.app_env.value != "production" else None,
        lifespan=lifespan,
    )
    application.state.settings = active_settings
    application.dependency_overrides[get_settings] = lambda: active_settings

    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-Timestamp"],
    )

    application.include_router(audit_router, prefix=active_settings.api_v1_prefix)
    application.include_router(auth_router, prefix=active_settings.api_v1_prefix)
    application.include_router(catalog_router, prefix=active_settings.api_v1_prefix)
    application.include_router(inventory_router, prefix=active_settings.api_v1_prefix)
    application.include_router(parties_router, prefix=active_settings.api_v1_prefix)
    application.include_router(purchases_router, prefix=active_settings.api_v1_prefix)
    application.include_router(rbac_router, prefix=active_settings.api_v1_prefix)
    application.include_router(locations_router, prefix=active_settings.api_v1_prefix)
    application.include_router(settings_router, prefix=active_settings.api_v1_prefix)

    @application.get("/health", tags=["health"])
    def health_check() -> JSONResponse:
        """Verify application liveness and PostgreSQL database connectivity."""
        is_healthy, db_status = check_database_health(getattr(application.state, "db_engine", None))
        payload = {
            "status": "ok" if is_healthy else "degraded",
            "service": active_settings.app_name,
            "environment": active_settings.app_env.value,
            "database": db_status,
        }
        http_status = status.HTTP_200_OK if is_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(status_code=http_status, content=payload)

    return application


app = create_app()
