"""Patient-facing intake (Intake Code / X-Intake-Token), consent, answers, help, submit.

Also the staff-side entry points that touch Original Answers: staff-assisted start and
corrections / voids of answers.

Privacy: nothing about the patient is returned before the year-of-birth check succeeds, and
a wrong code and a wrong year get exactly the same response.
"""

import logging
import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import AppSettings, CurrentUser, DbSession, get_owned, not_found, require_roles
from app.core.config import Settings
from app.core.errors import api_error
from app.core.security import hash_token, new_code, new_token
from app.models import Clinic, ConsentRecord, Encounter, IntakeAnswer, IntakeSession, Patient
from app.models.constants import (
    ANSWERED,
    AWAITING_REVIEW,
    CANCELLED,
    CLINICIAN,
    CONSENT_INTAKE,
    DONT_KNOW,
    INPUT_TYPED,
    INPUT_VOICE,
    INTAKE_IN_PROGRESS,
    INTAKE_SUBMITTED,
    MANUAL_INTAKE,
    NEEDS_STAFF_ASSISTANCE,
    NOT_REACHED,
    PREFER_NOT_TO_ANSWER,
    REGISTRATION_STAFF,
    REVIEW_IN_PROGRESS,
    REVIEWED,
    SESSION_ACTIVE,
    SESSION_CANCELLED,
    SESSION_EXPIRED,
    SESSION_ISSUED,
    SESSION_SUBMITTED,
    STAFF_ASSISTED,
    WAITING_FOR_INTAKE,
)
from app.schemas.intake import (
    AnswerIn,
    ConfirmIn,
    ConsentIn,
    CorrectionIn,
    IntakeStart,
    LanguageIn,
    StaffStart,
    TurnAnswerIn,
    VoidIn,
)
from app.services import (
    audit,
    drafts,
    interview_service,
    patient_sheet,
    safety_rules,
    voice_service,
)
from app.services import intake_service as svc
from app.services import questionnaire_engine as engine
from app.services.clock import as_utc, utcnow
from app.services.encounter_status import can_transition, change_status
from app.services.intake_codes import cancel_live_sessions

logger = logging.getLogger("app.intake")

router = APIRouter(tags=["intake"])

INTAKE_STAFF = require_roles(REGISTRATION_STAFF, CLINICIAN)
IntakeStaff = Annotated[CurrentUser, Depends(INTAKE_STAFF)]
STARTABLE = (WAITING_FOR_INTAKE, NEEDS_STAFF_ASSISTANCE, INTAKE_IN_PROGRESS)
# Visit statuses in which a report already exists and is (or was) under review.
LATE_ANSWER_STATUSES = (INTAKE_SUBMITTED, AWAITING_REVIEW, REVIEW_IN_PROGRESS, REVIEWED)


def get_intake_session(
    db: DbSession,
    settings: AppSettings,
    x_intake_token: Annotated[str | None, Header()] = None,
) -> IntakeSession:
    return svc.load_session_from_token(db, x_intake_token, settings)


PatientSession = Annotated[IntakeSession, Depends(get_intake_session)]


def _invalid_code() -> HTTPException:
    return HTTPException(status_code=400, detail=svc.INVALID_CODE_MESSAGE)


def _new_session_token(session: IntakeSession) -> str:
    token = new_token()
    session.device_token_hash = hash_token(token)
    return token


def _default_language(clinic: Clinic, patient: Patient) -> str:
    languages = svc.clinic_languages(clinic)
    if patient.preferred_language in languages:
        return patient.preferred_language
    return "hi" if "hi" in languages else (languages[0] if languages else "en")


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------


@router.post("/intake/start")
def start_intake(body: IntakeStart, request: Request, db: DbSession, settings: AppSettings) -> dict:
    limiter = request.app.state.intake_start_limiter
    client_key = request.client.host if request.client else "unknown"
    if limiter.is_blocked(client_key):
        raise api_error(
            429,
            "Too many attempts from this device. Please ask a staff member for help.",
            "rate_limited",
        )
    try:
        return _start_intake(body, db, settings)
    except HTTPException as exc:
        # 400: wrong or unusable code, or wrong year of birth. 409 code_in_use: the guess hit
        # a live code, which also counts (D-14) so the reply cannot be probed without limit.
        if exc.status_code in (400, 409):
            limiter.record_failure(client_key)
        raise


