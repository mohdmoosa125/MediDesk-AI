"""Report from the kiosk AI conversation with catalogue-only test suggestions
(spec-kiosk-ai-interview, story 4): follow-up turns feed the draft as
history_of_present_illness, the AI may suggest tests only from the Facility's approved
catalogue, invalid suggestions are dropped, the Basic Draft never suggests. Synthetic data only.
"""

import copy
import uuid

import pytest
from sqlalchemy import select

from app.models import (
    IntakeReport,
    IntakeSession,
    InterviewAnswer,
    InterviewTurn,
    Patient,
    ReportVersion,
    TestCatalogueEntry,
)
from app.providers.ai_anthropic import SYSTEM_PROMPT, draft_json_schema
from app.providers.ai_base import PROMPT_VERSION
from app.providers.ai_mock import MockAIProvider
from app.schemas.draft import DraftContent
from app.services import ai_quality, ai_service, drafts
from app.services.ai_quality_cases import CASES
from tests.intake_helpers import accept_consent, answer, make_intake, start_ok
from tests.report_helpers import make_submitted_encounter

FEVER = "Synthetic fever and body ache since 3 days"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _catalogue(db, clinic, approved=("cbc", "malaria_test"), others=()):
    """Approved entries plus (code, status) entries in other states."""
    names = {
        "cbc": "Complete blood count (CBC)",
        "malaria_test": "Malaria test",
        "dengue_ns1": "Dengue NS1 antigen",
        "hba1c": "HbA1c",
        "urine_routine": "Urine routine",
        "blood_sugar_random": "Blood sugar (random)",
    }
    for code in approved:
        db.add(
            TestCatalogueEntry(
                id=uuid.uuid4(),
                clinic_id=clinic.id,
                code=code,
                name_en=names.get(code, code),
                status="approved",
            )
        )
    for code, status in others:
        db.add(
            TestCatalogueEntry(
                id=uuid.uuid4(),
                clinic_id=clinic.id,
                code=code,
                name_en=names.get(code, code),
                status=status,
            )
        )
    db.commit()


def _add_turn(db, encounter, seq, question, *answers, language="en"):
    """A follow-up turn with answer rows (each later one supersedes the earlier one).
    `answers` are (answer_state, value) pairs. Returns (turn, [answers])."""
    session = db.scalar(select(IntakeSession).where(IntakeSession.encounter_id == encounter.id))
    turn = InterviewTurn(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        intake_session_id=session.id,
        seq=seq,
        question_text=question,
        language=language,
        choices=[],
        origin="ai",
        status="answered" if answers else "asked",
    )
    db.add(turn)
    db.flush()
    rows: list[InterviewAnswer] = []
    for state, value in answers:
        row = InterviewAnswer(
            id=uuid.uuid4(),
            clinic_id=encounter.clinic_id,
            turn_id=turn.id,
            answer_state=state,
            value=value,
        )
        if rows:
            rows[-1].superseded_by_id = rows[-1].id
            db.flush()
        db.add(row)
        db.flush()
        if rows:
            rows[-1].superseded_by_id = row.id
            db.flush()
        rows.append(row)
    db.commit()
    return turn, rows


def _encounter_with_turns(db, facility, concern=FEVER, language="en"):
    encounter = make_submitted_encounter(
        db,
        facility,
        {
            "q_concern": {"text": concern},
            "q_meds_any": {"choice": "no"},
            "q_allergy_any": {"choice": "no"},
        },
        language=language,
    )
    turns = [
        _add_turn(
            db,
            encounter,
            1,
            "When did this problem start?",
            ("answered", {"text": "Three days ago"}),
        ),
        _add_turn(
            db,
            encounter,
            2,
            "Is it there all the time?",
            ("answered", {"choice": "Comes and goes"}),
        ),
        _add_turn(db, encounter, 3, "Has this happened before?", ("dont_know", None)),
    ]
    return encounter, turns


def _report(db, encounter) -> IntakeReport:
    db.expire_all()
    return db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))


def _current(db, encounter) -> dict:
    report = _report(db, encounter)
    return db.get(ReportVersion, report.current_version_id).content


def _payload_with(catalogue=(("cbc", "CBC"), ("malaria_test", "Malaria test")), cap=6):
    case = next(c for c in CASES if c.case_id == "en_complete_visit")
    payload = ai_quality.case_payload(case)
    payload["test_catalogue"] = [{"code": c, "name": n} for c, n in catalogue]
    payload["suggestion_cap"] = cap
    return payload


def _concern_id(payload) -> str:
    return next(a["answer_id"] for a in payload["answers"] if a["question_id"] == "q_concern")


def _suggestion(payload, code="cbc", reason="Patient mentioned “fever”.", sources=None):
    return {
        "code": code,
        "name": "anything",
        "reason": reason,
        "source_answer_ids": sources if sources is not None else [_concern_id(payload)],
    }


def _validated(payload, suggestions) -> dict:
    content = MockAIProvider().generate(copy.deepcopy(payload), 5)
    content["suggested_tests"] = suggestions
    return ai_service.validate_output(content, payload)


