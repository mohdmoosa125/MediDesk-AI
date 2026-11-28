"""Safety Rules and Safety Alerts.

Rules are deterministic conditions on saved answers (never the AI). Alerts move
open -> acknowledged -> attended -> resolved; open alerts escalate every 2 minutes
(computed when alerts are read).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, select

from app.api.deps import CurrentUser, DbSession, Staff, get_owned, not_found, require_roles
from app.core.errors import api_error
from app.models import (
    Department,
    Encounter,
    IntakeAnswer,
    IntakeSession,
    InterviewAnswer,
    InterviewTurn,
    Patient,
    Questionnaire,
    QuestionnaireVersion,
    SafetyAlert,
    SafetyRule,
    User,
)
from app.models.constants import (
    ALERT_ACKNOWLEDGED,
    ALERT_ATTENDED,
    ALERT_OPEN,
    ALERT_RESOLVED,
    ALERT_RESPONDER,
    ALERT_STATUSES,
    CANCELLED,
    CLINICIAN,
    CLINICIAN_APPROVER,
    FACILITY_ADMIN,
    KIOSK,
    PATIENT_PHONE,
    Q_PUBLISHED,
    REGISTRATION_STAFF,
    RULE_APPROVED,
    RULE_PLACEHOLDER,
    RULE_RETIRED,
    SESSION_ACTIVE,
    STAFF_ASSISTED,
)
from app.schemas.intake import AlertResolve, ManualAlertIn, SafetyRuleCreate
from app.services import audit, safety_rules
from app.services import questionnaire_engine as engine
from app.services.clock import utcnow
from app.services.intake_service import clinic_languages

router = APIRouter(tags=["safety"])

RuleViewer = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN, CLINICIAN))]
Admin = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN))]
Approver = Annotated[CurrentUser, Depends(require_roles(CLINICIAN, permission=CLINICIAN_APPROVER))]
ManualAlertRaiser = Annotated[
    CurrentUser, Depends(require_roles(FACILITY_ADMIN, REGISTRATION_STAFF, CLINICIAN))
]

NO_PERMISSION = "You do not have permission to do this."
ACTIVE_STATUSES = (ALERT_OPEN, ALERT_ACKNOWLEDGED, ALERT_ATTENDED)
LOCATIONS = {KIOSK: "Kiosk", PATIENT_PHONE: "Patient's own phone", STAFF_ASSISTED: "With staff"}


def can_view_alerts(current: CurrentUser) -> bool:
    return current.has_role(FACILITY_ADMIN, CLINICIAN) or current.has_permission(ALERT_RESPONDER)


def can_act_on_alerts(current: CurrentUser) -> bool:
    return current.has_role(CLINICIAN) or current.has_permission(ALERT_RESPONDER)


def alert_viewer(current: Staff) -> CurrentUser:
    if not can_view_alerts(current):
        raise HTTPException(status_code=403, detail=NO_PERMISSION)
    return current


def alert_responder(current: Staff) -> CurrentUser:
    if not can_act_on_alerts(current):
        raise HTTPException(status_code=403, detail=NO_PERMISSION)
    return current


AlertViewer = Annotated[CurrentUser, Depends(alert_viewer)]
AlertResponder = Annotated[CurrentUser, Depends(alert_responder)]


def _iso(value):
    return value.isoformat() if value else None


def _names(db, ids) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())


# ---------------------------------------------------------------------------
# Safety rules
# ---------------------------------------------------------------------------


def _rule_out(rule: SafetyRule, names: dict) -> dict:
    return {
        "id": str(rule.id),
        "rule_key": rule.rule_key,
        "version_no": rule.version_no,
        "name": rule.name,
        "status": rule.status,
        "condition": rule.condition,
        "patient_instruction": rule.patient_instruction,
        "staff_instruction": rule.staff_instruction,
        "approved_by_name": names.get(rule.approved_by_id),
        "approved_at": _iso(rule.approved_at),
        "created_at": _iso(rule.created_at),
        "is_placeholder": rule.status == RULE_PLACEHOLDER,
    }


def _owned_rule(db, rule_id: uuid.UUID, clinic_id: uuid.UUID) -> SafetyRule:
    rule = db.scalar(select(SafetyRule).where(SafetyRule.id == rule_id).with_for_update())
    if rule is None or rule.clinic_id != clinic_id:
        raise not_found()
    return rule


@router.get("/safety-rules")
def list_rules(current: RuleViewer, db: DbSession) -> dict:
    rules = db.scalars(
        select(SafetyRule)
        .where(SafetyRule.clinic_id == current.clinic_id)
        .order_by(SafetyRule.rule_key, SafetyRule.version_no.desc())
    ).all()
    names = _names(db, [r.approved_by_id for r in rules])
    return {"items": [_rule_out(r, names) for r in rules]}


def _instruction_problems(label: str, texts: dict, languages: list[str]) -> list[str]:
    problems = []
    missing = [lang for lang in languages if not (texts.get(lang) or "").strip()]
    if missing:
        problems.append(f"The {label} is missing in: {', '.join(missing)}.")
    if any(len(t) > 1000 for t in texts.values()):
        problems.append(f"Keep the {label} under 1000 characters.")
    return problems


def _mentions_question_problem(db, clinic_id: uuid.UUID, condition: dict) -> str | None:
    """A phrase rule on one question must be on a text question: refused when the question
    is in a published questionnaire of the Facility and is not short_text / long_text."""
    if not isinstance(condition, dict) or condition.get("op") != safety_rules.MENTIONS_ANY:
        return None
    qid = condition.get("question_id")
    if not isinstance(qid, str) or qid == safety_rules.FREE_TEXT:
        return None
    definitions = db.scalars(
        select(QuestionnaireVersion.definition)
        .join(Questionnaire, Questionnaire.id == QuestionnaireVersion.questionnaire_id)
        .where(Questionnaire.clinic_id == clinic_id, QuestionnaireVersion.status == Q_PUBLISHED)
    ).all()
    for definition in definitions:
        question = engine.question_map(definition or {}).get(qid)
        if question is not None and question.get("type") not in safety_rules.TEXT_QUESTION_TYPES:
            return (
                f"'{qid}' is not a free-text question; '{safety_rules.MENTIONS_ANY}' only "
                "checks typed or spoken text answers. Use 'includes' or 'equals' for options."
            )
    return None


@router.post("/safety-rules", status_code=201)
def create_rule(body: SafetyRuleCreate, current: Admin, db: DbSession) -> dict:
    languages = clinic_languages(current.clinic)
    rule_key = body.rule_key or safety_rules.rule_key_from_name(body.name)
    problems = []
    if not safety_rules.valid_rule_key(rule_key):
        problems.append("The rule key may only use lower-case letters, digits and '_'.")
    problems += safety_rules.condition_problems(body.condition)
    mentions_problem = _mentions_question_problem(db, current.clinic_id, body.condition)
    if mentions_problem:
        problems.append(mentions_problem)
    problems += _instruction_problems("patient instruction", body.patient_instruction, languages)
    problems += _instruction_problems("staff instruction", body.staff_instruction, languages)
    reassurance = safety_rules.reassurance_problem(body.patient_instruction)
    if reassurance:
        problems.append(reassurance)
    if problems:
        raise api_error(
            422,
            problems[0] if len(problems) == 1 else "The safety rule has problems.",
            "invalid_rule",
            [{"message": p} for p in problems],
        )
    latest = db.scalar(
        select(func.max(SafetyRule.version_no)).where(
            SafetyRule.clinic_id == current.clinic_id, SafetyRule.rule_key == rule_key
        )
    )
    rule = SafetyRule(
        id=uuid.uuid4(),
        clinic_id=current.clinic_id,
        rule_key=rule_key,
        version_no=(latest or 0) + 1,
        name=body.name,
        status=RULE_PLACEHOLDER,
        condition=body.condition,
        patient_instruction={lang: body.patient_instruction[lang] for lang in languages},
        staff_instruction={lang: body.staff_instruction[lang] for lang in languages},
        created_by_id=current.id,
    )
    db.add(rule)
    db.flush()
    audit.record(
        db,
        action="safety_rule.create",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="safety_rule",
        target_id=rule.id,
        details={"rule_key": rule_key, "version_no": rule.version_no},
    )
    db.commit()
    db.refresh(rule)
    return _rule_out(rule, {})


@router.post("/safety-rules/{rule_id}/approve")
def approve_rule(rule_id: uuid.UUID, current: Approver, db: DbSession) -> dict:
    rule = _owned_rule(db, rule_id, current.clinic_id)
    if rule.status != RULE_PLACEHOLDER:
        raise api_error(409, "Only a rule waiting for approval can be approved.", "invalid_status")
    if rule.created_by_id is not None and rule.created_by_id == current.id:
        # Four-eyes: an independent clinician reviews what someone else wrote.
        raise api_error(
            409,
            "You created this rule. Another Clinician Approver must approve it.",
            "same_person_not_allowed",
        )
    others = db.scalars(
        select(SafetyRule).where(
            SafetyRule.clinic_id == current.clinic_id,
            SafetyRule.rule_key == rule.rule_key,
            SafetyRule.status == RULE_APPROVED,
            SafetyRule.id != rule.id,
        )
    ).all()
    for other in others:
        other.status = RULE_RETIRED
    rule.status = RULE_APPROVED
    rule.approved_by_id = current.id
    rule.approved_at = utcnow()
    audit.record(
        db,
        action="safety_rule.approve",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="safety_rule",
        target_id=rule.id,
        details={
            "rule_key": rule.rule_key,
            "version_no": rule.version_no,
            "retired_rule_ids": [str(o.id) for o in others],
        },
    )
    db.commit()
    return _rule_out(rule, {current.id: current.user.full_name})


@router.post("/safety-rules/{rule_id}/retire")
def retire_rule(rule_id: uuid.UUID, current: Admin, db: DbSession) -> dict:
    rule = _owned_rule(db, rule_id, current.clinic_id)
    if rule.status == RULE_RETIRED:
        raise api_error(409, "This rule is already retired.", "invalid_status")
    rule.status = RULE_RETIRED
    audit.record(
        db,
        action="safety_rule.retire",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="safety_rule",
        target_id=rule.id,
        details={"rule_key": rule.rule_key, "version_no": rule.version_no},
    )
    db.commit()
    return _rule_out(rule, _names(db, [rule.approved_by_id]))


# ---------------------------------------------------------------------------
# Safety alerts
# ---------------------------------------------------------------------------


def _location(db, encounter_id: uuid.UUID) -> str:
    channel = db.scalar(
        select(IntakeSession.channel).where(
            IntakeSession.encounter_id == encounter_id, IntakeSession.status == SESSION_ACTIVE
        )
    )
    return LOCATIONS.get(channel, "Unknown")


def _followup_trigger(db, answer_id: uuid.UUID) -> dict | None:
    """A free-text rule matched a kiosk follow-up answer: the AI-written question and the
    patient's answer (typed / confirmed voice text, or the chosen option)."""
    answer = db.get(InterviewAnswer, answer_id)
    if answer is None:
        return None
    turn = db.get(InterviewTurn, answer.turn_id)
    return {
        "question_id": "followup",
        "question_text": turn.question_text if turn else None,
        "answer_display": safety_rules.interview_answer_text(answer)
        or engine.answer_display(None, answer.answer_state, answer.value),
        "source": "followup",
        "language": turn.language if turn else None,
        "superseded": answer.superseded_by_id is not None,
    }


