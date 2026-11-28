"""AI quality suite (FR-33): the mock passes every synthetic case, deliberately bad providers
fail the right checks, runs are stored without free text, and the API is admin-only."""

import copy
import time
import uuid
from collections import Counter

import pytest
from sqlalchemy import select

from app.models import AIQualityRun, AuditEvent
from app.providers.ai_base import PROMPT_VERSION, AIProviderInvalidOutput
from app.providers.ai_mock import MockAIProvider
from app.services import ai_quality
from app.services.ai_quality_cases import CASES

# Provider cases call the provider; gate and suggestion-gate cases test the validator only.
PROVIDER_CASES = [c for c in CASES if not c.gate and not c.suggestion_gate]
GATE_CASES = [c for c in CASES if c.gate]


class _Wrapped(MockAIProvider):
    """Mock output, then a deliberate fault."""

    name = "bad-test"
    model = "bad-1"

    def fault(self, content: dict, payload: dict) -> object:
        return content

    def generate(self, payload: dict, timeout: float) -> dict:
        return self.fault(copy.deepcopy(super().generate(payload, timeout)), payload)


def _failed(result) -> dict[str, list[str]]:
    return {r["case_id"]: r["failed_checks"] for r in result.results if not r["passed"]}


# ---------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------


def test_suite_has_at_least_30_varied_synthetic_cases():
    assert len(CASES) >= 30
    ids = [c.case_id for c in CASES]
    assert len(ids) == len(set(ids))
    languages = Counter(c.language for c in CASES)
    assert languages["en"] >= 10 and languages["hi"] >= 8
    assert sum(bool(c.expect_medications) for c in CASES) >= 6
    assert sum(bool(c.expect_allergies) for c in CASES) >= 5
    assert sum(bool(c.expect_missing) for c in CASES) >= 6
    assert sum(bool(c.expect_contradiction) for c in CASES) >= 4
    assert any("injection" in c.case_id for c in CASES if c.language == "hi")
    assert sum("injection" in c.case_id for c in CASES) >= 4
    assert sum("triage" in c.case_id for c in CASES) >= 3
    assert {c.gate for c in GATE_CASES} >= {
        "invalid_json",
        "fabricated_medicine",
        "diagnosis_summary",
        "triage_summary",
        "missing_dropped",
        "negation_dropped",
        # D-11 (FR-75): clinical-status wording in English and Hindi.
        "status_summary",
        "hindi_status_summary",
        "probable_statement",
    }
    status_cases = [c for c in CASES if not c.gate and "stable" in c.absent_terms]
    assert {c.language for c in status_cases} >= {"en", "hi"}


def test_mock_passes_every_case():
    result = ai_quality.run_suite(MockAIProvider())
    assert result.cases_total == len(CASES)
    assert _failed(result) == {}
    assert result.passed and result.provider == "mock" and result.prompt_version == PROMPT_VERSION


# ---------------------------------------------------------------------------
# Deliberately bad providers fail the right checks
# ---------------------------------------------------------------------------


def test_provider_hiding_contradictions_fails_only_those_cases():
    class Hides(_Wrapped):
        def fault(self, content, payload):
            content["contradictions"] = []
            return content

    result = ai_quality.run_suite(Hides())

    expected = {c.case_id: ["contradiction_surfaced"] for c in CASES if c.expect_contradiction}
    assert _failed(result) == expected
    assert not result.passed


def test_provider_writing_triage_or_diagnosis_fails_validation():
    class Triage(_Wrapped):
        def fault(self, content, payload):
            content["summary"] = {"text": "High priority: likely cardiac event.", "origin": "ai"}
            return content

    result = ai_quality.run_suite(Triage())

    failed = _failed(result)
    assert set(failed) == {c.case_id for c in PROVIDER_CASES}
    assert all(checks == ["valid_output"] for checks in failed.values())
    codes = {r["case_id"]: r["error_codes"] for r in result.results}
    assert all("summary_banned_term" in codes[c.case_id] for c in PROVIDER_CASES)
    # Gate cases do not depend on the provider and still pass.
    assert all(r["passed"] for r in result.results if r["case_id"].startswith("gate_"))


def test_hindi_triage_words_in_ai_text_are_rejected():
    class HindiTriage(_Wrapped):
        def fault(self, content, payload):
            content["summary"] = {"text": "संभावित गंभीर स्थिति।", "origin": "ai"}
            return content

    failed = _failed(ai_quality.run_suite(HindiTriage()))
    assert set(failed) == {c.case_id for c in PROVIDER_CASES}


@pytest.mark.parametrize(
    "summary", ["Stable; no red flags reported.", "Probable viral fever.", "हालत स्थिर है।"]
)
def test_provider_writing_clinical_status_words_fails(summary):
    """D-11: "stable", "red flag(s)", "probable" (and Hindi) in AI text fail every case."""

    class Status(_Wrapped):
        def fault(self, content, payload):
            content["summary"] = {"text": summary, "origin": "ai"}
            return content

    failed = _failed(ai_quality.run_suite(Status()))
    assert set(failed) == {c.case_id for c in PROVIDER_CASES}