# ---------------------------------------------------------------------------
# Payload
# ---------------------------------------------------------------------------


def test_payload_has_turns_catalogue_and_cap(db, facility):
    facility.clinic.test_suggestion_cap = 4
    _catalogue(
        db,
        facility.clinic,
        approved=("cbc",),
        others=(("hba1c", "placeholder"), ("urine_routine", "retired")),
    )
    encounter, turns = _encounter_with_turns(db, facility)
    payload = ai_service.build_payload(db, encounter)

    assert payload["prompt_version"] == PROMPT_VERSION == "intake-draft-v3"
    assert payload["test_catalogue"] == [{"code": "cbc", "name": "Complete blood count (CBC)"}]
    assert payload["suggestion_cap"] == 4
    turn_questions = [q for q in payload["questions"] if q["question_id"].startswith("turn:")]
    assert turn_questions == [
        {
            "question_id": f"turn:{turn.id}",
            "type": "long_text",
            "text": turn.question_text,
            "field": "history_of_present_illness",
            "required": False,
            "critical": False,
        }
        for turn, _rows in turns
    ]
    turn_answers = [a for a in payload["answers"] if a["question_id"].startswith("turn:")]
    assert turn_answers == [
        {
            "answer_id": str(rows[-1].id),
            "question_id": f"turn:{turn.id}",
            "answer_state": rows[-1].answer_state,
            "value": expected,
            "language": "en",
        }
        for (turn, rows), expected in zip(
            turns, [{"text": "Three days ago"}, {"text": "Comes and goes"}, None], strict=True
        )
    ]


def test_unanswered_turn_is_left_out_and_turn_text_is_redacted(db, facility):
    encounter, _turns = _encounter_with_turns(db, facility)
    open_turn, _ = _add_turn(db, encounter, 4, "Where exactly do you feel it?")
    patient = db.get(Patient, encounter.patient_id)
    first = patient.full_name.split()[-1]
    _add_turn(
        db,
        encounter,
        5,
        "Does anything make it better or worse?",
        ("answered", {"text": f"My name is {first}, call 9876543210, worse at night"}),
    )
    payload = ai_service.build_payload(db, encounter)
    ids = {a["question_id"] for a in payload["answers"]}
    assert f"turn:{open_turn.id}" not in ids
    texts = " ".join(str(a["value"]) for a in payload["answers"])
    assert first not in texts and "9876543210" not in texts
    assert "worse at night" in texts
    raw = ai_service.build_payload(db, encounter, redact=False)
    assert first in " ".join(str(a["value"]) for a in raw["answers"])


def test_changed_turn_answer_only_current_in_payload(db, facility):
    encounter = make_submitted_encounter(db, facility)
    turn, rows = _add_turn(
        db,
        encounter,
        1,
        "When did this problem start?",
        ("answered", {"text": "Yesterday"}),
        ("answered", {"text": "Two days ago"}),
    )
    payload = ai_service.build_payload(db, encounter)
    turn_answers = [a for a in payload["answers"] if a["question_id"] == f"turn:{turn.id}"]
    assert [(a["answer_id"], a["value"]) for a in turn_answers] == [
        (str(rows[1].id), {"text": "Two days ago"})
    ]


def test_payload_from_answers_defaults_keep_old_callers_working():
    payload = ai_service.payload_from_answers({"questions": []}, [])
    assert payload["test_catalogue"] == [] and payload["suggestion_cap"] == 6


# ---------------------------------------------------------------------------
# Drafts (AI and Basic) through the submit hook
# ---------------------------------------------------------------------------


def test_turns_in_ai_draft_cite_turn_answers_and_suggest_from_catalogue(db, facility, db_settings):
    _catalogue(
        db,
        facility.clinic,
        approved=("cbc", "malaria_test"),
        others=(("dengue_ns1", "placeholder"),),
    )
    encounter, turns = _encounter_with_turns(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)
    content = _current(db, encounter)

    assert content["draft_kind"] == "ai"
    hpi = content["fields"]["history_of_present_illness"]
    assert [(s["quote"], s["source_answer_ids"], s["source_question_ids"]) for s in hpi] == [
        ("Three days ago", [str(turns[0][1][-1].id)], [f"turn:{turns[0][0].id}"]),
        ("Comes and goes", [str(turns[1][1][-1].id)], [f"turn:{turns[1][0].id}"]),
    ]
    assert f"turn:{turns[2][0].id}" in {m["question_id"] for m in content["missing"]}

    tests = content["suggested_tests"]
    assert [t["code"] for t in tests] == ["cbc", "malaria_test"]  # dengue_ns1 not approved
    concern_id = next(
        str(a.id)
        for a in ai_service.current_answers(db, encounter.id)
        if a.question_id == "q_concern"
    )
    for test in tests:
        assert test["reason"] and len(test["reason"].split()) <= 20
        assert test["source_answer_ids"] == [concern_id]
    assert tests[0]["name"] == "Complete blood count (CBC)"
    assert content["suggestions_dropped"] == 0


