"""Printed patient sheet of the kiosk interview (spec-kiosk-ai-interview, story 5).

On submit of a kiosk interview the server issues a single-use **sheet token** (10 minutes; only
its hash is stored, on a ``printed_sheets`` row that has no version yet). The kiosk swaps the
token for the PDF: the request waits up to ``sheet_ai_wait_seconds`` for a running AI draft, then
prints the report's current version (the Basic Draft when the AI is slow or failed). Every print
is a ``printed_sheets`` row with the version id and content SHA-256; staff reprint the same
version. Audit details carry ids, the fingerprint and the kind only, never patient text.
"""

import logging
import threading
import time
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import api_error
from app.core.security import hash_token, new_token
from app.models import (
    Clinic,
    Encounter,
    IntakeAnswer,
    IntakeReport,
    IntakeSession,
    InterviewAnswer,
    InterviewTurn,
    Job,
    Patient,
    PrintedSheet,
    QuestionnaireVersion,
    ReportVersion,
    SafetyAlert,
    SafetyRule,
)
from app.models.constants import (
    ANSWERED,
    JOB_AI_DRAFT,
    JOB_QUEUED,
    JOB_RUNNING,
    KIOSK,
    SHEET_BY_KIOSK,
    SHEET_BY_STAFF,
)
from app.services import audit, safety_rules
from app.services import questionnaire_engine as engine
from app.services.clock import as_utc, utcnow
from app.services.report_pdf import SHEET_LABELS, build_patient_sheet_pdf
from app.services.report_service import FINGERPRINT_CHARS, content_sha256

logger = logging.getLogger("app.sheet")

TOKEN_MINUTES = 10
POLL_SECONDS = 0.5
# At most this many sheet requests wait for the AI at once (each holds a worker thread).
MAX_CONCURRENT_WAITS = 8
_WAIT_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_WAITS)
UNAVAILABLE = "This sheet cannot be printed now. Please ask the reception desk."


def sheet_unavailable():
    return api_error(410, UNAVAILABLE, "sheet_unavailable")


def short_id(sheet: PrintedSheet) -> str:
    return str(sheet.id).split("-")[0].upper()


# ---------------------------------------------------------------------------
# Token
# ---------------------------------------------------------------------------


def issue_token(db: Session, session: IntakeSession) -> str:
    """A fresh single-use token for the kiosk's print request (caller commits)."""
    token = new_token()
    db.add(
        PrintedSheet(
            id=uuid.uuid4(),
            clinic_id=session.clinic_id,
            encounter_id=session.encounter_id,
            printed_by_kind=SHEET_BY_KIOSK,
            sheet_token_hash=hash_token(token),
            token_expires_at=utcnow() + timedelta(minutes=TOKEN_MINUTES),
        )
    )
    db.flush()
    return token


def _claim(db: Session, token: str | None) -> PrintedSheet:
    """The row of a valid, unused, unexpired token, row-locked; else 410."""
    if not token:
        raise sheet_unavailable()
    sheet = db.scalar(
        select(PrintedSheet)
        .where(PrintedSheet.sheet_token_hash == hash_token(token))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        sheet is None
        or sheet.token_used_at is not None
        or sheet.token_expires_at is None
        or as_utc(sheet.token_expires_at) <= utcnow()
    ):
        db.rollback()
        raise sheet_unavailable()
    return sheet


# ---------------------------------------------------------------------------
# Content
# ---------------------------------------------------------------------------


def _ai_job_open(db: Session, encounter_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(Job.id)
            .where(
                Job.encounter_id == encounter_id,
                Job.kind == JOB_AI_DRAFT,
                Job.status.in_((JOB_QUEUED, JOB_RUNNING)),
            )
            .limit(1)
        )
        is not None
    )


