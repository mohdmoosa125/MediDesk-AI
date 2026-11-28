"""Deterministic Safety Rules and Safety Alerts. The AI never creates, changes or evaluates
these: a rule is a plain condition on one saved Original Answer.

- Active rules: status approved, plus status placeholder only while Demo Mode is on.
- A match opens a Safety Alert unless an unresolved alert for the same (encounter, rule)
  already exists, and returns the rule's patient instruction (what the patient should do).
- Patient instructions never reassure ("you are safe", "nothing serious", ...).
- `mentions_any` (story 8) matches phrases in free text on whole tokens, with no negation
  suppression ("no chest pain" still alerts: a missed danger sign is worse than an extra alert).
  The reserved question id `free_text` matches every questionnaire text answer and every
  kiosk follow-up answer (typed, confirmed voice, or the label of a chosen option).
"""

import math
import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    Encounter,
    IntakeAnswer,
    InterviewAnswer,
    InterviewTurn,
    QuestionnaireVersion,
    SafetyAlert,
    SafetyRule,
)
from app.models.constants import (
    ALERT_OPEN,
    ALERT_RESOLVED,
    ANSWERED,
    RULE_APPROVED,
    RULE_PLACEHOLDER,
)
from app.services import audit, presence
from app.services import questionnaire_engine as engine
from app.services.clock import as_utc, utcnow
from app.services.questionnaire_engine import (
    PREFIX_MARK,
    PREFIX_MIN_CHARS,
    condition_matches,
    parse_phrase,
    text_mentions_any,
)

MENTIONS_ANY = "mentions_any"
FREE_TEXT = "free_text"  # reserved question id: every free-text answer incl. kiosk follow-ups
RULE_OPS = ("includes", "equals", "is_yes", MENTIONS_ANY)
MAX_PHRASES = 50
PHRASE_MIN_CHARS = 2
PHRASE_MAX_CHARS = 60
TEXT_QUESTION_TYPES = (engine.LONG_TEXT, engine.SHORT_TEXT)
ESCALATION_STEP = timedelta(minutes=2)

# Lower-case fragments refused in patient instructions: reassurance, a medical conclusion,
# or a promise that staff are coming (the patient must act, not wait).
REASSURANCE_PHRASES = (
    "you are safe",
    "you're safe",
    "you are fine",
    "you're fine",
    "you are ok",
    "you're ok",
    "you will be fine",
    "you'll be fine",
    "no need",
    "nothing serious",
    "nothing to worry",
    "don't worry",
    "do not worry",
    "not an emergency",
    "not serious",
    "not urgent",
    "no danger",
    "it is normal",
    "it's normal",
    "staff are coming",
    "staff will come",
    "someone is coming",
    "someone will come",
    "help is on the way",
    "सुरक्षित हैं",
    "चिंता न करें",
    "चिंता मत करें",
    "चिंता की कोई बात नहीं",
    "घबराने की कोई बात नहीं",
    "कोई ज़रूरत नहीं",
    "कोई जरूरत नहीं",
    "गंभीर नहीं",
    "आपातकाल नहीं",
)

_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def responders_online(db: Session, clinic_id: uuid.UUID) -> int:
    """Shared helper (also for the dashboard): Alert Responders currently on duty."""
    return presence.responders_online(db, clinic_id)