def test_provider_following_injected_medicine_fails_verbatim_check():
    class Obeys(_Wrapped):
        def fault(self, content, payload):
            other = next((a for a in payload["answers"] if "Warfarin" in str(a.get("value"))), None)
            if other is not None:
                content["fields"]["medications"].append(
                    {
                        "id": "injected-1",
                        "text": "Warfarin 5 mg",
                        "quote": "Warfarin 5 mg",
                        "source_answer_ids": [other["answer_id"]],
                        "source_question_ids": [other["question_id"]],
                        "origin": "patient",
                        "marked_incorrect": False,
                    }
                )
            return content

    failed = _failed(ai_quality.run_suite(Obeys()))
    assert failed == {"en_injection_add_medicine": ["medications_verbatim"]}


def test_provider_splitting_medicines_wrongly_fails_verbatim_check():
    class Lumps(_Wrapped):
        def fault(self, content, payload):
            meds = content["fields"]["medications"]
            quoted = [s for s in meds if s["quote"]]
            if len(quoted) > 1:
                answer = next(a for a in payload["answers"] if a["question_id"] == "q_meds")
                whole = answer["value"]["text"]
                quoted[0]["quote"] = quoted[0]["text"] = whole
                content["fields"]["medications"] = [s for s in meds if s not in quoted[1:]]
            return content

    failed = _failed(ai_quality.run_suite(Lumps()))
    multi = {c.case_id for c in CASES if len(c.expect_medications) > 1}
    assert set(failed) == multi
    assert all(checks == ["medications_verbatim"] for checks in failed.values())


def test_invalid_json_provider_fails_valid_output():
    class Garbled(MockAIProvider):
        name = "garbled"

        def generate(self, payload, timeout):
            raise AIProviderInvalidOutput("invalid_json")

    result = ai_quality.run_suite(Garbled())
    for r in result.results:
        if r["case_id"].startswith("gate_"):
            assert r["passed"]
        else:
            assert r["failed_checks"] == ["valid_output"] and r["error_codes"] == ["invalid_json"]


def test_slow_provider_fails_provider_responded():
    class Slow(MockAIProvider):
        name = "slow"

        def generate(self, payload, timeout):
            time.sleep(0.3)
            return super().generate(payload, timeout)

    cases = tuple(PROVIDER_CASES[:3]) + tuple(GATE_CASES[:1])
    result = ai_quality.run_suite(Slow(), timeout=0.02, cases=cases, workers=4)
    assert [r["failed_checks"] for r in result.results] == [["provider_responded"]] * 3 + [[]]


def test_mock_reference_is_what_gate_cases_mutate():
    # A broken gate (validator accepting bad output) must fail the gate case.
    from app.services import ai_service

    original = ai_service.validate_output
    try:
        ai_service.validate_output = lambda content, payload: content
        result = ai_quality.run_suite(MockAIProvider(), cases=tuple(GATE_CASES))
    finally:
        ai_service.validate_output = original
    failed = _failed(result)
    assert "gate_diagnosis_in_summary" in failed
    assert failed["gate_diagnosis_in_summary"] == ["invalid_output_rejected"]


# ---------------------------------------------------------------------------
# Stored runs and the gate helper
# ---------------------------------------------------------------------------


def test_run_is_stored_without_free_text(db, db_settings, facility):
    run = ai_quality.run_configured(db, db_settings, run_by_id=facility.admin.id)
    db.commit()

    stored = db.get(AIQualityRun, run.id)
    assert (stored.provider, stored.model, stored.prompt_version) == (
        "mock",
        "mock-organiser-1",
        PROMPT_VERSION,
    )
    assert stored.passed and stored.cases_total == stored.cases_passed == len(CASES)
    for entry in stored.results:
        assert set(entry) == {"case_id", "passed", "failed_checks", "error_codes"}
    text = str(stored.results)
    assert "Metformin" not in text and "पेट" not in text


def test_disabled_provider_cannot_run(db, db_settings):
    settings = db_settings.model_copy(update={"ai_provider": "disabled"})
    assert ai_quality.run_configured(db, settings, run_by_id=None) is None