def _current_match(db, encounter: Encounter, rule_id: uuid.UUID | None) -> dict | None:
    """The answer that still matches the rule now (the triggering answer was changed)."""
    rule = db.get(SafetyRule, rule_id) if rule_id else None
    match = safety_rules.current_rule_match(db, encounter, rule) if rule else None
    if match is None:
        return None
    turn_language = None
    if match["kind"] == "followup":
        turn = db.get(InterviewTurn, match["answer"].turn_id)
        turn_language = turn.language if turn else None
    return {
        "source": match["kind"],
        "question_text": match["question_text"],
        "answer_display": match["answer_text"],
        "language": turn_language,
    }


def _trigger(
    db,
    encounter: Encounter,
    answer_id: uuid.UUID | None,
    interview_answer_id: uuid.UUID | None = None,
    rule_id: uuid.UUID | None = None,
) -> dict | None:
    """What raised the alert. `superseded`: that answer was changed or voided later; then
    `current_match` is the current answer that still matches the rule (or None)."""
    if answer_id is None:
        trigger = _followup_trigger(db, interview_answer_id) if interview_answer_id else None
    else:
        answer = db.get(IntakeAnswer, answer_id)
        if answer is None:
            return None
        version = (
            db.get(QuestionnaireVersion, encounter.questionnaire_version_id)
            if encounter.questionnaire_version_id
            else None
        )
        question = engine.question_map(version.definition if version else {}).get(
            answer.question_id
        )
        trigger = {
            "question_id": answer.question_id,
            "question_text": ((question or {}).get("text") or {}).get("en"),
            "answer_display": engine.answer_display(question, answer.answer_state, answer.value),
            "superseded": answer.superseded_by_id is not None or answer.voided_at is not None,
        }
    if trigger is not None and trigger["superseded"]:
        trigger["current_match"] = _current_match(db, encounter, rule_id)
    return trigger


