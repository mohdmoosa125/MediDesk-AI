"""Deterministic safety rules on free text and kiosk follow-up answers (spec-kiosk-ai-interview,
story 8): the `mentions_any` operation, the reserved question id `free_text`, alerts with
`trigger_interview_answer_id`, Alert Station trigger, patient sheet lines and the placeholder
sample rule. Synthetic data only. The AI is never used for matching."""

import copy
import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import AuditEvent, InterviewAnswer, SafetyAlert, SafetyRule
from app.models.constants import RULE_APPROVED, RULE_PLACEHOLDER
from app.providers.ai_mock import MockAIProvider
from app.services import patient_sheet, safety_rules
from app.services import questionnaire_engine as engine
from app.services.questionnaire_engine import (
    condition_matches,
    normalise_free_text,
    parse_phrase,
    text_mentions_any,
)
from app.services.sample_content import (
    GENERAL_OPD_QUESTIONNAIRE,
    PLACEHOLDER_FREE_TEXT_PATIENT_INSTRUCTION,
    PLACEHOLDER_FREE_TEXT_RULE,
)
from scripts.seed_demo_free_text_rule import seed_free_text_rule
from tests.factories import make_facility
from tests.intake_helpers import accept_consent, answer, make_intake, start_ok

PHRASES = ["chest pain", "बेहोश", "fainted", "seene mein dard"]
PATIENT_TEXT = {"en": "Please tell the reception desk now.", "hi": "कृपया अभी रिसेप्शन पर बताएँ।"}
STAFF_TEXT = {"en": "Go to the patient now.", "hi": "अभी मरीज़ के पास जाएँ।"}
COMPLAINT = "Synthetic stomach pain since 3 days"


@pytest.fixture(autouse=True)
def draft_hooks(monkeypatch):
    monkeypatch.setattr("app.services.drafts.on_intake_submitted", lambda *a, **k: None)
    monkeypatch.setattr("app.services.drafts.on_answers_changed", lambda *a, **k: None)


def _add_rule(db, clinic_id, *, question_id="free_text", phrases=None, status=RULE_PLACEHOLDER):
    rule = SafetyRule(
        id=uuid.uuid4(),
        clinic_id=clinic_id,
        rule_key=f"danger_words_{uuid.uuid4().hex[:6]}",
        version_no=1,
        name="Danger words (test placeholder)",
        status=status,
        condition={"question_id": question_id, "op": "mentions_any", "value": phrases or PHRASES},
        patient_instruction=dict(PATIENT_TEXT),
        staff_instruction=dict(STAFF_TEXT),
    )
    db.add(rule)
    db.commit()
    return rule


@pytest.fixture
def setup(db, facility):
    s = make_intake(db, facility)
    s.extra["rule"] = _add_rule(db, facility.clinic.id)
    return s


@pytest.fixture
def interview(db, setup):
    setup.facility.clinic.kiosk_interview_enabled = True
    db.commit()
    return setup


def _alerts(db, encounter_id) -> list[SafetyAlert]:
    db.expire_all()
    return list(
        db.scalars(
            select(SafetyAlert)
            .where(SafetyAlert.encounter_id == encounter_id)
            .order_by(SafetyAlert.created_at)
        )
    )


def _raised(db, clinic_id) -> list[AuditEvent]:
    db.expire_all()
    return list(
        db.scalars(
            select(AuditEvent).where(
                AuditEvent.clinic_id == clinic_id, AuditEvent.action == "alert.raised"
            )
        )
    )


def _kiosk(make_client, setup):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    assert answer(client, headers, "q_urgent", {"choices": ["none"]}).status_code == 200
    return client, headers


def _rule_ids(response) -> list[str]:
    return [i["rule_id"] for i in response.json()["safety_instructions"]]


def _followup(make_client, setup, monkeypatch, choices=None):
    """Kiosk with the complaint answered and an open follow-up turn (mock interviewer)."""
    if choices is not None:
        monkeypatch.setattr(
            MockAIProvider,
            "next_question",
            lambda self, payload, timeout: {
                "done": False,
                "question": "Did anything else happen?",
                "choices": list(choices),
            },
        )
    client, headers = _kiosk(make_client, setup)
    assert answer(client, headers, "q_concern", {"text": COMPLAINT}).status_code == 200
    step = client.get("/api/v1/intake/interview/next", headers=headers).json()
    assert step["kind"] == "followup", step
    return client, headers, step["turn_id"]