def wait_for_ai(db: Session, encounter_id: uuid.UUID, settings: Settings) -> None:
    """Wait (at most ``sheet_ai_wait_seconds``) while the AI draft job of the visit is
    unfinished. Without the background worker nothing would finish it, so do not wait. The
    transaction is ended before every sleep (no connection is held while waiting), and when
    all wait slots are taken the sheet is printed from the version that exists now."""
    if not settings.ai_worker_enabled or settings.sheet_ai_wait_seconds <= 0:
        return
    if not _ai_job_open(db, encounter_id):
        db.rollback()
        return
    if not _WAIT_SLOTS.acquire(blocking=False):
        db.rollback()
        return
    try:
        deadline = time.monotonic() + settings.sheet_ai_wait_seconds
        while True:
            db.commit()  # release the connection while sleeping
            if time.monotonic() >= deadline:
                break
            time.sleep(POLL_SECONDS)
            if not _ai_job_open(db, encounter_id):
                break
    finally:
        _WAIT_SLOTS.release()
        db.rollback()


def _current_version(db: Session, encounter_id: uuid.UUID) -> ReportVersion | None:
    report = db.scalar(
        select(IntakeReport)
        .where(IntakeReport.encounter_id == encounter_id)
        .execution_options(populate_existing=True)
    )
    if report is None or report.current_version_id is None:
        return None
    return db.get(ReportVersion, report.current_version_id, populate_existing=True)


def _language(db: Session, encounter_id: uuid.UUID, *, submitted: bool = False) -> str:
    """Language of the kiosk session: the one that was submitted (it issued the sheet token),
    or the latest kiosk session when staff print."""
    query = select(IntakeSession.language).where(
        IntakeSession.encounter_id == encounter_id,
        IntakeSession.channel == KIOSK,
        IntakeSession.language.is_not(None),
    )
    if submitted:
        query = query.where(IntakeSession.submitted_at.is_not(None)).order_by(
            IntakeSession.submitted_at.desc()
        )
    else:
        query = query.order_by(IntakeSession.created_at.desc())
    language = db.scalar(query.limit(1))
    return language if language in SHEET_LABELS else "en"


SHEET_FOLLOWUP_ANSWER_CHARS = 200


def _short(text: str, limit: int = SHEET_FOLLOWUP_ANSWER_CHARS) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _alert_lines(db: Session, encounter: Encounter, language: str) -> list[str]:
    """Neutral wording of the visit's Safety Alerts ("Patient answered: <answer>").

    When the answer that raised a rule alert was later changed (superseded / voided), the
    rule is checked again against the visit's CURRENT answers (questionnaire, and kiosk
    follow-ups for free-text rules): the line shows the first current answer that still
    matches, and is left out only when nothing current matches (the alert stays for staff)."""
    labels = SHEET_LABELS[language]
    version = (
        db.get(QuestionnaireVersion, encounter.questionnaire_version_id)
        if encounter.questionnaire_version_id
        else None
    )
    questions = engine.question_map(version.definition if version else {})
    lines: list[str] = []
    alerts = db.scalars(
        select(SafetyAlert)
        .where(SafetyAlert.encounter_id == encounter.id)
        .order_by(SafetyAlert.created_at)
    )
    for alert in alerts:
        line = labels["staff_alert"]
        if alert.rule_id is not None:
            rule = db.get(SafetyRule, alert.rule_id)
            shown = ""
            if alert.trigger_interview_answer_id is not None:
                followup = db.get(InterviewAnswer, alert.trigger_interview_answer_id)
                changed = followup is not None and followup.superseded_by_id is not None
                if followup is not None and not changed:
                    shown = _short(safety_rules.interview_answer_text(followup) or "")
            else:
                answer = (
                    db.get(IntakeAnswer, alert.trigger_answer_id)
                    if alert.trigger_answer_id
                    else None
                )
                changed = answer is not None and (
                    answer.superseded_by_id is not None or answer.voided_at is not None
                )
                if answer is not None and not changed:
                    shown = engine.answer_display(
                        questions.get(answer.question_id),
                        answer.answer_state,
                        answer.value,
                        language,
                    )
            if changed:
                match = safety_rules.current_rule_match(db, encounter, rule) if rule else None
                if match is None:
                    continue  # nothing current matches any more; the alert stays for staff
                row = match["answer"]
                shown = (
                    _short(match["answer_text"])
                    if match["kind"] == "followup"
                    else engine.answer_display(
                        questions.get(row.question_id), row.answer_state, row.value, language
                    )
                )
            if not shown:
                shown = rule.name if rule else ""
            if shown:
                line = f"{labels['answered']} {shown}"
        if line not in lines:
            lines.append(line)
    return lines


