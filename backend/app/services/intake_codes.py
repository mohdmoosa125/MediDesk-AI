"""Issue single-use Intake Codes (also encoded in the QR link)."""

import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import new_code
from app.models import Encounter, IntakeSession, InterviewTurn
from app.models.constants import (
    KIOSK,
    SESSION_ACTIVE,
    SESSION_CANCELLED,
    SESSION_ISSUED,
    TURN_ASKED,
    TURN_SKIPPED,
)
from app.services.clock import utcnow


def cancel_live_sessions(db: Session, encounter_id: uuid.UUID) -> None:
    """End any issued/active session for the encounter. Saved answers are kept; unanswered
    kiosk AI follow-up turns of those sessions are closed (skipped)."""
    live = select(IntakeSession.id).where(
        IntakeSession.encounter_id == encounter_id,
        IntakeSession.status.in_((SESSION_ISSUED, SESSION_ACTIVE)),
    )
    db.execute(
        update(InterviewTurn)
        .where(InterviewTurn.intake_session_id.in_(live), InterviewTurn.status == TURN_ASKED)
        .values(status=TURN_SKIPPED)
    )
    db.execute(
        update(IntakeSession)
        .where(
            IntakeSession.encounter_id == encounter_id,
            IntakeSession.status.in_((SESSION_ISSUED, SESSION_ACTIVE)),
        )
        .values(status=SESSION_CANCELLED, device_token_hash=None)
    )


def issue_intake_code(db: Session, encounter: Encounter, settings: Settings) -> IntakeSession:
    """Replace any live session with a fresh code. Caller commits.

    The channel is set when a device starts the session (kiosk or patient_phone);
    "kiosk" is only the stored placeholder until then.
    """
    cancel_live_sessions(db, encounter.id)
    for _ in range(5):
        code = new_code(6)
        if db.scalar(select(IntakeSession.id).where(IntakeSession.code == code)) is None:
            break
    else:  # pragma: no cover - 25^6 codes; collisions are vanishingly rare
        raise IntegrityError("intake code", {}, Exception("could not allocate a unique code"))
    session = IntakeSession(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        code=code,
        channel=KIOSK,
        status=SESSION_ISSUED,
        respondent="patient",
        identity_attempts=0,
        expires_at=utcnow() + timedelta(minutes=settings.intake_code_ttl_minutes),
        confirmed_question_ids=[],
    )
    db.add(session)
    db.flush()
    return session


def intake_link_path(code: str) -> str:
    """Path the QR code points to on the web app (host added by the frontend)."""
    return f"/i/{code}"