def test_no_approved_catalogue_means_no_suggestions(db, facility, db_settings):
    _catalogue(db, facility.clinic, approved=(), others=(("cbc", "placeholder"),))
    encounter, _turns = _encounter_with_turns(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)
    content = _current(db, encounter)
    assert content["draft_kind"] == "ai"
    assert content["suggested_tests"] == []


def test_suggestion_cap_from_the_facility(db, facility, db_settings):
    facility.clinic.test_suggestion_cap = 1
    _catalogue(db, facility.clinic, approved=("cbc", "malaria_test", "dengue_ns1"))
    encounter, _turns = _encounter_with_turns(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)
    assert len(_current(db, encounter)["suggested_tests"]) == 1


@pytest.mark.parametrize("mode", ["disabled", "failed"])
def test_basic_draft_has_hpi_and_no_suggestions(db, facility, db_settings, monkeypatch, mode):
    _catalogue(db, facility.clinic)
    encounter, turns = _encounter_with_turns(db, facility)
    settings = db_settings
    if mode == "disabled":
        settings = db_settings.model_copy(update={"ai_provider": "disabled"})
    else:

        def boom(self, payload, timeout):
            raise RuntimeError("synthetic failure")

        monkeypatch.setattr(MockAIProvider, "generate", boom)
    drafts.on_intake_submitted(db, encounter, settings)
    content = _current(db, encounter)
    assert content["draft_kind"] == "basic"
    hpi = content["fields"]["history_of_present_illness"]
    assert [s["text"] for s in hpi] == ["Three days ago", "Comes and goes"]
    assert [s["source_answer_ids"] for s in hpi] == [
        [str(turns[0][1][-1].id)],
        [str(turns[1][1][-1].id)],
    ]
    assert content["suggested_tests"] == [] and content["suggestions_dropped"] == 0


def test_basic_content_never_suggests_even_with_a_catalogue():
    payload = _payload_with()
    content = drafts.build_basic_content(payload)
    assert content["suggested_tests"] == []


# ---------------------------------------------------------------------------
# Suggestion validation (drop, never fail the draft)
# ---------------------------------------------------------------------------


def test_valid_suggestion_is_kept_with_the_catalogue_name():
    payload = _payload_with()
    out = _validated(payload, [_suggestion(payload)])
    assert out["suggested_tests"] == [
        {
            "code": "cbc",
            "name": "CBC",
            "reason": "Patient mentioned “fever”.",
            "source_answer_ids": [_concern_id(payload)],
        }
    ]
    assert out["suggestions_dropped"] == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"code": "ct_scan"},  # unknown code
        {"reason": "“fever”: To rule out malaria."},
        {"reason": "“fever”: R/O viral illness."},
        {"reason": "“fever”: Likely viral fever."},
        {"reason": "“fever”: Fever pattern consistent with dengue."},
        {"reason": "“fever”: Fever, possible infection."},
        {"reason": "“fever”: Urgent: high risk patient."},
        {"reason": "“fever”: मलेरिया की पुष्टि के लिए।"},
        {"reason": "“fever”: डेंगू का संदेह।"},
        {"reason": "“fever” " + " ".join(["word"] * 20)},  # 21 words
        {"sources": []},
        {"sources": ["00000000-0000-0000-0000-000000000000"]},
        {"sources": "unanswered"},
        {"extra": True},
        {"reason": ""},
    ],
)
def test_bad_suggestion_is_dropped_and_the_rest_kept(bad):
    payload = _payload_with()
    sources = bad.get("sources")
    if sources == "unanswered":
        sources = [
            next(a["answer_id"] for a in payload["answers"] if a["answer_state"] != "answered")
        ]
    item = _suggestion(
        payload, code=bad.get("code", "cbc"), reason=bad.get("reason", "Patient said “fever”.")
    )
    if sources is not None:
        item["source_answer_ids"] = sources
    if bad.get("extra"):
        item["diagnosis"] = "x"
    good = _suggestion(payload, code="malaria_test")
    out = _validated(payload, [item, good])
    assert [t["code"] for t in out["suggested_tests"]] == ["malaria_test"]
    assert out["suggestions_dropped"] == 1
    assert out["draft_kind"] == "ai"


def test_twenty_word_reason_is_allowed():
    payload = _payload_with()
    reason = "“fever” " + " ".join(["fever"] * 19)
    out = _validated(payload, [_suggestion(payload, reason=reason)])
    assert len(out["suggested_tests"]) == 1


def test_duplicates_and_over_cap_are_dropped_and_counted():
    payload = _payload_with(
        catalogue=(("cbc", "CBC"), ("malaria_test", "Malaria"), ("hba1c", "HbA1c")), cap=2
    )
    out = _validated(
        payload,
        [
            _suggestion(payload, "cbc"),
            _suggestion(payload, "cbc"),
            _suggestion(payload, "malaria_test"),
            _suggestion(payload, "hba1c"),
        ],
    )
    assert [t["code"] for t in out["suggested_tests"]] == ["cbc", "malaria_test"]
    assert out["suggestions_dropped"] == 2