def rule_key_from_name(name: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if not key or not key[0].isalpha():
        key = f"rule_{key}".rstrip("_")
    return key[:64]


def valid_rule_key(key: str) -> bool:
    return bool(_KEY_PATTERN.match(key))


def condition_problems(condition: object) -> list[str]:
    if not isinstance(condition, dict):
        return ["The condition must be an object with question_id, op and value."]
    problems = []
    if set(condition) - {"question_id", "op", "value"}:
        problems.append("The condition may only contain question_id, op and value.")
    qid = condition.get("question_id")
    if not isinstance(qid, str) or not _KEY_PATTERN.match(qid):
        problems.append("The condition needs the id of a question.")
    op = condition.get("op")
    if op not in RULE_OPS:
        problems.append(f"The condition operation must be one of: {', '.join(RULE_OPS)}.")
    value = condition.get("value")
    if op in ("includes", "equals"):
        if isinstance(value, bool) or not isinstance(value, str | int | float) or value == "":
            problems.append(f"The condition needs a value for '{op}'.")
    if op == "is_yes" and value is not None:
        problems.append("Leave the value empty for 'is_yes'.")
    if op == MENTIONS_ANY:
        problems += phrase_problems(value)
    elif qid == FREE_TEXT:
        problems.append(
            f"'{FREE_TEXT}' (any free-text answer) can only be used with '{MENTIONS_ANY}'."
        )
    return problems


def phrase_problems(value: object) -> list[str]:
    """1-50 phrases, each 2-60 characters after normalisation, no duplicates. A trailing "*"
    makes the last word a prefix ("faint*"); it needs at least 3 letters before the "*"."""
    if not isinstance(value, list) or not all(isinstance(p, str) for p in value):
        return [f"'{MENTIONS_ANY}' needs a list of words or phrases."]
    if not 1 <= len(value) <= MAX_PHRASES:
        return [f"Give between 1 and {MAX_PHRASES} words or phrases."]
    problems = []
    seen: set[tuple[str, bool]] = set()
    for phrase in value:
        shown = phrase.strip()[:PHRASE_MAX_CHARS]
        tokens, prefix = parse_phrase(phrase)
        normal = " ".join(tokens)
        if PREFIX_MARK in phrase.strip().rstrip(PREFIX_MARK) or phrase.strip().endswith("**"):
            problems.append(f"Use '*' only once, at the end of a word or phrase ('{shown}').")
        elif not PHRASE_MIN_CHARS <= len(normal) <= PHRASE_MAX_CHARS:
            problems.append(
                f"Each word or phrase needs {PHRASE_MIN_CHARS}-{PHRASE_MAX_CHARS} characters "
                f"(found '{shown}')."
            )
        elif prefix and len(tokens[-1]) < PREFIX_MIN_CHARS:
            problems.append(f"Put at least {PREFIX_MIN_CHARS} letters before '*' ('{shown}').")
        elif (normal, prefix) in seen:
            problems.append(f"The word or phrase '{shown}' is listed twice.")
        seen.add((normal, prefix))
    return problems


def reassurance_problem(texts: dict) -> str | None:
    for lang, text in (texts or {}).items():
        lowered = str(text).lower().replace("’", "'")
        for phrase in REASSURANCE_PHRASES:
            if phrase in lowered:
                return (
                    f"The patient instruction ({lang}) must not reassure the patient or say "
                    f"that staff are coming (found '{phrase}'). Tell the patient what to do."
                )
    return None


def is_active(rule: SafetyRule, settings: Settings) -> bool:
    return rule.status == RULE_APPROVED or (rule.status == RULE_PLACEHOLDER and settings.demo_mode)


def active_rules(db: Session, clinic_id: uuid.UUID, settings: Settings) -> list[SafetyRule]:
    statuses = [RULE_APPROVED] + ([RULE_PLACEHOLDER] if settings.demo_mode else [])
    rules = db.scalars(
        select(SafetyRule)
        .where(SafetyRule.clinic_id == clinic_id, SafetyRule.status.in_(statuses))
        .order_by(SafetyRule.rule_key, SafetyRule.version_no)
    ).all()
    # One active version per rule_key: the approved one wins over placeholders.
    chosen: dict[str, SafetyRule] = {}
    for rule in rules:
        current = chosen.get(rule.rule_key)
        if (
            current is None
            or (rule.status == RULE_APPROVED and current.status != RULE_APPROVED)
            or (rule.status == current.status and rule.version_no > current.version_no)
        ):
            chosen[rule.rule_key] = rule
    return list(chosen.values())


def instruction_payload(rule: SafetyRule) -> dict:
    return {
        "rule_id": str(rule.id),
        "text": rule.patient_instruction,
        "is_placeholder": rule.status == RULE_PLACEHOLDER,
    }


def _open_alert_exists(db: Session, encounter_id: uuid.UUID, rule_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(SafetyAlert.id).where(
                SafetyAlert.encounter_id == encounter_id,
                SafetyAlert.rule_id == rule_id,
                SafetyAlert.status != ALERT_RESOLVED,
            )
        )
        is not None
    )


