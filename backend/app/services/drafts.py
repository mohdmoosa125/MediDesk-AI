"""Hooks between intake and reporting.

- on_intake_submitted: build a Basic Draft immediately (never blocked by AI), create the
  Intake Report (version 1) and move the Encounter to awaiting_review; then request the AI
  draft: with AI_WORKER_ENABLED it is queued as a background job (`ai_jobs`), otherwise the
  provider runs inline (v1 behaviour). The clinician's "retry AI" goes the same way.
  An AI Draft becomes the current version only if no clinician has opened the report when
  the draft is stored (also when a background job finishes later); otherwise it waits as a
  "newer AI draft" the clinician may switch to explicitly.
- on_answers_changed: an Original Answer was corrected, voided or added after the report
  was made. An Approved Report becomes needs_rereview, and the report gets a new Basic
  Draft version built from the current answers, labelled "Answers changed after the
  previous version — check again" (the clinician's notes are carried over). Then a fresh AI
  draft is requested through the same path as above (it never replaces a report a
  clinician has opened).
- Versions and drafts made before the latest answer change are out of date: approval and
  "use this draft" refuse them (409 answers_changed, see report_service). An AI result whose
  source answers changed while it was being made is discarded.
- Every report change takes the report row lock (SELECT ... FOR UPDATE), so an approval and
  an answer change are serialised: whichever commits second sees the other's result.

The timestamps compared here all come from the database clock (`now()`, the start of the
writing transaction), never from the application server clock.
"""

import logging
import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    Encounter,
    IntakeAnswer,
    IntakeDraft,
    IntakeReport,
    InterviewAnswer,
    InterviewTurn,
    ReportVersion,
)
from app.models.constants import (
    AWAITING_REVIEW,
    DRAFT_AI,
    DRAFT_BASIC,
    INTAKE_SUBMITTED,
    REPORT_APPROVED,
    REPORT_DRAFT,
    REPORT_NEEDS_REREVIEW,
    REVIEWED,
)
from app.providers.ai_base import PROMPT_VERSION, TURN_QUESTION_PREFIX, organise
from app.schemas.draft import BASIC_LABEL, DraftContent
from app.services import audit
from app.services.ai_service import AIResult, build_payload, run_ai, run_ai_now
from app.services.clock import as_utc
from app.services.encounter_status import can_transition, change_status

logger = logging.getLogger("app.drafts")

ANSWERS_CHANGED_NOTICE = "Answers changed after the previous version — check again"
ANSWERS_CHANGED_LABEL = f"{ANSWERS_CHANGED_NOTICE}. {BASIC_LABEL}"
MAX_NOTE_QUESTIONS = 50


def build_basic_content(payload: dict) -> dict:
    """Basic Draft: the patient's answers mapped to fields as given (no AI, no summary). The
    kiosk AI follow-up answers go to history_of_present_illness verbatim; the Basic Draft
    never suggests tests, even when the payload carries a catalogue."""
    organised = organise(payload, split_lists=False)
    content = {
        "draft_kind": "basic",
        "label": BASIC_LABEL,
        "fields": organised["fields"],
        "missing": organised["missing"],
        "contradictions": [],
        "uncertain": [],
        "summary": None,
        "suggested_tests": [],
        "suggestions_dropped": 0,
        "clinician_note": "",
        "clinician_assessment": "",
    }
    return DraftContent.model_validate(content).to_json()


def get_report(db: Session, encounter_id: uuid.UUID) -> IntakeReport | None:
    return db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter_id))


