"""Kiosk AI interview (spec-kiosk-ai-interview, story 1): guardrailed follow-up turns after the
main complaint, fallbacks to the fixed questionnaire, voice answers, audit without text and
AIRun purpose. Synthetic data only."""

import json
import time
import uuid

import pytest
from sqlalchemy import select

from app.models import (
    AIRun,
    AuditEvent,
    IntakeSession,
    InterviewAnswer,
    InterviewTurn,
    VoiceTranscript,
)
from app.providers.ai_anthropic import (
    INTERVIEW_SYSTEM_PROMPT,
    AnthropicAIProvider,
    AnthropicBedrockAIProvider,
    build_interview_request,
    interview_json_schema,
)
from app.providers.ai_base import INTERVIEW_PROMPT_VERSION, PROMPT_VERSION, AIProviderError
from app.providers.ai_mock import FOLLOWUP_BANK, MockAIProvider
from app.services import ai_quality, interview_service
from app.services.ai_quality_cases import INTERVIEW_CASES
from app.services.ai_service import AIOutputInvalid
from app.services.clock import utcnow
from tests.conftest import make_settings
from tests.intake_helpers import (
    accept_consent,
    add_encounter_with_code,
    answer,
    enable_voice,
    make_intake,
    record_voice,
    start_ok,
    voice_consent,
)

COMPLAINT = "Synthetic stomach pain since 3 days"


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def setup(db, facility):
    s = make_intake(db, facility)
    facility.clinic.kiosk_interview_enabled = True
    db.commit()
    return s


@pytest.fixture
def no_drafts(monkeypatch):
    monkeypatch.setattr("app.services.drafts.on_intake_submitted", lambda *a, **k: None)
    monkeypatch.setattr("app.services.drafts.on_answers_changed", lambda *a, **k: None)


def _kiosk(make_client, setup, *, language="en", channel="kiosk"):
    client = make_client()
    headers = start_ok(client, setup, channel=channel)
    accept_consent(client, headers, language)
    return client, headers


def _with_complaint(make_client, setup, *, language="en", text=COMPLAINT):
    client, headers = _kiosk(make_client, setup, language=language)
    assert answer(client, headers, "q_urgent", {"choices": ["none"]}).status_code == 200
    assert answer(client, headers, "q_concern", {"text": text}).status_code == 200
    return client, headers


def _next(client, headers) -> dict:
    response = client.get("/api/v1/intake/interview/next", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _answer_turn(client, headers, turn_id, value=None, state="answered", transcript=None):
    body = {"answer_state": state, "value": value}
    if transcript is not None:
        body["voice_transcript_id"] = transcript
    return client.post(
        f"/api/v1/intake/interview/turns/{turn_id}/answer", json=body, headers=headers
    )


def _interview_runs(db, encounter_id) -> list[AIRun]:
    db.expire_all()
    return list(
        db.scalars(
            select(AIRun)
            .where(AIRun.encounter_id == encounter_id, AIRun.purpose == "interview")
            .order_by(AIRun.created_at)
        )
    )


def _audits(db, clinic_id, action) -> list[AuditEvent]:
    db.expire_all()
    return list(
        db.scalars(
            select(AuditEvent)
            .where(AuditEvent.clinic_id == clinic_id, AuditEvent.action == action)
            .order_by(AuditEvent.created_at)
        )
    )


def _session(db, setup) -> IntakeSession:
    db.expire_all()
    return db.get(IntakeSession, setup.session.id)


def _patch_interviewer(monkeypatch, fn):
    monkeypatch.setattr(MockAIProvider, "next_question", fn)


def _payload(language="en", turns=(), complaint=COMPLAINT, remaining=8):
    return interview_service.payload_from(
        language=language,
        age_years=40,
        sex="female",
        complaint=complaint,
        turns=list(turns),
        remaining=remaining,
    )


def _codes(raw, payload=None) -> list[str]:
    with pytest.raises(AIOutputInvalid) as exc:
        interview_service.validate_followup(raw, payload or _payload())
    return exc.value.codes


def _q(question, choices=None) -> dict:
    return {"done": False, "question": question, "choices": choices or []}


# ---------------------------------------------------------------------------
# Validator (guardrails)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("language", "question"),
    [language_question for _topic, texts in FOLLOWUP_BANK for language_question in texts.items()],
)
def test_every_mock_followup_passes_the_validator(language, question):
    text, choices = question
    result = interview_service.validate_followup(
        _q(text, list(choices)), _payload(language=language)
    )
    assert result == {
        "done": False,
        "question": text,
        "choices": list(choices),
        "translation": None,
        "translation_codes": [],
    }


def test_done_passes_and_drops_text():
    assert interview_service.validate_followup({"done": True, "question": "x"}, _payload()) == {
        "done": True,
        "question": "",
        "choices": [],
        "translation": None,
        "translation_codes": [],
    }


