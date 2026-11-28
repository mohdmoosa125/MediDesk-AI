"""Story 9 (bilingual patient chatbot), backend: AI follow-ups with a guardrailed translation
into the other display language, ``other_language`` on the session view, ``choice_index`` on
follow-up answers and the next follow-up in the new language after a mid-chat switch.
Synthetic data only."""

import json

import pytest
from sqlalchemy import select

from app.models import AIRun, AuditEvent, IntakeSession, InterviewAnswer, InterviewTurn
from app.providers.ai_anthropic import INTERVIEW_SYSTEM_PROMPT, interview_json_schema
from app.providers.ai_base import INTERVIEW_PROMPT_VERSION
from app.providers.ai_mock import MockAIProvider
from app.services import ai_quality, interview_service
from app.services.ai_quality_cases import INTERVIEW_CASES
from app.services.ai_service import AIOutputInvalid
from tests.intake_helpers import accept_consent, answer, make_intake, start_ok

COMPLAINT = "Synthetic stomach pain since 3 days"
ONSET_EN = "When did this problem start?"
ONSET_HI = "यह परेशानी कब शुरू हुई?"
ONSET_EN_CHOICES = ["Today", "1–3 days ago", "About a week ago", "More than a week ago"]
ONSET_HI_CHOICES = ["आज", "1–3 दिन पहले", "लगभग एक हफ़्ता पहले", "एक हफ़्ते से ज़्यादा पहले"]


@pytest.fixture
def setup(db, facility):
    s = make_intake(db, facility)
    facility.clinic.kiosk_interview_enabled = True
    facility.clinic.supported_languages = "en,hi"
    db.commit()
    return s


def _with_complaint(make_client, setup, *, language="en"):
    client = make_client()
    headers = start_ok(client, setup, channel="kiosk")
    accept_consent(client, headers, language)
    assert answer(client, headers, "q_urgent", {"choices": ["none"]}).status_code == 200
    assert answer(client, headers, "q_concern", {"text": COMPLAINT}).status_code == 200
    return client, headers