def _followup_questions(db: Session, content: dict, language: str = "en") -> dict[str, str]:
    """Answer id -> the AI follow-up question it answers, for the history statements; in the
    sheet language when the turn's stored (validated) translation is in it."""
    fields = content.get("fields") or {}
    ids: set[uuid.UUID] = set()
    for statement in fields.get("history_of_present_illness") or []:
        for value in statement.get("source_answer_ids") or []:
            try:
                ids.add(uuid.UUID(str(value)))
            except ValueError:
                continue
    if not ids:
        return {}
    rows = db.execute(
        select(InterviewAnswer.id, InterviewTurn)
        .join(InterviewTurn, InterviewTurn.id == InterviewAnswer.turn_id)
        .where(InterviewAnswer.id.in_(ids))
    ).all()
    from app.services.interview_service import question_in  # imports intake_service

    return {str(answer_id): question_in(turn, language) for answer_id, turn in rows}


# Yes/no gate questions of the sample questionnaire ("Do you take any medicines?"); gates are
# also found from the questionnaire itself (a medicines/allergies question shown "is_yes").
DEFAULT_GATES = {"medications": "q_meds_any", "allergies": "q_allergy_any"}


def _gate_states(db: Session, encounter: Encounter) -> dict[str, str]:
    """Field ("medications" / "allergies") -> what the patient answered to its yes/no gate
    question, from the CURRENT original answers (never from AI text): "said_yes" or
    "said_none" ("no"). A field without an answered gate is left out, so the sheet prints
    "Not answered — ask the patient". A "yes" to any gate wins over a "no" (safer)."""
    version = (
        db.get(QuestionnaireVersion, encounter.questionnaire_version_id)
        if encounter.questionnaire_version_id
        else None
    )
    questions = engine.question_map(version.definition if version else {})
    gates: dict[str, set[str]] = {field: {qid} for field, qid in DEFAULT_GATES.items()}
    for question in questions.values():
        show_if = question.get("show_if") or {}
        if question.get("field") in gates and show_if.get("op") == "is_yes":
            if isinstance(show_if.get("question_id"), str):
                gates[question["field"]].add(show_if["question_id"])
    wanted = set().union(*gates.values())
    rows = db.scalars(
        select(IntakeAnswer).where(
            IntakeAnswer.encounter_id == encounter.id,
            IntakeAnswer.question_id.in_(wanted),
            IntakeAnswer.superseded_by_id.is_(None),
            IntakeAnswer.voided_at.is_(None),
        )
    ).all()
    choices = {
        row.question_id: (row.value or {}).get("choice")
        for row in rows
        if row.answer_state == ANSWERED and isinstance(row.value, dict)
    }
    states: dict[str, str] = {}
    for field, ids in gates.items():
        answered = {choices.get(qid) for qid in ids}
        if "yes" in answered:
            states[field] = "said_yes"
        elif "no" in answered:
            states[field] = "said_none"
    return states


def _render(
    db: Session,
    settings: Settings,
    *,
    sheet: PrintedSheet,
    version: ReportVersion,
    digest: str,
    is_reprint: bool,
    submitted_language: bool = False,
) -> bytes:
    encounter = db.get(Encounter, sheet.encounter_id)
    patient = db.get(Patient, encounter.patient_id)
    clinic = db.get(Clinic, sheet.clinic_id)
    language = _language(db, encounter.id, submitted=submitted_language)
    return build_patient_sheet_pdf(
        content=version.content,
        clinic=clinic,
        patient=patient,
        encounter=encounter,
        language=language,
        alert_lines=_alert_lines(db, encounter, language),
        followup_questions=_followup_questions(db, version.content, language),
        gate_states=_gate_states(db, encounter),
        sheet_id=short_id(sheet),
        fingerprint=digest[:FINGERPRINT_CHARS],
        is_reprint=is_reprint,
        settings=settings,
    )