def _locations(db, encounter_ids) -> dict:
    """_location for many visits in one query (at most one active session per visit)."""
    ids = {i for i in encounter_ids if i}
    if not ids:
        return {}
    rows = db.execute(
        select(IntakeSession.encounter_id, IntakeSession.channel).where(
            IntakeSession.encounter_id.in_(ids), IntakeSession.status == SESSION_ACTIVE
        )
    ).all()
    found = dict(rows)
    return {i: LOCATIONS.get(found.get(i), "Unknown") for i in ids}


def _load_by_id(db, model, ids) -> list:
    wanted = {i for i in ids if i}
    if not wanted:
        return []
    return list(db.scalars(select(model).where(model.id.in_(wanted))))


def _prefetch_alert_rows(db, alerts: list[SafetyAlert]) -> list:
    """Load what alert_item reads with db.get in a few batch queries, so building a page of
    alerts no longer costs several queries per alert (Alert Station polls every 5 s). The
    returned list keeps the rows referenced (the identity map holds them weakly)."""
    encounters = _load_by_id(db, Encounter, (a.encounter_id for a in alerts))
    followups = _load_by_id(db, InterviewAnswer, (a.trigger_interview_answer_id for a in alerts))
    return [
        *encounters,
        *followups,
        *_load_by_id(db, Patient, (e.patient_id for e in encounters)),
        *_load_by_id(db, Department, (e.department_id for e in encounters)),
        *_load_by_id(db, QuestionnaireVersion, (e.questionnaire_version_id for e in encounters)),
        *_load_by_id(db, SafetyRule, (a.rule_id for a in alerts)),
        *_load_by_id(db, IntakeAnswer, (a.trigger_answer_id for a in alerts)),
        *_load_by_id(db, InterviewTurn, (f.turn_id for f in followups)),
    ]