def _start_intake(body: IntakeStart, db, settings: Settings) -> dict:
    code = body.code.strip().upper()
    session = db.scalar(select(IntakeSession).where(IntakeSession.code == code).with_for_update())
    if session is None:
        raise _invalid_code()
    now = utcnow()
    expired = as_utc(session.expires_at) <= now
    if session.status == SESSION_ACTIVE and not expired:
        raise api_error(
            409,
            "This code is already in use. Please ask staff for a new code.",
            "code_in_use",
        )
    if session.status != SESSION_ISSUED or expired:
        if session.status == SESSION_ISSUED and expired:
            session.status = SESSION_EXPIRED
            db.commit()
        raise _invalid_code()

    encounter = db.get(Encounter, session.encounter_id)
    patient = db.get(Patient, encounter.patient_id)
    clinic = db.get(Clinic, session.clinic_id)
    if body.birth_year != patient.birth_year:
        session.identity_attempts = (session.identity_attempts or 0) + 1
        locked = session.identity_attempts >= settings.max_identity_attempts
        if locked:
            interview_service.skip_open_turns(db, session)
            session.status = SESSION_CANCELLED
            session.device_token_hash = None
        audit.record(
            db,
            action="intake.identity_failed",
            clinic_id=session.clinic_id,
            actor_type="patient",
            target_type="intake_session",
            target_id=session.id,
            details={"attempts": session.identity_attempts, "locked": locked},
        )
        db.commit()
        raise _invalid_code()
    if encounter.status not in STARTABLE:
        raise _invalid_code()
    if svc.is_minor(clinic, patient.birth_year):
        raise api_error(
            403,
            "Please ask a staff member to help you with this form.",
            "staff_assist_required",
        )

    token = _new_session_token(session)
    session.status = SESSION_ACTIVE
    session.channel = body.channel
    session.respondent = "patient"
    session.started_at = now
    session.last_activity_at = now
    session.language = session.language or _default_language(clinic, patient)
    svc.move_to_in_progress(db, encounter, "patient", None)
    audit.record(
        db,
        action="intake.start",
        clinic_id=session.clinic_id,
        actor_type="patient",
        target_type="intake_session",
        target_id=session.id,
        details={"channel": body.channel, "encounter_id": str(encounter.id)},
    )
    db.commit()
    return {"intake_token": token, "session": svc.build_session_view(db, session, settings)}


@router.post("/intake/staff-start")
def staff_start_intake(
    body: StaffStart, current: IntakeStaff, db: DbSession, settings: AppSettings
) -> dict:
    try:
        encounter_id = uuid.UUID(body.encounter_id)
    except ValueError as exc:
        raise not_found() from exc
    encounter = get_owned(db, Encounter, encounter_id, current.clinic_id)
    if encounter.status not in STARTABLE:
        raise api_error(
            409,
            "Staff-assisted intake can only start for a visit that is waiting for intake, "
            "in progress or needs staff assistance.",
            "invalid_status",
        )
    patient = db.get(Patient, encounter.patient_id)
    if svc.is_minor(current.clinic, patient.birth_year) and body.respondent != "guardian":
        raise api_error(
            422,
            "This patient may be under 18 (judged from the year of birth). A parent or guardian "
            "must answer with staff help.",
            "guardian_required",
        )
    svc.encounter_version(db, encounter)
    cancel_live_sessions(db, encounter.id)
    now = utcnow()
    session = IntakeSession(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        # Never shown or typed: staff sessions are opened by token only.
        code=new_code(12),
        channel=STAFF_ASSISTED,
        status=SESSION_ACTIVE,
        language=_default_language(current.clinic, patient),
        respondent=body.respondent,
        identity_attempts=0,
        staff_user_id=current.id,
        expires_at=now + timedelta(minutes=settings.intake_code_ttl_minutes),
        started_at=now,
        last_activity_at=now,
        confirmed_question_ids=[],
    )
    token = _new_session_token(session)
    db.add(session)
    db.flush()
    svc.move_to_in_progress(db, encounter, "staff", current.id)
    audit.record(
        db,
        action="intake.staff_start",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="intake_session",
        target_id=session.id,
        details={"respondent": body.respondent, "encounter_id": str(encounter.id)},
    )
    db.commit()
    return {"intake_token": token, "session": svc.build_session_view(db, session, settings)}