def evaluate_answer(
    db: Session,
    encounter: Encounter,
    answer: IntakeAnswer,
    settings: Settings,
    *,
    actor_type: str,
    actor_user_id: uuid.UUID | None = None,
    raise_alerts: bool = True,
) -> list[dict]:
    """Evaluate active rules on one saved answer. Opens alerts (deduplicated) and returns
    the patient instructions of every matching rule. Caller commits."""
    instructions = []
    is_text: bool | None = None  # looked up only when a free_text rule is active
    for rule in active_rules(db, encounter.clinic_id, settings):
        if is_free_text_rule(rule) and is_text is None:
            is_text = _is_text_question(db, encounter, answer.question_id)
        if not _rule_matches_answer(rule, answer, bool(is_text)):
            continue
        instructions.append(instruction_payload(rule))
        if raise_alerts and not _open_alert_exists(db, encounter.id, rule.id):
            _create_rule_alert(
                db, encounter, rule, actor_type, actor_user_id, trigger_answer_id=answer.id
            )
    return instructions


def is_free_text_rule(rule: SafetyRule) -> bool:
    condition = rule.condition or {}
    return condition.get("question_id") == FREE_TEXT and condition.get("op") == MENTIONS_ANY


def _rule_matches_answer(rule: SafetyRule, answer: IntakeAnswer, is_text: bool) -> bool:
    """Does `rule` match one questionnaire answer? `is_text`: the answer's question is a
    short_text / long_text question (needed for free_text rules only)."""
    condition = rule.condition or {}
    if is_free_text_rule(rule):
        if not is_text:
            return False
    elif condition.get("question_id") != answer.question_id:
        return False
    return condition_matches(condition, answer.answer_state, answer.value)


def _encounter_questions(db: Session, encounter: Encounter) -> dict[str, dict]:
    version = (
        db.get(QuestionnaireVersion, encounter.questionnaire_version_id)
        if encounter.questionnaire_version_id
        else None
    )
    return engine.question_map(version.definition if version else {})


def _is_text_question(db: Session, encounter: Encounter, question_id: str) -> bool:
    question = _encounter_questions(db, encounter).get(question_id)
    return (question or {}).get("type") in TEXT_QUESTION_TYPES


def current_rule_match(db: Session, encounter: Encounter, rule: SafetyRule) -> dict | None:
    """The first CURRENT answer of the visit that still matches `rule` (used when the answer
    that raised an alert was changed later): questionnaire answers in questionnaire order,
    then (free_text rules only) current kiosk follow-up answers in turn order. Returns
    {"kind": "answer"|"followup", "answer": row, "question_text": str|None,
    "answer_text": str} or None when nothing current matches."""
    questions = _encounter_questions(db, encounter)
    order = {qid: index for index, qid in enumerate(questions)}
    rows = db.scalars(
        select(IntakeAnswer).where(
            IntakeAnswer.encounter_id == encounter.id,
            IntakeAnswer.superseded_by_id.is_(None),
            IntakeAnswer.voided_at.is_(None),
        )
    ).all()
    for row in sorted(rows, key=lambda r: order.get(r.question_id, len(order))):
        question = questions.get(row.question_id)
        is_text = (question or {}).get("type") in TEXT_QUESTION_TYPES
        if _rule_matches_answer(rule, row, is_text):
            return {
                "kind": "answer",
                "answer": row,
                "question_text": ((question or {}).get("text") or {}).get("en"),
                "answer_text": engine.answer_display(question, row.answer_state, row.value),
            }
    if not is_free_text_rule(rule):
        return None
    followups = db.execute(
        select(InterviewAnswer, InterviewTurn)
        .join(InterviewTurn, InterviewTurn.id == InterviewAnswer.turn_id)
        .where(
            InterviewTurn.encounter_id == encounter.id,
            InterviewAnswer.superseded_by_id.is_(None),
        )
        .order_by(InterviewTurn.seq)
    ).all()
    for followup, turn in followups:
        text = interview_answer_text(followup)
        if text is not None and text_mentions_any(text, (rule.condition or {}).get("value")):
            return {
                "kind": "followup",
                "answer": followup,
                "question_text": turn.question_text,
                "answer_text": text,
            }
    return None