def alert_item(
    db, alert: SafetyAlert, names: dict | None = None, locations: dict | None = None
) -> dict:
    encounter = db.get(Encounter, alert.encounter_id)
    patient = db.get(Patient, encounter.patient_id)
    department = db.get(Department, encounter.department_id)
    rule = db.get(SafetyRule, alert.rule_id) if alert.rule_id else None
    if names is None:
        names = _names(
            db,
            [
                alert.raised_by_id,
                alert.acknowledged_by_id,
                alert.attended_by_id,
                alert.resolved_by_id,
            ],
        )
    return {
        "id": str(alert.id),
        "kind": alert.kind,
        "status": alert.status,
        "encounter_id": str(encounter.id),
        "token_number": encounter.token_number,
        "patient_name": patient.full_name,
        "department_name": department.name if department else None,
        "location": (
            locations[encounter.id]
            if locations is not None and encounter.id in locations
            else _location(db, encounter.id)
        ),
        "rule": (
            {
                "id": str(rule.id),
                "name": rule.name,
                "is_placeholder": rule.status == RULE_PLACEHOLDER,
            }
            if rule
            else None
        ),
        "trigger": _trigger(
            db,
            encounter,
            alert.trigger_answer_id,
            alert.trigger_interview_answer_id,
            alert.rule_id,
        ),
        "staff_instruction": rule.staff_instruction if rule else None,
        "reason": alert.reason,
        "escalation_level": safety_rules.escalation_level(alert),
        "created_at": _iso(alert.created_at),
        "raised_by_name": names.get(alert.raised_by_id),
        "acknowledged_by_name": names.get(alert.acknowledged_by_id),
        "acknowledged_at": _iso(alert.acknowledged_at),
        "attended_by_name": names.get(alert.attended_by_id),
        "attended_at": _iso(alert.attended_at),
        "resolved_by_name": names.get(alert.resolved_by_id),
        "resolved_at": _iso(alert.resolved_at),
        "action_note": alert.action_note,
    }


