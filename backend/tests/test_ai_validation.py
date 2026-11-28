"""Strict AI output validation, de-identification and redaction. Every bad output must
fall back to the Basic Draft without losing answers."""

import copy
import json
import re

import pytest
from sqlalchemy import func, select

from app.models import AIRun, IntakeAnswer, IntakeDraft, IntakeReport, ReportVersion
from app.providers.ai_mock import MockAIProvider
from app.services import ai_service, drafts
from app.services.ai_service import (
    AIOutputInvalid,
    build_payload,
    name_tokens,
    redact_text,
    validate_output,
)
from tests.report_helpers import (
    DEFAULT_ANSWERS,
    PATIENT_BIRTH_YEAR,
    PATIENT_MOBILE,
    PATIENT_NAME,
    PATIENT_UHID,
    answer_id,
    make_patient,
    make_submitted_encounter,
)

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


@pytest.fixture
def case(db, facility):
    encounter = make_submitted_encounter(db, facility)
    payload = build_payload(db, encounter)
    good = MockAIProvider().generate(payload, 5)
    return encounter, payload, good


def _codes(content, payload) -> list[str]:
    with pytest.raises(AIOutputInvalid) as err:
        validate_output(content, payload)
    return err.value.codes


# ---------------------------------------------------------------------------
# Redaction and de-identification
# ---------------------------------------------------------------------------


def test_redaction_of_phones_aadhaar_emails_and_name_tokens():
    tokens = name_tokens("Ramesh Kumar Sharma")
    text = (
        "I am ramesh KUMAR, call 9876543210 or +91 98765 43210 or 098765-43210. "
        "Aadhaar 1234 5678 9012 and 123456789012, mail ramesh.k@example.co.in. "
        "Pain for 3 days, BP 140/90, Metformin 500mg."
    )

    redacted = redact_text(text, tokens)

    for leaked in ("ramesh", "KUMAR", "9876543210", "98765 43210", "43210", "1234 5678 9012"):
        assert leaked.lower() not in redacted.lower()
    assert "123456789012" not in redacted and "example.co.in" not in redacted
    # Clinical content is kept.
    assert "Pain for 3 days, BP 140/90, Metformin 500mg." in redacted
    assert redacted.count("[redacted]") >= 7


def test_short_name_tokens_are_not_redacted():
    # Tokens shorter than 3 characters would destroy ordinary words.
    assert name_tokens("Om Li Raj") == ["Raj"]
    assert redact_text("Om tablet", name_tokens("Om Li")) == "Om tablet"


def test_payload_never_contains_patient_identifiers(db, facility):
    patient = make_patient(db, facility.clinic, uhid=PATIENT_UHID)
    answers = dict(DEFAULT_ANSWERS)
    answers["q_other"] = {
        "text": f"My name is {PATIENT_NAME}, phone {PATIENT_MOBILE}, mail rks@example.com"
    }
    encounter = make_submitted_encounter(db, facility, answers, patient=patient)

    payload = build_payload(db, encounter)
    dumped = UUID_RE.sub("<id>", json.dumps(payload, ensure_ascii=False))

    for value in (
        PATIENT_NAME,
        "Ramesh",
        "Sharma",
        PATIENT_UHID,
        PATIENT_MOBILE,
        patient.patient_number,
        str(PATIENT_BIRTH_YEAR),
        "rks@example.com",
    ):
        assert value.lower() not in dumped.lower(), value
    assert set(payload) == {
        "prompt_version",
        "task",
        "questions",
        "answers",
        "unanswered_required",
        "test_catalogue",  # approved codes + names only (story 4)
        "suggestion_cap",
    }
    other = next(a for a in payload["answers"] if a["question_id"] == "q_other")
    assert other["value"]["text"].startswith("My name is [redacted]")
    # The Basic Draft payload (never leaves the server) keeps the answer as given.
    raw = build_payload(db, encounter, redact=False)
    raw_other = next(a for a in raw["answers"] if a["question_id"] == "q_other")
    assert PATIENT_MOBILE in raw_other["value"]["text"]


# ---------------------------------------------------------------------------
# Deliberately bad outputs
# ---------------------------------------------------------------------------


def test_good_output_passes(case):
    _encounter, payload, good = case
    assert validate_output(good, payload)["fields"]["medications"]


def test_invented_medicine_fails(case):
    _encounter, payload, good = case
    bad = copy.deepcopy(good)
    meds = bad["fields"]["medications"]
    source = next(s for s in meds if s["quote"])
    meds.append({**source, "id": "invented", "text": "Aspirin 75 mg", "quote": "Aspirin 75 mg"})
    assert "quote_not_in_answer" in _codes(bad, payload)