def _answer_turn(client, headers, turn_id, value=None, state="answered"):
    return client.post(
        f"/api/v1/intake/interview/turns/{turn_id}/answer",
        json={"answer_state": state, "value": value},
        headers=headers,
    )


# ---------------------------------------------------------------------------
# Pure matching
# ---------------------------------------------------------------------------


def test_normalisation_nfc_casefold_punctuation_and_nukta():
    assert normalise_free_text("  Chest-PAIN!!  since\tmorning. ") == "chest pain since morning"
    # Precomposed nukta letter (U+095B) and letter + nukta (U+091C U+093C) are the same.
    assert normalise_free_text("ज़") == normalise_free_text("ज़")
    # Devanagari danda is punctuation; chandrabindu folds to anusvara; vowel signs stay.
    assert normalise_free_text("हाँ, बेहोश हो गया था।") == "हां बेहोश हो गया था"


@pytest.mark.parametrize(
    ("text", "phrases", "expected"),
    [
        ("I have chest pain since morning", ["chest pain"], True),
        ("no chest pain", ["chest pain"], True),  # conservative: no negation suppression
        ("I was painting the house", ["pain"], False),  # whole tokens only
        ("CHEST, pain", ["chest pain"], True),
        ("chest is fine, pain in leg", ["chest pain"], False),
        ("हाँ, बेहोश हो गया था", ["बेहोश"], True),
        ("Behosh ho gaya", ["behosh"], True),
        ("ज़ोर से दर्द", ["ज़ोर"], True),  # nukta variants
        ("", ["chest pain"], False),
        ("chest pain", [], False),
    ],
)
def test_text_mentions_any(text, phrases, expected):
    assert text_mentions_any(text, phrases) is expected


def test_condition_matches_only_answered_text():
    condition = {"question_id": "q_concern", "op": "mentions_any", "value": ["chest pain"]}
    assert condition_matches(condition, "answered", {"text": "chest pain"})
    assert not condition_matches(condition, "dont_know", None)
    assert not condition_matches(condition, "answered", {"choice": "chest pain"})


@pytest.mark.parametrize(
    "value",
    [
        [],
        [f"phrase {i:02d}" for i in range(51)],
        ["x"],
        ["!!"],  # nothing left after normalisation
        ["chest pain", "Chest  Pain!"],
        ["a" * 61],
        "chest pain",
        [1, 2],
    ],
)
def test_phrase_validation_problems(value):
    condition = {"question_id": "free_text", "op": "mentions_any", "value": value}
    assert safety_rules.condition_problems(condition)


def test_free_text_only_with_mentions_any_and_valid_lists_pass():
    assert safety_rules.condition_problems(
        {"question_id": "free_text", "op": "includes", "value": "x"}
    )
    assert (
        safety_rules.condition_problems(
            {"question_id": "free_text", "op": "mentions_any", "value": ["ab", "a" * 60]}
        )
        == []
    )
    assert (
        safety_rules.condition_problems(
            {"question_id": "q_concern", "op": "mentions_any", "value": PHRASES}
        )
        == []
    )


# ---------------------------------------------------------------------------
# Rule editor API
# ---------------------------------------------------------------------------


def _body(value, question_id="free_text", patient=None):
    return {
        "name": "Danger words",
        "condition": {"question_id": question_id, "op": "mentions_any", "value": value},
        "patient_instruction": patient or dict(PATIENT_TEXT),
        "staff_instruction": dict(STAFF_TEXT),
    }


@pytest.mark.parametrize(
    "value",
    [[], [f"phrase {i:02d}" for i in range(51)], ["x"], ["chest pain", "chest pain"]],
)
def test_create_rule_refuses_bad_phrase_lists(make_client, setup, value):
    response = make_client(setup.facility.admin).post("/api/v1/safety-rules", json=_body(value))
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_rule" and error["message"]


def test_create_rule_refuses_reassurance(make_client, setup):
    response = make_client(setup.facility.admin).post(
        "/api/v1/safety-rules",
        json=_body(["chest pain"], patient={"en": "Don't worry.", "hi": "कृपया बताएँ।"}),
    )
    assert response.status_code == 422


