"""FastAPI application factory.

Run with:  uv run uvicorn app.main:create_app --factory --reload
"""

from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    ai_quality,
    audit_events,
    auth,
    dashboard,
    demo,
    encounters,
    facility,
    health,
    intake,
    messages,
    patients,
    privacy_notices,
    questionnaires,
    reports,
    safety,
    test_catalogue,
    users,
    voice,
)
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import CsrfHeaderMiddleware, RequestContextMiddleware
from app.core.rate_limit import FailureLimiter
from app.services import ai_jobs


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    # Interactive API docs are for development only.
    docs_enabled = not settings.is_production
    prefix = settings.api_prefix

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        # Background AI drafting worker (database job queue); off in tests.
        worker = ai_jobs.start_worker(settings) if settings.ai_worker_enabled else None
        application.state.ai_worker = worker
        try:
            yield
        finally:
            if worker is not None:
                ai_jobs.stop_worker(worker)

    app = FastAPI(
        lifespan=lifespan,
        title=settings.app_name,
        version=settings.app_version,
        docs_url=f"{prefix}/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url=f"{prefix}/openapi.json" if docs_enabled else None,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    # Guessing protection for intake codes (per running app, so tests stay isolated).
    app.state.intake_start_limiter = FailureLimiter(
        settings.intake_start_max_failures, settings.intake_start_window_minutes * 60
    )
    # Failed staff sign-ins (password or two-step code) per client address: stops one device on
    # the patient Wi-Fi from locking accounts or flooding the audit log.
    app.state.login_limiter = FailureLimiter(30, 15 * 60)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=[
            "Content-Type",
            "X-Request-ID",
            "X-Requested-With",
            "X-Intake-Token",
            "X-Background-Request",
        ],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(CsrfHeaderMiddleware, api_prefix=prefix)
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)

    api = APIRouter(prefix=prefix)
    for module in (
        health,
        auth,
        users,
        facility,
        patients,
        encounters,
        dashboard,
        intake,
        questionnaires,
        privacy_notices,
        safety,
        reports,
        audit_events,
        voice,
        messages,
        ai_quality,
        test_catalogue,
        demo,
    ):
        api.include_router(module.router)
    app.include_router(api)
    return app