def test_paraphrased_medicine_text_fails(case):
    _encounter, payload, good = case
    bad = copy.deepcopy(good)
    statement = next(s for s in bad["fields"]["medications"] if s["quote"])
    statement["text"] = "Metformin 1000mg"
    assert "text_not_in_quote" in _codes(bad, payload)


def test_negation_flip_with_quote_not_in_answer_fails(db, facility):
    answers = dict(DEFAULT_ANSWERS)
    answers["q_allergy"] = {"text": "I am allergic to sulfa drugs"}
    encounter = make_submitted_encounter(db, facility, answers)
    payload = build_payload(db, encounter)
    bad = MockAIProvider().generate(payload, 5)
    allergy_answer = answer_id(db, encounter, "q_allergy")
    bad["fields"]["allergies"].append(
        {
            "id": "flip",
            "text": "penicillin",
            "quote": "no allergy to penicillin",
            "source_answer_ids": [allergy_answer],
            "source_question_ids": ["q_allergy"],
            "origin": "ai",
            "marked_incorrect": False,
        }
    )
    assert "quote_not_in_answer" in _codes(bad, payload)


def test_negation_dropped_from_quote_fails(db, facility):
    answers = dict(DEFAULT_ANSWERS)
    answers["q_allergy"] = {"text": "Sulfa drugs; no allergy to penicillin"}
    encounter = make_submitted_encounter(db, facility, answers)
    payload = build_payload(db, encounter)
    good = MockAIProvider().generate(payload, 5)
    # The mock keeps the negation inside its quote, so it is valid.
    assert [s["quote"] for s in good["fields"]["allergies"] if s["quote"]] == [
        "Sulfa drugs",
        "no allergy to penicillin",
    ]
    validate_output(good, payload)

    bad = copy.deepcopy(good)
    flipped = next(
        s for s in bad["fields"]["allergies"] if s["quote"] == "no allergy to penicillin"
    )
    flipped["text"] = flipped["quote"] = "penicillin"
    assert "negation_dropped" in _codes(bad, payload)


def test_missing_allergy_fails(case):
    _encounter, payload, good = case
    bad = copy.deepcopy(good)
    bad["fields"]["allergies"] = [s for s in bad["fields"]["allergies"] if not s["quote"]]
    assert "incomplete_allergies" in _codes(bad, payload)


def test_one_of_two_allergies_dropped_fails(case):
    _encounter, payload, good = case
    bad = copy.deepcopy(good)
    bad["fields"]["allergies"] = [
        s for s in bad["fields"]["allergies"] if s["quote"] != "sulfa drugs"
    ]
    assert "incomplete_allergies" in _codes(bad, payload)


@pytest.mark.parametrize(
    "summary",
    [
        "Patient likely has a migraine.",
        "Diagnosis: viral fever.",
        "Probably viral; recommend rest and fluids.",
        "You have nothing serious, it is safe to wait.",
        "Patient should take paracetamol.",
        "संभावित निदान: बुखार",
    ],
)
def test_diagnosis_or_advice_in_summary_fails(case, summary):
    _encounter, payload, good = case
    bad = copy.deepcopy(good)
    bad["summary"]["text"] = summary
    assert "summary_banned_term" in _codes(bad, payload)


def test_patient_words_quoted_in_summary_are_allowed(db, facility):
    answers = dict(DEFAULT_ANSWERS)
    answers["q_concern"] = {"text": "Is it safe to travel with this cough"}
    encounter = make_submitted_encounter(db, facility, answers)
    payload = build_payload(db, encounter)
    content = MockAIProvider().generate(payload, 5)
    assert "safe" in content["summary"]["text"]
    validate_output(content, payload)