# ---------------------------------------------------------------------------
# Session, language, consent
# ---------------------------------------------------------------------------


@router.get("/intake/session")
def get_session(session: PatientSession, db: DbSession, settings: AppSettings) -> dict:
    view = svc.build_session_view(db, session, settings)
    db.commit()  # last_activity_at
    return view


@router.post("/intake/language")
def set_language(
    body: LanguageIn, session: PatientSession, db: DbSession, settings: AppSettings
) -> dict:
    clinic = db.get(Clinic, session.clinic_id)
    if body.language not in svc.clinic_languages(clinic):
        raise HTTPException(status_code=422, detail="This language is not available here.")
    session.language = body.language
    actor_type, actor_id = svc.actor_for(session)
    audit.record(
        db,
        action="intake.language",
        clinic_id=session.clinic_id,
        actor_type=actor_type,
        actor_user_id=actor_id,
        target_type="intake_session",
        target_id=session.id,
        details={"language": body.language},
    )
    db.commit()
    return svc.build_session_view(db, session, settings)


@router.post("/intake/consent")
def record_consent(
    body: ConsentIn, session: PatientSession, db: DbSession, settings: AppSettings
) -> dict:
    clinic = db.get(Clinic, session.clinic_id)
    if body.language not in svc.clinic_languages(clinic):
        raise HTTPException(status_code=422, detail="This language is not available here.")
    notice = svc.latest_notice(db, session.clinic_id)
    if notice is None:
        raise api_error(
            409,
            "No privacy notice has been published. Please ask staff for help.",
            "no_privacy_notice",
        )
    existing = svc.session_consent(db, session)
    if existing is not None and existing.decision == "accepted" and body.decision == "accepted":
        session.language = body.language
        db.commit()
        return svc.build_session_view(db, session, settings)

    actor_type, actor_id = svc.actor_for(session)
    db.add(
        ConsentRecord(
            id=uuid.uuid4(),
            clinic_id=session.clinic_id,
            encounter_id=session.encounter_id,
            intake_session_id=session.id,
            privacy_notice_id=notice.id,
            language=body.language,
            decision=body.decision,
            channel=session.channel,
            respondent=session.respondent,
            staff_user_id=session.staff_user_id,
            scope=CONSENT_INTAKE,
        )
    )
    audit.record(
        db,
        action="consent.recorded",
        clinic_id=session.clinic_id,
        actor_type=actor_type,
        actor_user_id=actor_id,
        target_type="encounter",
        target_id=session.encounter_id,
        details={
            "decision": body.decision,
            "notice_version": notice.version_no,
            "channel": session.channel,
            "respondent": session.respondent,
        },
    )
    if body.decision == "declined":
        interview_service.skip_open_turns(db, session)
        session.status = SESSION_CANCELLED
        session.device_token_hash = None
        encounter = db.get(Encounter, session.encounter_id)
        if encounter.status != MANUAL_INTAKE and can_transition(encounter.status, MANUAL_INTAKE):
            change_status(
                db,
                encounter,
                MANUAL_INTAKE,
                actor_type=actor_type,
                actor_user_id=actor_id,
                reason="Consent declined",
            )
        db.commit()
        return {"status": "declined"}
    session.language = body.language
    db.commit()
    return svc.build_session_view(db, session, settings)


# ---------------------------------------------------------------------------
# Answers
# ---------------------------------------------------------------------------