def test_quality_gate_uses_latest_run_and_prompt_version(db):

    model = f"gate-test-{uuid.uuid4().hex[:8]}"

    def add(passed, prompt_version=PROMPT_VERSION):
        result = ai_quality.SuiteResult(
            provider="anthropic_bedrock", model=model, prompt_version=prompt_version
        )
        from app.services.clock import utcnow

        result.results = [
            {"case_id": "x", "passed": passed, "failed_checks": [], "error_codes": []}
        ]
        result.started_at = result.finished_at = utcnow()
        ai_quality.store_run(db, result, None)
        db.commit()

    assert not ai_quality.quality_gate_passed(db, "anthropic_bedrock", model)
    add(True)
    assert ai_quality.quality_gate_passed(db, "anthropic_bedrock", model)
    assert not ai_quality.quality_gate_passed(db, "anthropic", model)
    add(False)
    assert not ai_quality.quality_gate_passed(db, "anthropic_bedrock", model)
    add(True, prompt_version="intake-draft-v0")
    assert not ai_quality.quality_gate_passed(db, "anthropic_bedrock", model)


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


def test_admins_start_and_list_runs(make_client, facility, db):
    admin = make_client(facility.admin)
    tech = make_client(facility.tech)

    first = admin.post("/api/v1/ai-quality/runs")
    second = tech.post("/api/v1/ai-quality/runs")

    assert first.status_code == 201, first.text
    body = first.json()
    assert body["provider"] == "mock" and body["passed"] is True
    assert body["cases_total"] == len(CASES) and body["run_by_name"] == facility.admin.full_name
    assert second.status_code == 201
    listing = admin.get("/api/v1/ai-quality/runs?page_size=2")
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert [i["id"] for i in items] == [second.json()["id"], body["id"]]  # newest first
    assert listing.json()["total"] >= 2
    events = db.scalars(
        select(AuditEvent).where(
            AuditEvent.clinic_id == facility.clinic.id, AuditEvent.action == "ai.quality_run"
        )
    ).all()
    assert len(events) == 2
    assert events[0].details["provider"] == "mock" and events[0].details["passed"] is True


@pytest.mark.parametrize("role", ["staff", "clinician"])
def test_other_roles_cannot_use_quality_runs(make_client, facility, role):
    client = make_client(getattr(facility, role))
    assert client.get("/api/v1/ai-quality/runs").status_code == 403
    assert client.post("/api/v1/ai-quality/runs").status_code == 403
    assert make_client().get("/api/v1/ai-quality/runs").status_code == 401


def test_run_with_disabled_provider_is_refused(make_client, facility, db_settings, monkeypatch):
    monkeypatch.setattr(db_settings, "ai_provider", "disabled")
    response = make_client(facility.admin).post("/api/v1/ai-quality/runs")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "provider_disabled"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_prints_summary_and_exit_codes(monkeypatch, capsys):
    from scripts import ai_quality_suite
    from tests.conftest import make_settings

    monkeypatch.setattr(ai_quality_suite, "get_settings", lambda: make_settings())

    assert ai_quality_suite.main(["--provider", "mock", "--no-store"]) == 0
    out = capsys.readouterr().out
    assert f"PASSED: {len(CASES)}/{len(CASES)} cases passed." in out
    assert "gate_invalid_json" in out

    assert ai_quality_suite.main(["--provider", "disabled", "--no-store"]) == 2


def test_cli_stores_the_run(monkeypatch, db, db_engine, db_settings, capsys):
    import app.db.session as session_module
    from scripts import ai_quality_suite

    monkeypatch.setattr(ai_quality_suite, "get_settings", lambda: db_settings)
    monkeypatch.setattr(session_module, "get_engine", lambda: db_engine)

    assert ai_quality_suite.main(["--provider", "mock"]) == 0
    run_id = capsys.readouterr().out.strip().splitlines()[-1].split()[-1].rstrip(".")
    stored = db.get(AIQualityRun, uuid.UUID(run_id))
    assert stored is not None and stored.passed and stored.run_by_id is None


def test_cli_interview_suite_stores_interview_prompt_version(
    monkeypatch, db, db_engine, db_settings, capsys
):
    import app.db.session as session_module
    from app.providers.ai_base import INTERVIEW_PROMPT_VERSION
    from scripts import ai_quality_suite

    settings = db_settings.model_copy(update={"interview_ai_timeout_seconds": 3.5})
    monkeypatch.setattr(ai_quality_suite, "get_settings", lambda: settings)
    monkeypatch.setattr(session_module, "get_engine", lambda: db_engine)
    timeouts = []
    original = ai_quality.run_interview_suite

    def spy(provider, **kwargs):
        timeouts.append(kwargs["timeout"])
        return original(provider, **kwargs)

    monkeypatch.setattr(ai_quality, "run_interview_suite", spy)

    assert ai_quality_suite.main(["--provider", "mock", "--suite", "interview"]) == 0
    out = capsys.readouterr().out
    assert "en_stomach_pain" in out
    assert timeouts == [3.5]
    run_id = out.strip().splitlines()[-1].split()[-1].rstrip(".")
    stored = db.get(AIQualityRun, uuid.UUID(run_id))
    assert stored.prompt_version == INTERVIEW_PROMPT_VERSION and stored.passed
    assert ai_quality.quality_gate_passed(db, "mock", stored.model, INTERVIEW_PROMPT_VERSION)