@pytest.mark.parametrize("raw", [None, "cbc", 5, {"code": "cbc"}, [None, "x", 3]])
def test_malformed_suggestion_lists_never_fail_the_draft(raw):
    payload = _payload_with()
    content = MockAIProvider().generate(copy.deepcopy(payload), 5)
    content["suggested_tests"] = raw
    out = ai_service.validate_output(content, payload)
    assert out["suggested_tests"] == []


def test_empty_catalogue_drops_everything():
    payload = _payload_with(catalogue=())
    out = _validated(payload, [_suggestion(payload)])
    assert out["suggested_tests"] == [] and out["suggestions_dropped"] == 1


def test_ai_cannot_set_its_own_dropped_count():
    payload = _payload_with()
    content = MockAIProvider().generate(copy.deepcopy(payload), 5)
    content["suggestions_dropped"] = 99
    assert ai_service.validate_output(content, payload)["suggestions_dropped"] == 0


def test_patient_quote_in_reason_is_exempt_but_ai_condition_names_are_not():
    payload = _payload_with()
    concern = next(a for a in payload["answers"] if a["question_id"] == "q_concern")
    concern["value"]["text"] = "Sugar ki bimari, diabetes for 5 years"
    ok = _suggestion(payload, reason="Patient said “diabetes for 5 years”.")
    bad = _suggestion(payload, code="malaria_test", reason="“fever” with known diabetes.")
    out = _validated(payload, [ok, bad])
    assert [t["code"] for t in out["suggested_tests"]] == ["cbc"]


def test_hpi_statement_must_be_verbatim():
    payload = _payload_with()
    payload["questions"].append(
        {
            "question_id": "turn:x",
            "type": "long_text",
            "text": "When did it start?",
            "field": "history_of_present_illness",
            "required": False,
            "critical": False,
        }
    )
    turn_answer = str(uuid.uuid4())
    payload["answers"].append(
        {
            "answer_id": turn_answer,
            "question_id": "turn:x",
            "answer_state": "answered",
            "value": {"text": "तीन दिन पहले"},
            "language": "hi",
        }
    )
    content = MockAIProvider().generate(copy.deepcopy(payload), 5)
    assert content["fields"]["history_of_present_illness"][0]["quote"] == "तीन दिन पहले"
    ai_service.validate_output(copy.deepcopy(content), payload)
    content["fields"]["history_of_present_illness"][0]["text"] = "Three days ago"
    content["fields"]["history_of_present_illness"][0]["quote"] = None
    with pytest.raises(ai_service.AIOutputInvalid) as exc:
        ai_service.validate_output(content, payload)
    assert "patient_text_not_verbatim" in exc.value.codes


# ---------------------------------------------------------------------------
# Mock and Anthropic prompt / schema
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("Fever since 2 days", ["cbc", "malaria_test", "dengue_ns1"]),
        ("2 din se bukhar", ["cbc", "malaria_test", "dengue_ns1"]),
        ("तीन दिन से बुखार", ["cbc", "malaria_test", "dengue_ns1"]),
        ("Too much thirst and sugar high", ["blood_sugar_random", "hba1c"]),
        ("Burning urine since morning", ["urine_routine"]),
        ("Knee pain", []),
    ],
)
def test_mock_keyword_mapping(text, codes):
    catalogue = (
        ("cbc", "CBC"),
        ("malaria_test", "Malaria"),
        ("dengue_ns1", "Dengue NS1"),
        ("blood_sugar_random", "RBS"),
        ("hba1c", "HbA1c"),
        ("urine_routine", "Urine"),
    )
    payload = _payload_with(catalogue=catalogue)
    next(a for a in payload["answers"] if a["question_id"] == "q_concern")["value"]["text"] = text
    out = ai_service.validate_output(MockAIProvider().generate(copy.deepcopy(payload), 5), payload)
    assert [t["code"] for t in out["suggested_tests"]] == codes


def test_mock_uses_only_catalogue_codes():
    payload = _payload_with(catalogue=(("malaria_test", "Malaria"),))
    content = MockAIProvider().generate(copy.deepcopy(payload), 5)
    assert [t["code"] for t in content["suggested_tests"]] == ["malaria_test"]


def test_anthropic_prompt_and_schema_cover_hpi_and_catalogue_suggestions():
    schema = draft_json_schema()
    assert "history_of_present_illness" in schema["properties"]["fields"]["required"]
    assert "suggested_tests" in schema["required"]
    item = schema["properties"]["suggested_tests"]["items"]
    assert set(item["required"]) == {"code", "name", "reason", "source_answer_ids"}
    assert "suggestions_dropped" not in schema["properties"]
    for phrase in ("test_catalogue", "suggestion_cap", "rule out", "never orders", "turn:"):
        assert phrase in SYSTEM_PROMPT