def lock_report(db: Session, encounter_id: uuid.UUID) -> IntakeReport | None:
    """The Encounter's report, row-locked until the caller commits or rolls back, with fresh
    column values (sessions keep loaded objects across commits)."""
    return db.scalar(
        select(IntakeReport)
        .where(IntakeReport.encounter_id == encounter_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


# ---------------------------------------------------------------------------
# Answer changes
# ---------------------------------------------------------------------------


def _turn_answers(encounter_id: uuid.UUID):
    """Kiosk AI follow-up answers of the Encounter (all rows, current and superseded)."""
    return (
        select(InterviewAnswer, InterviewTurn.id.label("turn_id"))
        .join(InterviewTurn, InterviewTurn.id == InterviewAnswer.turn_id)
        .where(InterviewTurn.encounter_id == encounter_id)
    )


def current_answer_ids(db: Session, encounter_id: uuid.UUID) -> frozenset[uuid.UUID]:
    """Ids of the current Original Answers and current kiosk follow-up answers. Any
    correction, void or new answer changes this set, so it identifies exactly which answers a
    draft was made from."""
    intake = db.scalars(
        select(IntakeAnswer.id).where(
            IntakeAnswer.encounter_id == encounter_id,
            IntakeAnswer.superseded_by_id.is_(None),
            IntakeAnswer.voided_at.is_(None),
        )
    )
    follow_ups = db.scalars(
        select(InterviewAnswer.id)
        .join(InterviewTurn, InterviewTurn.id == InterviewAnswer.turn_id)
        .where(
            InterviewTurn.encounter_id == encounter_id,
            InterviewAnswer.superseded_by_id.is_(None),
        )
    )
    return frozenset([*intake, *follow_ups])


def latest_answer_change(db: Session, encounter_id: uuid.UUID) -> datetime | None:
    """When an Original Answer or a kiosk follow-up answer of the Encounter was last added,
    corrected or voided."""
    created, voided = db.execute(
        select(func.max(IntakeAnswer.created_at), func.max(IntakeAnswer.voided_at)).where(
            IntakeAnswer.encounter_id == encounter_id
        )
    ).one()
    follow_up = db.scalar(
        select(func.max(InterviewAnswer.created_at))
        .join(InterviewTurn, InterviewTurn.id == InterviewAnswer.turn_id)
        .where(InterviewTurn.encounter_id == encounter_id)
    )
    moments = [as_utc(m) for m in (created, voided, follow_up) if m is not None]
    return max(moments) if moments else None


def predates_answers(
    db: Session,
    encounter_id: uuid.UUID,
    created_at: datetime | None,
    latest: datetime | None = None,
) -> bool:
    """True when a version or draft made at `created_at` is older than the latest answer
    change, so it may not show the answers as they are now."""
    if created_at is None:
        return False
    latest = latest if latest is not None else latest_answer_change(db, encounter_id)
    return latest is not None and as_utc(created_at) < latest


def changed_question_ids(db: Session, encounter_id: uuid.UUID, since: datetime | None) -> list[str]:
    """Questions whose answers were added, corrected or voided after `since` (kiosk follow-up
    answers as "turn:<turn id>")."""
    query = select(IntakeAnswer.question_id).where(IntakeAnswer.encounter_id == encounter_id)
    if since is not None:
        query = query.where(or_(IntakeAnswer.created_at > since, IntakeAnswer.voided_at > since))
    out: list[str] = []
    for question_id in db.scalars(query.order_by(IntakeAnswer.created_at, IntakeAnswer.id)):
        if question_id not in out:
            out.append(question_id)
    turns = _turn_answers(encounter_id)
    if since is not None:
        turns = turns.where(InterviewAnswer.created_at > since)
    for _answer, turn_id in db.execute(
        turns.order_by(InterviewAnswer.created_at, InterviewAnswer.id)
    ):
        question_id = f"{TURN_QUESTION_PREFIX}{turn_id}"
        if question_id not in out:
            out.append(question_id)
    return out


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------


def add_version(
    db: Session,
    report: IntakeReport,
    content: dict,
    *,
    source_draft_id: uuid.UUID | None,
    created_by_id: uuid.UUID | None,
) -> ReportVersion:
    """Append an immutable Report Version and make it current (caller audits and commits)."""
    last = db.scalar(
        select(func.max(ReportVersion.version_no)).where(ReportVersion.report_id == report.id)
    )
    version = ReportVersion(
        id=uuid.uuid4(),
        report_id=report.id,
        version_no=(last or 0) + 1,
        content=content,
        source_draft_id=source_draft_id,
        created_by_id=created_by_id,
    )
    db.add(version)
    db.flush()
    report.current_version_id = version.id
    db.flush()
    return version


def _store_basic_draft(db: Session, encounter: Encounter, content: dict) -> IntakeDraft:
    draft = IntakeDraft(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        kind=DRAFT_BASIC,
        content=content,
        provider=None,
        model=None,
        prompt_version=None,
    )
    db.add(draft)
    db.flush()
    audit.record(
        db,
        action="draft.created",
        clinic_id=encounter.clinic_id,
        actor_type="system",
        target_type="encounter",
        target_id=encounter.id,
        details={"draft_id": str(draft.id), "kind": DRAFT_BASIC},
    )
    return draft


def create_basic_report(db: Session, encounter: Encounter) -> IntakeReport:
    """Store a Basic Draft and make it the report's current version (creating the report,
    version 1, when it does not exist yet). Caller commits."""
    payload = build_payload(db, encounter, redact=False)
    draft = _store_basic_draft(db, encounter, build_basic_content(payload))
    report = lock_report(db, encounter.id)
    if report is None:
        report = IntakeReport(
            id=uuid.uuid4(),
            clinic_id=encounter.clinic_id,
            encounter_id=encounter.id,
            status=REPORT_DRAFT,
        )
        db.add(report)
        db.flush()
        action = "report.created"
    else:
        # A new submission (e.g. after staff follow-up): the clinician has not seen it yet.
        report.status = REPORT_NEEDS_REREVIEW if report.status == REPORT_APPROVED else REPORT_DRAFT
        report.opened_by_clinician_at = None
        action = "report.version_created"
    version = add_version(db, report, draft.content, source_draft_id=draft.id, created_by_id=None)
    audit.record(
        db,
        action=action,
        clinic_id=encounter.clinic_id,
        actor_type="system",
        target_type="report",
        target_id=report.id,
        details={"version_no": version.version_no, "draft_kind": DRAFT_BASIC},
    )
    return report


def _mark_needs_rereview(db: Session, encounter: Encounter, report: IntakeReport) -> None:
    report.status = REPORT_NEEDS_REREVIEW
    if encounter.status == REVIEWED:
        change_status(
            db,
            encounter,
            AWAITING_REVIEW,
            actor_type="system",
            reason="An original answer changed after approval.",
        )
    audit.record(
        db,
        action="report.needs_rereview",
        clinic_id=encounter.clinic_id,
        actor_type="system",
        target_type="report",
        target_id=report.id,
        details={"encounter_id": str(encounter.id)},
    )


def _refresh_basic_version(
    db: Session, encounter: Encounter, report: IntakeReport, previous: ReportVersion | None
) -> ReportVersion:
    """A new Basic Draft version from the current answers, flagged for a fresh check."""
    content = build_basic_content(build_payload(db, encounter, redact=False))
    content["label"] = ANSWERS_CHANGED_LABEL
    changed = changed_question_ids(db, encounter.id, previous.created_at if previous else None)
    content["uncertain"] = [
        {"description": f"{ANSWERS_CHANGED_NOTICE}.", "question_ids": changed[:MAX_NOTE_QUESTIONS]},
        *content["uncertain"],
    ]
    if previous is not None:
        # The clinician's own notes are not taken from the answers: keep them.
        content["clinician_note"] = (previous.content or {}).get("clinician_note", "")
        content["clinician_assessment"] = (previous.content or {}).get("clinician_assessment", "")
    content = DraftContent.model_validate(content).to_json()
    draft = _store_basic_draft(db, encounter, content)
    version = add_version(db, report, content, source_draft_id=draft.id, created_by_id=None)
    audit.record(
        db,
        action="report.version_created",
        clinic_id=encounter.clinic_id,
        actor_type="system",
        target_type="report",
        target_id=report.id,
        details={
            "version_no": version.version_no,
            "draft_kind": DRAFT_BASIC,
            "reason": "answers_changed",
        },
    )
    return version


def reconcile_with_answers(
    db: Session,
    encounter: Encounter,
    report: IntakeReport,
    *,
    answers_changed: bool = False,
) -> ReportVersion | None:
    """Bring a row-locked report in line with the current Original Answers. Caller commits.

    When answers changed (`answers_changed=True`: the correction hooks, called after the
    change is committed) or the current version is older than the latest answer change, an
    Approved Report becomes needs_rereview and a new Basic Draft version is made from the
    current answers (returned). The hooks always rebuild: a version saved while the change
    was in flight may carry a later timestamp but still show the old answers."""
    current = (
        db.get(ReportVersion, report.current_version_id) if report.current_version_id else None
    )
    out_of_date = (
        answers_changed or current is None or predates_answers(db, encounter.id, current.created_at)
    )
    if not out_of_date:
        return None
    if report.status == REPORT_APPROVED:
        _mark_needs_rereview(db, encounter, report)
    return _refresh_basic_version(db, encounter, report, current)


# ---------------------------------------------------------------------------
# AI drafts
# ---------------------------------------------------------------------------


def store_ai_result(
    db: Session,
    encounter: Encounter,
    report: IntakeReport | None,
    result: AIResult,
    *,
    actor_user_id: uuid.UUID | None = None,
    based_on: frozenset[uuid.UUID] | None = None,
) -> IntakeDraft | None:
    """Save a validated AI Draft. It replaces the current version only while no clinician
    has opened the report. `based_on` is current_answer_ids() from before the provider ran:
    when the answers changed meanwhile, the result is discarded (a newer request follows the
    change). Caller locks the report row and commits."""
    if result.outcome != "ok" or result.content is None:
        return None
    if based_on is not None and current_answer_ids(db, encounter.id) != based_on:
        logger.info(
            "AI draft for encounter %s discarded: answers changed while it was made",
            encounter.id,
        )
        audit.record(
            db,
            action="draft.discarded",
            clinic_id=encounter.clinic_id,
            actor_type="system",
            target_type="encounter",
            target_id=encounter.id,
            details={"kind": DRAFT_AI, "reason": "answers_changed"},
        )
        return None
    draft = IntakeDraft(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        kind=DRAFT_AI,
        content=result.content,
        provider=result.provider,
        model=result.model,
        prompt_version=result.prompt_version or PROMPT_VERSION,
    )
    db.add(draft)
    db.flush()
    audit.record(
        db,
        action="draft.created",
        clinic_id=encounter.clinic_id,
        actor_type="staff" if actor_user_id else "system",
        actor_user_id=actor_user_id,
        target_type="encounter",
        target_id=encounter.id,
        details={"draft_id": str(draft.id), "kind": DRAFT_AI, "provider": result.provider},
    )
    if (
        report is not None
        and report.status == REPORT_DRAFT
        and report.opened_by_clinician_at is None
    ):
        version = add_version(
            db, report, draft.content, source_draft_id=draft.id, created_by_id=None
        )
        audit.record(
            db,
            action="report.version_created",
            clinic_id=encounter.clinic_id,
            actor_type="system",
            target_type="report",
            target_id=report.id,
            details={"version_no": version.version_no, "draft_kind": DRAFT_AI},
        )
    return draft


def run_ai_draft_now(db: Session, encounter: Encounter, settings: Settings) -> AIResult:
    """Background job step: call the provider now and store a valid AI draft. The report row
    is locked so a clinician opening it (or an answer change) at the same moment is
    serialised with this check. Caller commits."""
    based_on = current_answer_ids(db, encounter.id)
    result = run_ai_now(db, encounter, settings)
    if result.outcome == "ok":
        report = lock_report(db, encounter.id)
        store_ai_result(db, encounter, report, result, based_on=based_on)
    return result


def request_ai_draft(
    db: Session,
    encounter: Encounter,
    settings: Settings,
    *,
    actor_user_id: uuid.UUID | None = None,
) -> tuple[AIResult, IntakeDraft | None]:
    """Queue (worker on) or run (inline) the AI draft and store a valid result whose source
    answers are still current. Caller commits."""
    based_on = current_answer_ids(db, encounter.id)
    # Worker enabled: only queues the job (outcome "queued", nothing to store yet).
    result = run_ai(db, encounter, settings)
    draft = None
    if result.outcome == "ok":
        report = lock_report(db, encounter.id)
        draft = store_ai_result(
            db, encounter, report, result, actor_user_id=actor_user_id, based_on=based_on
        )
    return result, draft


def _request_ai_safely(db: Session, encounter: Encounter, settings: Settings) -> None:
    encounter_id = encounter.id
    try:
        request_ai_draft(db, encounter, settings)
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error(
            "AI drafting failed for encounter %s (%s); Basic Draft kept",
            encounter_id,
            type(exc).__name__,
        )


def on_intake_submitted(db: Session, encounter: Encounter, settings: Settings) -> None:
    """Never raises: the patient's submission is already saved by the caller."""
    encounter_id = encounter.id
    try:
        create_basic_report(db, encounter)
        if encounter.status == INTAKE_SUBMITTED and can_transition(
            encounter.status, AWAITING_REVIEW
        ):
            change_status(db, encounter, AWAITING_REVIEW, actor_type="system")
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error(
            "Basic Draft could not be built for encounter %s (%s)",
            encounter_id,
            type(exc).__name__,
        )
        return
    _request_ai_safely(db, encounter, settings)


def on_answers_changed(db: Session, encounter: Encounter, settings: Settings) -> None:
    """An Original Answer was corrected, voided or added after the report was made.

    Under the report row lock: an Approved Report must be reviewed again, and a new Basic
    Draft version shows the current answers. Then a fresh AI draft is requested (it waits as
    a "newer AI draft" when a clinician has opened the report)."""
    report = lock_report(db, encounter.id)
    if report is None:
        db.commit()
        return
    db.refresh(encounter)  # an approval may have changed the visit status meanwhile
    version = reconcile_with_answers(db, encounter, report, answers_changed=True)
    db.commit()
    if version is not None:
        _request_ai_safely(db, encounter, settings)
