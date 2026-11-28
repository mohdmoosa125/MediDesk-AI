"""Patient intake: token sessions, the session view, consent and Original Answers.

Original Answers are never edited. A changed or corrected answer is a NEW row; the old row
only gets `superseded_by_id` (or the void fields). The partial unique index
`uq_intake_answers_current` allows one current row per (encounter, question), and the
self-referencing foreign key is not deferrable, so `insert_answer` does it in three steps
inside one transaction (see there).
"""

import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import api_error
from app.core.security import hash_token
from app.models import (
    Clinic,
    ConsentRecord,
    Department,
    Encounter,
    IntakeAnswer,
    IntakeSession,
    Patient,
    PrivacyNotice,
    QuestionnaireVersion,
)
from app.models.constants import (
    CONSENT_INTAKE,
    CONSENT_VOICE,
    INPUT_TYPED,
    INTAKE_IN_PROGRESS,
    PATIENT_PHONE,
    RULE_PLACEHOLDER,
    SESSION_ACTIVE,
    SESSION_EXPIRED,
    STAFF_ASSISTED,
    WAITING_FOR_INTAKE,
)
from app.providers.stt_base import DISABLED, provider_name
from app.services import audit, safety_rules
from app.services import questionnaire_engine as engine
from app.services.clock import as_utc, local_today, utcnow
from app.services.encounter_status import can_transition, change_status

INVALID_CODE_MESSAGE = "This code is not valid. Please ask staff for help."
EXPIRED_MESSAGE = "This form has timed out. Please ask staff for a new code."
NOT_OPEN_MESSAGE = "This form is no longer open. Please ask staff for help."
ADULT_AGE = 18
# Server-side idle limit of staff-assisted sessions (patient channels: phone_idle_minutes).
STAFF_ASSISTED_IDLE_MINUTES = 30


def clinic_languages(clinic: Clinic) -> list[str]:
    return [x for x in (clinic.supported_languages or "").split(",") if x]


# Bilingual patient screens (story 9): the pair shown together.
BILINGUAL_PAIR = ("en", "hi")


def other_language(clinic: Clinic, language: str | None) -> str | None:
    """Second display language: the other of en/hi when the Facility offers both and the
    session language is one of them; else None (monolingual)."""
    languages = clinic_languages(clinic)
    if language not in BILINGUAL_PAIR or not all(x in languages for x in BILINGUAL_PAIR):
        return None
    return BILINGUAL_PAIR[1] if language == BILINGUAL_PAIR[0] else BILINGUAL_PAIR[0]


def is_minor(clinic: Clinic, birth_year: int) -> bool:
    """Only the birth year is known, so use the youngest possible age: someone born in
    `birth_year` may not have had this year's birthday yet. The borderline year (turning 18
    this year) therefore counts as a minor and needs staff help (D-9). Display ages are not
    affected."""
    youngest_possible_age = local_today(clinic.timezone).year - birth_year - 1
    return youngest_possible_age < ADULT_AGE


def idle_limit(session: IntakeSession, settings: Settings) -> timedelta:
    """Server-side idle limit for every channel (D-13): patient phone and kiosk use
    phone_idle_minutes, staff-assisted sessions 30 minutes."""
    if session.channel == STAFF_ASSISTED:
        return timedelta(minutes=STAFF_ASSISTED_IDLE_MINUTES)
    return timedelta(minutes=settings.phone_idle_minutes)


def actor_for(session: IntakeSession) -> tuple[str, uuid.UUID | None]:
    """Audit actor: the staff member in a staff-assisted session, otherwise the patient."""
    if session.channel == STAFF_ASSISTED and session.staff_user_id:
        return "staff", session.staff_user_id
    return "patient", None


# ---------------------------------------------------------------------------
# Token sessions
# ---------------------------------------------------------------------------


def expire_session(db: Session, session: IntakeSession, *, reason: str) -> None:
    """Close a session (answers kept); the visit goes back to waiting_for_intake."""
    from app.services import interview_service  # interview_service imports this module

    interview_service.skip_open_turns(db, session)
    session.status = SESSION_EXPIRED
    session.device_token_hash = None
    encounter = db.get(Encounter, session.encounter_id)
    if encounter is not None and encounter.status == INTAKE_IN_PROGRESS:
        change_status(db, encounter, WAITING_FOR_INTAKE, actor_type="system", reason=reason)
    audit.record(
        db,
        action="intake.expired",
        clinic_id=session.clinic_id,
        actor_type="system",
        target_type="intake_session",
        target_id=session.id,
        details={"reason": reason, "channel": session.channel},
    )


def expiry_reason(session: IntakeSession, settings: Settings, now) -> str | None:
    """Why an active session must be closed now ("code_expired", "phone_idle", "kiosk_idle",
    "staff_assisted_idle"), or None while it is still usable."""
    if as_utc(session.expires_at) <= now:
        return "code_expired"
    if (
        session.last_activity_at is not None
        and as_utc(session.last_activity_at) + idle_limit(session, settings) <= now
    ):
        return "phone_idle" if session.channel == PATIENT_PHONE else f"{session.channel}_idle"
    return None