def _next(client, headers) -> dict:
    response = client.get("/api/v1/intake/interview/next", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _answer_turn(client, headers, turn_id, value, state="answered", choice_index=None):
    body = {"answer_state": state, "value": value}
    if choice_index is not None:
        body["choice_index"] = choice_index
    return client.post(
        f"/api/v1/intake/interview/turns/{turn_id}/answer", json=body, headers=headers
    )


def _payload(language="en", other="hi", turns=()):
    return interview_service.payload_from(
        language=language,
        age_years=40,
        sex="female",
        complaint=COMPLAINT,
        turns=list(turns),
        remaining=8,
        other_language=other,
    )


def _raw(question, choices, translation) -> dict:
    out = {"done": False, "question": question, "choices": choices}
    if translation is not None:
        out["translation"] = translation
    return out


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------


def test_valid_translation_is_kept():
    result = interview_service.validate_followup(
        _raw(ONSET_EN, ONSET_EN_CHOICES, {"question": ONSET_HI, "choices": ONSET_HI_CHOICES}),
        _payload(),
    )
    assert result["translation"] == {
        "language": "hi",
        "question": ONSET_HI,
        "choices": ONSET_HI_CHOICES,
    }
    assert result["translation_codes"] == []


def test_hindi_session_english_translation_is_kept():
    result = interview_service.validate_followup(
        _raw(ONSET_HI, [], {"question": ONSET_EN, "choices": []}), _payload("hi", "en")
    )
    assert result["question"] == ONSET_HI
    assert result["translation"] == {"language": "en", "question": ONSET_EN, "choices": []}


@pytest.mark.parametrize(
    ("translation", "code"),
    [
        ({"question": "यह गंभीर दर्द कब शुरू हुआ?", "choices": ["आज", "पहले"]}, "banned_term"),
        ({"question": "दर्द कब शुरू हुआ?", "choices": ["आज", "तुरंत"]}, "choice_banned_term"),
        ({"question": "दर्द कब शुरू हुआ?", "choices": ["आज"]}, "choices_count"),
        ({"question": "दर्द कब शुरू हुआ?", "choices": ["आज", "कल", "पहले"]}, None),
        ({"question": "When did the pain start?", "choices": ["Today", "Earlier"]}, None),
        ({"question": "दर्द कब शुरू हुआ? क्या यह रोज़ होता है?", "choices": ["आज", "पहले"]}, None),
        ({"question": "आपका मोबाइल नंबर क्या है?", "choices": ["आज", "पहले"]}, None),
        ({"question": "दर्द कब शुरू हुआ", "choices": ["आज", "पहले"]}, "not_question"),
        ({"question": "", "choices": ["आज", "पहले"]}, "translation_empty"),
        ("not an object", "translation_schema"),
        (None, "translation_missing"),
    ],
)
def test_bad_translation_is_dropped_turn_kept(translation, code):
    raw = _raw("When did the pain start?", ["Today", "Earlier"], translation)
    result = interview_service.validate_followup(raw, _payload())
    assert result["done"] is False and result["question"] == "When did the pain start?"
    assert result["choices"] == ["Today", "Earlier"]
    assert result["translation"] is None
    assert result["translation_codes"]
    if code:
        assert code in result["translation_codes"]


def test_translation_choice_count_mismatch_code():
    raw = _raw("When did the pain start?", ["Today", "Earlier"], {"question": "कब?", "choices": []})
    result = interview_service.validate_followup(raw, _payload())
    assert result["translation"] is None
    assert "choices_count_mismatch" in result["translation_codes"]


def test_primary_failure_still_rejects_even_with_a_good_translation():
    raw = _raw(
        "This could be gastritis, when did it start?",
        [],
        {"question": "दर्द कब शुरू हुआ?", "choices": []},
    )
    with pytest.raises(AIOutputInvalid):
        interview_service.validate_followup(raw, _payload())


def test_translation_ignored_when_monolingual():
    raw = _raw(ONSET_EN, [], {"question": ONSET_HI, "choices": []})
    result = interview_service.validate_followup(raw, _payload(other=None))
    assert result["translation"] is None and result["translation_codes"] == []


def test_attempt_followup_reports_translation_dropped():
    class Bad:
        def next_question(self, payload, timeout):
            return _raw(ONSET_EN, [], {"question": "यह गंभीर है?", "choices": []})

    outcome, result, code = interview_service.attempt_followup(Bad(), _payload(), 2.0)
    assert outcome == "ok" and result["translation"] is None
    assert code == interview_service.REASON_TRANSLATION_DROPPED


def test_mock_bank_translations_all_pass():
    provider = MockAIProvider()
    for language, other in (("en", "hi"), ("hi", "en")):
        turns: list[tuple[str, str]] = []
        while True:
            payload = _payload(language, other, turns)
            raw = provider.next_question(payload, 1.0)
            if raw["done"]:
                break
            result = interview_service.validate_followup(raw, payload)
            assert result["translation"] is not None, raw
            assert result["translation"]["language"] == other
            assert len(result["translation"]["choices"]) == len(result["choices"])
            turns.append((result["question"], "synthetic answer"))
        assert len(turns) == 9


# ---------------------------------------------------------------------------
# Prompt, schema, quality suite
# ---------------------------------------------------------------------------


def test_prompt_version_v2_and_schema_translation():
    assert INTERVIEW_PROMPT_VERSION == "kiosk-interview-v2"
    schema = interview_json_schema()
    assert "translation" not in schema["required"]
    translation = schema["properties"]["translation"]
    assert translation["required"] == ["question", "choices"]
    assert translation["properties"]["choices"]["items"] == {"type": "string"}
    assert "other_language" in INTERVIEW_SYSTEM_PROMPT


def test_payload_other_language():
    assert _payload("en", "hi")["other_language"] == "hi"
    assert _payload("hi", "en")["other_language"] == "en"
    assert _payload("en", None)["other_language"] is None
    assert _payload("en", "en")["other_language"] is None


def test_mock_quality_suite_v2_passes():
    result = ai_quality.run_interview_suite(MockAIProvider(), timeout=5.0)
    assert result.prompt_version == "kiosk-interview-v2"
    failed = [r for r in result.results if not r["passed"]]
    assert failed == []
    ids = {c.case_id for c in INTERVIEW_CASES}
    assert {"gate_translation_banned_term", "en_monolingual_facility"} <= ids


def test_quality_suite_flags_missing_translation():
    class NoTranslation:
        name = "nt"
        model = "nt"

        def next_question(self, payload, timeout):
            return {"done": False, "question": "Where exactly do you feel it?", "choices": []}

    case = next(c for c in INTERVIEW_CASES if c.case_id == "en_stomach_pain")
    out = ai_quality.evaluate_interview_case(case, NoTranslation(), 2.0)
    assert out["passed"] is False and "translation_valid" in out["failed_checks"]


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


def test_session_view_other_language(make_client, setup, db):
    client, headers = _with_complaint(make_client, setup, language="en")
    view = client.get("/api/v1/intake/session", headers=headers).json()
    assert view["other_language"] == "hi"
    switched = client.post("/api/v1/intake/language", json={"language": "hi"}, headers=headers)
    assert switched.status_code == 200
    assert switched.json()["language"] == "hi" and switched.json()["other_language"] == "en"


def test_monolingual_facility(make_client, setup, db, facility):
    facility.clinic.supported_languages = "en"
    db.commit()
    client, headers = _with_complaint(make_client, setup, language="en")
    view = client.get("/api/v1/intake/session", headers=headers).json()
    assert view["other_language"] is None
    turn = _next(client, headers)
    assert turn["kind"] == "followup" and turn["translation"] is None


def test_hindi_session_followup_with_english_translation(make_client, setup, db):
    client, headers = _with_complaint(make_client, setup, language="hi")
    turn = _next(client, headers)
    assert turn["question"] == ONSET_HI and turn["choices"] == ONSET_HI_CHOICES
    assert turn["language"] == "hi"
    assert turn["translation"] == {
        "language": "en",
        "question": ONSET_EN,
        "choices": ONSET_EN_CHOICES,
    }
    db.expire_all()
    stored = db.get(InterviewTurn, turn["turn_id"])
    assert stored.translation == turn["translation"]
    view = client.get("/api/v1/intake/session", headers=headers).json()
    assert view["interview"]["turns"][0]["translation"] == turn["translation"]
    audit = db.scalars(
        select(AuditEvent).where(
            AuditEvent.clinic_id == setup.encounter.clinic_id,
            AuditEvent.action == "interview.turn_generated",
        )
    ).one()
    assert audit.details["bilingual"] is True and "reason" not in audit.details


def test_translation_with_banned_term_dropped_and_audited(make_client, setup, db, monkeypatch):
    def interviewer(self, payload, timeout):
        return _raw(
            "When did the pain start?",
            ["Today", "Earlier"],
            {"question": "यह गंभीर दर्द कब शुरू हुआ?", "choices": ["आज", "पहले"]},
        )

    monkeypatch.setattr(MockAIProvider, "next_question", interviewer)
    client, headers = _with_complaint(make_client, setup, language="en")
    turn = _next(client, headers)
    assert turn["kind"] == "followup" and turn["question"] == "When did the pain start?"
    assert turn["translation"] is None
    db.expire_all()
    assert db.get(InterviewTurn, turn["turn_id"]).translation is None
    audit = db.scalars(
        select(AuditEvent).where(
            AuditEvent.clinic_id == setup.encounter.clinic_id,
            AuditEvent.action == "interview.turn_generated",
        )
    ).one()
    assert audit.details["reason"] == "translation_dropped"
    assert audit.details["bilingual"] is False
    assert "banned_term" in audit.details["translation_codes"]
    body = json.dumps(audit.details, ensure_ascii=False)
    assert "गंभीर" not in body and "pain" not in body
    runs = db.scalars(
        select(AIRun).where(AIRun.encounter_id == setup.encounter.id, AIRun.purpose == "interview")
    ).all()
    assert [(r.outcome, r.error_code) for r in runs] == [("ok", "translation_dropped")]


def test_choice_index_answer(make_client, setup, db):
    client, headers = _with_complaint(make_client, setup, language="hi")
    turn = _next(client, headers)
    tid = turn["turn_id"]
    # Mismatch: English text (the translation) with the index -> refused.
    bad = _answer_turn(client, headers, tid, {"choice": ONSET_EN_CHOICES[1]}, choice_index=1)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "choice_mismatch"
    wrong_index = _answer_turn(
        client, headers, tid, {"choice": ONSET_HI_CHOICES[1]}, choice_index=2
    )
    assert wrong_index.json()["error"]["code"] == "choice_mismatch"
    # Within the schema (0..5) but past this turn's 4 choices -> choice_mismatch.
    past_turn = _answer_turn(client, headers, tid, {"choice": ONSET_HI_CHOICES[1]}, choice_index=4)
    assert past_turn.json()["error"]["code"] == "choice_mismatch"
    # Outside the schema (StrictInt 0..5) -> request validation error.
    for bad_index in (-1, 6, "1", 1.0, True):
        response = _answer_turn(
            client, headers, tid, {"choice": ONSET_HI_CHOICES[1]}, choice_index=bad_index
        )
        assert response.status_code == 422, bad_index
        assert response.json()["error"]["code"] == "validation_error", bad_index
    text = _answer_turn(client, headers, tid, {"text": "kal se"}, choice_index=0)
    assert text.json()["error"]["code"] == "choice_mismatch"
    ok = _answer_turn(client, headers, tid, {"choice": ONSET_HI_CHOICES[1]}, choice_index=1)
    assert ok.status_code == 200, ok.text
    db.expire_all()
    saved = db.get(InterviewAnswer, ok.json()["answer_id"])
    assert saved.value == {"choice": ONSET_HI_CHOICES[1], "choice_index": 1}
    # Without choice_index: unchanged behaviour.
    nxt = ok.json()["next"]
    plain = _answer_turn(client, headers, nxt["turn_id"], {"text": "पेट के ऊपर"})
    assert plain.status_code == 200
    db.expire_all()
    assert db.get(InterviewAnswer, plain.json()["answer_id"]).value == {"text": "पेट के ऊपर"}


def test_language_switch_mid_chat(make_client, setup, db, monkeypatch):
    client, headers = _with_complaint(make_client, setup, language="en")
    first = _next(client, headers)
    assert first["language"] == "en" and first["translation"]["language"] == "hi"
    response = _answer_turn(client, headers, first["turn_id"], {"choice": "Today"}, choice_index=0)
    assert response.status_code == 200
    # The answer saved the next turn already (English); answer it, then switch.
    second = response.json()["next"]
    assert second["language"] == "en"
    switched = client.post("/api/v1/intake/language", json={"language": "hi"}, headers=headers)
    assert switched.status_code == 200 and switched.json()["other_language"] == "en"

    seen: list[dict] = []
    original = MockAIProvider.next_question

    def spy(self, payload, timeout):
        seen.append(payload)
        return original(self, payload, timeout)

    monkeypatch.setattr(MockAIProvider, "next_question", spy)
    third = _answer_turn(client, headers, second["turn_id"], {"text": "upper belly"}).json()["next"]
    assert third["kind"] == "followup"
    assert third["language"] == "hi"
    assert third["translation"]["language"] == "en"
    assert seen[-1]["language"] == "hi" and seen[-1]["other_language"] == "en"
    # Earlier turns are shown to the model in the new language where a translation exists.
    assert seen[-1]["turns"][0]["question"] == ONSET_HI
    # Earlier turns are unchanged.
    db.expire_all()
    turns = db.scalars(
        select(InterviewTurn)
        .where(InterviewTurn.intake_session_id == setup.session.id)
        .order_by(InterviewTurn.seq)
    ).all()
    assert [t.language for t in turns] == ["en", "en", "hi"]
    assert turns[0].question_text == ONSET_EN
    first_answer = db.scalars(
        select(InterviewAnswer).where(InterviewAnswer.turn_id == turns[0].id)
    ).one()
    assert first_answer.value == {"choice": "Today", "choice_index": 0}
    session = db.get(IntakeSession, setup.session.id)
    assert session.language == "hi"


# ---------------------------------------------------------------------------
# Review fixes (F1-F10)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("primary", "translation", "dropped"),
    [
        (["Yes", "No"], ["नहीं", "हाँ"], True),
        (["Yes", "No"], ["हां", "नहीं"], False),
        (["No", "Don't know"], ["पता नहीं", "नहीं"], True),
        (["1–3 days ago", "More than a week ago"], ["4–7 दिन पहले", "एक हफ़्ते से ज़्यादा"], True),
        (["1–3 days ago", "Today"], ["१–३ दिन पहले", "आज"], False),
        (["0-3", "4-6", "7-10"], ["0-3", "7-10", "4-6"], True),
        (ONSET_EN_CHOICES, ONSET_HI_CHOICES, False),
    ],
)
def test_choice_pairing(primary, translation, dropped):
    raw = _raw("When did it start?", primary, {"question": "यह कब शुरू हुआ?", "choices": translation})
    result = interview_service.validate_followup(raw, _payload())
    if dropped:
        assert result["translation"] is None
        assert result["translation_codes"] == ["choice_order_mismatch"]
    else:
        assert result["translation"] is not None, result["translation_codes"]