def _audit(db: Session, sheet: PrintedSheet, action: str, user_id: uuid.UUID | None) -> None:
    audit.record(
        db,
        action=action,
        clinic_id=sheet.clinic_id,
        actor_type="staff" if user_id else "patient",
        actor_user_id=user_id,
        target_type="encounter",
        target_id=sheet.encounter_id,
        details={
            "sheet_id": str(sheet.id),
            "report_version_id": str(sheet.report_version_id),
            "fingerprint": (sheet.content_sha256 or "")[:FINGERPRINT_CHARS],
            "kind": sheet.printed_by_kind,
        },
    )


# ---------------------------------------------------------------------------
# Kiosk print and staff reprint
# ---------------------------------------------------------------------------


def print_for_token(db: Session, token: str | None, settings: Settings) -> bytes:
    """Swap a sheet token for the PDF and record the print. 410 for an unknown, used or
    expired token. A PDF that cannot be built leaves the token unused (nothing is recorded)."""
    sheet = _claim(db, token)
    encounter_id = sheet.encounter_id
    db.commit()  # do not hold the row lock while waiting for the AI draft
    wait_for_ai(db, encounter_id, settings)
    sheet = _claim(db, token)
    version = _current_version(db, encounter_id)
    if version is None:
        db.rollback()
        raise sheet_unavailable()
    digest = content_sha256(version.content)
    try:
        pdf = _render(
            db,
            settings,
            sheet=sheet,
            version=version,
            digest=digest,
            is_reprint=False,
            submitted_language=True,
        )
    except Exception:
        # The token stays unused so the kiosk (or a retry) can still get the sheet.
        db.rollback()
        logger.exception("Patient sheet could not be built")
        raise api_error(503, UNAVAILABLE, "sheet_failed") from None
    now = utcnow()
    sheet.token_used_at = now
    sheet.printed_at = now
    sheet.report_version_id = version.id
    sheet.content_sha256 = digest
    sheet.is_reprint = False
    _audit(db, sheet, "sheet.printed", None)
    db.commit()
    return pdf


def last_printed(db: Session, encounter_id: uuid.UUID) -> PrintedSheet | None:
    return db.scalar(
        select(PrintedSheet)
        .where(PrintedSheet.encounter_id == encounter_id, PrintedSheet.printed_at.is_not(None))
        .order_by(PrintedSheet.printed_at.desc())
        .limit(1)
    )


def reprint(db: Session, encounter: Encounter, user_id: uuid.UUID, settings: Settings) -> bytes:
    """The PDF of the last printed version, marked "Reprint". When nothing was printed yet (the
    kiosk could not print) staff print the report's current version instead: recorded as a
    staff print, not a reprint. 409 ``no_report`` when the visit has no report. The caller has
    checked that the visit belongs to the user's Facility."""
    previous = last_printed(db, encounter.id)
    is_reprint = previous is not None and previous.report_version_id is not None
    if is_reprint:
        version = db.get(ReportVersion, previous.report_version_id)
    else:
        version = _current_version(db, encounter.id)
        if version is None:
            raise api_error(409, "This visit has no report to print yet.", "no_report")
    digest = content_sha256(version.content)
    sheet = PrintedSheet(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        report_version_id=version.id,
        content_sha256=digest,
        printed_at=utcnow(),
        printed_by_kind=SHEET_BY_STAFF,
        printed_by_user_id=user_id,
        is_reprint=is_reprint,
    )
    db.add(sheet)
    db.flush()
    pdf = _render(db, settings, sheet=sheet, version=version, digest=digest, is_reprint=is_reprint)
    _audit(db, sheet, "sheet.reprinted" if is_reprint else "sheet.printed", user_id)
    db.commit()
    return pdf


def sheet_summary(db: Session, encounter_id: uuid.UUID) -> dict | None:
    """For the visit page: when a sheet was last printed (None when never)."""
    sheet = last_printed(db, encounter_id)
    if sheet is None:
        return None
    return {"printed_at": sheet.printed_at, "is_reprint": sheet.is_reprint}
