"""Encounter creation (token numbers, initial status, first Intake Code) and the queue and
detail views shared by the encounter routes."""

import uuid
from datetime import date
from itertools import groupby
from operator import attrgetter

from fastapi import HTTPException
from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import api_error
from app.models import (
    ConsentRecord,
    Department,
    Encounter,
    EncounterStatusEvent,
    IntakeReport,
    IntakeSession,
    Patient,
    QuestionnaireVersion,
    SafetyAlert,
    SafetyRule,
    User,
)
from app.models.constants import (
    ALERT_RESOLVED,
    CLINICIAN,
    CONSENT_INTAKE,
    Q_PUBLISHED,
    SESSION_ACTIVE,
    SESSION_ISSUED,
    WAITING_FOR_INTAKE,
)
from app.services.clock import as_utc, utcnow
from app.services.intake_codes import intake_link_path, issue_intake_code
from app.services.patients import next_counter

MAX_TOKEN_ATTEMPTS = 1000


def latest_published_versions(
    db: Session, questionnaire_ids: list[uuid.UUID]
) -> dict[uuid.UUID, uuid.UUID]:
    """questionnaire_id -> id of its newest published version."""
    ids = [qid for qid in questionnaire_ids if qid is not None]
    if not ids:
        return {}
    rows = db.execute(
        select(QuestionnaireVersion.questionnaire_id, QuestionnaireVersion.id)
        .where(
            QuestionnaireVersion.questionnaire_id.in_(ids),
            QuestionnaireVersion.status == Q_PUBLISHED,
        )
        .ext(distinct_on(QuestionnaireVersion.questionnaire_id))
        .order_by(QuestionnaireVersion.questionnaire_id, QuestionnaireVersion.version_no.desc())
    ).all()
    return {qid: vid for qid, vid in rows}


def active_clinician(db: Session, clinic_id: uuid.UUID, user_id: uuid.UUID) -> User | None:
    user = db.get(User, user_id)
    if user is None or user.clinic_id != clinic_id or not user.is_active:
        return None
    return user if CLINICIAN in (user.roles or []) else None


def token_taken(db: Session, department_id: uuid.UUID, visit_date: date, token: str) -> bool:
    return (
        db.scalar(
            select(Encounter.id).where(
                Encounter.department_id == department_id,
                Encounter.visit_date == visit_date,
                Encounter.token_number == token,
            )
        )
        is not None
    )


def allocate_token(db: Session, department: Department, visit_date: date) -> str:
    """Next "{code}-{seq:03d}" for the department and day, skipping tokens typed by hand."""
    scope = f"token:{department.id}:{visit_date.isoformat()}"
    for _ in range(MAX_TOKEN_ATTEMPTS):
        token = f"{department.code}-{next_counter(db, scope):03d}"
        if not token_taken(db, department.id, visit_date, token):
            return token
    raise HTTPException(status_code=409, detail="No free token number is left for today.")


def create_encounter(
    db: Session,
    *,
    settings: Settings,
    patient: Patient,
    department: Department,
    questionnaire_version_id: uuid.UUID,
    visit_date: date,
    actor_user_id: uuid.UUID,
    assigned_clinician_id: uuid.UUID | None,
    token_number: str | None,
) -> tuple[Encounter, IntakeSession]:
    """Create the visit in waiting_for_intake with its first Intake Code. Caller commits."""
    if token_number is not None:
        if token_taken(db, department.id, visit_date, token_number):
            raise token_in_use()
    else:
        token_number = allocate_token(db, department, visit_date)

    encounter = Encounter(
        id=uuid.uuid4(),
        clinic_id=patient.clinic_id,
        patient_id=patient.id,
        department_id=department.id,
        visit_date=visit_date,
        token_number=token_number,
        # The only status set outside change_status: the first one, recorded below.
        status=WAITING_FOR_INTAKE,
        questionnaire_version_id=questionnaire_version_id,
        assigned_clinician_id=assigned_clinician_id,
        created_by_id=actor_user_id,
        row_version=1,
    )
    db.add(encounter)
    db.add(
        EncounterStatusEvent(
            id=uuid.uuid4(),
            encounter_id=encounter.id,
            from_status=None,
            to_status=WAITING_FOR_INTAKE,
            actor_type="staff",
            actor_user_id=actor_user_id,
        )
    )
    db.flush()
    session = issue_intake_code(db, encounter, settings)
    return encounter, session