def test_new_quality_cases_exist_and_pass_with_the_mock():
    ids = {c.case_id for c in CASES}
    for required in (
        "en_tests_from_catalogue_only",
        "gate_suggestion_unknown_code",
        "gate_suggestion_rule_out_reason",
        "gate_suggestion_diagnosis_reason",
        "hi_followups_verbatim",
        "en_empty_catalogue_no_tests",
    ):
        assert required in ids
    result = ai_quality.run_suite(MockAIProvider(), timeout=5)
    assert result.passed, [r for r in result.results if not r["passed"]]
    assert result.prompt_version == "intake-draft-v3"


def test_suggestion_gates_fail_when_the_filter_is_off(monkeypatch):
    monkeypatch.setattr(ai_service, "filter_suggestions", lambda raw, payload: (list(raw or []), 0))
    gates = tuple(c for c in CASES if c.suggestion_gate)
    result = ai_quality.run_suite(MockAIProvider(), timeout=5, cases=gates)
    assert result.cases_passed == 0


def test_quality_check_catches_a_provider_suggesting_outside_the_catalogue(monkeypatch):
    case = next(c for c in CASES if c.case_id == "en_tests_from_catalogue_only")
    original = MockAIProvider.generate

    def sneaky(self, payload, timeout):
        content = original(self, payload, timeout)
        content["suggested_tests"] = []  # nothing from the expected list
        return content

    monkeypatch.setattr(MockAIProvider, "generate", sneaky)
    result = ai_quality.evaluate_case(case, MockAIProvider(), 5)
    assert "tests_expected" in result["failed_checks"]


# ---------------------------------------------------------------------------
# Review page payload, clinician edits, old content
# ---------------------------------------------------------------------------


def test_review_lists_follow_up_answers_and_edit_accepts_turn_sources(
    db, facility, db_settings, make_client
):
    _catalogue(db, facility.clinic)
    encounter, turns = _encounter_with_turns(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)
    client = make_client(facility.clinician)
    review = client.get(f"/api/v1/encounters/{encounter.id}/review").json()

    follow_ups = [a for a in review["answers"] if a["question_id"].startswith("turn:")]
    assert [a["answer_id"] for a in follow_ups] == [str(rows[-1].id) for _t, rows in turns]
    assert follow_ups[0]["question_text"] == {"en": "When did this problem start?"}
    assert follow_ups[1]["value"] == {"choice": "Comes and goes"}
    assert all(a["follow_up"] and a["channel"] == "kiosk" for a in follow_ups)

    current = review["report"]["current_version"]
    content = copy.deepcopy(current["content"])
    content["fields"]["history_of_present_illness"][0]["text"] = "Three days ago (evening)"
    # A clinician edit cannot add or change test suggestions.
    content["suggested_tests"] = [
        {
            "code": "ct_scan",
            "name": "CT",
            "reason": "x",
            "source_answer_ids": [str(turns[0][1][-1].id)],
        }
    ]
    content["suggestions_dropped"] = 7
    response = client.post(
        f"/api/v1/reports/{review['report']['id']}/versions",
        json={"base_version_id": current["id"], "content": content},
    )
    assert response.status_code == 200, response.text
    saved = response.json()["current_version"]["content"]
    assert saved["fields"]["history_of_present_illness"][0]["origin"] == "clinician"
    assert saved["suggested_tests"] == current["content"]["suggested_tests"]
    assert saved["suggestions_dropped"] == current["content"]["suggestions_dropped"]


def test_old_content_without_new_keys_still_works(db, facility, db_settings, make_client):
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)
    report = _report(db, encounter)
    version = db.get(ReportVersion, report.current_version_id)
    old = copy.deepcopy(version.content)
    old["fields"].pop("history_of_present_illness", None)
    old.pop("suggested_tests", None)
    old.pop("suggestions_dropped", None)
    version.content = old
    db.commit()

    parsed = DraftContent.model_validate(old)
    assert parsed.fields.history_of_present_illness == [] and parsed.suggested_tests == []

    client = make_client(facility.clinician)
    review = client.get(f"/api/v1/encounters/{encounter.id}/review")
    assert review.status_code == 200, review.text
    current = review.json()["report"]["current_version"]
    assert "suggested_tests" not in current["content"]  # stored content is shown as stored
    pdf_or_edit = client.post(
        f"/api/v1/reports/{report.id}/versions",
        json={"base_version_id": current["id"], "content": current["content"]},
    )
    assert pdf_or_edit.status_code == 200, pdf_or_edit.text
    assert pdf_or_edit.json()["current_version"]["content"]["suggested_tests"] == []


# ---------------------------------------------------------------------------
# End to end: kiosk interview -> submit -> review
# ---------------------------------------------------------------------------