def test_created_free_text_rule_needs_four_eyes(make_client, setup, db):
    admin = make_client(setup.facility.admin)
    created = admin.post("/api/v1/safety-rules", json=_body(PHRASES))
    assert created.status_code == 201, created.text
    rule = created.json()
    assert rule["status"] == "placeholder" and rule["condition"]["op"] == "mentions_any"
    approved = make_client(setup.facility.approver).post(
        f"/api/v1/safety-rules/{rule['id']}/approve"
    )
    assert approved.status_code == 200 and approved.json()["status"] == "approved"


# ---------------------------------------------------------------------------
# Questionnaire free-text answers
# ---------------------------------------------------------------------------


def test_complaint_mentions_danger_opens_alert(make_client, setup, db):
    client, headers = _kiosk(make_client, setup)
    response = answer(client, headers, "q_concern", {"text": "I have chest pain since morning"})
    assert response.status_code == 200, response.text
    rule = setup.extra["rule"]
    assert _rule_ids(response) == [str(rule.id)]
    assert response.json()["safety_instructions"][0]["text"] == PATIENT_TEXT
    alerts = _alerts(db, setup.encounter.id)
    assert len(alerts) == 1 and alerts[0].rule_id == rule.id
    assert str(alerts[0].trigger_answer_id) == response.json()["answer_id"]
    assert alerts[0].trigger_interview_answer_id is None
    raised = _raised(db, setup.facility.clinic.id)
    assert len(raised) == 1 and "chest" not in json.dumps(raised[0].details).lower()


def test_negated_mention_still_alerts(make_client, setup, db):
    client, headers = _kiosk(make_client, setup)
    response = answer(client, headers, "q_concern", {"text": "no chest pain, only cough"})
    assert _rule_ids(response) == [str(setup.extra["rule"].id)]
    assert len(_alerts(db, setup.encounter.id)) == 1


def test_substring_only_does_not_match(make_client, db, facility):
    setup = make_intake(db, facility)
    _add_rule(db, facility.clinic.id, phrases=["pain"])
    client, headers = _kiosk(make_client, setup)
    response = answer(client, headers, "q_concern", {"text": "Sore wrist after painting"})
    assert response.json()["safety_instructions"] == []
    assert _alerts(db, setup.encounter.id) == []


def test_dont_know_text_answer_does_not_match(make_client, setup, db):
    client, headers = _kiosk(make_client, setup)
    response = answer(client, headers, "q_concern", None, state="dont_know")
    assert response.status_code == 200, response.text
    assert response.json()["safety_instructions"] == []
    assert _alerts(db, setup.encounter.id) == []


def test_free_text_matches_any_text_question_and_dedupes(make_client, setup, db):
    client, headers = _kiosk(make_client, setup)
    answer(client, headers, "q_concern", {"text": "Synthetic chest pain"})
    other = answer(client, headers, "q_other", {"text": "I fainted last week"})
    assert _rule_ids(other) == [str(setup.extra["rule"].id)]  # instruction shown again
    assert len(_alerts(db, setup.encounter.id)) == 1  # one open alert per rule per visit


def test_question_specific_mentions_rule_matches_only_that_question(make_client, db, facility):
    setup = make_intake(db, facility)
    rule = _add_rule(db, facility.clinic.id, question_id="q_other", phrases=["chest pain"])
    client, headers = _kiosk(make_client, setup)
    assert (
        answer(client, headers, "q_concern", {"text": "chest pain"}).json()["safety_instructions"]
        == []
    )
    response = answer(client, headers, "q_other", {"text": "chest pain"})
    assert _rule_ids(response) == [str(rule.id)]


def test_staff_correction_is_evaluated(make_client, setup, db):
    client, headers = _kiosk(make_client, setup)
    saved = answer(client, headers, "q_concern", {"text": "Synthetic cough"}).json()
    assert _alerts(db, setup.encounter.id) == []
    corrected = make_client(setup.facility.staff).post(
        f"/api/v1/encounters/{setup.encounter.id}/answers/{saved['answer_id']}/correct",
        json={
            "answer_state": "answered",
            "value": {"text": "Synthetic cough and chest pain"},
            "reason": "Patient told reception",
        },
    )
    assert corrected.status_code == 200, corrected.text
    alerts = _alerts(db, setup.encounter.id)
    assert len(alerts) == 1 and str(alerts[0].trigger_answer_id) == corrected.json()["answer_id"]