def token_in_use() -> HTTPException:
    return api_error(
        409, "This token number is already used in this department today.", "token_in_use"
    )


# ---------------------------------------------------------------------------
# Read models
# ---------------------------------------------------------------------------


def _live_first():
    return case((IntakeSession.status.in_((SESSION_ISSUED, SESSION_ACTIVE)), 0), else_=1)


def latest_sessions(db: Session, encounter_ids: list[uuid.UUID]) -> dict[uuid.UUID, IntakeSession]:
    """Per encounter: the live (issued/active) session, else the most recent one."""
    if not encounter_ids:
        return {}
    rows = db.scalars(
        select(IntakeSession)
        .where(IntakeSession.encounter_id.in_(encounter_ids))
        .ext(distinct_on(IntakeSession.encounter_id))
        .order_by(IntakeSession.encounter_id, _live_first(), IntakeSession.created_at.desc())
        # Sessions may have been changed by bulk UPDATEs earlier in this request.
        .execution_options(populate_existing=True)
    )
    return {row.encounter_id: row for row in rows}


def open_alert_counts(db: Session, encounter_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not encounter_ids:
        return {}
    rows = db.execute(
        select(SafetyAlert.encounter_id, func.count())
        .where(SafetyAlert.encounter_id.in_(encounter_ids), SafetyAlert.status != ALERT_RESOLVED)
        .group_by(SafetyAlert.encounter_id)
    ).all()
    return dict(rows)


def reports_by_encounter(
    db: Session, encounter_ids: list[uuid.UUID]
) -> dict[uuid.UUID, IntakeReport]:
    if not encounter_ids:
        return {}
    rows = db.scalars(select(IntakeReport).where(IntakeReport.encounter_id.in_(encounter_ids)))
    return {row.encounter_id: row for row in rows}


def _by_id(db: Session, model, ids) -> dict:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return {row.id: row for row in db.scalars(select(model).where(model.id.in_(ids)))}


def _person(user: User | None) -> dict | None:
    return {"id": user.id, "full_name": user.full_name} if user else None


def queue_items(db: Session, encounters: list[Encounter]) -> list[dict]:
    ids = [e.id for e in encounters]
    patients = _by_id(db, Patient, (e.patient_id for e in encounters))
    departments = _by_id(db, Department, (e.department_id for e in encounters))
    clinicians = _by_id(db, User, (e.assigned_clinician_id for e in encounters))
    sessions = latest_sessions(db, ids)
    alerts = open_alert_counts(db, ids)
    reports = reports_by_encounter(db, ids)
    items = []
    for e in encounters:
        patient = patients[e.patient_id]
        department = departments[e.department_id]
        session = sessions.get(e.id)
        report = reports.get(e.id)
        items.append(
            {
                "id": e.id,
                "token_number": e.token_number,
                "visit_date": e.visit_date,
                "status": e.status,
                "patient": {
                    "id": patient.id,
                    "full_name": patient.full_name,
                    "birth_year": patient.birth_year,
                    "patient_number": patient.patient_number,
                    "uhid": patient.uhid,
                },
                "department": {"id": department.id, "name": department.name},
                "assigned_clinician": _person(clinicians.get(e.assigned_clinician_id)),
                "open_alert_count": alerts.get(e.id, 0),
                "report_status": report.status if report else None,
                "intake": {
                    "channel": session.channel,
                    "status": session.status,
                    "help_requested_at": session.help_requested_at,
                }
                if session
                else None,
                "updated_at": e.updated_at,
            }
        )
    return items


def _ordered_history(events: list[EncounterStatusEvent]) -> list[EncounterStatusEvent]:
    """Oldest first. Events written in one transaction share a timestamp; follow the chain
    of statuses to keep them in the order they happened."""
    ordered: list[EncounterStatusEvent] = []
    for _, group in groupby(sorted(events, key=attrgetter("created_at")), attrgetter("created_at")):
        pending = list(group)
        while pending:
            previous = ordered[-1].to_status if ordered else None
            pick = next((e for e in pending if e.from_status == previous), pending[0])
            pending.remove(pick)
            ordered.append(pick)
    return ordered


def _intake_view(session: IntakeSession | None) -> dict | None:
    if session is None:
        return None
    show_code = session.status == SESSION_ISSUED and as_utc(session.expires_at) > utcnow()
    return {
        "session_id": session.id,
        "code": session.code if show_code else None,
        "link_path": intake_link_path(session.code) if show_code else None,
        "channel": session.channel,
        "status": session.status,
        "respondent": session.respondent,
        "expires_at": session.expires_at,
        "started_at": session.started_at,
        "submitted_at": session.submitted_at,
        "help_requested_at": session.help_requested_at,
    }


def encounter_detail(db: Session, encounter: Encounter) -> dict:
    patient = db.get(Patient, encounter.patient_id)
    department = db.get(Department, encounter.department_id)
    clinician = (
        db.get(User, encounter.assigned_clinician_id) if encounter.assigned_clinician_id else None
    )
    session = latest_sessions(db, [encounter.id]).get(encounter.id)
    events = _ordered_history(
        list(
            db.scalars(
                select(EncounterStatusEvent).where(
                    EncounterStatusEvent.encounter_id == encounter.id
                )
            )
        )
    )
    actors = _by_id(db, User, (e.actor_user_id for e in events))
    alerts = db.execute(
        select(SafetyAlert, SafetyRule.name)
        .outerjoin(SafetyRule, SafetyRule.id == SafetyAlert.rule_id)
        .where(SafetyAlert.encounter_id == encounter.id, SafetyAlert.status != ALERT_RESOLVED)
        .order_by(SafetyAlert.created_at)
    ).all()
    consent = db.scalars(
        select(ConsentRecord)
        # Intake (privacy notice) consent only; voice consent has its own scope.
        .where(ConsentRecord.encounter_id == encounter.id, ConsentRecord.scope == CONSENT_INTAKE)
        .order_by(ConsentRecord.created_at.desc())
        .limit(1)
    ).first()
    report = reports_by_encounter(db, [encounter.id]).get(encounter.id)
    from app.services.patient_sheet import sheet_summary

    return {
        "id": encounter.id,
        "sheet": sheet_summary(db, encounter.id),
        "status": encounter.status,
        "row_version": encounter.row_version,
        "visit_date": encounter.visit_date,
        "token_number": encounter.token_number,
        "patient": {
            "id": patient.id,
            "full_name": patient.full_name,
            "birth_year": patient.birth_year,
            "sex": patient.sex,
            "patient_number": patient.patient_number,
            "uhid": patient.uhid,
            "preferred_language": patient.preferred_language,
        },
        "department": {"id": department.id, "name": department.name},
        "assigned_clinician": _person(clinician),
        "questionnaire_version_id": encounter.questionnaire_version_id,
        "intake": _intake_view(session),
        "status_history": [
            {
                "from_status": e.from_status,
                "to_status": e.to_status,
                "actor_type": e.actor_type,
                "actor_name": actors[e.actor_user_id].full_name
                if e.actor_user_id in actors
                else None,
                "reason": e.reason,
                "created_at": e.created_at,
            }
            for e in events
        ],
        "open_alerts": [
            {
                "id": alert.id,
                "kind": alert.kind,
                "status": alert.status,
                "created_at": alert.created_at,
                "rule_name": rule_name,
                "reason": alert.reason,
            }
            for alert, rule_name in alerts
        ],
        "consent": {
            "decision": consent.decision,
            "language": consent.language,
            "created_at": consent.created_at,
        }
        if consent
        else None,
        "report": {"id": report.id, "status": report.status} if report else None,
    }