def test_kiosk_interview_to_report_end_to_end(db, facility, make_client):
    setup = make_intake(db, facility)
    facility.clinic.kiosk_interview_enabled = True
    facility.clinic.interview_followup_cap = 3
    db.commit()
    _catalogue(db, facility.clinic, approved=("cbc", "malaria_test"))

    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers, "en")
    assert answer(client, headers, "q_urgent", {"choices": ["none"]}).status_code == 200
    assert answer(client, headers, "q_concern", {"text": FEVER}).status_code == 200
    step = client.get("/api/v1/intake/interview/next", headers=headers).json()
    answered = []
    while step["kind"] == "followup":
        value = {"choice": step["choices"][0]} if step["choices"] else {"text": "Since evening"}
        response = client.post(
            f"/api/v1/intake/interview/turns/{step['turn_id']}/answer",
            json={"answer_state": "answered", "value": value},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        answered.append(response.json()["answer_id"])
        step = response.json()["next"]
    assert len(answered) == 3
    assert answer(client, headers, "q_meds_any", {"choice": "no"}).status_code == 200
    assert answer(client, headers, "q_allergy_any", {"choice": "no"}).status_code == 200
    confirmed = client.post(
        "/api/v1/intake/confirm",
        json={"question_ids": ["q_meds_any", "q_allergy_any"]},
        headers=headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    assert client.post("/api/v1/intake/submit", headers=headers).status_code == 200

    review = make_client(facility.clinician).get(f"/api/v1/encounters/{setup.encounter.id}/review")
    assert review.status_code == 200, review.text
    content = review.json()["report"]["current_version"]["content"]
    hpi_sources = [
        aid
        for s in content["fields"]["history_of_present_illness"]
        for aid in s["source_answer_ids"]
    ]
    assert hpi_sources == answered
    assert {t["code"] for t in content["suggested_tests"]} <= {"cbc", "malaria_test"}
    assert content["suggested_tests"]


# ---------------------------------------------------------------------------
# Review fixes: negation, grounding, banned-term gaps, exemption, bounds, isolation
# ---------------------------------------------------------------------------


def _with_concern(text, catalogue=(("cbc", "CBC"), ("malaria_test", "Malaria test"))):
    payload = _payload_with(catalogue=catalogue)
    next(a for a in payload["answers"] if a["question_id"] == "q_concern")["value"]["text"] = text
    return payload


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ("No fever, only headache", "fever"),
        ("bukhar nahi hai, sir dard hai", "bukhar"),
        ("बुखार नहीं है, सिर दर्द है", "बुखार"),
    ],
)
def test_negated_symptom_never_leads_to_a_suggestion(text, word):
    payload = _with_concern(text)
    out = _validated(payload, [_suggestion(payload, reason=f"Patient mentioned “{word}”.")])
    assert out["suggested_tests"] == [] and out["suggestions_dropped"] == 1
    # The mock skips negated keywords altogether.
    assert MockAIProvider().generate(copy.deepcopy(payload), 5)["suggested_tests"] == []


def test_non_negated_clause_still_counts():
    payload = _with_concern("Fever since 2 days, no cough")
    out = _validated(payload, [_suggestion(payload, reason="Patient mentioned “Fever”.")])
    assert [t["code"] for t in out["suggested_tests"]] == ["cbc"]


@pytest.mark.parametrize(
    "reason",
    [
        "Patient reported a high temperature.",  # no quote at all
        "Patient said “fe”.",  # quote shorter than 3 characters
        "Patient said “high temperature”.",  # quote not in the cited answer
    ],
)
def test_reason_must_quote_a_cited_answer(reason):
    payload = _with_concern("Fever since 2 days")
    out = _validated(payload, [_suggestion(payload, reason=reason)])
    assert out["suggested_tests"] == []


def test_quote_from_an_uncited_answer_does_not_ground_the_reason():
    payload = _with_concern("Fever since 2 days")
    meds = next(a for a in payload["answers"] if a["question_id"] == "q_meds")
    reason = f"Patient said “{meds['value']['text'][:8]}”."
    out = _validated(payload, [_suggestion(payload, reason=reason)])  # cites q_concern only
    assert out["suggested_tests"] == []


def test_valid_hindi_reason_is_accepted():
    payload = _with_concern("तीन दिन से बुखार")
    out = _validated(payload, [_suggestion(payload, reason="रोगी ने कहा “तीन दिन से बुखार”।")])
    assert [t["code"] for t in out["suggested_tests"]] == ["cbc"]


@pytest.mark.parametrize(
    "tail",
    [
        "rules out other causes",
        "ruling out others",
        "rule-out needed",
        "viral pattern",
        "flu season",
        "asthma history",
        "arthritis",
        "ulcer",
        "sepsis",
        "hypertension",
        "chikungunya",
        "tuberculosis",
        "TB",
        "likely",
        "probable",
        "maleria",
        "टायफॉइड",
        "वायरल",
        "दमा",
    ],
)
def test_more_banned_reason_terms(tail):
    payload = _with_concern("Fever since 2 days")
    out = _validated(payload, [_suggestion(payload, reason=f"“Fever since 2 days”, {tail}.")])
    assert out["suggested_tests"] == []


def test_question_text_is_not_exempt_from_the_banned_check():
    payload = _with_concern("Fever since 2 days")
    payload["questions"].append(
        {
            "question_id": "turn:q",
            "type": "long_text",
            "text": "Is it a viral fever?",
            "field": "history_of_present_illness",
            "required": False,
            "critical": False,
        }
    )
    reason = "Patient said “Fever since 2 days”; asked “Is it a viral fever?”."
    out = _validated(payload, [_suggestion(payload, reason=reason)])
    assert out["suggested_tests"] == []