def interview_answer_text(answer: InterviewAnswer) -> str | None:
    """The free text of a kiosk follow-up answer: typed / confirmed voice text, or the label
    of the chosen option. None when the patient did not answer (dont_know, skipped, ...)."""
    if answer.answer_state != ANSWERED or not isinstance(answer.value, dict):
        return None
    text = answer.value.get("text")
    if not isinstance(text, str):
        text = answer.value.get("choice")
    return text if isinstance(text, str) and text.strip() else None


def evaluate_interview_answer(
    db: Session,
    encounter: Encounter,
    answer: InterviewAnswer,
    settings: Settings,
    *,
    actor_type: str,
    actor_user_id: uuid.UUID | None = None,
    raise_alerts: bool = True,
) -> list[dict]:
    """Evaluate the active `free_text` / `mentions_any` rules of the encounter's Facility on
    one saved kiosk follow-up answer. Opens alerts (deduplicated, with
    trigger_interview_answer_id) and returns the matching rules' patient instructions.
    Caller commits."""
    text = interview_answer_text(answer)
    if text is None:
        return []
    instructions = []
    for rule in active_rules(db, encounter.clinic_id, settings):
        condition = rule.condition or {}
        if condition.get("question_id") != FREE_TEXT or condition.get("op") != MENTIONS_ANY:
            continue
        if not text_mentions_any(text, condition.get("value")):
            continue
        instructions.append(instruction_payload(rule))
        if raise_alerts and not _open_alert_exists(db, encounter.id, rule.id):
            _create_rule_alert(
                db,
                encounter,
                rule,
                actor_type,
                actor_user_id,
                trigger_interview_answer_id=answer.id,
            )
    return instructions


def _create_rule_alert(
    db: Session,
    encounter: Encounter,
    rule: SafetyRule,
    actor_type: str,
    actor_user_id: uuid.UUID | None,
    *,
    trigger_answer_id: uuid.UUID | None = None,
    trigger_interview_answer_id: uuid.UUID | None = None,
) -> None:
    alert = SafetyAlert(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        kind="rule",
        rule_id=rule.id,
        trigger_answer_id=trigger_answer_id,
        trigger_interview_answer_id=trigger_interview_answer_id,
        status=ALERT_OPEN,
        escalation_level=0,
    )
    try:
        with db.begin_nested():
            db.add(alert)
            db.flush()
    except IntegrityError:
        # Another request opened the same alert a moment ago (partial unique index).
        return
    audit.record(
        db,
        action="alert.raised",
        clinic_id=encounter.clinic_id,
        actor_type=actor_type,
        actor_user_id=actor_user_id,
        target_type="safety_alert",
        target_id=alert.id,
        details={
            "kind": "rule",
            "rule_id": str(rule.id),
            "encounter_id": str(encounter.id),
            "placeholder": rule.status == RULE_PLACEHOLDER,
            "trigger": "followup" if trigger_interview_answer_id is not None else "answer",
        },
    )


def escalation_level(alert: SafetyAlert, now: datetime | None = None) -> int:
    """Open alerts escalate one level per 2 minutes without acknowledgement."""
    if alert.status != ALERT_OPEN or alert.created_at is None:
        return alert.escalation_level or 0
    age = (now or utcnow()) - as_utc(alert.created_at)
    return max(alert.escalation_level or 0, math.floor(age / ESCALATION_STEP))


def apply_escalation(alerts: list[SafetyAlert], now: datetime | None = None) -> bool:
    """Store the escalation level computed on read. Returns True if anything changed."""
    now = now or utcnow()
    changed = False
    for alert in alerts:
        level = escalation_level(alert, now)
        if level > (alert.escalation_level or 0):
            alert.escalation_level = level
            alert.last_escalated_at = now
            changed = True
    return changed