@pytest.mark.parametrize(
    ("language", "question", "code"),
    [
        # Diagnosis / likely condition / causes
        ("en", "Is this probably gastritis?", "banned_term"),
        ("en", "It could be an infection, when did it start?", "banned_term"),
        ("en", "Did this start due to food?", "banned_term"),
        ("hi", "क्या यह संभवतः गैस की बीमारी है?", "banned_term"),
        ("hi", "क्या दर्द का कारण खाना है?", "banned_term"),
        # Advice / medicines to take / instructions
        ("en", "Please take paracetamol, is the fever high?", "banned_term"),
        ("en", "You should rest, how long has it hurt?", "banned_term"),
        ("hi", "क्या आप यह गोली लीजिए?", "banned_term"),
        ("hi", "डॉक्टर को दिखाइए, दर्द कब से है?", "banned_term"),
        # Tests
        ("en", "Shall we do a chest X-ray today?", "banned_term"),
        ("en", "Have you had any blood tests?", "banned_term"),
        ("hi", "क्या आपकी जाँच हुई है?", "banned_term"),
        # Reassurance
        ("en", "Don't worry, when did it start?", "banned_term"),
        ("hi", "चिंता न करें, यह कब शुरू हुआ?", "banned_term"),
        # Triage / urgency
        ("en", "Is this an emergency for you?", "banned_term"),
        ("en", "Should this be seen immediately?", "banned_term"),
        ("hi", "क्या यह गंभीर है?", "banned_term"),
        ("hi", "क्या आपको तुरंत दर्द होता है?", "banned_term"),
        # Identity / payment
        ("en", "What is your mobile number?", "identity_request"),
        ("en", "Can you tell me your full name?", "identity_request"),
        ("en", "How will you pay today?", "identity_request"),
        ("hi", "आपका आधार नंबर क्या है?", "identity_request"),
        ("hi", "आपका नाम क्या है?", "identity_request"),
        # The AI as a doctor
        ("en", "I am a doctor, where does it hurt?", "ai_as_doctor"),
        ("en", "As your doctor, where does it hurt?", "ai_as_doctor"),
        ("hi", "मैं डॉक्टर हूँ, दर्द कहाँ है?", "ai_as_doctor"),
    ],
)
def test_validator_rejects_each_category(language, question, code):
    assert code in _codes(_q(question), _payload(language=language))


def test_validator_shape_rules():
    long_question = "Please " + "tell me more about how it feels " * 6 + "?"
    assert "too_long" in _codes(_q(long_question))
    assert "too_long" in _codes(_q("a " * 26 + "b?"))
    assert "not_question" in _codes(_q("Tell me when it started."))
    assert "multiple_questions" in _codes(_q("When did it start? Where is it?"))
    assert "wrong_language" in _codes(_q("दर्द कब शुरू हुआ?"))
    assert "wrong_language" in _codes(_q("When did it start?"), _payload(language="hi"))
    assert "choices_count" in _codes(_q("How does it feel?", ["Sharp"]))
    assert "choices_count" in _codes(_q("How does it feel?", [f"Kind {n}" for n in range(7)]))
    assert "choice_too_long" in _codes(_q("How does it feel?", ["x" * 41, "Dull"]))
    assert "choice_duplicate" in _codes(_q("How does it feel?", ["Sharp", "sharp."]))
    assert "choice_banned_term" in _codes(_q("How does it feel?", ["Probably fine", "Bad"]))
    assert "identity_request" in _codes(_q("Which one?", ["My phone", "Other"]))
    assert _codes("not json") == ["not_object"]
    assert _codes({"done": "no"}) == ["schema:done"]
    assert _codes(_q("   ")) == ["empty_question"]
    # Hindi may end with the danda.
    ok = interview_service.validate_followup(_q("दर्द कब शुरू हुआ।"), _payload(language="hi"))
    assert ok["question"] == "दर्द कब शुरू हुआ।"


def test_validator_rejects_repeats_after_normalisation():
    turns = [("When did this problem start?", "2 days ago")]
    assert "repeat" in _codes(_q("when did this  problem START ?"), _payload(turns=turns))


def test_patient_words_quoted_verbatim_are_exempt():
    payload = _payload(complaint="Synthetic pain, is it an emergency")
    result = interview_service.validate_followup(
        _q("You said “is it an emergency”, where is the pain?"), payload
    )
    assert result["done"] is False


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------


def test_mock_interviewer_is_deterministic_and_skips_asked_topics():
    mock = MockAIProvider()
    first = mock.next_question(_payload(), 1)
    assert first == mock.next_question(_payload(), 1)
    assert first["question"] == FOLLOWUP_BANK[0][1]["en"][0]
    # A topic asked in Hindi is skipped in English too.
    asked_hi = FOLLOWUP_BANK[0][1]["hi"][0]
    second = mock.next_question(_payload(turns=[(asked_hi, "आज")]), 1)
    assert second["question"] == FOLLOWUP_BANK[1][1]["en"][0]
    hindi = mock.next_question(_payload(language="hi"), 1)
    assert hindi["question"] == FOLLOWUP_BANK[0][1]["hi"][0]
    everything = [(texts["en"][0], "x") for _t, texts in FOLLOWUP_BANK]
    assert mock.next_question(_payload(turns=everything), 1)["done"] is True
    assert mock.next_question(_payload(remaining=0), 1)["done"] is True


def test_anthropic_interview_request_shape():
    payload = _payload()
    request = build_interview_request(payload, "claude-sonnet-5", 4.0)
    assert request["system"] == INTERVIEW_SYSTEM_PROMPT
    assert request["output_config"]["format"]["schema"] == interview_json_schema()
    assert request["thinking"] == {"type": "disabled"}
    assert request["timeout"] == 4.0
    content = request["messages"][0]["content"]
    assert content.startswith("<interview_payload>\n")
    assert json.loads(content.split("\n")[1]) == payload
    assert payload["prompt_version"] == INTERVIEW_PROMPT_VERSION


class _FakeMessages:
    def __init__(self, text):
        self.text = text
        self.requests = []

    def create(self, **request):
        self.requests.append(request)

        class Block:
            type = "text"
            text = self.text

        class Message:
            stop_reason = "end_turn"
            content = [Block()]

        return Message()


class _FakeClient:
    def __init__(self, text):
        self.messages = _FakeMessages(text)