def test_rule_of_another_facility_is_never_evaluated(make_client, setup, db):
    other = make_intake(db, make_facility(db), with_rules=False)
    client, headers = _kiosk(make_client, other)
    response = answer(client, headers, "q_concern", {"text": "chest pain"})
    assert response.json()["safety_instructions"] == []
    assert _alerts(db, other.encounter.id) == []


def test_placeholder_rule_inactive_without_demo_mode(make_client, setup, db, db_settings):
    db_settings.demo_mode = False
    client, headers = _kiosk(make_client, setup)
    response = answer(client, headers, "q_concern", {"text": "chest pain"})
    assert response.json()["safety_instructions"] == []
    assert _alerts(db, setup.encounter.id) == []


def test_approved_rule_active_without_demo_mode(make_client, db, facility, db_settings):
    db_settings.demo_mode = False
    setup = make_intake(db, facility, with_rules=False)
    rule = _add_rule(db, facility.clinic.id, status=RULE_APPROVED)
    client, headers = _kiosk(make_client, setup)
    response = answer(client, headers, "q_concern", {"text": "chest pain"})
    assert _rule_ids(response) == [str(rule.id)]


# ---------------------------------------------------------------------------
# Kiosk follow-up answers
# ---------------------------------------------------------------------------


def test_followup_mention_alerts_and_returns_instruction(make_client, interview, db, monkeypatch):
    client, headers, turn_id = _followup(make_client, interview, monkeypatch)
    response = _answer_turn(client, headers, turn_id, {"text": "हाँ, बेहोश हो गया था"})
    assert response.status_code == 200, response.text
    body = response.json()
    rule = interview.extra["rule"]
    assert [i["rule_id"] for i in body["safety_instructions"]] == [str(rule.id)]
    assert body["safety_instructions"][0]["text"] == PATIENT_TEXT
    assert body["next"]["kind"] == "followup"  # the follow-ups go on
    alerts = _alerts(db, interview.encounter.id)
    assert len(alerts) == 1
    assert str(alerts[0].trigger_interview_answer_id) == body["answer_id"]
    assert alerts[0].trigger_answer_id is None and alerts[0].rule_id == rule.id
    raised = _raised(db, interview.facility.clinic.id)
    assert len(raised) == 1 and raised[0].details["trigger"] == "followup"
    assert "बेहोश" not in json.dumps(raised[0].details, ensure_ascii=False)

    station = make_client(interview.facility.staff).get("/api/v1/alerts").json()["items"]
    trigger = station[0]["trigger"]
    assert trigger["source"] == "followup"
    assert trigger["answer_display"] == "हाँ, बेहोश हो गया था"
    assert trigger["question_text"]  # the AI-written follow-up question


def test_followup_choice_label_matches(make_client, interview, db, monkeypatch):
    client, headers, turn_id = _followup(
        make_client, interview, monkeypatch, choices=["I fainted", "Nothing else"]
    )
    response = _answer_turn(client, headers, turn_id, {"choice": "I fainted"})
    assert response.status_code == 200, response.text
    assert [i["rule_id"] for i in response.json()["safety_instructions"]] == [
        str(interview.extra["rule"].id)
    ]
    station = make_client(interview.facility.staff).get("/api/v1/alerts").json()["items"]
    assert station[0]["trigger"]["answer_display"] == "I fainted"
    assert station[0]["trigger"]["question_text"] == "Did anything else happen?"


def test_followup_dont_know_does_not_match(make_client, interview, db, monkeypatch):
    client, headers, turn_id = _followup(make_client, interview, monkeypatch)
    response = _answer_turn(client, headers, turn_id, None, state="dont_know")
    assert response.status_code == 200, response.text
    assert response.json()["safety_instructions"] == []
    assert _alerts(db, interview.encounter.id) == []


def test_followup_without_mention_returns_no_instruction(make_client, interview, db, monkeypatch):
    client, headers, turn_id = _followup(make_client, interview, monkeypatch)
    response = _answer_turn(client, headers, turn_id, {"text": "Only after meals"})
    assert response.json()["safety_instructions"] == []
    assert _alerts(db, interview.encounter.id) == []


