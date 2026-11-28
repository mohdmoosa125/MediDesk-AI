"""System status for staff (FR-44, FR-49; docs/design/v2-features.md section 4).

Operational data only: provider names, counts and times. Never patient data, error texts,
configuration values such as URLs or keys, or infrastructure details.
"""

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import AIRun, Clinic, Heartbeat, Job, SafetyAlert, VoiceTranscript
from app.models.constants import (
    AI_PURPOSE_DRAFT,
    ALERT_OPEN,
    JOB_FAILED,
    JOB_QUEUED,
    VOICE_FAILED,
)
from app.services.clock import as_utc, utcnow
from app.services.interview_status import kiosk_interview_status
from app.services.presence import responders_online

logger = logging.getLogger(__name__)

AI_WORKER_COMPONENT = "ai_worker"
WORKER_FRESH = timedelta(seconds=30)
FAILED_JOBS_WINDOW = timedelta(hours=24)
UNACKNOWLEDGED_LIMIT = timedelta(minutes=5)
# AIRun outcomes that are not failures ("disabled" = AI switched off, Basic Draft used).
AI_NON_FAILURE_OUTCOMES = ("ok", "disabled")

OK = "ok"
DEGRADED = "degraded"
UNAVAILABLE = "unavailable"


def _provider_name(value: str | None) -> str:
    return (value or "").strip().lower()[:40] or "disabled"


def _ai_section(db: Session, clinic: Clinic, settings: Settings, now: datetime) -> dict:
    last_run = db.execute(
        select(AIRun.outcome, AIRun.created_at)
        .where(AIRun.clinic_id == clinic.id, AIRun.purpose == AI_PURPOSE_DRAFT)
        .order_by(AIRun.created_at.desc())
        .limit(1)
    ).first()
    last_failure_at = db.scalar(
        select(func.max(AIRun.created_at)).where(
            AIRun.clinic_id == clinic.id,
            AIRun.purpose == AI_PURPOSE_DRAFT,
            AIRun.outcome.not_in(AI_NON_FAILURE_OUTCOMES),
        )
    )
    heartbeat = db.get(Heartbeat, AI_WORKER_COMPONENT)
    last_seen_at = as_utc(heartbeat.last_seen_at) if heartbeat else None
    enabled = bool(settings.ai_worker_enabled)
    healthy = (not enabled) or (last_seen_at is not None and now - last_seen_at <= WORKER_FRESH)
    queued = db.scalar(
        select(func.count(Job.id)).where(Job.clinic_id == clinic.id, Job.status == JOB_QUEUED)
    )
    failed_24h = db.scalar(
        select(func.count(Job.id)).where(
            Job.clinic_id == clinic.id,
            Job.status == JOB_FAILED,
            func.coalesce(Job.finished_at, Job.created_at) >= now - FAILED_JOBS_WINDOW,
        )
    )
    return {
        "provider": _provider_name(settings.ai_provider),
        "enabled_for_facility": bool(clinic.ai_enabled),
        "last_run": {"outcome": last_run.outcome, "at": last_run.created_at} if last_run else None,
        "last_failure_at": last_failure_at,
        "worker": {
            "enabled": enabled,
            "last_seen_at": last_seen_at,
            "healthy": healthy,
            "queued": queued or 0,
            "failed_24h": failed_24h or 0,
        },
    }


def _stt_section(db: Session, clinic: Clinic, settings: Settings) -> dict:
    last_failure_at = db.scalar(
        select(func.max(VoiceTranscript.created_at)).where(
            VoiceTranscript.clinic_id == clinic.id, VoiceTranscript.status == VOICE_FAILED
        )
    )
    return {
        "provider": _provider_name(settings.stt_provider),
        "voice_enabled": bool(clinic.voice_enabled),
        "last_failure_at": last_failure_at,
    }


def _alerts_section(db: Session, clinic_id: uuid.UUID, now: datetime) -> dict:
    online = responders_online(db, clinic_id)
    open_count = db.scalar(
        select(func.count(SafetyAlert.id)).where(
            SafetyAlert.clinic_id == clinic_id, SafetyAlert.status == ALERT_OPEN
        )
    )
    stale = db.scalar(
        select(func.count(SafetyAlert.id)).where(
            SafetyAlert.clinic_id == clinic_id,
            SafetyAlert.status == ALERT_OPEN,
            SafetyAlert.created_at < now - UNACKNOWLEDGED_LIMIT,
        )
    )
    return {
        "responders_online": online,
        "open": open_count or 0,
        "unacknowledged_over_5min": stale or 0,
        "delivery": DEGRADED if online == 0 or stale else OK,
    }


def _interview_section(db: Session, clinic: Clinic, settings: Settings) -> dict:
    """Informational: a switched-on interviewer that cannot run means the kiosk uses the fixed
    questions (intake still works), so this never degrades `overall`."""
    info = kiosk_interview_status(db, clinic, settings)
    info["check"] = "attention" if info["enabled"] and not info["can_run"] else OK
    return info


def _unavailable(clinic: Clinic | None, settings: Settings, now: datetime) -> dict:
    """Shape kept stable when the database cannot be read."""
    enabled = bool(settings.ai_worker_enabled)
    return {
        "checked_at": now,
        "database": UNAVAILABLE,
        "ai": {
            "provider": _provider_name(settings.ai_provider),
            "enabled_for_facility": bool(clinic.ai_enabled) if clinic else False,
            "last_run": None,
            "last_failure_at": None,
            "worker": {
                "enabled": enabled,
                "last_seen_at": None,
                "healthy": not enabled,
                "queued": 0,
                "failed_24h": 0,
            },
        },
        "stt": {
            "provider": _provider_name(settings.stt_provider),
            "voice_enabled": bool(clinic.voice_enabled) if clinic else False,
            "last_failure_at": None,
        },
        "alerts": {
            "responders_online": 0,
            "open": 0,
            "unacknowledged_over_5min": 0,
            "delivery": DEGRADED,
        },
        "kiosk_interview": {
            "enabled": bool(clinic.kiosk_interview_enabled) if clinic else False,
            "can_run": False,
            "reason_code": None,
            "message": None,
            "check": "attention" if clinic is not None and clinic.kiosk_interview_enabled else OK,
        },
        "overall": DEGRADED,
    }


def system_status(db: Session, clinic: Clinic, settings: Settings) -> dict:
    """Overall is degraded when the database is unavailable, the AI worker is enabled but
    has not been seen for 30 s, or Safety Alert delivery is degraded. AI or speech-to-text
    failures alone do not degrade it: intake falls back to the Basic Draft / typing."""
    now = utcnow()
    try:
        db.execute(text("SELECT 1"))
        ai = _ai_section(db, clinic, settings, now)
        stt = _stt_section(db, clinic, settings)
        alerts = _alerts_section(db, clinic.id, now)
        interview = _interview_section(db, clinic, settings)
    except SQLAlchemyError:
        logger.warning("System status: database unavailable")
        db.rollback()
        return _unavailable(clinic, settings, now)
    degraded = not ai["worker"]["healthy"] or alerts["delivery"] == DEGRADED
    return {
        "checked_at": now,
        "database": OK,
        "ai": ai,
        "stt": stt,
        "alerts": alerts,
        "kiosk_interview": interview,
        "overall": DEGRADED if degraded else OK,
    }