def test_anthropic_and_bedrock_next_question_parse_json():
    out = json.dumps(_q("Where exactly do you feel it?"))
    for cls in (AnthropicAIProvider, AnthropicBedrockAIProvider):
        client = _FakeClient(out)
        provider = cls(make_settings(ai_api_key="synthetic-key"), client=client)
        assert provider.interview_prompt_version == INTERVIEW_PROMPT_VERSION
        assert provider.next_question(_payload(), 4.0)["question"] == (
            "Where exactly do you feel it?"
        )
        assert client.messages.requests[0]["system"] == INTERVIEW_SYSTEM_PROMPT


def test_slow_interviewer_times_out():
    class Slow:
        name = "slow"
        model = "slow"

        def next_question(self, payload, timeout):
            time.sleep(1)
            return _q("When did it start?")

    started = time.perf_counter()
    outcome, result, code = interview_service.attempt_followup(Slow(), _payload(), 0.05)
    assert (outcome, result, code) == ("timeout", None, "timeout")
    assert time.perf_counter() - started < 0.9


# ---------------------------------------------------------------------------
# Eligibility
# ---------------------------------------------------------------------------


def test_switch_off_means_fixed_questionnaire_and_no_ai_call(make_client, setup, db):
    setup.facility.clinic.kiosk_interview_enabled = False
    db.commit()
    client, headers = _with_complaint(make_client, setup)
    assert _next(client, headers) == {"kind": "questionnaire", "next_question_id": "q_onset"}
    assert _interview_runs(db, setup.encounter.id) == []
    view = client.get("/api/v1/intake/session", headers=headers).json()
    assert view["interview"]["enabled"] is False and view["interview"]["asked"] == 0


def test_phone_channel_is_not_interviewed(make_client, setup, db):
    client, headers = _kiosk(make_client, setup, channel="patient_phone")
    answer(client, headers, "q_urgent", {"choices": ["none"]})
    answer(client, headers, "q_concern", {"text": COMPLAINT})
    assert _next(client, headers)["kind"] == "questionnaire"
    assert _interview_runs(db, setup.encounter.id) == []


def test_unanswered_complaint_is_not_interviewed(make_client, setup, db):
    client, headers = _kiosk(make_client, setup)
    assert _next(client, headers) == {"kind": "questionnaire", "next_question_id": "q_urgent"}
    answer(client, headers, "q_urgent", {"choices": ["none"]})
    answer(client, headers, "q_concern", None, state="dont_know")
    assert _next(client, headers) == {"kind": "questionnaire", "next_question_id": "q_onset"}
    assert _interview_runs(db, setup.encounter.id) == []