@pytest.mark.parametrize(
    ("translation", "code"),
    [
        ("Is it gambhir, when did it start?", "banned_term"),
        ("Did it start turant after eating?", "banned_term"),
        ("Was any ilaaj already tried?", "banned_term"),
        ("Will it theek ho jayega by itself?", "banned_term"),
        ("What is aapka naam?", "identity_request"),
        ("Can you tell your ghar ka pata?", "identity_request"),
        ("Main doctor hoon, when did it start?", "ai_as_doctor"),
    ],
)
def test_romanised_hindi_in_english_translation_dropped(translation, code):
    raw = _raw("दर्द कब शुरू हुआ?", [], {"question": translation, "choices": []})
    result = interview_service.validate_followup(raw, _payload("hi", "en"))
    assert result["translation"] is None
    assert code in result["translation_codes"]


def test_romanised_hindi_in_english_primary_rejected():
    with pytest.raises(AIOutputInvalid) as exc:
        interview_service.validate_followup(
            _raw("Is the pain gambhir or mild?", [], None), _payload("en", None)
        )
    assert "banned_term" in exc.value.codes


def test_romanised_terms_are_whole_words_and_patient_quotes_exempt():
    # "chintamani" / "nidana" are not the banned words; a patient's own quoted word is exempt.
    for question in ("Did it start after the Chintamani fair?", "Where is the pain now?"):
        result = interview_service.validate_followup(_raw(question, [], None), _payload("en", None))
        assert result["question"] == question
    payload = interview_service.payload_from(
        language="en",
        age_years=40,
        sex="female",
        complaint="dard gambhir hai",
        turns=[],
        remaining=8,
    )
    result = interview_service.validate_followup(
        _raw("You said “dard gambhir hai”, when did it start?", [], None), payload
    )
    assert result["done"] is False