def close_expired(db: Session, session: IntakeSession, settings: Settings, reason: str) -> None:
    """Expire the session and discard its unconfirmed voice transcripts (never kept without
    the speaker's confirmation). Used on the next request and by the housekeeping sweep."""
    from app.services import voice_service  # voice_service imports this module

    voice_service.discard_unconfirmed_of_session(db, session, settings, "session_expired")
    expire_session(db, session, reason=reason)


def load_session_from_token(db: Session, token: str | None, settings: Settings) -> IntakeSession:
    """Resolve X-Intake-Token to an active session or raise 401. Updates last_activity_at."""
    if not token:
        raise api_error(401, NOT_OPEN_MESSAGE, "intake_invalid")
    session = db.scalar(
        select(IntakeSession)
        .where(IntakeSession.device_token_hash == hash_token(token))
        .with_for_update()
    )
    if session is None or session.status != SESSION_ACTIVE:
        raise api_error(401, NOT_OPEN_MESSAGE, "intake_invalid")
    now = utcnow()
    reason = expiry_reason(session, settings, now)
    if reason is not None:
        close_expired(db, session, settings, reason)
        db.commit()
        raise api_error(401, EXPIRED_MESSAGE, "intake_expired")
    session.last_activity_at = now
    return session


# ---------------------------------------------------------------------------
# Lookups
# ---------------------------------------------------------------------------


def current_answer_rows(db: Session, encounter_id: uuid.UUID) -> dict[str, IntakeAnswer]:
    rows = db.scalars(
        select(IntakeAnswer).where(
            IntakeAnswer.encounter_id == encounter_id,
            IntakeAnswer.superseded_by_id.is_(None),
            IntakeAnswer.voided_at.is_(None),
        )
    ).all()
    return {row.question_id: row for row in rows}


def answers_map(rows: dict[str, IntakeAnswer]) -> dict[str, tuple[str, dict | None]]:
    return {qid: (row.answer_state, row.value) for qid, row in rows.items()}


def latest_notice(db: Session, clinic_id: uuid.UUID) -> PrivacyNotice | None:
    return db.scalar(
        select(PrivacyNotice)
        .where(PrivacyNotice.clinic_id == clinic_id, PrivacyNotice.published_at.is_not(None))
        .order_by(PrivacyNotice.version_no.desc())
        .limit(1)
    )


def session_consent(
    db: Session, session: IntakeSession, scope: str = CONSENT_INTAKE
) -> ConsentRecord | None:
    """Latest consent of this session for `scope` ("intake" privacy notice or "voice")."""
    return db.scalar(
        select(ConsentRecord)
        .where(ConsentRecord.intake_session_id == session.id, ConsentRecord.scope == scope)
        .order_by(ConsentRecord.created_at.desc())
        .limit(1)
    )


def voice_consent(db: Session, session: IntakeSession) -> ConsentRecord | None:
    return session_consent(db, session, CONSENT_VOICE)


def voice_available(clinic: Clinic, settings: Settings) -> bool:
    """Voice input is on for the Facility and a speech-to-text provider is configured."""
    return bool(clinic.voice_enabled) and provider_name(settings) != DISABLED


def retention_possible(clinic: Clinic, settings: Settings) -> bool:
    """Audio may be kept (still needs the speaker's accepted voice consent)."""
    return bool(clinic.voice_retain_audio) and bool(settings.voice_audio_dir.strip())


def voice_block(db: Session, session: IntakeSession, clinic: Clinic, settings: Settings) -> dict:
    consent = voice_consent(db, session)
    # Before consent: what the patient will be told. After consent: what they agreed to (audio
    # is kept only if their consent said so and retention is still possible).
    retain = retention_possible(clinic, settings)
    if consent is not None:
        retain = consent.retain_audio is True and retain
    return {
        "enabled": voice_available(clinic, settings),
        "consented": None if consent is None else consent.decision == "accepted",
        "retain_audio": retain,
        # What the consent step would tell the patient now (the Facility's current setting).
        "retain_audio_offered": retention_possible(clinic, settings),
        "max_seconds": settings.voice_max_seconds,
    }


def require_consent(db: Session, session: IntakeSession) -> None:
    consent = session_consent(db, session)
    if consent is None or consent.decision != "accepted":
        raise api_error(
            409, "Please read the privacy notice and choose Accept first.", "consent_required"
        )


def encounter_version(db: Session, encounter: Encounter) -> QuestionnaireVersion:
    version = (
        db.get(QuestionnaireVersion, encounter.questionnaire_version_id)
        if encounter.questionnaire_version_id
        else None
    )
    if version is None:
        raise api_error(
            409,
            "This visit has no questionnaire. Please ask staff for help.",
            "no_questionnaire",
        )
    return version


def notice_view(notice: PrivacyNotice | None) -> dict | None:
    if notice is None:
        return None
    return {
        "id": str(notice.id),
        "version_no": notice.version_no,
        "texts": notice.texts,
        "is_sample": notice.is_sample,
    }