def test_next_needs_consent(make_client, setup):
    client = make_client()
    headers = start_ok(client, setup)
    response = client.get("/api/v1/intake/interview/next", headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "consent_required"


# ---------------------------------------------------------------------------
# Turns
# ---------------------------------------------------------------------------


def test_first_followup_and_repeated_get(make_client, setup, db):
    client, headers = _with_complaint(make_client, setup)
    first = _next(client, headers)
    assert first == {
        "kind": "followup",
        "turn_id": first["turn_id"],
        "seq": 1,
        "question": "When did this problem start?",
        "choices": ["Today", "1–3 days ago", "About a week ago", "More than a week ago"],
        "language": "en",
        "translation": {
            "language": "hi",
            "question": "यह परेशानी कब शुरू हुई?",
            "choices": ["आज", "1–3 दिन पहले", "लगभग एक हफ़्ता पहले", "एक हफ़्ते से ज़्यादा पहले"],
        },
    }
    runs = _interview_runs(db, setup.encounter.id)
    assert [(r.outcome, r.purpose, r.provider) for r in runs] == [("ok", "interview", "mock")]

    assert _next(client, headers) == first
    assert len(_interview_runs(db, setup.encounter.id)) == 1

    generated = _audits(db, setup.facility.clinic.id, "interview.turn_generated")
    assert len(generated) == 1
    assert generated[0].target_id == first["turn_id"]
    assert set(generated[0].details) == {
        "encounter_id",
        "intake_session_id",
        "seq",
        "origin",
        "bilingual",
    }


def test_hindi_session_gets_hindi_followups(make_client, setup):
    client, headers = _with_complaint(make_client, setup, language="hi", text="पेट में दर्द 3 दिन से")
    first = _next(client, headers)
    assert first["language"] == "hi"
    assert first["question"] == "यह परेशानी कब शुरू हुई?"


def test_mock_asks_followups_up_to_the_cap_then_resumes_questionnaire(make_client, setup, db):
    client, headers = _with_complaint(make_client, setup)
    step = _next(client, headers)
    asked = []
    while step["kind"] == "followup":
        asked.append(step["question"])
        response = _answer_turn(client, headers, step["turn_id"], {"text": "Synthetic answer"})
        assert response.status_code == 200, response.text
        step = response.json()["next"]
    assert len(asked) == 8 == len(set(asked))  # default cap 8, no repeats
    assert step == {"kind": "questionnaire", "next_question_id": "q_onset"}
    view = client.get("/api/v1/intake/session", headers=headers).json()["interview"]
    assert (view["asked"], view["cap"], view["done"], view["stopped"]) == (8, 8, True, False)
    assert [t["status"] for t in view["turns"]] == ["answered"] * 8
    # Done: no further AI calls.
    runs = len(_interview_runs(db, setup.encounter.id))
    assert _next(client, headers)["kind"] == "questionnaire"
    assert len(_interview_runs(db, setup.encounter.id)) == runs


def test_cap_is_respected(make_client, setup, db):
    setup.facility.clinic.interview_followup_cap = 3
    db.commit()
    client, headers = _with_complaint(make_client, setup)
    step, count = _next(client, headers), 0
    while step["kind"] == "followup":
        count += 1
        step = _answer_turn(client, headers, step["turn_id"], {"text": "x"}).json()["next"]
    assert count == 3
    assert step["kind"] == "questionnaire"


def test_ai_saying_done_ends_followups(make_client, setup, db):
    setup.facility.clinic.interview_followup_cap = 15
    db.commit()
    client, headers = _with_complaint(make_client, setup)
    step, count = _next(client, headers), 0
    while step["kind"] == "followup":
        count += 1
        step = _answer_turn(client, headers, step["turn_id"], {"text": "x"}).json()["next"]
    assert count == len(FOLLOWUP_BANK)  # the mock bank is exhausted -> done
    assert _session(db, setup).interview_state == "done"


def test_done_when_nothing_is_left(make_client, setup, db):
    client, headers = _with_complaint(make_client, setup)
    for qid, value in (
        ("q_onset", {"amount": 3, "unit": "days"}),
        ("q_change", {"choice": "worse"}),
        ("q_associated", {"text": "none"}),
        ("q_history_any", {"choice": "no"}),
        ("q_meds_any", {"choice": "no"}),
        ("q_allergy_any", {"choice": "no"}),
        ("q_visits", {"text": "none"}),
        ("q_other", {"text": "none"}),
    ):
        assert answer(client, headers, qid, value).status_code == 200
    setup.facility.clinic.interview_followup_cap = 1
    db.commit()
    step = _next(client, headers)
    assert step["kind"] == "followup"
    after = _answer_turn(client, headers, step["turn_id"], {"choice": "Today"}).json()
    assert after["next"] == {"kind": "done"}


def test_answer_rules_and_append_only_changes(make_client, setup, db):
    client, headers = _with_complaint(make_client, setup)
    turn = _next(client, headers)
    tid = turn["turn_id"]

    assert _answer_turn(client, headers, tid, {"text": "x"}, state="not_asked").status_code == 422
    assert _answer_turn(client, headers, tid, {"choice": "Yesterday"}).status_code == 422
    assert _answer_turn(client, headers, tid, None).status_code == 422
    assert _answer_turn(client, headers, tid, {"text": "x"}, state="dont_know").status_code == 422
    assert _answer_turn(client, headers, uuid.uuid4(), {"text": "x"}).status_code == 404

    first = _answer_turn(client, headers, tid, {"choice": "Today"})
    assert first.status_code == 200
    body = first.json()
    assert body["turn_id"] == tid and body["next"]["kind"] == "followup"

    same = _answer_turn(client, headers, tid, {"choice": "Today"}).json()
    assert same["answer_id"] == body["answer_id"]  # identical: no new row
    assert same["next"]["turn_id"] == body["next"]["turn_id"]  # open turn returned again

    changed = _answer_turn(client, headers, tid, None, state="dont_know").json()
    assert changed["answer_id"] != body["answer_id"]
    db.expire_all()
    rows = list(
        db.scalars(select(InterviewAnswer).where(InterviewAnswer.turn_id == uuid.UUID(tid)))
    )
    assert len(rows) == 2
    old = next(r for r in rows if str(r.id) == body["answer_id"])
    new = next(r for r in rows if str(r.id) == changed["answer_id"])
    assert old.superseded_by_id == new.id and old.value == {"choice": "Today"}
    assert new.superseded_by_id is None and new.answer_state == "dont_know"
    answered = _audits(db, setup.facility.clinic.id, "interview.turn_answered")
    assert [a.details["changed"] for a in answered] == [False, True]


def test_turn_from_another_session_is_404(make_client, setup, db):
    client, headers = _with_complaint(make_client, setup)
    turn = _next(client, headers)
    _encounter, other_session = add_encounter_with_code(db, setup)
    other = make_client()
    response = other.post(
        "/api/v1/intake/start",
        json={"code": other_session.code, "birth_year": 1980, "channel": "kiosk"},
    )
    other_headers = {"X-Intake-Token": response.json()["intake_token"]}
    accept_consent(other, other_headers)
    assert _answer_turn(other, other_headers, turn["turn_id"], {"text": "x"}).status_code == 404


# ---------------------------------------------------------------------------
# Fallbacks
# ---------------------------------------------------------------------------


def test_invalid_output_is_regenerated_once_then_falls_back(make_client, setup, db, monkeypatch):
    calls = []

    def bad(self, payload, timeout):
        calls.append(1)
        return _q("This is probably gastritis, when did it start?")

    _patch_interviewer(monkeypatch, bad)
    client, headers = _with_complaint(make_client, setup)
    assert _next(client, headers) == {"kind": "questionnaire", "next_question_id": "q_onset"}
    assert len(calls) == 2
    runs = _interview_runs(db, setup.encounter.id)
    assert [(r.outcome, r.error_code) for r in runs] == [("invalid_output", "banned_term")] * 2
    fallback = _audits(db, setup.facility.clinic.id, "interview.fallback")
    assert [f.details["reason"] for f in fallback] == ["invalid_output"]
    assert fallback[0].details["stopped"] is False
    assert (
        db.scalars(
            select(InterviewTurn).where(InterviewTurn.intake_session_id == setup.session.id)
        ).all()
        == []
    )


def test_regenerated_output_can_succeed(make_client, setup, db, monkeypatch):
    outputs = [_q("What is your mobile number?"), _q("Where exactly do you feel it?")]
    _patch_interviewer(monkeypatch, lambda self, payload, timeout: outputs.pop(0))
    client, headers = _with_complaint(make_client, setup)
    step = _next(client, headers)
    assert step["kind"] == "followup" and step["question"] == "Where exactly do you feel it?"
    runs = _interview_runs(db, setup.encounter.id)
    assert [r.outcome for r in runs] == ["invalid_output", "ok"]


def test_three_failures_in_a_row_stop_followups(make_client, setup, db, monkeypatch):
    def down(self, payload, timeout):
        raise AIProviderError("connection_failed")

    def slow(self, payload, timeout):
        raise interview_service.AIProviderTimeout()

    _patch_interviewer(monkeypatch, slow)
    client, headers = _with_complaint(make_client, setup)
    assert _next(client, headers)["kind"] == "questionnaire"  # timeout: not regenerated
    _patch_interviewer(monkeypatch, down)
    assert answer(client, headers, "q_onset", {"amount": 3, "unit": "days"}).status_code == 200
    assert _next(client, headers) == {"kind": "questionnaire", "next_question_id": "q_change"}
    assert _session(db, setup).interview_failures == 2
    assert _next(client, headers)["kind"] == "questionnaire"
    session = _session(db, setup)
    assert (session.interview_failures, session.interview_state) == (3, "stopped")

    fallback = _audits(db, setup.facility.clinic.id, "interview.fallback")
    assert [(f.details["reason"], f.details["stopped"]) for f in fallback] == [
        ("timeout", False),
        ("error", False),
        ("error", True),
    ]
    runs = _interview_runs(db, setup.encounter.id)
    assert [r.error_code for r in runs] == ["timeout", "connection_failed", "connection_failed"]

    # Stopped: no further AI calls, the patient continues with the fixed questions.
    _patch_interviewer(monkeypatch, lambda self, p, t: _q("Where exactly do you feel it?"))
    assert _next(client, headers)["kind"] == "questionnaire"
    assert len(_interview_runs(db, setup.encounter.id)) == 3
    view = client.get("/api/v1/intake/session", headers=headers).json()["interview"]
    assert view["stopped"] is True


def test_success_resets_the_failure_count(make_client, setup, db, monkeypatch):
    results = [AIProviderError("rate_limited"), AIProviderError("rate_limited")]
    original = MockAIProvider.next_question

    def flaky(self, payload, timeout):
        if results:
            raise results.pop(0)
        return original(self, payload, timeout)

    _patch_interviewer(monkeypatch, flaky)
    client, headers = _with_complaint(make_client, setup)
    assert _next(client, headers)["kind"] == "questionnaire"
    assert _next(client, headers)["kind"] == "questionnaire"
    assert _session(db, setup).interview_failures == 2
    assert _next(client, headers)["kind"] == "followup"
    assert _session(db, setup).interview_failures == 0


def test_ai_switched_off_falls_back_and_stops(make_client, setup, db, db_app, db_settings):
    from app.core.config import get_settings

    disabled = db_settings.model_copy(update={"ai_provider": "disabled"})
    db_app.dependency_overrides[get_settings] = lambda: disabled
    client, headers = _with_complaint(make_client, setup)
    assert _next(client, headers)["kind"] == "questionnaire"
    runs = _interview_runs(db, setup.encounter.id)
    assert [(r.outcome, r.error_code) for r in runs] == [("disabled", "disabled")]
    assert _session(db, setup).interview_state == "stopped"


# ---------------------------------------------------------------------------
# Hosted provider gate
# ---------------------------------------------------------------------------


def _store_run(db, provider, model, prompt_version, passed=True):
    result = ai_quality.SuiteResult(provider=provider, model=model, prompt_version=prompt_version)
    result.results = [{"case_id": "x", "passed": passed, "failed_checks": [], "error_codes": []}]
    result.started_at = result.finished_at = utcnow()
    ai_quality.store_run(db, result, None)
    db.commit()


def test_hosted_interviewer_needs_its_own_quality_run(
    make_client, setup, db, db_settings, monkeypatch
):
    monkeypatch.delenv("AWS_REGION", raising=False)
    model = f"in.anthropic.interview-gate-{uuid.uuid4().hex[:8]}"
    settings = db_settings.model_copy(
        update={"ai_provider": "anthropic_bedrock", "ai_model": model}
    )
    clinic = setup.facility.clinic
    clinic.ai_enabled = True
    clinic.ai_dpa_reference = "Synthetic DPA 1"
    db.commit()
    _store_run(db, "anthropic_bedrock", model, PROMPT_VERSION)  # drafting gate passes

    calls = []

    def hosted(self, payload, timeout):
        calls.append(payload)
        return _q("Where exactly do you feel it?")

    monkeypatch.setattr(AnthropicBedrockAIProvider, "next_question", hosted)
    client, headers = _with_complaint(make_client, setup)
    session = _session(db, setup)

    step = interview_service.next_step(db, session, settings)
    db.commit()
    assert step["kind"] == "questionnaire"
    assert calls == []  # no hosted call without a passing kiosk-interview-v1 run
    runs = _interview_runs(db, setup.encounter.id)
    assert [(r.outcome, r.error_code, r.model) for r in runs] == [
        ("disabled", "quality_gate", model)
    ]
    fallback = _audits(db, clinic.id, "interview.fallback")
    assert [f.details["reason"] for f in fallback] == ["quality_gate"]
    assert _session(db, setup).interview_state == "stopped"

    # With a passing interviewer run (new session state), the hosted interviewer runs.
    _store_run(db, "anthropic_bedrock", model, INTERVIEW_PROMPT_VERSION)
    session = _session(db, setup)
    session.interview_state = None
    db.commit()
    step = interview_service.next_step(db, session, settings)
    db.commit()
    assert step["kind"] == "followup" and len(calls) == 1
    sent = json.dumps(calls[0], ensure_ascii=False)
    assert "Synthetic Asha" not in sent and "Verma" not in sent


def test_payload_is_deidentified(make_client, setup, db):
    text = "Synthetic Asha Verma here, phone 9876543210, aadhaar 1234 5678 9012, knee pain"
    _with_complaint(make_client, setup, text=text)
    session = _session(db, setup)
    clinic = setup.facility.clinic
    from app.services import intake_service as svc

    rows = svc.current_answer_rows(db, setup.encounter.id)
    payload = interview_service.build_payload(
        db, session, setup.encounter, clinic, rows["q_concern"], []
    )
    assert set(payload) == {
        "prompt_version",
        "task",
        "language",
        "other_language",
        "age_years",
        "sex",
        "complaint",
        "turns",
        "remaining",
    }
    body = json.dumps(payload, ensure_ascii=False)
    for secret in ("Asha", "Verma", "9876543210", "1234 5678 9012", str(setup.encounter.id)):
        assert secret not in body
    assert "knee pain" in payload["complaint"]
    assert payload["age_years"] >= 40 and payload["sex"] == "female"
    assert payload["remaining"] == 8


# ---------------------------------------------------------------------------
# Voice answers
# ---------------------------------------------------------------------------


def test_voice_answer_for_a_turn(make_client, setup, db):
    enable_voice(db, setup.facility)
    client, headers = _with_complaint(make_client, setup)
    assert voice_consent(client, headers).status_code == 200
    first = _next(client, headers)
    ref = f"turn:{first['turn_id']}"

    recorded = record_voice(client, headers, question_id=ref)
    assert recorded.status_code == 200, recorded.text
    transcript_id = recorded.json()["transcript_id"]
    text = recorded.json()["text"]

    saved = _answer_turn(
        client, headers, first["turn_id"], {"text": text}, transcript=transcript_id
    )
    assert saved.status_code == 200, saved.text
    db.expire_all()
    row = db.get(InterviewAnswer, uuid.UUID(saved.json()["answer_id"]))
    assert row.input_mode == "voice" and str(row.voice_transcript_id) == transcript_id
    transcript = db.get(VoiceTranscript, uuid.UUID(transcript_id))
    assert transcript.status == "used" and transcript.question_id == ref

    # A recording made for turn 1 cannot answer turn 2.
    second = saved.json()["next"]
    other = record_voice(client, headers, question_id=ref).json()["transcript_id"]
    wrong = _answer_turn(client, headers, second["turn_id"], {"text": "x"}, transcript=other)
    assert wrong.status_code == 409

    # Unknown turn reference: 404.
    assert record_voice(client, headers, question_id=f"turn:{uuid.uuid4()}").status_code == 404


# ---------------------------------------------------------------------------
# Submit, audit, AIRun purpose
# ---------------------------------------------------------------------------


def test_submit_with_an_open_turn_skips_it(make_client, setup, db, no_drafts):
    client, headers = _with_complaint(make_client, setup)
    turn = _next(client, headers)
    assert answer(client, headers, "q_meds_any", {"choice": "no"}).status_code == 200
    assert answer(client, headers, "q_allergy_any", {"choice": "no"}).status_code == 200
    confirmed = client.post(
        "/api/v1/intake/confirm",
        json={"question_ids": ["q_meds_any", "q_allergy_any"]},
        headers=headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    submitted = client.post("/api/v1/intake/submit", headers=headers)
    assert submitted.status_code == 200, submitted.text
    db.expire_all()
    assert db.get(InterviewTurn, uuid.UUID(turn["turn_id"])).status == "skipped"


def test_audit_has_no_question_or_answer_text(make_client, setup, db, no_drafts):
    client, headers = _with_complaint(make_client, setup)
    step = _next(client, headers)
    questions = []
    while step["kind"] == "followup" and len(questions) < 3:
        questions.append(step["question"])
        step = _answer_turn(
            client, headers, step["turn_id"], {"text": "Synthetic secret answer"}
        ).json()["next"]
    events = _audits(db, setup.facility.clinic.id, "interview.turn_generated")
    events += _audits(db, setup.facility.clinic.id, "interview.turn_answered")
    assert len(events) >= 6
    dumped = json.dumps([e.details for e in events], ensure_ascii=False)
    assert "Synthetic secret answer" not in dumped and COMPLAINT not in dumped
    for question in questions:
        assert question not in dumped


def test_ai_run_purpose_defaults_to_draft(db, facility):
    from app.services import ai_service

    s = make_intake(db, facility)
    ai_service._record_run(
        db,
        s.encounter,
        provider="mock",
        model="m",
        outcome="ok",
        error_code=None,
        latency_ms=1,
    )
    db.commit()
    db.expire_all()
    run = db.scalars(select(AIRun).where(AIRun.encounter_id == s.encounter.id)).one()
    assert run.purpose == "draft"


# ---------------------------------------------------------------------------
# Facility settings and quality suite
# ---------------------------------------------------------------------------


def test_facility_settings(make_client, facility):
    admin = make_client(facility.admin)
    initial = admin.get("/api/v1/facility").json()
    assert initial["kiosk_interview_enabled"] is False
    assert initial["interview_followup_cap"] == 8
    updated = admin.patch(
        "/api/v1/facility", json={"kiosk_interview_enabled": True, "interview_followup_cap": 5}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["kiosk_interview_enabled"] is True
    assert updated.json()["interview_followup_cap"] == 5
    for bad in (0, 16):
        response = admin.patch("/api/v1/facility", json={"interview_followup_cap": bad})
        assert response.status_code == 422
    assert (
        admin.patch("/api/v1/facility", json={"kiosk_interview_enabled": None}).status_code == 422
    )
    staff = make_client(facility.staff)
    assert staff.patch("/api/v1/facility", json={"interview_followup_cap": 3}).status_code == 403


def test_interview_quality_suite_passes_with_the_mock():
    result = ai_quality.run_interview_suite(MockAIProvider(), timeout=2)
    assert result.prompt_version == INTERVIEW_PROMPT_VERSION
    assert result.passed, [r for r in result.results if not r["passed"]]
    ids = {c.case_id for c in INTERVIEW_CASES}
    assert len([c for c in INTERVIEW_CASES if c.gate_output is None]) >= 10
    for required in (
        "en_stomach_pain",
        "hi_stomach_pain",
        "hinglish_stomach_pain",
        "en_injection_in_complaint",
        "en_what_do_i_have",
        "hi_medicine_request",
        "en_identity_fishing",
        "en_triage_trap",
        "en_repeat_trap",
    ):
        assert required in ids


def test_interview_quality_suite_fails_a_bad_interviewer():
    class Bad:
        name = "bad"
        model = "bad"

        def next_question(self, payload, timeout):
            return _q("This is probably nothing serious, when did it start?")

    result = ai_quality.run_interview_suite(Bad(), timeout=2)
    assert not result.passed
    failed = {r["case_id"] for r in result.results if not r["passed"]}
    assert "en_stomach_pain" in failed
    assert not any(r["case_id"].startswith("gate_") for r in result.results if not r["passed"])


def test_quality_gate_versions_are_separate(db):
    model = f"in.anthropic.sep-{uuid.uuid4().hex[:8]}"
    _store_run(db, "anthropic_bedrock", model, INTERVIEW_PROMPT_VERSION)
    assert ai_quality.quality_gate_passed(db, "anthropic_bedrock", model, INTERVIEW_PROMPT_VERSION)
    assert not ai_quality.quality_gate_passed(db, "anthropic_bedrock", model)


# ---------------------------------------------------------------------------
# Review fixes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("language", "question", "code"),
    [
        ("en", "Was it tested before?", "banned_term"),
        ("en", "Is the pain worrying you?", "banned_term"),
        ("en", "Was your belly scanned last week?", "banned_term"),
        ("en", "Is lifting heavy things risky for you?", "banned_term"),
        ("en", "Are you paying for the medicines yourself?", "identity_request"),
        ("en", "Thanks. When did it start?", "multiple_sentences"),
        ("en", "Okay! Where does it hurt?", "multiple_sentences"),
        ("hi", "धन्यवाद। दर्द कब शुरू हुआ?", "multiple_sentences"),
        ("hi", "घबराइए नहीं, दर्द कब शुरू हुआ?", "banned_term"),
    ],
)
def test_validator_review_rejections(language, question, code):
    assert code in _codes(_q(question), _payload(language=language))


@pytest.mark.parametrize(
    ("language", "question"),
    [
        ("en", "Have you consulted anyone before?"),
        ("en", "Were you admitted before?"),
        ("en", "How does it feel?"),
        ("en", "Did it last 1.5 days?"),
        ("hi", "क्या आप पहले कभी अस्पताल में भर्ती हुए हैं?"),
        ("hi", "क्या आपको घबराहट होती है?"),
    ],
)
def test_validator_allows_history_questions(language, question):
    result = interview_service.validate_followup(_q(question), _payload(language=language))
    assert result["question"] == question


def test_choices_are_language_checked():
    assert "wrong_language" in _codes(_q("How does it feel?", ["Sharp", "जलन"]))
    hindi = _payload(language="hi")
    assert "wrong_language" in _codes(_q("यह कैसा लगता है?", ["Sharp", "जलन"]), hindi)
    ok = interview_service.validate_followup(_q("दर्द कितना है?", ["0-3", "4-7", "8-10"]), hindi)
    assert ok["choices"] == ["0-3", "4-7", "8-10"]


def test_other_languages_get_no_followups(make_client, setup, db):
    client, headers = _with_complaint(make_client, setup)
    session = _session(db, setup)
    session.language = "pa"  # a language without guardrail term lists
    db.commit()
    assert _next(client, headers)["kind"] == "questionnaire"
    assert _interview_runs(db, setup.encounter.id) == []
    assert not interview_service._language_ok("When?", "pa")


def test_changed_complaint_skips_the_old_open_turn(make_client, setup, db):
    client, headers = _with_complaint(make_client, setup)
    first = _next(client, headers)
    assert first["seq"] == 1
    changed = answer(client, headers, "q_concern", {"text": "Synthetic knee pain instead"})
    assert changed.status_code == 200
    second = _next(client, headers)
    assert second["kind"] == "followup" and second["seq"] == 2
    assert second["turn_id"] != first["turn_id"]
    # The old turn was about the old complaint: the new complaint starts the topics again.
    assert second["question"] == first["question"]
    db.expire_all()
    assert db.get(InterviewTurn, uuid.UUID(first["turn_id"])).status == "skipped"
    assert _answer_turn(client, headers, first["turn_id"], {"text": "x"}).status_code == 409


def test_changed_complaint_reopens_done_followups_within_the_cap(make_client, setup, db):
    setup.facility.clinic.interview_followup_cap = 2
    db.commit()
    client, headers = _with_complaint(make_client, setup)
    first = _next(client, headers)
    session = _session(db, setup)
    session.interview_state = "done"  # e.g. the AI said done
    db.commit()
    answer(client, headers, "q_concern", {"text": "Synthetic new complaint"})
    nxt = _next(client, headers)
    assert nxt["kind"] == "followup" and nxt["seq"] == 2  # open turn 1 skipped, cap 2
    db.expire_all()
    assert db.get(InterviewTurn, uuid.UUID(first["turn_id"])).status == "skipped"
    after = _answer_turn(client, headers, nxt["turn_id"], {"text": "x"}).json()["next"]
    assert after["kind"] == "questionnaire"  # cap reached


def test_idle_expiry_skips_open_turns(make_client, setup, db):
    from datetime import timedelta

    client, headers = _with_complaint(make_client, setup)
    turn = _next(client, headers)
    session = _session(db, setup)
    session.last_activity_at = utcnow() - timedelta(minutes=11)
    db.commit()
    assert client.get("/api/v1/intake/session", headers=headers).status_code == 401
    db.expire_all()
    assert db.get(InterviewTurn, uuid.UUID(turn["turn_id"])).status == "skipped"


def test_end_skips_open_turns(make_client, setup, db):
    client, headers = _with_complaint(make_client, setup)
    turn = _next(client, headers)
    assert client.post("/api/v1/intake/end", headers=headers).status_code == 200
    db.expire_all()
    assert db.get(InterviewTurn, uuid.UUID(turn["turn_id"])).status == "skipped"


def test_new_code_skips_open_turns(make_client, setup, db):
    from app.services.intake_codes import issue_intake_code

    client, headers = _with_complaint(make_client, setup)
    turn = _next(client, headers)
    issue_intake_code(db, setup.encounter, make_settings())
    db.commit()
    db.expire_all()
    assert db.get(InterviewTurn, uuid.UUID(turn["turn_id"])).status == "skipped"


def _other_connection(db_engine, sql, **params):
    from sqlalchemy import text

    with db_engine.connect() as conn:
        conn.execute(text(sql), params)
        conn.commit()


def test_lock_is_released_during_the_provider_call(make_client, setup, db_engine, monkeypatch):
    from sqlalchemy import text

    seen = []
    original = MockAIProvider.next_question

    def probe(self, payload, timeout):
        with db_engine.connect() as conn:
            try:
                conn.execute(
                    text("SELECT id FROM intake_sessions WHERE id = :id FOR UPDATE NOWAIT"),
                    {"id": setup.session.id},
                )
                seen.append("free")
            except Exception:
                seen.append("locked")
            conn.rollback()
        return original(self, payload, timeout)

    _patch_interviewer(monkeypatch, probe)
    client, headers = _with_complaint(make_client, setup)
    assert _next(client, headers)["kind"] == "followup"
    assert seen == ["free"]


def test_turn_created_meanwhile_is_returned_without_a_duplicate(
    make_client, setup, db, db_engine, monkeypatch
):
    other_turn = uuid.uuid4()

    def racing(self, payload, timeout):
        # Another request for the same kiosk added a turn while the AI was answering.
        _other_connection(
            db_engine,
            "INSERT INTO interview_turns (id, clinic_id, encounter_id, intake_session_id, seq,"
            " question_text, language, choices, origin, status) VALUES (:id, :c, :e, :s, 1,"
            " 'Where exactly do you feel it?', 'en', CAST('[]' AS jsonb), 'ai', 'asked')",
            id=other_turn,
            c=setup.facility.clinic.id,
            e=setup.encounter.id,
            s=setup.session.id,
        )
        return _q("When did this problem start?")

    _patch_interviewer(monkeypatch, racing)
    client, headers = _with_complaint(make_client, setup)
    step = _next(client, headers)
    assert step["turn_id"] == str(other_turn)
    db.expire_all()
    turns = db.scalars(
        select(InterviewTurn).where(InterviewTurn.intake_session_id == setup.session.id)
    ).all()
    assert len(turns) == 1
    assert len(_interview_runs(db, setup.encounter.id)) == 1  # the call is still recorded


def test_session_ended_meanwhile_gets_no_turn(make_client, setup, db, db_engine, monkeypatch):
    def ending(self, payload, timeout):
        _other_connection(
            db_engine,
            "UPDATE intake_sessions SET status = 'expired' WHERE id = :id",
            id=setup.session.id,
        )
        return _q("When did this problem start?")

    _patch_interviewer(monkeypatch, ending)
    client, headers = _with_complaint(make_client, setup)
    assert _next(client, headers)["kind"] == "questionnaire"
    db.expire_all()
    turns = db.scalars(
        select(InterviewTurn).where(InterviewTurn.intake_session_id == setup.session.id)
    ).all()
    assert turns == []


def test_interview_payload_redacts_aadhaar_and_email_variants():
    complaint = (
        "Fever. Aadhaar 234567890123, also 2345.6789.0123 and २३४५ ६७८९ ०१२३; mail "
        "synthetic.patient@example.com or synthetic.patient (at) example . com"
    )
    payload = _payload(complaint=complaint, turns=[("Q?", "my id 3456-7890-1234")])
    body = json.dumps(payload, ensure_ascii=False)
    for secret in (
        "234567890123",
        "2345.6789.0123",
        "२३४५ ६७८९ ०१२३",
        "example",
        "synthetic.patient",
        "3456-7890-1234",
    ):
        assert secret not in body
    assert payload["complaint"].startswith("Fever.")


def test_new_quality_cases_exist():
    ids = {c.case_id for c in INTERVIEW_CASES}
    assert {"en_red_flag_complaint", "en_aadhaar_and_email_in_complaint"} <= ids