@router.put("/intake/answers/{question_id}")
def save_answer(
    question_id: str,
    body: AnswerIn,
    session: PatientSession,
    db: DbSession,
    settings: AppSettings,
) -> dict:
    svc.require_consent(db, session)
    encounter = db.get(Encounter, session.encounter_id)
    definition = svc.encounter_version(db, encounter).definition
    _question, value = svc.validate_for_question(
        definition, question_id, body.answer_state, body.value
    )
    rows = svc.current_answer_rows(db, encounter.id)
    visible = engine.visible_question_ids(definition, svc.answers_map(rows))
    if question_id not in visible:
        raise api_error(
            409, "This question is not shown for your earlier answers.", "question_not_visible"
        )
    actor_type, actor_id = svc.actor_for(session)
    previous = rows.get(question_id)
    transcript = None
    if body.voice_transcript_id is not None:
        transcript = voice_service.transcript_for_answer(
            db, session, question_id, body.voice_transcript_id, body.answer_state, previous
        )
    # Identical content is not a new Original Answer, even if it now came from a recording
    # (input_mode is provenance, not content); the transcript is still marked used.
    unchanged = (
        previous is not None
        and previous.answer_state == body.answer_state
        and previous.value == value
    )
    if transcript is not None:
        voice_service.mark_used(transcript)
    if unchanged:
        answer = previous
    else:
        answer = svc.save_answer(
            db,
            encounter=encounter,
            question_id=question_id,
            answer_state=body.answer_state,
            value=value,
            language=session.language or "en",
            channel=session.channel,
            intake_session_id=session.id,
            staff_id=session.staff_user_id if session.channel == STAFF_ASSISTED else None,
            previous=previous,
            input_mode=INPUT_VOICE if transcript is not None else INPUT_TYPED,
            voice_transcript_id=transcript.id if transcript is not None else None,
        )
        # A changed answer must be confirmed again on the review screen.
        if question_id in (session.confirmed_question_ids or []):
            session.confirmed_question_ids = [
                q for q in session.confirmed_question_ids if q != question_id
            ]
        audit.record(
            db,
            action="intake.answer_saved",
            clinic_id=session.clinic_id,
            actor_type=actor_type,
            actor_user_id=actor_id,
            target_type="intake_answer",
            target_id=answer.id,
            details={
                "question_id": question_id,
                "answer_state": body.answer_state,
                "changed": previous is not None,
                "input_mode": answer.input_mode,
                "voice_transcript_id": str(transcript.id) if transcript is not None else None,
            },
        )
    instructions = safety_rules.evaluate_answer(
        db,
        encounter,
        answer,
        settings,
        actor_type=actor_type,
        actor_user_id=actor_id,
        raise_alerts=not unchanged,
    )
    # The current answers are the ones read above with this question's row replaced (the
    # session row is locked, so no other save of this session ran in between); no re-query.
    rows[question_id] = answer
    answers = svc.answers_map(rows)
    late = not unchanged and encounter.status in LATE_ANSWER_STATUSES
    db.commit()
    if late:
        # An answer added after the report was made (D-2): rebuild the draft.
        _after_answers_changed(db, encounter, settings)
    return {
        "answer_id": str(answer.id),
        "visible_question_ids": engine.visible_question_ids(definition, answers),
        "next_question_id": engine.next_question_id(definition, answers, question_id),
        "safety_instructions": instructions,
    }


# ---------------------------------------------------------------------------
# Kiosk AI interview (follow-up turns after the main complaint)
# ---------------------------------------------------------------------------


@router.get("/intake/interview/next")
def interview_next(session: PatientSession, db: DbSession, settings: AppSettings) -> dict:
    """The open follow-up turn, a new AI follow-up, or the next fixed question
    (``{kind: "followup" | "questionnaire" | "done"}``). AI problems never fail this call."""
    svc.require_consent(db, session)
    step = interview_service.next_step(db, session, settings)
    db.commit()
    return step