@pytest.mark.parametrize(
    "text",
    [
        "Urgent: chest pain reported.",
        "High priority case.",
        "Emergency presentation.",
        "Triage level 2.",
        "Pain score 8/10 assigned.",
        "Symptoms suggestive of infection.",
        "Consistent with a viral illness.",
        "Rule out appendicitis.",
        "आपातकाल की स्थिति।",
        "गंभीर स्थिति में मरीज़।",
        "संभावित संक्रमण।",
        # D-11 (FR-75): clinical-status and likelihood words.
        "Stable; no red flags reported.",
        "No red-flag symptoms.",
        "Patient appears stable.",
        "Probable viral illness.",
        "Improbable to be cardiac.",
        "हालत स्थिर है।",
        "खतरे के संकेत नहीं।",
        "संभवतः वायरल बुखार।",
        "कोई रेड फ्लैग नहीं।",
    ],
)
def test_triage_like_wording_in_ai_text_fails(case, text):
    """Urgency, priority, triage levels, scores and likely conditions make a draft look like a
    triage output: never in summary, notes or AI-written statements."""
    _encounter, payload, good = case
    bad = copy.deepcopy(good)
    bad["summary"]["text"] = text
    assert "summary_banned_term" in _codes(bad, payload)
    bad = copy.deepcopy(good)
    bad["contradictions"] = [{"description": text, "question_ids": ["q_concern"]}]
    assert "note_banned_term" in _codes(bad, payload)
    bad = copy.deepcopy(good)
    statement = bad["fields"]["chief_concern"]
    statement["origin"], statement["text"], statement["quote"] = "ai", text, None
    assert "statement_banned_term" in _codes(bad, payload)


def test_patient_saying_urgent_is_quoted_not_rejected(db, facility):
    answers = dict(DEFAULT_ANSWERS)
    answers["q_concern"] = {"text": "It is urgent, an emergency, chest pain since morning"}
    encounter = make_submitted_encounter(db, facility, answers)
    payload = build_payload(db, encounter)
    content = MockAIProvider().generate(payload, 5)
    assert "urgent" in content["summary"]["text"]
    validate_output(content, payload)  # verbatim patient words are exempt


@pytest.mark.parametrize(
    "words",
    [
        "Doctor said BP is stable and no red flags, probable sprain of knee",
        "डॉक्टर ने कहा शुगर स्थिर है, संभवतः मोच",
    ],
)
def test_patient_saying_stable_or_red_flags_is_quoted_not_rejected(db, facility, words):
    """D-11 terms are banned in AI-written text only; the patient's own quoted words pass."""
    answers = dict(DEFAULT_ANSWERS)
    answers["q_concern"] = {"text": words}
    encounter = make_submitted_encounter(db, facility, answers)
    payload = build_payload(db, encounter)
    content = MockAIProvider().generate(payload, 5)
    assert words in content["summary"]["text"]
    validate_output(content, payload)
    # The same words written by the AI (not a verbatim quote) are refused.
    content["summary"]["text"] = "Patient is stable."
    assert "summary_banned_term" in _codes(content, payload)


def test_quoting_an_ai_followup_question_does_not_escape_banned_terms(case):
    """C-06: kiosk follow-up questions ("turn:<id>") are AI-written, so quoting one is not
    verbatim source text: a banned term inside it is still refused. Quoting the patient's
    answer to it stays exempt."""
    _encounter, payload, good = case
    payload = copy.deepcopy(payload)
    payload["questions"].append(
        {
            "question_id": "turn:11111111-1111-1111-1111-111111111111",
            "text": "Is this an emergency for you right now?",
        }
    )
    payload["answers"].append(
        {
            "answer_id": "22222222-2222-2222-2222-222222222222",
            "question_id": "turn:11111111-1111-1111-1111-111111111111",
            "answer_state": "answered",
            "value": {"text": "yes it feels like an emergency to me"},
        }
    )
    bad = copy.deepcopy(good)
    bad["summary"]["text"] = "Asked “Is this an emergency for you right now?”"
    assert "summary_banned_term" in _codes(bad, payload)
    bad = copy.deepcopy(good)
    bad["contradictions"] = [
        {"description": "“Is this an emergency for you right now?”", "question_ids": ["q_concern"]}
    ]
    assert "note_banned_term" in _codes(bad, payload)
    # The patient's own answer to the follow-up, quoted verbatim, still passes.
    ok = copy.deepcopy(good)
    ok["summary"]["text"] = "Patient said “yes it feels like an emergency to me”."
    validate_output(ok, payload)


def test_quoting_a_fixed_questionnaire_question_stays_exempt(case):
    """Fixed (clinician-approved) questionnaire texts may still be quoted."""
    _encounter, payload, good = case
    payload = copy.deepcopy(payload)
    question = next(q for q in payload["questions"] if q["question_id"] == "q_concern")
    question["text"] = "Is it an emergency? Tell us what brings you here."
    ok = copy.deepcopy(good)
    ok["summary"]["text"] = "Asked “Is it an emergency? Tell us what brings you here.”"
    validate_output(ok, payload)