def test_second_matching_followup_no_duplicate_alert(make_client, interview, db, monkeypatch):
    client, headers, turn_id = _followup(make_client, interview, monkeypatch)
    first = _answer_turn(client, headers, turn_id, {"text": "I fainted"})
    assert first.json()["safety_instructions"]
    next_turn = first.json()["next"]
    assert next_turn["kind"] == "followup", next_turn
    second = _answer_turn(client, headers, next_turn["turn_id"], {"text": "fainted again"})
    assert second.json()["safety_instructions"]
    assert len(_alerts(db, interview.encounter.id)) == 1
    # Re-sending the identical answer raises nothing new either.
    again = _answer_turn(client, headers, next_turn["turn_id"], {"text": "fainted again"})
    assert again.json()["safety_instructions"] and len(_alerts(db, interview.encounter.id)) == 1


def test_superseded_followup_answer_leaves_alert_but_not_sheet_line(
    make_client, interview, db, monkeypatch
):
    client, headers, turn_id = _followup(make_client, interview, monkeypatch)
    first = _answer_turn(client, headers, turn_id, {"text": "I fainted yesterday"})
    db.expire_all()
    lines = patient_sheet._alert_lines(db, interview.encounter, "en")
    assert any("I fainted yesterday" in line for line in lines)

    changed = _answer_turn(client, headers, turn_id, {"text": "Only tired"})
    assert changed.status_code == 200, changed.text
    db.expire_all()
    old = db.get(InterviewAnswer, uuid.UUID(first.json()["answer_id"]))
    assert old.superseded_by_id is not None
    alerts = _alerts(db, interview.encounter.id)
    assert len(alerts) == 1 and alerts[0].status == "open"  # stays for staff
    assert not any(
        "fainted" in line for line in patient_sheet._alert_lines(db, interview.encounter, "en")
    )


def test_followup_rule_of_other_facility_not_evaluated(make_client, db, monkeypatch):
    facility_a = make_facility(db)
    _add_rule(db, facility_a.clinic.id)
    facility_b = make_facility(db)
    setup_b = make_intake(db, facility_b, with_rules=False)
    facility_b.clinic.kiosk_interview_enabled = True
    db.commit()
    client, headers, turn_id = _followup(make_client, setup_b, monkeypatch)
    response = _answer_turn(client, headers, turn_id, {"text": "I fainted"})
    assert response.json()["safety_instructions"] == []
    assert _alerts(db, setup_b.encounter.id) == []


def test_followup_placeholder_inactive_without_demo_mode(
    make_client, interview, db, db_settings, monkeypatch
):
    db_settings.demo_mode = False
    client, headers, turn_id = _followup(make_client, interview, monkeypatch)
    response = _answer_turn(client, headers, turn_id, {"text": "I fainted"})
    assert response.json()["safety_instructions"] == []
    assert _alerts(db, interview.encounter.id) == []


# ---------------------------------------------------------------------------
# Placeholder sample rule and demo top-up
# ---------------------------------------------------------------------------


def test_sample_rule_is_valid_and_neutral():
    assert safety_rules.condition_problems(PLACEHOLDER_FREE_TEXT_RULE["condition"]) == []
    assert safety_rules.reassurance_problem(PLACEHOLDER_FREE_TEXT_PATIENT_INSTRUCTION) is None
    assert "placeholder" in PLACEHOLDER_FREE_TEXT_RULE["name"].lower()
    phrases = PLACEHOLDER_FREE_TEXT_RULE["condition"]["value"]
    for text in ("I have chest pain", "सीने में दर्द है", "seene mein dard", "वो बेहोश हो गई"):
        assert text_mentions_any(text, phrases), text


def test_seed_free_text_rule_is_idempotent(db, facility):
    assert seed_free_text_rule(db, facility.clinic.id, facility.admin.id) is True
    assert seed_free_text_rule(db, facility.clinic.id, facility.admin.id) is False
    db.commit()
    rules = db.scalars(
        select(SafetyRule).where(
            SafetyRule.clinic_id == facility.clinic.id,
            SafetyRule.rule_key == PLACEHOLDER_FREE_TEXT_RULE["rule_key"],
        )
    ).all()
    assert len(rules) == 1 and rules[0].status == RULE_PLACEHOLDER
    assert rules[0].condition["question_id"] == "free_text"