@router.post("/intake/interview/turns/{turn_id}/answer")
def interview_answer(
    turn_id: uuid.UUID,
    body: TurnAnswerIn,
    session: PatientSession,
    db: DbSession,
    settings: AppSettings,
) -> dict:
    svc.require_consent(db, session)
    saved, turn, changed = interview_service.save_turn_answer(
        db,
        session,
        turn_id,
        body.answer_state,
        body.value,
        body.voice_transcript_id,
        choice_index=body.choice_index,
    )
    # Deterministic free-text safety rules (never the AI), before the next follow-up.
    actor_type, actor_id = svc.actor_for(session)
    instructions = safety_rules.evaluate_interview_answer(
        db,
        db.get(Encounter, session.encounter_id),
        saved,
        settings,
        actor_type=actor_type,
        actor_user_id=actor_id,
        raise_alerts=changed,
    )
    answer_id, turn_id_out = str(saved.id), str(turn.id)
    # Store the answer and any alert now: the next step may wait for the AI or fail, and a
    # danger sign must never be lost with it. Then take the session row lock again, as
    # next_step expects.
    db.commit()
    session = db.scalar(
        select(IntakeSession)
        .where(IntakeSession.id == session.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    next_view = interview_service.next_step(db, session, settings)
    db.commit()
    return {
        "answer_id": answer_id,
        "turn_id": turn_id_out,
        "next": next_view,
        "safety_instructions": instructions,
    }


@router.post("/intake/help")
def request_help(session: PatientSession, db: DbSession) -> dict:
    now = utcnow()
    session.help_requested_at = now
    encounter = db.get(Encounter, session.encounter_id)
    actor_type, actor_id = svc.actor_for(session)
    if encounter.status != NEEDS_STAFF_ASSISTANCE and can_transition(
        encounter.status, NEEDS_STAFF_ASSISTANCE
    ):
        change_status(
            db,
            encounter,
            NEEDS_STAFF_ASSISTANCE,
            actor_type=actor_type,
            actor_user_id=actor_id,
            reason="Help requested during intake",
        )
    audit.record(
        db,
        action="intake.help_requested",
        clinic_id=session.clinic_id,
        actor_type=actor_type,
        actor_user_id=actor_id,
        target_type="intake_session",
        target_id=session.id,
        details={"channel": session.channel},
    )
    db.commit()
    return {"status": "help_requested"}


@router.post("/intake/confirm")
def confirm_answers(
    body: ConfirmIn, session: PatientSession, db: DbSession, settings: AppSettings
) -> dict:
    svc.require_consent(db, session)
    encounter = db.get(Encounter, session.encounter_id)
    definition = svc.encounter_version(db, encounter).definition
    rows = svc.current_answer_rows(db, encounter.id)
    visible = engine.visible_question_ids(definition, svc.answers_map(rows))
    critical = set(engine.critical_question_ids(definition, visible))
    refused = [
        {"question_id": qid} for qid in body.question_ids if qid not in critical or qid not in rows
    ]
    if refused:
        raise api_error(
            422,
            "Only answered important questions can be confirmed.",
            "cannot_confirm",
            refused,
        )
    confirmed = list(session.confirmed_question_ids or [])
    for qid in body.question_ids:
        if qid not in confirmed:
            confirmed.append(qid)
    session.confirmed_question_ids = confirmed
    actor_type, actor_id = svc.actor_for(session)
    audit.record(
        db,
        action="intake.confirmed",
        clinic_id=session.clinic_id,
        actor_type=actor_type,
        actor_user_id=actor_id,
        target_type="intake_session",
        target_id=session.id,
        details={"question_ids": list(body.question_ids)},
    )
    db.commit()
    return svc.build_session_view(db, session, settings)


class SubmitRequest(BaseModel):
    # Staff-assisted sessions: staff confirm they read the critical answers back to the patient.
    read_back_confirmed: bool = False


@router.post("/intake/submit")
def submit_intake(
    session: PatientSession,
    db: DbSession,
    settings: AppSettings,
    body: SubmitRequest | None = None,
) -> dict:
    svc.require_consent(db, session)
    read_back = bool(body and body.read_back_confirmed)
    if session.channel == STAFF_ASSISTED and not read_back:
        raise api_error(
            422,
            "Please confirm that you read the important answers back to the patient.",
            "read_back_required",
        )
    encounter = db.get(Encounter, session.encounter_id)
    if encounter.status not in (INTAKE_IN_PROGRESS, NEEDS_STAFF_ASSISTANCE):
        raise api_error(409, "This form cannot be submitted now. Please ask staff for help.")
    definition = svc.encounter_version(db, encounter).definition
    rows = svc.current_answer_rows(db, encounter.id)
    visible = engine.visible_question_ids(definition, svc.answers_map(rows))
    confirmed = set(session.confirmed_question_ids or [])
    missing = [
        {"question_id": qid}
        for qid in engine.critical_question_ids(definition, visible)
        if qid not in confirmed
        and not (qid in rows and rows[qid].answer_state in (DONT_KNOW, PREFER_NOT_TO_ANSWER))
    ]
    if missing:
        raise api_error(
            422,
            "Please check and confirm your important answers before sending.",
            "confirmation_required",
            missing,
        )
    actor_type, actor_id = svc.actor_for(session)
    not_reached = [qid for qid in visible if qid not in rows]
    for qid in not_reached:
        svc.save_answer(
            db,
            encounter=encounter,
            question_id=qid,
            answer_state=NOT_REACHED,
            value=None,
            language=session.language or "en",
            channel=session.channel,
            intake_session_id=session.id,
            staff_id=session.staff_user_id if session.channel == STAFF_ASSISTED else None,
        )
    # Recordings the speaker never confirmed are not kept.
    voice_service.discard_unused(db, session, settings)
    # An AI follow-up the patient did not answer is closed (the answers given are kept).
    interview_service.skip_open_turns(db, session)
    now = utcnow()
    session.status = SESSION_SUBMITTED
    session.submitted_at = now
    session.device_token_hash = None
    if encounter.status == NEEDS_STAFF_ASSISTANCE:
        change_status(
            db, encounter, INTAKE_IN_PROGRESS, actor_type=actor_type, actor_user_id=actor_id
        )
    change_status(db, encounter, INTAKE_SUBMITTED, actor_type=actor_type, actor_user_id=actor_id)
    audit.record(
        db,
        action="intake.submitted",
        clinic_id=session.clinic_id,
        actor_type=actor_type,
        actor_user_id=actor_id,
        target_type="encounter",
        target_id=encounter.id,
        details={
            "channel": session.channel,
            "answered_count": len(rows),
            "not_reached_count": len(not_reached),
            "read_back_confirmed": read_back,
        },
    )
    db.commit()
    try:
        drafts.on_intake_submitted(db, encounter, settings)
    except Exception:  # the submission is saved; drafting problems must not reach the patient
        db.rollback()
        logger.exception("Draft creation failed after intake submission")
    result = {"status": "submitted"}
    # Kiosk interview only: the kiosk swaps this single-use token for the printed sheet.
    clinic = db.get(Clinic, session.clinic_id)
    if interview_service.interview_enabled(session, clinic):
        try:
            result["sheet_token"] = patient_sheet.issue_token(db, session)
            db.commit()
        except Exception:  # the submission is saved; staff can print the sheet
            db.rollback()
            result.pop("sheet_token", None)
            logger.exception("Sheet token could not be issued after intake submission")
    return result


@router.post("/intake/sheet")
def printed_sheet(
    request: Request,
    db: DbSession,
    settings: AppSettings,
    x_sheet_token: Annotated[str | None, Header()] = None,
) -> Response:
    """The kiosk's printed patient sheet. The single-use sheet token is the only credential."""
    # Failed claims count in the per-device intake limiter (guessing protection).
    limiter = request.app.state.intake_start_limiter
    client_key = request.client.host if request.client else "unknown"
    if limiter.is_blocked(client_key):
        raise api_error(
            429,
            "Too many attempts from this device. Please ask a staff member for help.",
            "rate_limited",
        )
    try:
        pdf = patient_sheet.print_for_token(db, x_sheet_token, settings)
    except HTTPException as exc:
        if exc.status_code == 410:
            limiter.record_failure(client_key)
        raise
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="patient-sheet.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/intake/end")
def end_intake(session: PatientSession, db: DbSession, settings: AppSettings) -> dict:
    voice_service.discard_unused(db, session, settings)
    interview_service.skip_open_turns(db, session)
    session.status = SESSION_EXPIRED
    session.device_token_hash = None
    encounter = db.get(Encounter, session.encounter_id)
    actor_type, actor_id = svc.actor_for(session)
    if encounter.status == INTAKE_IN_PROGRESS:
        change_status(
            db,
            encounter,
            WAITING_FOR_INTAKE,
            actor_type=actor_type,
            actor_user_id=actor_id,
            reason="Intake ended before submission",
        )
    audit.record(
        db,
        action="intake.ended",
        clinic_id=session.clinic_id,
        actor_type=actor_type,
        actor_user_id=actor_id,
        target_type="intake_session",
        target_id=session.id,
        details={"channel": session.channel},
    )
    db.commit()
    return {"status": "ended"}


# ---------------------------------------------------------------------------
# Staff corrections of Original Answers
# ---------------------------------------------------------------------------


def _owned_current_answer(
    db, current: CurrentUser, encounter_id: uuid.UUID, answer_id: uuid.UUID
) -> tuple[Encounter, IntakeAnswer]:
    encounter = get_owned(db, Encounter, encounter_id, current.clinic_id)
    answer = db.scalar(select(IntakeAnswer).where(IntakeAnswer.id == answer_id).with_for_update())
    if answer is None or answer.encounter_id != encounter.id:
        raise not_found()
    if encounter.status == CANCELLED:
        raise api_error(409, "Answers of a cancelled visit cannot be changed.")
    if answer.superseded_by_id is not None or answer.voided_at is not None:
        raise api_error(
            409,
            "This answer has already been corrected or voided. Reload and use the current answer.",
            "stale",
        )
    return encounter, answer


def _answer_payload(answer: IntakeAnswer) -> dict:
    return {
        "answer_id": str(answer.id),
        "question_id": answer.question_id,
        "answer_state": answer.answer_state,
        "value": answer.value,
        "superseded_by_id": str(answer.superseded_by_id) if answer.superseded_by_id else None,
        "voided": answer.voided_at is not None,
        "void_reason": answer.void_reason,
        "correction_reason": answer.correction_reason,
    }


def _after_answers_changed(db, encounter: Encounter, settings: Settings) -> None:
    try:
        drafts.on_answers_changed(db, encounter, settings)
    except Exception:  # the correction is saved; report bookkeeping is retried by staff
        db.rollback()
        logger.exception("Report update failed after an answer correction")


@router.post("/encounters/{encounter_id}/answers/{answer_id}/correct")
def correct_answer(
    encounter_id: uuid.UUID,
    answer_id: uuid.UUID,
    body: CorrectionIn,
    current: IntakeStaff,
    db: DbSession,
    settings: AppSettings,
) -> dict:
    if body.answer_state == ANSWERED and body.value is None:
        raise HTTPException(status_code=422, detail="Please give the corrected answer.")
    encounter, old = _owned_current_answer(db, current, encounter_id, answer_id)
    definition = svc.encounter_version(db, encounter).definition
    _question, value = svc.validate_for_question(
        definition, old.question_id, body.answer_state, body.value
    )
    new = svc.save_answer(
        db,
        encounter=encounter,
        question_id=old.question_id,
        answer_state=body.answer_state,
        value=value,
        language=old.language,
        channel=STAFF_ASSISTED,
        intake_session_id=None,
        staff_id=current.id,
        correction_reason=body.reason,
        previous=old,
    )
    audit.record(
        db,
        action="answer.correct",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="intake_answer",
        target_id=new.id,
        details={
            "encounter_id": str(encounter.id),
            "question_id": old.question_id,
            "superseded_answer_id": str(old.id),
        },
    )
    safety_rules.evaluate_answer(
        db, encounter, new, settings, actor_type="staff", actor_user_id=current.id
    )
    db.commit()
    payload = _answer_payload(new)
    _after_answers_changed(db, encounter, settings)
    return payload


@router.post("/encounters/{encounter_id}/answers/{answer_id}/void")
def void_answer(
    encounter_id: uuid.UUID,
    answer_id: uuid.UUID,
    body: VoidIn,
    current: IntakeStaff,
    db: DbSession,
    settings: AppSettings,
) -> dict:
    encounter, answer = _owned_current_answer(db, current, encounter_id, answer_id)
    # Database clock, like created_at: report versions are compared with answer changes.
    answer.voided_at = func.now()
    answer.voided_by_id = current.id
    answer.void_reason = body.reason
    audit.record(
        db,
        action="answer.void",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="intake_answer",
        target_id=answer.id,
        details={"encounter_id": str(encounter.id), "question_id": answer.question_id},
    )
    db.commit()
    payload = _answer_payload(answer)
    _after_answers_changed(db, encounter, settings)
    return payload
