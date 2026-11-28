"""Clinician review: queue, review payload, report versions, AI retry and decisions.

Every state change is audited in the same transaction. Audit details never hold names,
answers or report text.
"""

import hashlib
import json
import re
import uuid
from datetime import UTC, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select, union_all
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_owned, not_found
from app.core.config import Settings
from app.core.errors import api_error
from app.models import (
    ClinicalReview,
    ConsentRecord,
    Department,
    Encounter,
    IntakeAnswer,
    IntakeDraft,
    IntakeReport,
    IntakeSession,
    InterviewAnswer,
    InterviewTurn,
    Job,
    Patient,
    QuestionnaireVersion,
    ReportVersion,
    SafetyAlert,
    SafetyRule,
    User,
)
from app.models.constants import (
    ALERT_RESOLVED,
    APPROVE,
    AWAITING_REVIEW,
    CANCELLED,
    CONSENT_INTAKE,
    DRAFT_AI,
    FOLLOW_UP,
    INTAKE_SUBMITTED,
    JOB_AI_DRAFT,
    KIOSK,
    NEEDS_STAFF_ASSISTANCE,
    REJECT,
    REPORT_APPROVED,
    REPORT_DRAFT,
    REPORT_NEEDS_REREVIEW,
    REPORT_REJECTED,
    REVIEW_IN_PROGRESS,
    REVIEWED,
)
from app.providers.ai_base import TURN_QUESTION_PREFIX
from app.schemas.draft import DraftContent
from app.schemas.report import ApproveRequest, ReasonRequest, UseDraft, VersionCreate
from app.services import audit, mfa
from app.services.clock import as_utc, utcnow
from app.services.drafts import (
    add_version,
    create_basic_report,
    lock_report,
    predates_answers,
    reconcile_with_answers,
    request_ai_draft,
)
from app.services.encounter_status import can_transition, change_status
from app.services.encounters import open_alert_counts
from app.services.messages import post_system_message

REVIEW_STATUSES = (INTAKE_SUBMITTED, AWAITING_REVIEW, REVIEW_IN_PROGRESS)
FINGERPRINT_CHARS = 16
REASON_IN_REVIEW = "Reason recorded in the review."
ANSWERS_CHANGED_MESSAGE = (
    "The patient's answers changed after this version was made. Review the latest version "
    "before approving."
)


def _iso(value) -> str | None:
    return as_utc(value).isoformat() if value is not None else None


def content_sha256(content: dict) -> str:
    """Tamper evidence for an approved version: SHA-256 of its canonical JSON."""
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def review_sha256(review: ClinicalReview, version: ReportVersion | None) -> str | None:
    """Stored hash; approvals made before v2 have none, so compute it from the (immutable)
    approved version."""
    if review.content_sha256:
        return review.content_sha256
    if review.decision == APPROVE and version is not None:
        return content_sha256(version.content)
    return None


def auth_method(review: ClinicalReview) -> str:
    """How the clinician proved who they were for this decision (for evidence certificates):
    a recent password sign-in / re-authentication, plus a two-step code when verified."""
    return "password+mfa" if review.mfa_verified else "password"


def utc_iso(value) -> str | None:
    """Server time in UTC, ISO 8601 with 'Z'."""
    if value is None:
        return None
    return as_utc(value).astimezone(UTC).isoformat().replace("+00:00", "Z")


def fingerprint(sha256_hex: str | None) -> str | None:
    """What people see and type: the first 16 hex characters."""
    return sha256_hex[:FINGERPRINT_CHARS] if sha256_hex else None


class _Names:
    """Small cache of user display names for one response."""

    def __init__(self, db: Session):
        self.db = db
        self.cache: dict[uuid.UUID, str | None] = {}

    def __call__(self, user_id: uuid.UUID | None) -> str | None:
        if user_id is None:
            return None
        if user_id not in self.cache:
            user = self.db.get(User, user_id)
            self.cache[user_id] = user.full_name if user else None
        return self.cache[user_id]


def _user_ref(names: _Names, user_id: uuid.UUID | None) -> dict | None:
    if user_id is None:
        return None
    return {"id": str(user_id), "full_name": names(user_id)}


def _latest_session(db: Session, encounter_id: uuid.UUID) -> IntakeSession | None:
    return db.scalar(
        select(IntakeSession)
        .where(IntakeSession.encounter_id == encounter_id)
        .order_by(IntakeSession.submitted_at.desc().nulls_last(), IntakeSession.created_at.desc())
        .limit(1)
    )


def _latest_sessions(db: Session, encounter_ids: list[uuid.UUID]) -> dict:
    """_latest_session for many visits in one query (same order: submitted first, newest)."""
    if not encounter_ids:
        return {}
    rows = db.scalars(
        select(IntakeSession)
        .where(IntakeSession.encounter_id.in_(encounter_ids))
        .ext(distinct_on(IntakeSession.encounter_id))
        .order_by(
            IntakeSession.encounter_id,
            IntakeSession.submitted_at.desc().nulls_last(),
            IntakeSession.created_at.desc(),
        )
    )
    return {row.encounter_id: row for row in rows}


