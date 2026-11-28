"""Health checks. Responses contain no patient, configuration or infrastructure details.

`/health` and `/health/ready` are public (no sign-in); `/health/status` is the staff system
status page data for Facility and Technical Admins (FR-44, FR-49).
"""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import AppSettings, CurrentUser, DbSession, require_roles
from app.core.config import Settings, get_settings
from app.db.session import get_engine
from app.models.constants import FACILITY_ADMIN, TECHNICAL_ADMIN
from app.schemas.ops import UtcDatetime
from app.services.system_status import system_status

router = APIRouter(prefix="/health", tags=["health"])
logger = logging.getLogger(__name__)


@router.get("")
def liveness(settings: Annotated[Settings, Depends(get_settings)]) -> dict:
    """The API process is running."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "demo_mode": settings.demo_mode,
    }


@router.get("/ready", responses={503: {"description": "A dependency is unavailable"}})
def readiness(engine: Annotated[Engine, Depends(get_engine)]) -> JSONResponse:
    """The API can reach its database."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.warning("Readiness check failed: database unavailable")
        return JSONResponse(
            status_code=503, content={"status": "not_ready", "checks": {"database": "unavailable"}}
        )
    return JSONResponse(content={"status": "ready", "checks": {"database": "ok"}})


class _WorkerStatus(BaseModel):
    enabled: bool
    last_seen_at: UtcDatetime | None
    healthy: bool
    queued: int
    failed_24h: int


class _LastRun(BaseModel):
    outcome: str
    at: UtcDatetime


class _AIStatus(BaseModel):
    provider: str
    enabled_for_facility: bool
    last_run: _LastRun | None
    last_failure_at: UtcDatetime | None
    worker: _WorkerStatus


class _STTStatus(BaseModel):
    provider: str
    voice_enabled: bool
    last_failure_at: UtcDatetime | None


class _AlertStatus(BaseModel):
    responders_online: int
    open: int
    unacknowledged_over_5min: int
    delivery: Literal["ok", "degraded"]


class _KioskInterviewStatus(BaseModel):
    enabled: bool
    can_run: bool
    reason_code: str | None = None
    message: str | None = None
    # "attention" = switched on but cannot run (the kiosk uses the fixed questions).
    check: Literal["ok", "attention"] = "ok"


class SystemStatus(BaseModel):
    checked_at: UtcDatetime
    database: Literal["ok", "unavailable"]
    ai: _AIStatus
    stt: _STTStatus
    alerts: _AlertStatus
    kiosk_interview: _KioskInterviewStatus | None = None
    overall: Literal["ok", "degraded"]


StatusViewer = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN, TECHNICAL_ADMIN))]


@router.get("/status", response_model=SystemStatus)
def status(current: StatusViewer, db: DbSession, settings: AppSettings) -> dict:
    """Operational status for Facility and Technical Admins (no patient data)."""
    return system_status(db, current.clinic, settings)