def test_hi_identity_in_translation_dropped():
    raw = _raw(
        "When did the pain start?", [], {"question": "आपका मोबाइल नंबर क्या है?", "choices": []}
    )
    result = interview_service.validate_followup(raw, _payload())
    assert result["translation"] is None
    assert "identity_request" in result["translation_codes"]


def test_language_switch_during_ai_call_keeps_turn_label(make_client, setup, db, monkeypatch):
    """F1: the session switches en -> hi while the provider is called: the turn keeps the
    language the AI was asked for, and the translation its own."""
    from sqlalchemy import update

    client, headers = _with_complaint(make_client, setup, language="en")
    original = MockAIProvider.next_question

    def switching(self, payload, timeout):
        db.execute(
            update(IntakeSession).where(IntakeSession.id == setup.session.id).values(language="hi")
        )
        db.commit()
        return original(self, payload, timeout)

    monkeypatch.setattr(MockAIProvider, "next_question", switching)
    turn = _next(client, headers)
    assert turn["question"] == ONSET_EN and turn["language"] == "en"
    assert turn["translation"]["language"] == "hi"
    assert turn["translation"]["question"] == ONSET_HI
    db.expire_all()
    stored = db.get(InterviewTurn, turn["turn_id"])
    assert stored.language == "en" and stored.translation["language"] == "hi"
    assert db.get(IntakeSession, setup.session.id).language == "hi"