def build_session_view(db: Session, session: IntakeSession, settings: Settings) -> dict:
    encounter = db.get(Encounter, session.encounter_id)
    clinic = db.get(Clinic, session.clinic_id)
    patient = db.get(Patient, encounter.patient_id)
    department = db.get(Department, encounter.department_id)
    version = encounter_version(db, encounter)
    definition = version.definition or {}
    rows = current_answer_rows(db, encounter.id)
    answers = answers_map(rows)
    visible = engine.visible_question_ids(definition, answers)
    consent = session_consent(db, session)
    rules = safety_rules.active_rules(db, clinic.id, settings)
    first_name = (patient.full_name or "").split()
    return {
        "session_id": str(session.id),
        "status": session.status,
        "channel": session.channel,
        "respondent": session.respondent,
        "language": session.language,
        "other_language": other_language(clinic, session.language),
        "expires_at": as_utc(session.expires_at).isoformat(),
        "kiosk_timeout_seconds": clinic.kiosk_timeout_seconds,
        "phone_idle_minutes": settings.phone_idle_minutes,
        "demo_mode": settings.demo_mode,
        "facility_name": clinic.name,
        "patient": {
            "display_name": first_name[0] if first_name else "",
            "token_number": encounter.token_number,
        },
        "department_name": department.name if department else None,
        "languages": clinic_languages(clinic),
        "consent": {
            "decision": consent.decision if consent else None,
            "notice": notice_view(latest_notice(db, clinic.id)),
        },
        "questionnaire": {
            "version_id": str(version.id),
            "is_sample": version.is_sample,
            "title": definition.get("title") or {},
            "questions": engine.questions(definition),
        },
        "answers": {
            qid: {
                "answer_id": str(row.id),
                "answer_state": row.answer_state,
                "value": row.value,
                "input_mode": row.input_mode or INPUT_TYPED,
            }
            for qid, row in rows.items()
        },
        "visible_question_ids": visible,
        "next_question_id": engine.next_question_id(definition, answers),
        "critical_question_ids": engine.critical_question_ids(definition, visible),
        "confirmed_question_ids": list(session.confirmed_question_ids or []),
        "safety_rules": [
            {
                "rule_id": str(rule.id),
                "condition": rule.condition,
                "patient_instruction": rule.patient_instruction,
                "is_placeholder": rule.status == RULE_PLACEHOLDER,
            }
            for rule in rules
        ],
        "help_requested": session.help_requested_at is not None,
        "voice": voice_block(db, session, clinic, settings),
        "interview": _interview_block(db, session, clinic),
    }


def _interview_block(db: Session, session: IntakeSession, clinic: Clinic) -> dict:
    from app.services import interview_service  # interview_service imports this module

    return interview_service.session_block(db, session, clinic)


# ---------------------------------------------------------------------------
# Original Answers
# ---------------------------------------------------------------------------


def insert_answer(db: Session, new: IntakeAnswer, previous: IntakeAnswer | None) -> IntakeAnswer:
    """Insert `new` as the current answer, superseding `previous` (never edited otherwise).

    Order matters: the unique index allows one current row, and superseded_by_id is an
    immediate foreign key. So (1) park the old row by pointing it at itself (it stops being
    current, the FK holds), (2) insert the new row, (3) point the old row at the new one.
    All three statements run in the caller's transaction; nobody sees the parked state.
    """
    if new.id is None:
        new.id = uuid.uuid4()
    if previous is not None:
        previous.superseded_by_id = previous.id
        db.flush()
    db.add(new)
    db.flush()
    if previous is not None:
        previous.superseded_by_id = new.id
        db.flush()
    return new


def save_answer(
    db: Session,
    *,
    encounter: Encounter,
    question_id: str,
    answer_state: str,
    value: dict | None,
    language: str,
    channel: str,
    intake_session_id: uuid.UUID | None,
    staff_id: uuid.UUID | None,
    correction_reason: str | None = None,
    previous: IntakeAnswer | None = None,
    input_mode: str = INPUT_TYPED,
    voice_transcript_id: uuid.UUID | None = None,
) -> IntakeAnswer:
    new = IntakeAnswer(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        intake_session_id=intake_session_id,
        question_id=question_id,
        answer_state=answer_state,
        value=value,
        language=language,
        channel=channel,
        entered_by_staff_id=staff_id,
        correction_reason=correction_reason,
        input_mode=input_mode,
        voice_transcript_id=voice_transcript_id,
    )
    return insert_answer(db, new, previous)


def validate_for_question(definition: dict, question_id: str, answer_state: str, value):
    """Look up the question and validate the value; 404 / 422 in plain language."""
    question = engine.question_map(definition).get(question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="This question is not part of the form.")
    try:
        return question, engine.validate_answer(question, answer_state, value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def move_to_in_progress(
    db: Session, encounter: Encounter, actor_type: str, actor_user_id: uuid.UUID | None
) -> None:
    if encounter.status != INTAKE_IN_PROGRESS and can_transition(
        encounter.status, INTAKE_IN_PROGRESS
    ):
        change_status(
            db, encounter, INTAKE_IN_PROGRESS, actor_type=actor_type, actor_user_id=actor_user_id
        )
