"""Mock AI Provider faithfulness: only facts from the answers, verbatim medicines and
allergies, missing stays missing, contradictions surfaced, Hindi passes through."""

from app.providers.ai_base import normalise
from app.providers.ai_mock import MockAIProvider
from app.schemas.draft import AI_LABEL, DraftContent
from app.services.ai_service import build_payload, validate_output
from tests.report_helpers import DEFAULT_ANSWERS, answer_id, make_submitted_encounter


def _generate(db, encounter):
    payload = build_payload(db, encounter)
    return payload, MockAIProvider().generate(payload, timeout=5)


def _answer_texts(payload):
    return [
        a["value"]["text"]
        for a in payload["answers"]
        if a["answer_state"] == "answered" and "text" in (a["value"] or {})
    ]


def test_mock_output_passes_strict_validation(db, facility):
    encounter = make_submitted_encounter(db, facility)
    payload, content = _generate(db, encounter)

    validated = validate_output(content, payload)

    assert validated["draft_kind"] == "ai"
    assert validated["label"] == AI_LABEL
    DraftContent.model_validate(validated)


def test_mock_states_no_fact_absent_from_the_answers(db, facility):
    encounter = make_submitted_encounter(db, facility)
    payload, content = _generate(db, encounter)
    texts = [normalise(t) for t in _answer_texts(payload)]

    statements = DraftContent.model_validate(content).fields.statements()
    assert statements
    for _field, statement in statements:
        assert statement.origin == "patient"
        if statement.quote is not None:
            assert any(normalise(statement.quote) in t for t in texts)
            assert normalise(statement.text) in normalise(statement.quote)
        else:
            assert statement.text.startswith("Patient answered: ")
    # Summary only restates the patient's own words.
    assert content["summary"]["text"] == (
        "Patient reports “Headache and mild fever since Monday” for 3 days."
    )


def test_medicines_and_allergies_are_split_and_kept_verbatim(db, facility):
    encounter = make_submitted_encounter(db, facility)
    _payload, content = _generate(db, encounter)
    meds_id = answer_id(db, encounter, "q_meds")

    meds = [s for s in content["fields"]["medications"] if s["quote"] is not None]
    assert [s["quote"] for s in meds] == ["Metformin 500mg", "Amlodipine 5 mg", "Pantop 40"]
    assert all(s["text"] == s["quote"] for s in meds)
    assert all(s["source_answer_ids"] == [meds_id] for s in meds)
    allergies = [s["quote"] for s in content["fields"]["allergies"] if s["quote"]]
    assert allergies == ["Penicillin - rash", "sulfa drugs"]
    # The "Yes" to the gate question is shown as the patient's answer, not an invented fact.
    assert any(s["text"] == "Patient answered: Yes" for s in content["fields"]["medications"])


def test_missing_stays_missing_and_hidden_questions_are_not_listed(db, facility):
    encounter = make_submitted_encounter(db, facility)
    _payload, content = _generate(db, encounter)

    missing = {m["question_id"]: m["answer_state"] for m in content["missing"]}
    assert missing == {
        "q_associated": "dont_know",
        "q_visits": "not_reached",
        "q_other": "not_reached",
    }
    assert content["fields"]["associated"] == []
    # q_history is hidden (q_history_any = no): "not asked", never listed as missing.
    assert "q_history" not in missing
    assert content["fields"]["history"] == [
        {
            "id": "q_history_any-1",
            "text": "Patient answered: No",
            "quote": None,
            "source_answer_ids": [answer_id(db, encounter, "q_history_any")],
            "source_question_ids": ["q_history_any"],
            "origin": "patient",
            "marked_incorrect": False,
        }
    ]


def test_contradiction_is_surfaced(db, facility):
    answers = dict(DEFAULT_ANSWERS)
    answers["q_meds_any"] = {"choice": "no"}
    answers.pop("q_meds")
    answers["q_other"] = {"text": "Main roz BP ki goli leta hoon"}
    encounter = make_submitted_encounter(db, facility, answers)
    payload, content = _generate(db, encounter)

    assert len(content["contradictions"]) == 1
    note = content["contradictions"][0]
    assert note["question_ids"] == ["q_meds_any", "q_other"]
    assert "goli" in note["description"]
    assert content["fields"]["medications"][0]["text"] == "Patient answered: No"
    validate_output(content, payload)


def test_hindi_answer_text_passes_through(db, facility):
    answers = dict(DEFAULT_ANSWERS)
    answers["q_concern"] = {"text": "दो दिन से सिर में दर्द है"}
    answers["q_meds"] = {"text": "पैरासिटामोल और मेटफॉर्मिन"}
    encounter = make_submitted_encounter(db, facility, answers, language="hi")
    payload, content = _generate(db, encounter)

    assert content["fields"]["chief_concern"]["text"] == "दो दिन से सिर में दर्द है"
    assert "दो दिन से सिर में दर्द है" in content["summary"]["text"]
    meds = [s["quote"] for s in content["fields"]["medications"] if s["quote"]]
    assert meds == ["पैरासिटामोल", "मेटफॉर्मिन"]
    validate_output(content, payload)


def test_mock_is_deterministic(db, facility):
    encounter = make_submitted_encounter(db, facility)
    payload = build_payload(db, encounter)
    provider = MockAIProvider()
    assert provider.generate(payload, 1) == provider.generate(payload, 1)