def test_answer_language_recorded_after_switch(make_client, setup, db):
    """F2: a turn asked in Hindi, answered in English after a switch."""
    from app.services import ai_service

    client, headers = _with_complaint(make_client, setup, language="hi")
    turn = _next(client, headers)
    assert turn["language"] == "hi"
    assert (
        client.post("/api/v1/intake/language", json={"language": "en"}, headers=headers).status_code
        == 200
    )
    response = _answer_turn(client, headers, turn["turn_id"], {"text": "since yesterday"})
    assert response.status_code == 200, response.text
    db.expire_all()
    saved = db.get(InterviewAnswer, response.json()["answer_id"])
    assert saved.language == "en"
    items = ai_service.interview_turn_items(db, setup.encounter.id)
    assert items[0]["language"] == "en"
    assert db.get(InterviewTurn, turn["turn_id"]).language == "hi"


def test_resent_choice_with_index_adds_no_row(make_client, setup, db):
    """F6: the same option re-sent (with or without its index) is not a new answer."""
    client, headers = _with_complaint(make_client, setup, language="en")
    tid = _next(client, headers)["turn_id"]
    first = _answer_turn(client, headers, tid, {"choice": "Today"})
    assert first.status_code == 200
    again = _answer_turn(client, headers, tid, {"choice": "Today"}, choice_index=0)
    assert again.status_code == 200
    assert again.json()["answer_id"] == first.json()["answer_id"]
    db.expire_all()
    rows = db.scalars(select(InterviewAnswer).where(InterviewAnswer.turn_id == tid)).all()
    assert len(rows) == 1
    answered = db.scalars(
        select(AuditEvent).where(
            AuditEvent.clinic_id == setup.encounter.clinic_id,
            AuditEvent.action == "interview.turn_answered",
        )
    ).all()
    assert len(answered) == 1


def test_sheet_followup_question_in_sheet_language(make_client, setup, db):
    """F9: the patient sheet prints the follow-up question in the sheet language when the
    validated translation is in it."""
    from app.services import patient_sheet

    client, headers = _with_complaint(make_client, setup, language="hi")
    turn = _next(client, headers)
    saved = _answer_turn(client, headers, turn["turn_id"], {"text": "कल से"})
    answer_id = saved.json()["answer_id"]
    content = {"fields": {"history_of_present_illness": [{"source_answer_ids": [answer_id]}]}}
    db.expire_all()
    assert patient_sheet._followup_questions(db, content, "hi") == {answer_id: ONSET_HI}
    assert patient_sheet._followup_questions(db, content, "en") == {answer_id: ONSET_EN}