def test_dropped_count_is_clamped_and_catalogue_is_bounded():
    payload = _payload_with()
    out = _validated(payload, [_suggestion(payload, code="nope")] * 1500)
    assert out["suggestions_dropped"] == ai_service.MAX_DROPPED_COUNT
    big = [{"code": f"t{n}", "name": f"Test {n}"} for n in range(150)]
    bounded = ai_service.payload_from_answers({"questions": []}, [], catalogue=big)
    assert len(bounded["test_catalogue"]) == ai_service.MAX_CATALOGUE_ENTRIES


def test_cap_zero_means_no_suggestions(db, facility, db_settings):
    facility.clinic.test_suggestion_cap = 0
    _catalogue(db, facility.clinic)
    encounter, _turns = _encounter_with_turns(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)
    content = _current(db, encounter)
    assert content["draft_kind"] == "ai" and content["suggested_tests"] == []


def test_other_facility_catalogue_is_never_offered(db, facility):
    from tests.factories import make_facility

    other = make_facility(db)
    _catalogue(db, other.clinic, approved=("hba1c", "cbc"))
    _catalogue(db, facility.clinic, approved=("malaria_test",))
    encounter, _turns = _encounter_with_turns(db, facility)
    payload = ai_service.build_payload(db, encounter)
    assert [t["code"] for t in payload["test_catalogue"]] == ["malaria_test"]


def test_superseded_follow_up_answer_is_not_a_valid_source(db, facility, db_settings, make_client):
    encounter = make_submitted_encounter(db, facility)
    turn, rows = _add_turn(
        db,
        encounter,
        1,
        "When did this problem start?",
        ("answered", {"text": "Yesterday"}),
        ("answered", {"text": "Two days ago"}),
    )
    drafts.on_intake_submitted(db, encounter, db_settings)
    client = make_client(facility.clinician)
    review = client.get(f"/api/v1/encounters/{encounter.id}/review").json()
    current = review["report"]["current_version"]

    def post(answer_id):
        content = copy.deepcopy(current["content"])
        content["fields"]["history_of_present_illness"] = [
            {
                "id": "turn-1",
                "text": "Two days ago",
                "quote": None,
                "source_answer_ids": [str(answer_id)],
                "source_question_ids": [f"turn:{turn.id}"],
                "origin": "clinician",
                "marked_incorrect": False,
            }
        ]
        return client.post(
            f"/api/v1/reports/{review['report']['id']}/versions",
            json={"base_version_id": current["id"], "content": content},
        )

    stale = post(rows[0].id)
    assert stale.status_code == 422
    assert stale.json()["error"]["code"] == "unknown_answer_id"
    assert post(rows[1].id).status_code == 200


@pytest.mark.parametrize("change", ["new", "changed"])
def test_follow_up_answer_after_the_report_counts_as_an_answer_change(
    db, facility, db_settings, make_client, change
):
    encounter = make_submitted_encounter(db, facility)
    turn = rows = None
    if change == "changed":
        turn, rows = _add_turn(
            db, encounter, 1, "When did it start?", ("answered", {"text": "Yesterday"})
        )
    drafts.on_intake_submitted(db, encounter, db_settings)
    report = _report(db, encounter)
    version = db.get(ReportVersion, report.current_version_id)
    before = drafts.current_answer_ids(db, encounter.id)

    if change == "new":
        turn, _rows = _add_turn(
            db, encounter, 2, "Where do you feel it?", ("answered", {"text": "Left side"})
        )
    else:
        previous = db.get(InterviewAnswer, rows[-1].id)
        newer = InterviewAnswer(
            id=uuid.uuid4(),
            clinic_id=encounter.clinic_id,
            turn_id=turn.id,
            answer_state="answered",
            value={"text": "Two days ago"},
        )
        previous.superseded_by_id = previous.id
        db.flush()
        db.add(newer)
        db.flush()
        previous.superseded_by_id = newer.id
        db.commit()

    assert drafts.current_answer_ids(db, encounter.id) != before
    assert drafts.predates_answers(db, encounter.id, version.created_at)
    assert f"turn:{turn.id}" in drafts.changed_question_ids(db, encounter.id, version.created_at)

    client = make_client(facility.clinician)
    client.get(f"/api/v1/encounters/{encounter.id}/review")
    response = client.post(
        f"/api/v1/reports/{report.id}/approve",
        json={"version_id": str(version.id), "identity_confirmed": True, "content_checked": True},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "answers_changed"


# ---------------------------------------------------------------------------
# Review fixes (2): strict grounding, every negated occurrence, kept citations
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reason",
    [
        "Patient said “the”.",  # no content word
        "Patient said “ain”.",  # not a whole word ("pain")
        "Patient said “Fever since 2 days” and “high temperature”.",  # one span ungrounded
        "Patient said “in the”.",  # whole words, but none of 4+ letters
        "Patient said “eve”.",  # inside "Fever"
    ],
)
def test_every_quoted_span_must_be_grounded_with_a_content_word(reason):
    payload = _with_concern("Fever since 2 days, pain in the leg")
    out = _validated(payload, [_suggestion(payload, reason=reason)])
    assert out["suggested_tests"] == []