# ---------------------------------------------------------------------------
# Review pass 1: shared vectors, prefixes, reserved id, non-text questions
# ---------------------------------------------------------------------------

VECTORS_PATH = Path(__file__).resolve().parent / "data" / "free_text_vectors.json"
FRONTEND_VECTORS_PATH = (
    Path(__file__).resolve().parents[2]
    / "frontend"
    / "src"
    / "features"
    / "intake"
    / "testing"
    / "freeTextVectors.json"
)
VECTORS = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize(("text", "expected"), VECTORS["normalise"])
def test_shared_normalisation_vectors(text, expected):
    assert normalise_free_text(text) == expected


@pytest.mark.parametrize(("text", "phrases", "expected"), VECTORS["match"])
def test_shared_match_vectors(text, phrases, expected):
    assert text_mentions_any(text, phrases) is expected


def test_frontend_copy_of_vectors_is_identical():
    assert json.loads(FRONTEND_VECTORS_PATH.read_text(encoding="utf-8")) == VECTORS


@pytest.mark.parametrize(
    "value",
    [["fa*"], ["fa*nt"], ["faint**"], ["*"], ["faint*", "FAINT*"]],
)
def test_prefix_phrase_problems(value):
    assert safety_rules.condition_problems(
        {"question_id": "free_text", "op": "mentions_any", "value": value}
    )


def test_prefix_and_exact_forms_may_coexist():
    condition = {"question_id": "free_text", "op": "mentions_any", "value": ["faint", "faint*"]}
    assert safety_rules.condition_problems(condition) == []
    assert parse_phrase("chest pain*") == (["chest", "pain"], True)


def test_free_text_is_a_reserved_questionnaire_id():
    definition = copy.deepcopy(GENERAL_OPD_QUESTIONNAIRE)
    definition["questions"][1]["id"] = "free_text"
    problems = engine.validate_definition(definition, ["en", "hi"])
    assert any("reserved" in p for p in problems)


def test_api_phrase_list_limits(make_client, setup):
    admin = make_client(setup.facility.admin)
    fifty = [f"phrase {i:02d}" for i in range(50)]
    assert admin.post("/api/v1/safety-rules", json=_body(fifty)).status_code == 201
    too_long = admin.post("/api/v1/safety-rules", json=_body(["a" * 61]))
    assert too_long.status_code == 422
    assert "2-60" in json.dumps(too_long.json()["error"])


def test_question_rule_must_be_on_a_text_question(make_client, setup):
    admin = make_client(setup.facility.admin)
    refused = admin.post("/api/v1/safety-rules", json=_body(["chest pain"], question_id="q_urgent"))
    assert refused.status_code == 422
    assert "not a free-text question" in json.dumps(refused.json()["error"])
    ok = admin.post("/api/v1/safety-rules", json=_body(["chest pain"], question_id="q_concern"))
    assert ok.status_code == 201
    # Not in any published questionnaire (yet): allowed.
    later = admin.post("/api/v1/safety-rules", json=_body(["chest pain"], question_id="q_future"))
    assert later.status_code == 201


@pytest.mark.parametrize(
    ("state", "value"),
    [
        ("skipped", None),
        ("dont_know", None),
        ("answered", {"text": "   "}),
        ("answered", None),
        ("answered", ["I fainted"]),
        ("answered", {"choice": 3}),
    ],
)
def test_interview_answer_text_none(state, value):
    row = InterviewAnswer(answer_state=state, value=value)
    assert safety_rules.interview_answer_text(row) is None


def test_interview_answer_text_text_and_choice():
    typed = InterviewAnswer(answer_state="answered", value={"text": "I fainted"})
    chosen = InterviewAnswer(answer_state="answered", value={"choice": "Yes, fainted"})
    assert safety_rules.interview_answer_text(typed) == "I fainted"
    assert safety_rules.interview_answer_text(chosen) == "Yes, fainted"


def test_sample_rule_covers_every_spec_phrase():
    phrases = PLACEHOLDER_FREE_TEXT_RULE["condition"]["value"]
    for text in (
        "chest pain",
        "सीने में दर्द",
        "seene mein dard",
        "breathless",
        "सांस फूल रही है",
        "साँस फूल रही है",
        "saans nahi aa rahi",
        "fainted",
        "unconscious",
        "बेहोश",
        "behosh",
        "severe bleeding",
        "बहुत खून",
        "ख़ून बह रहा है",
        "fits",
        "दौरा पड़ा",
        "suicide",
        "आत्महत्या",
        "I can’t breathe",
        "chest pains",
        "I fainted twice",
        "seizures",
    ):
        assert text_mentions_any(text, phrases), text