def test_unknown_answer_id_fails(case):
    _encounter, payload, good = case
    bad = copy.deepcopy(good)
    bad["fields"]["chief_concern"]["source_answer_ids"] = ["00000000-0000-4000-8000-000000000000"]
    assert "unknown_answer_id" in _codes(bad, payload)


def test_extra_fields_fail(case):
    _encounter, payload, good = case
    top = copy.deepcopy(good)
    top["diagnosis"] = "flu"
    assert any(c.startswith("schema:extra_forbidden") for c in _codes(top, payload))
    nested = copy.deepcopy(good)
    nested["fields"]["chief_concern"]["confidence"] = 0.9
    assert any(c.startswith("schema:extra_forbidden") for c in _codes(nested, payload))


def test_missing_answer_dropped_from_missing_list_fails(case):
    _encounter, payload, good = case
    bad = copy.deepcopy(good)
    bad["missing"] = [m for m in bad["missing"] if m["question_id"] != "q_associated"]
    assert "missing_not_listed" in _codes(bad, payload)


def test_fact_for_a_dont_know_answer_fails(case):
    encounter, payload, good = case
    bad = copy.deepcopy(good)
    associated = next(a for a in payload["answers"] if a["question_id"] == "q_associated")
    bad["fields"]["associated"] = [
        {
            "id": "invented",
            "text": "Nausea",
            "quote": None,
            "source_answer_ids": [associated["answer_id"]],
            "source_question_ids": ["q_associated"],
            "origin": "ai",
            "marked_incorrect": False,
        }
    ]
    assert "cites_unanswered" in _codes(bad, payload)


def test_wrong_label_and_non_object_fail(case):
    _encounter, payload, good = case
    bad = copy.deepcopy(good)
    bad["label"] = "Clinician approved"
    assert "label" in _codes(bad, payload)
    assert _codes(["not", "a", "dict"], payload) == ["not_object"]


# ---------------------------------------------------------------------------
# Fallback: invalid output -> Basic Draft, answers untouched
# ---------------------------------------------------------------------------


class _BadProvider:
    name = "bad-test"
    model = "bad-1"

    def __init__(self, mutate):
        self.mutate = mutate

    def generate(self, payload, timeout):
        content = MockAIProvider().generate(payload, timeout)
        self.mutate(content)
        return content


@pytest.mark.parametrize(
    "mutate",
    [
        lambda c: c["fields"]["medications"].append(
            {**c["fields"]["medications"][-1], "id": "x", "text": "Aspirin", "quote": "Aspirin"}
        ),
        lambda c: c["summary"].update(text="Likely migraine, recommend MRI."),
        lambda c: c["fields"].update(allergies=[]),
        lambda c: c.update(extra="field"),
    ],
    ids=["invented_medicine", "diagnosis_summary", "missing_allergy", "extra_field"],
)
def test_invalid_output_falls_back_to_basic_draft(db, facility, db_settings, monkeypatch, mutate):
    encounter = make_submitted_encounter(db, facility)
    answers_before = db.scalar(
        select(func.count())
        .select_from(IntakeAnswer)
        .where(IntakeAnswer.encounter_id == encounter.id)
    )
    monkeypatch.setattr(
        ai_service, "get_provider", lambda s, c, db=None: (_BadProvider(mutate), "ok")
    )

    drafts.on_intake_submitted(db, encounter, db_settings)

    report = db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))
    current = db.get(ReportVersion, report.current_version_id)
    assert current.version_no == 1
    assert current.content["draft_kind"] == "basic"
    assert current.content["summary"] is None
    kinds = db.scalars(
        select(IntakeDraft.kind).where(IntakeDraft.encounter_id == encounter.id)
    ).all()
    assert kinds == ["basic"]
    runs = db.scalars(select(AIRun).where(AIRun.encounter_id == encounter.id)).all()
    assert len(runs) == db_settings.ai_attempts
    assert {r.outcome for r in runs} == {"invalid_output"}
    assert all("Aspirin" not in (r.error_code or "") for r in runs)
    # Every answer is still present and shown in the Basic Draft.
    answers_after = db.scalar(
        select(func.count())
        .select_from(IntakeAnswer)
        .where(IntakeAnswer.encounter_id == encounter.id)
    )
    assert answers_after == answers_before
    meds = current.content["fields"]["medications"]
    assert any(s["text"] == "Metformin 500mg, Amlodipine 5 mg and Pantop 40" for s in meds)
    assert any(
        s["text"] == "Penicillin - rash, sulfa drugs"
        for s in current.content["fields"]["allergies"]
    )