_STATUS_FILTERS = {
    "active": ACTIVE_STATUSES,
    "all": ALERT_STATUSES,
    **{status: (status,) for status in ALERT_STATUSES},
}


@router.get("/alerts")
def list_alerts(
    current: AlertViewer,
    db: DbSession,
    status: str = "active",
    department_id: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict:
    statuses = _STATUS_FILTERS.get(status)
    if statuses is None:
        raise HTTPException(
            status_code=422,
            detail="Status must be active, open, acknowledged, attended, resolved or all.",
        )
    query = select(SafetyAlert).where(
        SafetyAlert.clinic_id == current.clinic_id, SafetyAlert.status.in_(statuses)
    )
    if department_id is not None:
        query = query.join(Encounter, Encounter.id == SafetyAlert.encounter_id).where(
            Encounter.department_id == department_id
        )
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    if status in ("active", "open"):
        # Unacknowledged first, then oldest first (the longest-waiting patient on top).
        order = (
            case((SafetyAlert.status == ALERT_OPEN, 0), else_=1),
            SafetyAlert.created_at.asc(),
        )
    else:
        order = (SafetyAlert.created_at.desc(),)
    alerts = db.scalars(
        query.order_by(*order, SafetyAlert.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    if safety_rules.apply_escalation(list(alerts)):
        db.commit()
    names = _names(
        db,
        [
            uid
            for a in alerts
            for uid in (a.raised_by_id, a.acknowledged_by_id, a.attended_by_id, a.resolved_by_id)
        ],
    )
    prefetched = _prefetch_alert_rows(db, list(alerts))  # noqa: F841 (keeps rows loaded)
    locations = _locations(db, [a.encounter_id for a in alerts])
    return {
        "items": [alert_item(db, a, names, locations) for a in alerts],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/alerts/summary")
def alerts_summary(current: Staff, db: DbSession) -> dict:
    # The responder count is not sensitive and every staff screen needs it to warn when
    # nobody on duty would receive a Safety Alert; alert counts stay limited to alert roles.
    online = safety_rules.responders_online(db, current.clinic_id)
    if not can_view_alerts(current):
        return {"open": 0, "active": 0, "responders_online": online}
    counts = dict(
        db.execute(
            select(SafetyAlert.status, func.count())
            .where(
                SafetyAlert.clinic_id == current.clinic_id,
                SafetyAlert.status.in_(ACTIVE_STATUSES),
            )
            .group_by(SafetyAlert.status)
        ).all()
    )
    return {
        "open": counts.get(ALERT_OPEN, 0),
        "active": sum(counts.values()),
        "responders_online": online,
    }


def _owned_alert(db, alert_id: uuid.UUID, clinic_id: uuid.UUID) -> SafetyAlert:
    alert = db.scalar(select(SafetyAlert).where(SafetyAlert.id == alert_id).with_for_update())
    if alert is None or alert.clinic_id != clinic_id:
        raise not_found()
    return alert


def _transition(
    db, current: CurrentUser, alert_id: uuid.UUID, allowed_from: tuple[str, ...], to: str
) -> SafetyAlert:
    alert = _owned_alert(db, alert_id, current.clinic_id)
    if alert.status not in allowed_from:
        raise api_error(
            409,
            f"This alert is already {alert.status}. Reload to see the latest state.",
            "invalid_transition",
        )
    # Keep the escalation reached while it was open.
    safety_rules.apply_escalation([alert])
    now = utcnow()
    alert.status = to
    if to == ALERT_ACKNOWLEDGED:
        alert.acknowledged_by_id, alert.acknowledged_at = current.id, now
    elif to == ALERT_ATTENDED:
        alert.attended_by_id, alert.attended_at = current.id, now
    elif to == ALERT_RESOLVED:
        alert.resolved_by_id, alert.resolved_at = current.id, now
    return alert


def _finish(db, current: CurrentUser, alert: SafetyAlert, action: str) -> dict:
    audit.record(
        db,
        action=action,
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="safety_alert",
        target_id=alert.id,
        details={"status": alert.status, "kind": alert.kind},
    )
    db.commit()
    return alert_item(db, alert)


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: uuid.UUID, current: AlertResponder, db: DbSession) -> dict:
    alert = _transition(db, current, alert_id, (ALERT_OPEN,), ALERT_ACKNOWLEDGED)
    return _finish(db, current, alert, "alert.acknowledge")


@router.post("/alerts/{alert_id}/attend")
def attend_alert(alert_id: uuid.UUID, current: AlertResponder, db: DbSession) -> dict:
    alert = _transition(db, current, alert_id, (ALERT_ACKNOWLEDGED,), ALERT_ATTENDED)
    return _finish(db, current, alert, "alert.attend")


@router.post("/alerts/{alert_id}/resolve")
def resolve_alert(
    alert_id: uuid.UUID, body: AlertResolve, current: AlertResponder, db: DbSession
) -> dict:
    alert = _transition(db, current, alert_id, (ALERT_ACKNOWLEDGED, ALERT_ATTENDED), ALERT_RESOLVED)
    alert.action_note = body.action_note
    return _finish(db, current, alert, "alert.resolve")


@router.post("/encounters/{encounter_id}/alerts", status_code=201)
def raise_manual_alert(
    encounter_id: uuid.UUID, body: ManualAlertIn, current: ManualAlertRaiser, db: DbSession
) -> dict:
    encounter = get_owned(db, Encounter, encounter_id, current.clinic_id)
    if encounter.status == CANCELLED:
        raise api_error(409, "This visit is cancelled.", "invalid_status")
    alert = SafetyAlert(
        id=uuid.uuid4(),
        clinic_id=current.clinic_id,
        encounter_id=encounter.id,
        kind="manual",
        reason=body.reason,
        status=ALERT_OPEN,
        escalation_level=0,
        raised_by_id=current.id,
    )
    db.add(alert)
    db.flush()
    audit.record(
        db,
        action="alert.raised",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="safety_alert",
        target_id=alert.id,
        details={"kind": "manual", "encounter_id": str(encounter.id)},
    )
    db.commit()
    db.refresh(alert)
    return alert_item(db, alert)