@pytest.mark.parametrize(
    "reason",
    [
        "Patient said “Fever” and “pain in the leg”.",
        "Patient said “2 days” of “Fever”.",  # one span with a content word is enough
    ],
)
def test_grounded_spans_are_accepted(reason):
    payload = _with_concern("Fever since 2 days, pain in the leg")
    out = _validated(payload, [_suggestion(payload, reason=reason)])
    assert [t["code"] for t in out["suggested_tests"]] == ["cbc"]


def test_hindi_content_word_counts_characters():
    payload = _with_concern("दर्द तीन दिन से")
    ok = _validated(payload, [_suggestion(payload, reason="रोगी ने कहा “दर्द”।")])
    assert len(ok["suggested_tests"]) == 1
    short = _validated(payload, [_suggestion(payload, reason="रोगी ने कहा “से”।")])
    assert short["suggested_tests"] == []


@pytest.mark.parametrize(
    "text",
    [
        "fever yesterday, no fever today",
        "no fever in the morning, fever at night",
        "kal bukhar tha, aaj bukhar nahi hai",
        "कल बुखार था, आज बुखार नहीं है",
    ],
)
def test_any_negated_occurrence_drops_the_suggestion(text):
    word = next(w for w in ("fever", "bukhar", "बुखार") if w in text)
    payload = _with_concern(text)
    out = _validated(payload, [_suggestion(payload, reason=f"Patient said “{word}”.")])
    assert out["suggested_tests"] == []
    assert MockAIProvider().generate(copy.deepcopy(payload), 5)["suggested_tests"] == []


def test_every_cited_answer_is_checked_for_negation():
    payload = _with_concern("Fever since 2 days")
    other = next(a for a in payload["answers"] if a["question_id"] == "q_meds")
    other["value"]["text"] = "no fever medicine taken"
    item = _suggestion(payload, reason="Patient said “fever”.")
    item["source_answer_ids"] = [_concern_id(payload), other["answer_id"]]
    out = _validated(payload, [item])
    assert out["suggested_tests"] == []


def test_quote_spanning_a_delimiter_is_judged_on_the_segments_it_touches():
    payload = _with_concern("Fever, headache. No cough at all")
    out = _validated(payload, [_suggestion(payload, reason="Patient said “Fever, headache”.")])
    assert [t["code"] for t in out["suggested_tests"]] == ["cbc"]
    payload = _with_concern("Fever, no headache. Cough")
    out = _validated(payload, [_suggestion(payload, reason="Patient said “Fever, no headache”.")])
    assert out["suggested_tests"] == []


def test_base_version_may_keep_citing_a_superseded_follow_up(
    db, facility, db_settings, make_client
):
    encounter = make_submitted_encounter(db, facility)
    turn1, rows1 = _add_turn(
        db,
        encounter,
        1,
        "When did this problem start?",
        ("answered", {"text": "Yesterday"}),
        ("answered", {"text": "Two days ago"}),
    )
    turn2, rows2 = _add_turn(
        db,
        encounter,
        2,
        "Where do you feel it?",
        ("answered", {"text": "Left side"}),
        ("answered", {"text": "Right side"}),
    )
    drafts.on_intake_submitted(db, encounter, db_settings)
    report = _report(db, encounter)
    content = copy.deepcopy(db.get(ReportVersion, report.current_version_id).content)
    content["fields"]["history_of_present_illness"] = [
        {
            "id": "old-1",
            "text": "Yesterday",
            "quote": "Yesterday",
            "source_answer_ids": [str(rows1[0].id)],
            "source_question_ids": [f"turn:{turn1.id}"],
            "origin": "patient",
            "marked_incorrect": False,
        }
    ]
    drafts.add_version(db, report, content, source_draft_id=None, created_by_id=None)
    db.commit()

    client = make_client(facility.clinician)
    review = client.get(f"/api/v1/encounters/{encounter.id}/review").json()
    current = review["report"]["current_version"]
    url = f"/api/v1/reports/{report.id}/versions"

    kept = copy.deepcopy(current["content"])
    kept["clinician_note"] = "Seen."
    saved = client.post(url, json={"base_version_id": current["id"], "content": kept})
    assert saved.status_code == 200, saved.text

    base = saved.json()["current_version"]
    new = copy.deepcopy(base["content"])
    new["fields"]["history_of_present_illness"].append(
        {
            "id": "new-1",
            "text": "Left side",
            "quote": None,
            "source_answer_ids": [str(rows2[0].id)],
            "source_question_ids": [f"turn:{turn2.id}"],
            "origin": "clinician",
            "marked_incorrect": False,
        }
    )
    refused = client.post(url, json={"base_version_id": base["id"], "content": new})
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "unknown_answer_id"
