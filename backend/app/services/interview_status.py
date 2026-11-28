"""Whether the kiosk AI interviewer can run for a Facility, and if not, why.

Uses the runtime's own gate (`interview_service.resolve_provider`), so the answer never
differs from what the kiosk will do. Operational data only: no patient data, no secrets.
"""

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Clinic
from app.services import interview_service

MESSAGES = {
    "disabled": "AI is switched off on this server.",
    "unknown_provider": "The AI provider on this server is not configured correctly.",
    "facility_ai_disabled": "AI is not enabled for this Facility.",
    "quality_gate": (
        "There is no passing quality test run for the drafting and/or interview prompt for "
        "this provider and model, or no data processing agreement is recorded."
    ),
    "region_not_allowed": "The AI provider would process data outside India.",
    "not_supported": "The AI provider does not support interview questions.",
}


def kiosk_interview_status(db: Session, clinic: Clinic, settings: Settings) -> dict:
    """{enabled, can_run, reason_code, message}; reason_code/message are null when it can run
    (or when the switch is off and nothing is wrong to report)."""
    enabled = bool(clinic.kiosk_interview_enabled)
    provider, reason = interview_service.resolve_provider(db, settings, clinic, quiet=True)
    if provider is not None:
        return {"enabled": enabled, "can_run": True, "reason_code": None, "message": None}
    code = reason if reason and reason != "ok" else "unavailable"
    return {
        "enabled": enabled,
        "can_run": False,
        "reason_code": code,
        "message": MESSAGES.get(code, "The AI interviewer cannot run right now."),
    }