def _rows_by_id(db: Session, model, ids) -> dict:
    """Rows of `model` by primary key in one query (also fills the identity map)."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {row.id: row for row in db.scalars(select(model).where(model.id.in_(wanted)))}


def _version(db: Session, version_id: uuid.UUID | None) -> ReportVersion | None:
    return db.get(ReportVersion, version_id) if version_id else None


def _locked_report(db: Session, current: CurrentUser, report_id: uuid.UUID) -> IntakeReport:
    """The report row-locked (SELECT ... FOR UPDATE) until commit, so decisions, edits and
    answer-change handling on the same report run one after another; 404 when missing or
    another Facility's."""
    report = db.scalar(
        select(IntakeReport)
        .where(IntakeReport.id == report_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if report is None or report.clinic_id != current.clinic_id:
        raise not_found()
    return report


def _answers_changed_error(message: str = ANSWERS_CHANGED_MESSAGE) -> HTTPException:
    return api_error(409, message, "answers_changed")


# ---------------------------------------------------------------------------
# Queue
# ---------------------------------------------------------------------------


def review_queue(
    db: Session,
    current: CurrentUser,
    department_id: uuid.UUID | None,
    page: int,
    page_size: int,
) -> dict:
    # Performance (docs/performance.md F-1): the visits to show are the union of "in a review
    # status" and "report needs re-review" (a report belongs to one visit), instead of an OR
    # across the outer join that made PostgreSQL hash-join every visit ever made with every
    # report on each poll. Each branch can use an index; the rows are the same.
    in_queue = union_all(
        select(Encounter.id).where(
            Encounter.clinic_id == current.clinic_id, Encounter.status.in_(REVIEW_STATUSES)
        ),
        select(IntakeReport.encounter_id).where(IntakeReport.status == REPORT_NEEDS_REREVIEW),
    )
    filters = [
        Encounter.clinic_id == current.clinic_id,
        Encounter.status != CANCELLED,
        Encounter.id.in_(in_queue),
    ]
    if department_id is not None:
        filters.append(Encounter.department_id == department_id)
    own_departments = [d for d in (current.user.department_ids or []) if d]
    if own_departments:
        dept_ids = []
        for d in own_departments:
            try:
                dept_ids.append(uuid.UUID(str(d)))
            except ValueError:
                continue
        filters.append(Encounter.department_id.in_(dept_ids))
    total = db.scalar(select(func.count()).select_from(Encounter).where(*filters))
    rows = db.execute(
        select(Encounter, IntakeReport)
        .outerjoin(IntakeReport, IntakeReport.encounter_id == Encounter.id)
        .where(*filters)
        .order_by(Encounter.visit_date, Encounter.token_number)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    # One query per kind for the whole page (was several queries per row).
    encounter_ids = [encounter.id for encounter, _ in rows]
    patients = _rows_by_id(db, Patient, (e.patient_id for e, _ in rows))
    departments = _rows_by_id(db, Department, (e.department_id for e, _ in rows))
    versions = _rows_by_id(db, ReportVersion, (r.current_version_id for _, r in rows if r))
    sessions = _latest_sessions(db, encounter_ids)
    alert_counts = open_alert_counts(db, encounter_ids)
    names = _Names(db)
    items = []
    for encounter, report in rows:
        patient = patients[encounter.patient_id]
        department = departments[encounter.department_id]
        session = sessions.get(encounter.id)
        report_out = None
        if report is not None:
            version = versions.get(report.current_version_id)
            report_out = {
                "id": str(report.id),
                "status": report.status,
                "draft_kind": (version.content or {}).get("draft_kind") if version else None,
                "version_no": version.version_no if version else None,
            }
        items.append(
            {
                "encounter_id": str(encounter.id),
                "encounter_status": encounter.status,
                "token_number": encounter.token_number,
                "visit_date": encounter.visit_date.isoformat(),
                "patient": {
                    "id": str(patient.id),
                    "full_name": patient.full_name,
                    "birth_year": patient.birth_year,
                    "patient_number": patient.patient_number,
                },
                "department": {"id": str(department.id), "name": department.name},
                "assigned_clinician": _user_ref(names, encounter.assigned_clinician_id),
                "report": report_out,
                "open_alert_count": alert_counts.get(encounter.id, 0),
                "submitted_at": _iso(session.submitted_at) if session else None,
            }
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


# ---------------------------------------------------------------------------
# Review payload
# ---------------------------------------------------------------------------


def _newer_ai_draft(db: Session, report: IntakeReport, current: ReportVersion | None):
    used = set(
        db.scalars(
            select(ReportVersion.source_draft_id).where(
                ReportVersion.report_id == report.id, ReportVersion.source_draft_id.is_not(None)
            )
        )
    )
    query = select(IntakeDraft).where(
        IntakeDraft.encounter_id == report.encounter_id, IntakeDraft.kind == DRAFT_AI
    )
    if current is not None:
        query = query.where(IntakeDraft.created_at >= current.created_at)
    latest = db.scalar(query.order_by(IntakeDraft.created_at.desc()).limit(1))
    if latest is None or latest.id in used:
        return None
    # A draft made before the latest answer change is never offered.
    if predates_answers(db, report.encounter_id, latest.created_at):
        return None
    return latest


def _ensure_report(db: Session, encounter: Encounter) -> IntakeReport:
    """The visit's report (row-locked), created from the answers when missing."""
    report = lock_report(db, encounter.id)
    if report is not None:
        db.refresh(encounter)  # read after the lock: an approval may just have committed
        return report
    if encounter.status not in REVIEW_STATUSES:
        raise api_error(409, "This visit has no submitted intake yet.", "no_report")
    report = create_basic_report(db, encounter)
    if encounter.status == INTAKE_SUBMITTED:
        change_status(db, encounter, AWAITING_REVIEW, actor_type="system")
    return report


def open_review(db: Session, current: CurrentUser, encounter_id: uuid.UUID) -> dict:
    encounter = get_owned(db, Encounter, encounter_id, current.clinic_id)
    report = _ensure_report(db, encounter)
    # Safety net when the answer-change hook did not run: never show an out-of-date version
    # as current.
    reconcile_with_answers(db, encounter, report)
    if report.opened_by_clinician_at is None:
        report.opened_by_clinician_at = utcnow()
    if encounter.status == AWAITING_REVIEW:
        change_status(
            db, encounter, REVIEW_IN_PROGRESS, actor_type="staff", actor_user_id=current.id
        )
    audit.record(
        db,
        action="report.view",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="report",
        target_id=report.id,
        details={"encounter_id": str(encounter.id)},
    )
    db.commit()
    return review_payload(db, encounter, report)


def review_payload(db: Session, encounter: Encounter, report: IntakeReport) -> dict:
    names = _Names(db)
    patient = db.get(Patient, encounter.patient_id)
    department = db.get(Department, encounter.department_id)
    qv = (
        db.get(QuestionnaireVersion, encounter.questionnaire_version_id)
        if encounter.questionnaire_version_id
        else None
    )
    questions = ((qv.definition or {}).get("questions") or []) if qv else []
    qtext = {q["id"]: q.get("text") or {} for q in questions}
    session = _latest_session(db, encounter.id)

    answers = db.scalars(
        select(IntakeAnswer)
        .where(IntakeAnswer.encounter_id == encounter.id)
        .order_by(IntakeAnswer.created_at, IntakeAnswer.id)
    ).all()
    turn_answers = db.execute(
        select(InterviewAnswer, InterviewTurn)
        .join(InterviewTurn, InterviewTurn.id == InterviewAnswer.turn_id)
        .where(InterviewTurn.encounter_id == encounter.id)
        .order_by(InterviewTurn.created_at, InterviewTurn.seq, InterviewAnswer.created_at)
    ).all()

    versions = db.scalars(
        select(ReportVersion)
        .where(ReportVersion.report_id == report.id)
        .order_by(ReportVersion.version_no.desc())
    ).all()
    current = next((v for v in versions if v.id == report.current_version_id), None)
    source_kind = None
    if current is not None and current.source_draft_id:
        draft = db.get(IntakeDraft, current.source_draft_id)
        source_kind = draft.kind if draft else None
    reviews = db.scalars(
        select(ClinicalReview)
        .where(ClinicalReview.report_id == report.id)
        .order_by(ClinicalReview.created_at.desc())
    ).all()
    newer = _newer_ai_draft(db, report, current)
    alerts = db.scalars(
        select(SafetyAlert)
        .where(SafetyAlert.encounter_id == encounter.id)
        .order_by(SafetyAlert.created_at.desc())
    ).all()
    consent = db.scalar(
        select(ConsentRecord)
        # Intake (privacy notice) consent only; voice consent has its own scope.
        .where(ConsentRecord.encounter_id == encounter.id, ConsentRecord.scope == CONSENT_INTAKE)
        .order_by(ConsentRecord.created_at.desc())
        .limit(1)
    )

    def rule_name(rule_id):
        rule = db.get(SafetyRule, rule_id) if rule_id else None
        return rule.name if rule else None

    version_by_id = {v.id: v for v in versions}
    ai_job = db.scalar(
        select(Job)
        .where(Job.encounter_id == encounter.id, Job.kind == JOB_AI_DRAFT)
        .order_by(Job.created_at.desc())
        .limit(1)
    )

    return {
        "encounter": {
            "id": str(encounter.id),
            "status": encounter.status,
            "token_number": encounter.token_number,
            "visit_date": encounter.visit_date.isoformat(),
            "row_version": encounter.row_version,
        },
        "patient": {
            "id": str(patient.id),
            "full_name": patient.full_name,
            "birth_year": patient.birth_year,
            "sex": patient.sex,
            "patient_number": patient.patient_number,
            "uhid": patient.uhid,
            "preferred_language": patient.preferred_language,
        },
        "department": {"id": str(department.id), "name": department.name},
        "intake": (
            {
                "channel": session.channel,
                "respondent": session.respondent,
                "language": session.language,
                "submitted_at": _iso(session.submitted_at),
            }
            if session
            else None
        ),
        "questionnaire": (
            {
                "version_id": str(qv.id),
                "version_no": qv.version_no,
                "is_sample": qv.is_sample,
                "questions": questions,
            }
            if qv
            else None
        ),
        "answers": [
            {
                "answer_id": str(a.id),
                "question_id": a.question_id,
                "question_text": qtext.get(a.question_id, {}),
                "answer_state": a.answer_state,
                "value": a.value,
                "language": a.language,
                "channel": a.channel,
                "entered_by_staff_name": names(a.entered_by_staff_id),
                "created_at": _iso(a.created_at),
                "superseded": a.superseded_by_id is not None,
                "voided": a.voided_at is not None,
                "void_reason": a.void_reason,
                "correction_reason": a.correction_reason,
                "input_mode": a.input_mode or "typed",
            }
            for a in answers
        ]
        # Kiosk AI follow-up answers (question id "turn:<turn id>"), cited by
        # history_of_present_illness statements; superseded rows are kept and marked.
        + [
            {
                "answer_id": str(a.id),
                "question_id": f"{TURN_QUESTION_PREFIX}{t.id}",
                "question_text": {t.language or "en": t.question_text},
                "answer_state": a.answer_state,
                "value": a.value,
                "language": a.language or t.language,
                "channel": KIOSK,
                "entered_by_staff_name": None,
                "created_at": _iso(a.created_at),
                "superseded": a.superseded_by_id is not None,
                "voided": False,
                "void_reason": None,
                "correction_reason": None,
                "input_mode": a.input_mode or "typed",
                "follow_up": True,
            }
            for a, t in turn_answers
        ],
        "report": {
            "id": str(report.id),
            "status": report.status,
            "current_version": (
                {
                    "id": str(current.id),
                    "version_no": current.version_no,
                    "content": current.content,
                    "created_by_name": names(current.created_by_id),
                    "created_at": _iso(current.created_at),
                    "source_draft_kind": source_kind,
                }
                if current
                else None
            ),
            "approved_version_id": (
                str(report.approved_version_id) if report.approved_version_id else None
            ),
            "versions": [
                {
                    "id": str(v.id),
                    "version_no": v.version_no,
                    "created_by_name": names(v.created_by_id),
                    "created_at": _iso(v.created_at),
                }
                for v in versions
            ],
            "reviews": [
                {
                    "decision": r.decision,
                    "clinician_name": names(r.clinician_id),
                    "reason": r.reason,
                    "identity_confirmed": r.identity_confirmed,
                    "created_at": _iso(r.created_at),
                }
                for r in reviews
            ],
        },
        "approval_history": [
            _history_item(r, version_by_id.get(r.report_version_id), names) for r in reviews
        ],
        "unresolved_alerts_count": sum(1 for al in alerts if al.status != ALERT_RESOLVED),
        "ai_job": _job_out(ai_job),
        "newer_ai_draft": (
            {"id": str(newer.id), "created_at": _iso(newer.created_at)} if newer else None
        ),
        "alerts": [
            {
                "id": str(al.id),
                "kind": al.kind,
                "status": al.status,
                "rule_name": rule_name(al.rule_id),
                "created_at": _iso(al.created_at),
            }
            for al in alerts
        ],
        "consent": (
            {"decision": consent.decision, "created_at": _iso(consent.created_at)}
            if consent
            else None
        ),
    }


def _history_item(review: ClinicalReview, version: ReportVersion | None, names: _Names) -> dict:
    return {
        "decision": review.decision,
        "clinician_name": names(review.clinician_id),
        "at": _iso(review.created_at),
        "reason": review.reason,
        "version_no": version.version_no if version else None,
        "content_sha256": review_sha256(review, version),
        "mfa_verified": bool(review.mfa_verified),
        "alerts_acknowledged": bool(review.alerts_acknowledged),
        "identity_confirmed": bool(review.identity_confirmed),
        "content_checked": bool(review.content_checked),
        "approval_kind": "electronic" if review.decision == APPROVE else None,
        "auth_method": auth_method(review),
        "server_time_utc": utc_iso(review.created_at),
    }


def _job_out(job: Job | None) -> dict | None:
    if job is None:
        return None
    moments = [m for m in (job.created_at, job.locked_at, job.finished_at) if m is not None]
    return {
        "status": job.status,
        "updated_at": _iso(max(as_utc(m) for m in moments)) if moments else None,
    }


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------

_EDITABLE = (REPORT_DRAFT, REPORT_REJECTED, REPORT_NEEDS_REREVIEW)


def _editable_report(db: Session, current: CurrentUser, report_id: uuid.UUID) -> IntakeReport:
    report = _locked_report(db, current, report_id)
    if report.status not in _EDITABLE:
        raise api_error(
            409, "This report is approved or archived and cannot be changed.", "report_locked"
        )
    return report


def _clinician_edits(base: DraftContent, new: DraftContent) -> DraftContent:
    """Statements that are new, edited or moved become origin 'clinician'."""
    base_items = {s.id: (field, s) for field, s in base.fields.statements()}
    for field, statement in new.fields.statements():
        old = base_items.get(statement.id)
        if old is None:
            statement.origin = "clinician"
            continue
        old_field, old_statement = old
        changed = (
            field != old_field
            or statement.text != old_statement.text
            or statement.quote != old_statement.quote
            or statement.source_answer_ids != old_statement.source_answer_ids
            or statement.source_question_ids != old_statement.source_question_ids
        )
        if changed or old_statement.origin == "clinician":
            statement.origin = "clinician"
        else:
            statement.origin = old_statement.origin
    if new.summary is not None and (
        base.summary is None
        or new.summary.text != base.summary.text
        or base.summary.origin == "clinician"
    ):
        new.summary.origin = "clinician"
    new.draft_kind = base.draft_kind
    new.label = base.label
    # Test suggestions are AI output checked against the approved catalogue: a clinician's
    # edit keeps them exactly as they were (they are not edited through report versions).
    new.suggested_tests = [t.model_copy(deep=True) for t in base.suggested_tests]
    new.suggestions_dropped = base.suggestions_dropped
    return new


def _after_edit(report: IntakeReport) -> None:
    if report.status == REPORT_REJECTED:
        report.status = REPORT_DRAFT


def create_version(
    db: Session, current: CurrentUser, report_id: uuid.UUID, body: VersionCreate
) -> dict:
    report = _editable_report(db, current, report_id)
    if body.base_version_id != report.current_version_id:
        raise api_error(
            409,
            "Someone saved a newer version of this report. Reload to see it.",
            "stale",
        )
    base_version = db.get(ReportVersion, report.current_version_id)
    if predates_answers(db, report.encounter_id, base_version.created_at):
        raise _answers_changed_error(
            "The patient's answers changed after this version was made. Reload to see the "
            "latest version."
        )
    base = DraftContent.model_validate(base_version.content)
    content = _clinician_edits(base, body.content.model_copy(deep=True))

    known = set(
        db.scalars(select(IntakeAnswer.id).where(IntakeAnswer.encounter_id == report.encounter_id))
    )
    # Kiosk follow-up answers: current rows are valid sources; a superseded row only when the
    # base version already cites it (keeping an existing citation is not a new one).
    base_cited = {aid for _, s in base.fields.statements() for aid in s.source_answer_ids}
    for answer_id, superseded_by in db.execute(
        select(InterviewAnswer.id, InterviewAnswer.superseded_by_id)
        .join(InterviewTurn, InterviewTurn.id == InterviewAnswer.turn_id)
        .where(InterviewTurn.encounter_id == report.encounter_id)
    ):
        if superseded_by is None or answer_id in base_cited:
            known.add(answer_id)
    unknown = [
        s.id
        for _, s in content.fields.statements()
        if any(aid not in known for aid in s.source_answer_ids)
    ]
    if unknown:
        raise api_error(
            422,
            "Some statements cite answers that do not belong to this visit.",
            "unknown_answer_id",
            [{"statement_id": sid} for sid in unknown],
        )
    version = add_version(
        db, report, content.to_json(), source_draft_id=None, created_by_id=current.id
    )
    _after_edit(report)
    audit.record(
        db,
        action="report.edit",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="report",
        target_id=report.id,
        details={"version_no": version.version_no},
    )
    db.commit()
    return _report_state(db, report)


def use_draft(db: Session, current: CurrentUser, report_id: uuid.UUID, body: UseDraft) -> dict:
    report = _editable_report(db, current, report_id)
    draft = db.get(IntakeDraft, body.draft_id)
    if draft is None or draft.clinic_id != current.clinic_id:
        raise not_found()
    if draft.encounter_id != report.encounter_id:
        raise not_found()
    if predates_answers(db, report.encounter_id, draft.created_at):
        raise _answers_changed_error(
            "This draft was made before the patient's answers changed. Use the latest version "
            "or retry the AI draft."
        )
    content = dict(draft.content)
    # Keep the clinician's own notes when switching drafts.
    base_version = db.get(ReportVersion, report.current_version_id)
    if base_version is not None:
        content["clinician_note"] = (base_version.content or {}).get("clinician_note", "")
        content["clinician_assessment"] = (base_version.content or {}).get(
            "clinician_assessment", ""
        )
    version = add_version(db, report, content, source_draft_id=draft.id, created_by_id=current.id)
    _after_edit(report)
    audit.record(
        db,
        action="report.use_draft",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="report",
        target_id=report.id,
        details={"version_no": version.version_no, "draft_id": str(draft.id), "kind": draft.kind},
    )
    db.commit()
    return _report_state(db, report)


def _report_state(db: Session, report: IntakeReport) -> dict:
    version = _version(db, report.current_version_id)
    return {
        "id": str(report.id),
        "status": report.status,
        "approved_version_id": (
            str(report.approved_version_id) if report.approved_version_id else None
        ),
        "current_version": (
            {
                "id": str(version.id),
                "version_no": version.version_no,
                "content": version.content,
                "created_at": _iso(version.created_at),
            }
            if version
            else None
        ),
    }


def _enqueue_function(settings: Settings):
    """ai_jobs.enqueue_ai_draft when the background worker is enabled (and implemented)."""
    if not settings.ai_worker_enabled:
        return None
    from app.services import ai_jobs

    return getattr(ai_jobs, "enqueue_ai_draft", None)


def retry_ai(db: Session, current: CurrentUser, encounter_id: uuid.UUID, settings: Settings):
    encounter = get_owned(db, Encounter, encounter_id, current.clinic_id)
    if encounter.status == CANCELLED:
        raise api_error(409, "This visit was cancelled.", "invalid_status")
    _ensure_report(db, encounter)
    db.commit()
    enqueue = _enqueue_function(settings)
    if enqueue is not None:
        # Background worker on: queue the AI draft instead of waiting for the provider.
        enqueue(db, encounter)
        audit.record(
            db,
            action="draft.retry",
            clinic_id=current.clinic_id,
            actor_user_id=current.id,
            target_type="encounter",
            target_id=encounter.id,
            details={"outcome": "queued"},
        )
        db.commit()
        return {"draft": None, "outcome": "queued"}
    result, draft = request_ai_draft(db, encounter, settings, actor_user_id=current.id)
    audit.record(
        db,
        action="draft.retry",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="encounter",
        target_id=encounter.id,
        details={"outcome": result.outcome},
    )
    db.commit()
    return {
        "draft": (
            {"id": str(draft.id), "kind": draft.kind, "created_at": _iso(draft.created_at)}
            if draft
            else None
        ),
        "outcome": result.outcome,
    }


# ---------------------------------------------------------------------------
# Decisions
# ---------------------------------------------------------------------------


def _review(
    db,
    current,
    report,
    version_id,
    decision,
    reason=None,
    identity=False,
    *,
    content_hash: str | None = None,
    alerts_acknowledged: bool = False,
    mfa_verified: bool = False,
    content_checked: bool = False,
) -> ClinicalReview:
    review = ClinicalReview(
        id=uuid.uuid4(),
        clinic_id=current.clinic_id,
        report_id=report.id,
        report_version_id=version_id,
        clinician_id=current.id,
        decision=decision,
        reason=reason,
        identity_confirmed=identity,
        content_sha256=content_hash,
        alerts_acknowledged=alerts_acknowledged,
        mfa_verified=mfa_verified,
        content_checked=content_checked,
    )
    db.add(review)
    return review


def _unresolved_alerts(db: Session, encounter_id: uuid.UUID) -> list[SafetyAlert]:
    return db.scalars(
        select(SafetyAlert)
        .where(SafetyAlert.encounter_id == encounter_id, SafetyAlert.status != ALERT_RESOLVED)
        .order_by(SafetyAlert.created_at)
    ).all()


def _alert_details(db: Session, alerts: list[SafetyAlert]) -> list[dict]:
    out = []
    for alert in alerts:
        rule = db.get(SafetyRule, alert.rule_id) if alert.rule_id else None
        out.append(
            {
                "id": str(alert.id),
                "kind": alert.kind,
                "rule_name": rule.name if rule else None,
                "status": alert.status,
            }
        )
    return out


def _approval_step_up(
    db: Session, current: CurrentUser, code: str | None, settings: Settings
) -> bool:
    """True when the approver passed two-step verification for this approval; False when
    the approver has no two-step sign-in. Raises 403 mfa_step_up_required otherwise."""
    if not mfa.is_enabled(current.user):
        return False
    now = utcnow()
    verified_at = current.session.mfa_verified_at
    window = timedelta(minutes=settings.approval_mfa_minutes)
    if verified_at is not None and as_utc(verified_at) + window >= now:
        return True
    if not (code or "").strip():
        raise api_error(
            403,
            "Confirm it is you to approve: enter the code from your authenticator app or use "
            "your security key.",
            "mfa_step_up_required",
        )
    if mfa.is_locked(db, current.user, settings):
        raise HTTPException(status_code=429, detail=mfa.LOCKED_MESSAGE)
    method = mfa.check_code(db, current.user, code, settings)
    if method is None:
        mfa.record_failure(db, current.user, "approval")
        db.commit()
        raise api_error(
            403,
            "That code is not correct. Enter the newest code from your authenticator app, or use "
            "your security key.",
            "mfa_step_up_required",
        )
    current.session.mfa_verified_at = now
    details = {"method": method, "context": "approval"}
    if method == mfa.METHOD_RECOVERY:
        details["recovery_codes_left"] = len(current.user.mfa_recovery_hashes or [])
    audit.record(
        db,
        action="auth.mfa_verified",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="user",
        target_id=current.id,
        details=details,
    )
    return True


def approve(
    db: Session,
    current: CurrentUser,
    report_id: uuid.UUID,
    body: ApproveRequest,
    settings: Settings,
) -> dict:
    # Row lock first (D-12): an answer change waits until this approval is committed (and
    # then marks it for re-review), or this approval sees the change and refuses.
    report = _locked_report(db, current, report_id)
    if body.identity_confirmed is not True:
        raise api_error(
            422,
            "Confirm the patient's identity in the room before approving.",
            "identity_not_confirmed",
        )
    if body.content_checked is not True:
        raise api_error(
            422,
            "Confirm you checked the medicines, allergies and the missing or contradictory items "
            "against the patient's original answers before approving.",
            "content_check_required",
        )
    if report.status == REPORT_APPROVED:
        raise api_error(409, "This report is already approved.", "already_approved")
    if report.status not in (REPORT_DRAFT, REPORT_NEEDS_REREVIEW):
        raise api_error(409, "Edit the report before approving it.", "report_locked")
    requested = db.get(ReportVersion, body.version_id)
    if (
        requested is not None
        and requested.report_id == report.id
        and predates_answers(db, report.encounter_id, requested.created_at)
    ):
        raise _answers_changed_error()
    if body.version_id != report.current_version_id:
        raise api_error(
            409, "A newer version of this report exists. Reload and review it.", "stale"
        )
    encounter = db.get(Encounter, report.encounter_id)
    if encounter.status not in (AWAITING_REVIEW, REVIEW_IN_PROGRESS):
        raise api_error(409, "This visit is not waiting for review.", "invalid_status")
    limit = timedelta(minutes=settings.approval_reauth_minutes)
    if as_utc(current.session.authenticated_at) + limit < utcnow():
        raise api_error(401, "Please confirm your password to approve.", "reauth_required")
    unresolved = _unresolved_alerts(db, encounter.id)
    if unresolved and body.alerts_acknowledged is not True:
        raise api_error(
            422,
            "This visit has Safety Alerts that are not resolved. Confirm you have seen them "
            "before approving.",
            "alerts_not_acknowledged",
            _alert_details(db, unresolved),
        )
    # Last check: a valid code is consumed only when everything else allows the approval.
    mfa_verified = _approval_step_up(db, current, body.mfa_code, settings)

    version = db.get(ReportVersion, report.current_version_id)
    digest = content_sha256(version.content)
    alerts_acknowledged = bool(unresolved) and body.alerts_acknowledged is True
    if encounter.status == AWAITING_REVIEW:
        change_status(
            db, encounter, REVIEW_IN_PROGRESS, actor_type="staff", actor_user_id=current.id
        )
    change_status(db, encounter, REVIEWED, actor_type="staff", actor_user_id=current.id)
    report.status = REPORT_APPROVED
    report.approved_version_id = version.id
    _review(
        db,
        current,
        report,
        version.id,
        APPROVE,
        identity=True,
        content_hash=digest,
        alerts_acknowledged=alerts_acknowledged,
        mfa_verified=mfa_verified,
        content_checked=True,
    )
    audit.record(
        db,
        action="report.approve",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="report",
        target_id=report.id,
        details={
            "version_no": version.version_no,
            "identity_confirmed": True,
            "fingerprint": fingerprint(digest),
            "unresolved_alerts": len(unresolved),
            "alerts_acknowledged": alerts_acknowledged,
            "mfa_verified": mfa_verified,
        },
    )
    post_system_message(
        db,
        encounter,
        f"Report version {version.version_no} approved by {current.user.full_name}.",
    )
    db.commit()
    return _report_state(db, report)


def _to_staff_assistance(db, current, encounter, reason_label: str) -> None:
    if not can_transition(encounter.status, NEEDS_STAFF_ASSISTANCE):
        raise api_error(409, "This visit is not waiting for review.", "invalid_status")
    change_status(
        db,
        encounter,
        NEEDS_STAFF_ASSISTANCE,
        actor_type="staff",
        actor_user_id=current.id,
        reason=reason_label,
    )


def reject(db: Session, current: CurrentUser, report_id: uuid.UUID, body: ReasonRequest) -> dict:
    report = _locked_report(db, current, report_id)
    if report.status not in (REPORT_DRAFT, REPORT_NEEDS_REREVIEW):
        raise api_error(409, "Only a report waiting for review can be rejected.", "report_locked")
    encounter = db.get(Encounter, report.encounter_id)
    _to_staff_assistance(db, current, encounter, "Report rejected by clinician")
    report.status = REPORT_REJECTED
    _review(db, current, report, report.current_version_id, REJECT, reason=body.reason)
    audit.record(
        db,
        action="report.reject",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="report",
        target_id=report.id,
        details={"version_id": str(report.current_version_id)},
    )
    version = _version(db, report.current_version_id)
    post_system_message(
        db,
        encounter,
        f"Report version {version.version_no if version else '?'} rejected by "
        f"{current.user.full_name}. {REASON_IN_REVIEW}",
    )
    db.commit()
    return _report_state(db, report)


def follow_up(db: Session, current: CurrentUser, report_id: uuid.UUID, body: ReasonRequest) -> dict:
    report = _locked_report(db, current, report_id)
    if report.status not in _EDITABLE:
        raise api_error(409, "This report is approved or archived.", "report_locked")
    encounter = db.get(Encounter, report.encounter_id)
    _to_staff_assistance(db, current, encounter, "Clinician requested staff follow-up")
    _review(db, current, report, report.current_version_id, FOLLOW_UP, reason=body.reason)
    audit.record(
        db,
        action="report.follow_up",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="report",
        target_id=report.id,
        details={"version_id": str(report.current_version_id)},
    )
    post_system_message(
        db,
        encounter,
        f"Staff follow-up requested by {current.user.full_name}. {REASON_IN_REVIEW}",
    )
    db.commit()
    return _report_state(db, report)


def approved_report(db: Session, current: CurrentUser, report_id: uuid.UUID):
    """(report, approved version) or 404/409."""
    report = get_owned(db, IntakeReport, report_id, current.clinic_id)
    if report.status != REPORT_APPROVED or report.approved_version_id is None:
        raise api_error(409, "Only approved reports can be printed.", "not_approved")
    version = db.get(ReportVersion, report.approved_version_id)
    if version is None:
        raise HTTPException(status_code=409, detail="Only approved reports can be printed.")
    return report, version


def approval_review(db: Session, report: IntakeReport, version_id: uuid.UUID):
    """The latest 'approve' decision for a report version (or None)."""
    return db.scalar(
        select(ClinicalReview)
        .where(
            ClinicalReview.report_id == report.id,
            ClinicalReview.report_version_id == version_id,
            ClinicalReview.decision == APPROVE,
        )
        .order_by(ClinicalReview.created_at.desc())
        .limit(1)
    )


_FINGERPRINT_RE = re.compile(r"[0-9a-f]{16}|[0-9a-f]{64}")


def verify_fingerprint(db: Session, current: CurrentUser, report_id: uuid.UUID, value: str) -> dict:
    """Does a printed approval fingerprint belong to an approval of this report?"""
    report = get_owned(db, IntakeReport, report_id, current.clinic_id)
    wanted = (value or "").strip().lower()
    if not _FINGERPRINT_RE.fullmatch(wanted):
        raise api_error(
            422,
            "Enter the 16-character approval fingerprint printed on the report.",
            "invalid_fingerprint",
            [{"field": "query.fingerprint", "message": "16 or 64 hexadecimal characters."}],
        )
    approvals = db.scalars(
        select(ClinicalReview)
        .where(ClinicalReview.report_id == report.id, ClinicalReview.decision == APPROVE)
        .order_by(ClinicalReview.created_at.desc())
    ).all()
    result = {
        "match": False,
        "version_no": None,
        "approved_at": None,
        "approver_name": None,
        "approval_kind": None,
        "auth_method": None,
        "server_time_utc": None,
        "content_sha256": None,
        "identity_confirmed": None,
        "alerts_acknowledged": None,
        "current": False,
    }
    for review in approvals:
        version = db.get(ReportVersion, review.report_version_id)
        digest = review_sha256(review, version)
        if digest and digest.startswith(wanted):
            approver = db.get(User, review.clinician_id)
            result = {
                "match": True,
                "version_no": version.version_no if version else None,
                "approved_at": _iso(review.created_at),
                "approver_name": approver.full_name if approver else None,
                "approval_kind": "electronic",
                "auth_method": auth_method(review),
                "server_time_utc": utc_iso(review.created_at),
                "content_sha256": digest,
                "identity_confirmed": bool(review.identity_confirmed),
                "alerts_acknowledged": bool(review.alerts_acknowledged),
                # Still the approved version (not superseded by changed answers / re-review).
                "current": report.status == REPORT_APPROVED
                and report.approved_version_id == review.report_version_id,
            }
            break
    audit.record(
        db,
        action="report.verify",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="report",
        target_id=report.id,
        details={"match": result["match"]},
    )
    db.commit()
    return result