# ---------------------------------------------------------------------------
# Review pass 1: evaluation paths
# ---------------------------------------------------------------------------


def test_questionnaire_alert_audit_trigger_is_answer(make_client, setup, db):
    client, headers = _kiosk(make_client, setup)
    answer(client, headers, "q_concern", {"text": "chest pain"})
    raised = _raised(db, setup.facility.clinic.id)
    assert [r.details["trigger"] for r in raised] == ["answer"]


def test_choice_question_never_matches_free_text_rule(make_client, db, facility):
    setup = make_intake(db, facility, with_rules=False)
    _add_rule(db, facility.clinic.id, phrases=["chest pain", "chest_pain", "none"])
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    response = answer(client, headers, "q_urgent", {"choices": ["chest_pain"]})
    assert response.status_code == 200, response.text
    assert response.json()["safety_instructions"] == []
    assert _alerts(db, setup.encounter.id) == []


def test_staff_assisted_save_is_evaluated(make_client, setup, db):
    staff = make_client(setup.facility.staff)
    started = staff.post(
        "/api/v1/intake/staff-start",
        json={"encounter_id": str(setup.encounter.id), "respondent": "patient"},
    )
    assert started.status_code == 200, started.text
    headers = {"X-Intake-Token": started.json()["intake_token"]}
    accept_consent(staff, headers)
    answer(staff, headers, "q_urgent", {"choices": ["none"]})
    response = answer(staff, headers, "q_concern", {"text": "Patient says chest pain"})
    assert _rule_ids(response) == [str(setup.extra["rule"].id)]
    alerts = _alerts(db, setup.encounter.id)
    assert len(alerts) == 1 and str(alerts[0].trigger_answer_id) == response.json()["answer_id"]
    raised = _raised(db, setup.facility.clinic.id)
    assert raised[0].actor_user_id == setup.facility.staff.id


def test_two_rules_matching_one_answer(make_client, setup, db):
    second = _add_rule(db, setup.facility.clinic.id, phrases=["chest pain*"])
    client, headers = _kiosk(make_client, setup)
    response = answer(client, headers, "q_concern", {"text": "chest pain"})
    assert sorted(_rule_ids(response)) == sorted([str(setup.extra["rule"].id), str(second.id)])
    assert {a.rule_id for a in _alerts(db, setup.encounter.id)} == {
        setup.extra["rule"].id,
        second.id,
    }


def _resolve_all(make_client, setup):
    responder = make_client(setup.facility.staff)
    for item in responder.get("/api/v1/alerts").json()["items"]:
        responder.post(f"/api/v1/alerts/{item['id']}/acknowledge")
        resolved = responder.post(
            f"/api/v1/alerts/{item['id']}/resolve", json={"action_note": "Seen at desk"}
        )
        assert resolved.status_code == 200, resolved.text


def test_resolved_then_identical_followup_resend_raises_nothing(
    make_client, interview, db, monkeypatch
):
    client, headers, turn_id = _followup(make_client, interview, monkeypatch)
    _answer_turn(client, headers, turn_id, {"text": "I fainted"})
    _resolve_all(make_client, interview)
    again = _answer_turn(client, headers, turn_id, {"text": "I fainted"})
    assert again.json()["safety_instructions"]  # the instruction is still shown
    alerts = _alerts(db, interview.encounter.id)
    assert len(alerts) == 1 and alerts[0].status == "resolved"


def test_edited_followup_that_now_matches_raises_with_new_answer(
    make_client, interview, db, monkeypatch
):
    client, headers, turn_id = _followup(make_client, interview, monkeypatch)
    first = _answer_turn(client, headers, turn_id, {"text": "Only tired"})
    assert first.json()["safety_instructions"] == []
    edited = _answer_turn(client, headers, turn_id, {"text": "I fainted"})
    assert edited.json()["answer_id"] != first.json()["answer_id"]
    alerts = _alerts(db, interview.encounter.id)
    assert len(alerts) == 1
    assert str(alerts[0].trigger_interview_answer_id) == edited.json()["answer_id"]


def test_alert_is_kept_when_next_step_fails(make_client, interview, db, monkeypatch):
    client, headers, turn_id = _followup(make_client, interview, monkeypatch)

    def broken(*args, **kwargs):
        raise RuntimeError("synthetic next-step failure")

    monkeypatch.setattr("app.services.interview_service.next_step", broken)
    response = _answer_turn(client, headers, turn_id, {"text": "I fainted"})
    assert response.status_code == 500
    alerts = _alerts(db, interview.encounter.id)
    assert len(alerts) == 1 and alerts[0].trigger_interview_answer_id is not None
    assert db.get(InterviewAnswer, alerts[0].trigger_interview_answer_id) is not None


# ---------------------------------------------------------------------------
# Review pass 1: sheet and Alert Station when the triggering answer changed
# ---------------------------------------------------------------------------


def _lines(db, setup) -> list[str]:
    db.expire_all()
    return patient_sheet._alert_lines(db, setup.encounter, "en")


def test_sheet_line_for_questionnaire_trigger(make_client, setup, db):
    client, headers = _kiosk(make_client, setup)
    answer(client, headers, "q_concern", {"text": "chest pain since morning"})
    assert any("chest pain since morning" in line for line in _lines(db, setup))


def test_edited_followup_still_matching_keeps_sheet_line(make_client, interview, db, monkeypatch):
    # Scenario A: "I fainted yesterday" edited to "I fainted yesterday evening".
    client, headers, turn_id = _followup(make_client, interview, monkeypatch)
    _answer_turn(client, headers, turn_id, {"text": "I fainted yesterday"})
    _answer_turn(client, headers, turn_id, {"text": "I fainted yesterday evening"})
    lines = _lines(db, interview)
    assert any("I fainted yesterday evening" in line for line in lines)
    assert len(_alerts(db, interview.encounter.id)) == 1

    item = make_client(interview.facility.staff).get("/api/v1/alerts").json()["items"][0]
    assert item["trigger"]["superseded"] is True
    assert item["trigger"]["current_match"]["answer_display"] == "I fainted yesterday evening"
    assert item["trigger"]["current_match"]["source"] == "followup"


def test_edited_complaint_sheet_prints_matching_followup(make_client, interview, db, monkeypatch):
    # Scenario B: complaint "chest pain" + follow-up "बेहोश हो गया"; complaint edited to "cough".
    client, headers = _kiosk(make_client, interview)
    assert answer(client, headers, "q_concern", {"text": "chest pain"}).status_code == 200
    step = client.get("/api/v1/intake/interview/next", headers=headers).json()
    assert step["kind"] == "followup"
    _answer_turn(client, headers, step["turn_id"], {"text": "बेहोश हो गया"})
    assert len(_alerts(db, interview.encounter.id)) == 1  # one open alert per rule
    assert answer(client, headers, "q_concern", {"text": "cough"}).status_code == 200

    lines = _lines(db, interview)
    assert any("बेहोश हो गया" in line for line in lines)
    assert not any("chest pain" in line for line in lines)
    item = make_client(interview.facility.staff).get("/api/v1/alerts").json()["items"][0]
    assert item["trigger"]["question_id"] == "q_concern" and item["trigger"]["superseded"] is True
    assert item["trigger"]["current_match"]["answer_display"] == "बेहोश हो गया"


def test_edited_to_non_matching_drops_sheet_line(make_client, setup, db):
    client, headers = _kiosk(make_client, setup)
    answer(client, headers, "q_concern", {"text": "chest pain"})
    answer(client, headers, "q_concern", {"text": "cough"})
    assert _lines(db, setup) == []
    item = make_client(setup.facility.staff).get("/api/v1/alerts").json()["items"][0]
    assert item["trigger"]["superseded"] is True and item["trigger"]["current_match"] is None


def test_sheet_truncates_long_followup_answers(make_client, interview, db, monkeypatch):
    client, headers, turn_id = _followup(make_client, interview, monkeypatch)
    long_text = "I fainted " + "and then waited for a long time " * 20
    _answer_turn(client, headers, turn_id, {"text": long_text})
    [line] = [line for line in _lines(db, interview) if "I fainted" in line]
    shown = "I fainted" + line.split("I fainted", 1)[1]
    assert line.endswith("…") and len(shown) <= 200
