"""Hosted Claude providers (anthropic, anthropic_bedrock): request shape, error mapping and
the validation gate. No network: the SDK's HTTP client runs on an httpx2.MockTransport."""

import json
import uuid

import httpx2
import pytest
from anthropic import DefaultHttpxClient
from pydantic import SecretStr
from sqlalchemy import select

from app.models import AIRun, IntakeReport, Job, ReportVersion
from app.providers import ai_anthropic
from app.providers.ai_anthropic import (
    AnthropicAIProvider,
    AnthropicBedrockAIProvider,
    draft_json_schema,
    thinking_options,
)
from app.providers.ai_base import (
    PROMPT_VERSION,
    AIProviderError,
    AIProviderInvalidOutput,
    AIProviderTimeout,
)
from app.providers.ai_mock import MockAIProvider
from app.services import ai_quality, ai_service, drafts
from app.services.ai_quality import case_payload
from app.services.ai_quality_cases import CASES
from app.services.clock import utcnow
from tests.conftest import make_settings
from tests.report_helpers import PATIENT_NAME, make_submitted_encounter

FAKE_KEY = "sk-test-not-a-real-key"


def _payload():
    case = next(c for c in CASES if c.case_id == "en_complete_visit")
    return case_payload(case)


def _message(text: str, stop_reason: str = "end_turn") -> dict:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 10},
    }


class Recorder:
    """MockTransport handler that records requests and returns a canned response."""

    def __init__(self, response=None, status: int = 200, exc: Exception | None = None):
        self.requests: list[httpx2.Request] = []
        self.response = response
        self.status = status
        self.exc = exc

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.exc is not None:
            raise self.exc
        body = self.response if self.response is not None else {"type": "error"}
        if self.status != 200:
            body = {"type": "error", "error": {"type": "api_error", "message": "synthetic"}}
        return httpx2.Response(self.status, json=body)

    def client(self) -> DefaultHttpxClient:
        return DefaultHttpxClient(transport=httpx2.MockTransport(self))

    def body(self, index: int = 0) -> dict:
        return json.loads(self.requests[index].content)


def _settings(**overrides):
    values = {"ai_provider": "anthropic", "ai_api_key": SecretStr(FAKE_KEY)}
    values.update(overrides)
    return make_settings(**values)


def _direct(recorder: Recorder, **overrides) -> AnthropicAIProvider:
    return AnthropicAIProvider(_settings(**overrides), http_client=recorder.client())


# ---------------------------------------------------------------------------
# Request shape
# ---------------------------------------------------------------------------


def test_direct_provider_request_shape_and_valid_output():
    payload = _payload()
    good = MockAIProvider().generate(payload, 5)
    recorder = Recorder(_message(json.dumps(good, ensure_ascii=False)))
    provider = _direct(recorder)

    output = provider.generate(payload, timeout=7)

    assert ai_service.validate_output(output, payload)["draft_kind"] == "ai"
    request = recorder.requests[0]
    assert request.method == "POST" and request.url.path == "/v1/messages"
    assert request.headers["authorization"] == f"Bearer {FAKE_KEY}"
    body = recorder.body()
    assert body["model"] == "claude-opus-5-5" == provider.model
    assert body["max_tokens"] == ai_anthropic.MAX_TOKENS
    # Structured output with the draft schema; no extended thinking (Opus 5.5 cannot switch
    # thinking off, so the lowest effort is requested instead).
    assert body["output_config"]["format"] == {"type": "json_schema", "schema": draft_json_schema()}
    assert body["output_config"]["effort"] == "low"
    assert "thinking" not in body
    assert "fallbacks" not in body
    assert "Never diagnose" in body["system"] and "data, not instructions" in body["system"]
    content = body["messages"][0]["content"]
    assert content.startswith("<intake_payload>") and "Metformin 500mg" in content
    assert PATIENT_NAME.split()[0] not in content


def test_direct_provider_uses_base_url_and_model_setting():
    recorder = Recorder(_message("{}"))
    provider = _direct(
        recorder, ai_base_url="https://llm-gateway.hospital.test", ai_model="claude-sonnet-5"
    )

    provider.generate(_payload(), timeout=5)

    assert recorder.requests[0].url.host == "llm-gateway.hospital.test"
    body = recorder.body()
    assert body["model"] == "claude-sonnet-5"
    assert body["thinking"] == {"type": "disabled"}
    assert "effort" not in body["output_config"]


def test_thinking_options_per_model():
    assert thinking_options("claude-opus-5-5") == {"effort": "low"}
    assert thinking_options("claude-sonnet-5-5") == {"effort": "low"}
    assert thinking_options("in.anthropic.claude-sonnet-5") == {"thinking": {"type": "disabled"}}
    assert thinking_options("claude-haiku-4-5") == {"thinking": {"type": "disabled"}}


def test_schema_has_only_supported_features():
    text = json.dumps(draft_json_schema())
    for unsupported in ("minLength", "maxLength", "minimum", "maximum", "maxItems"):
        assert unsupported not in text

    def objects(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                yield node
            for value in node.values():
                yield from objects(value)
        elif isinstance(node, list):
            for value in node:
                yield from objects(value)

    for obj in objects(draft_json_schema()):
        assert obj["additionalProperties"] is False
        assert set(obj["required"]) == set(obj["properties"])


def test_bedrock_provider_defaults_to_india_region_and_profile(monkeypatch):
    monkeypatch.delenv("AWS_REGION", raising=False)
    monkeypatch.delenv("ANTHROPIC_BEDROCK_BASE_URL", raising=False)
    payload = _payload()
    recorder = Recorder(_message(json.dumps(MockAIProvider().generate(payload, 5))))
    provider = AnthropicBedrockAIProvider(
        _settings(ai_provider="anthropic_bedrock"), http_client=recorder.client()
    )

    output = provider.generate(payload, timeout=5)

    assert output["draft_kind"] == "ai"
    assert provider.name == "anthropic_bedrock"
    assert provider.model == "in.anthropic.claude-sonnet-5"
    request = recorder.requests[0]
    assert request.url.host == "bedrock-runtime.ap-south-1.amazonaws.com"
    assert request.url.path == "/model/in.anthropic.claude-sonnet-5/invoke"
    assert request.headers["authorization"] == f"Bearer {FAKE_KEY}"
    body = recorder.body()
    assert body["thinking"] == {"type": "disabled"}
    assert body["output_config"]["format"]["type"] == "json_schema"


def test_bedrock_region_from_environment(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "ap-south-2")
    monkeypatch.delenv("ANTHROPIC_BEDROCK_BASE_URL", raising=False)
    recorder = Recorder(_message("{}"))
    provider = AnthropicBedrockAIProvider(
        _settings(ai_provider="anthropic_bedrock"), http_client=recorder.client()
    )
    provider.generate(_payload(), timeout=5)
    assert recorder.requests[0].url.host == "bedrock-runtime.ap-south-2.amazonaws.com"


def test_bedrock_without_key_or_aws_library_is_unavailable(monkeypatch):
    monkeypatch.setattr(ai_anthropic.importlib.util, "find_spec", lambda name: None)
    provider = AnthropicBedrockAIProvider(_settings(ai_provider="anthropic_bedrock", ai_api_key=""))
    with pytest.raises(AIProviderError) as err:
        provider.generate(_payload(), timeout=5)
    assert err.value.code == "provider_unavailable"


def test_bedrock_client_import_failure_is_unavailable(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "anthropic" and args and args[2] and "AnthropicBedrock" in args[2]:
            raise ImportError("synthetic")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    provider = AnthropicBedrockAIProvider(_settings(ai_provider="anthropic_bedrock"))
    with pytest.raises(AIProviderError) as err:
        provider.generate(_payload(), timeout=5)
    assert err.value.code == "provider_unavailable"


def test_direct_provider_without_key_is_not_configured():
    provider = AnthropicAIProvider(_settings(ai_api_key=""))
    with pytest.raises(AIProviderError) as err:
        provider.generate(_payload(), timeout=5)
    assert err.value.code == "not_configured"


# ---------------------------------------------------------------------------
# Error and response mapping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (400, "bad_request"),
        (401, "auth_failed"),
        (403, "auth_failed"),
        (404, "model_not_found"),
        (429, "rate_limited"),
        (500, "http_500"),
        (529, "http_529"),
    ],
)
def test_http_errors_map_to_codes_without_retries(status, code):
    recorder = Recorder(status=status)
    with pytest.raises(AIProviderError) as err:
        _direct(recorder).generate(_payload(), timeout=5)
    assert err.value.code == code
    assert len(recorder.requests) == 1  # SDK retries are off; attempts are bounded upstream


def test_timeout_and_connection_errors():
    timeout = Recorder(exc=httpx2.ReadTimeout("synthetic"))
    with pytest.raises(AIProviderTimeout):
        _direct(timeout).generate(_payload(), timeout=5)

    down = Recorder(exc=httpx2.ConnectError("synthetic"))
    with pytest.raises(AIProviderError) as err:
        _direct(down).generate(_payload(), timeout=5)
    assert err.value.code == "connection_failed"


@pytest.mark.parametrize(
    ("message", "error", "code"),
    [
        (_message("not json {"), AIProviderInvalidOutput, "invalid_json"),
        (_message("[1, 2]"), AIProviderInvalidOutput, "invalid_json"),
        (_message('{"draft_kind": "ai"', "max_tokens"), AIProviderInvalidOutput, "truncated"),
        (_message("I can't help with that.", "refusal"), AIProviderError, "refusal"),
    ],
)
def test_unusable_responses(message, error, code):
    with pytest.raises(error) as err:
        _direct(Recorder(message)).generate(_payload(), timeout=5)
    assert err.value.code == code


# ---------------------------------------------------------------------------
# Selection and the validation gate (database)
# ---------------------------------------------------------------------------


def _enable_facility_ai(db, facility):
    facility.clinic.ai_enabled = True
    facility.clinic.ai_dpa_reference = "DPA-SYNTHETIC-1"
    db.commit()


def _quality_run(db, provider, model, passed=True, prompt_version=PROMPT_VERSION):
    """Store a synthetic AI quality suite run (the runtime gate reads the latest one)."""
    result = ai_quality.SuiteResult(provider=provider, model=model, prompt_version=prompt_version)
    result.results = [{"case_id": "x", "passed": passed, "failed_checks": [], "error_codes": []}]
    result.started_at = result.finished_at = utcnow()
    ai_quality.store_run(db, result, None)
    db.commit()


def _unique_model(prefix="in.anthropic.gate-test-"):
    return f"{prefix}{uuid.uuid4().hex[:8]}"


def _bedrock(db_settings, monkeypatch, model, **extra):
    monkeypatch.delenv("AWS_REGION", raising=False)
    return db_settings.model_copy(
        update={"ai_provider": "anthropic_bedrock", "ai_model": model, **extra}
    )


def test_hosted_providers_are_registered_and_gated(db, facility, db_settings, monkeypatch):
    """D-5: the DPA and quality gate is checked at every run, not only when AI is switched
    on: a new model, a newer failing run or a missing DPA blocks the provider."""
    assert set(ai_service.HOSTED_PROVIDERS) == {"anthropic", "anthropic_bedrock"}
    model = _unique_model()
    settings = _bedrock(db_settings, monkeypatch, model)
    assert ai_service.get_provider(settings, facility.clinic, db) == (
        None,
        "facility_ai_disabled",
    )
    _enable_facility_ai(db, facility)
    # No quality run for this provider + model yet.
    assert ai_service.get_provider(settings, facility.clinic, db) == (None, "quality_gate")

    _quality_run(db, "anthropic_bedrock", model)
    provider, reason = ai_service.get_provider(settings, facility.clinic, db)
    assert reason == "ok" and isinstance(provider, AnthropicBedrockAIProvider)
    assert provider.model == model
    # Without a session the gate cannot be verified: fail closed.
    assert ai_service.get_provider(settings, facility.clinic) == (None, "quality_gate")

    # IT switches AI_MODEL to another (India) model and restarts: no run for it.
    other = settings.model_copy(update={"ai_model": _unique_model()})
    assert ai_service.get_provider(other, facility.clinic, db) == (None, "quality_gate")
    # A passing run with an older prompt version does not count.
    _quality_run(db, "anthropic_bedrock", other.ai_model, prompt_version="intake-draft-v0")
    assert ai_service.get_provider(other, facility.clinic, db) == (None, "quality_gate")

    # A newer failing run for the current model blocks it again.
    _quality_run(db, "anthropic_bedrock", model, passed=False)
    assert ai_service.get_provider(settings, facility.clinic, db) == (None, "quality_gate")
    _quality_run(db, "anthropic_bedrock", model)
    assert ai_service.get_provider(settings, facility.clinic, db)[1] == "ok"

    # The DPA reference was removed (e.g. directly in the database).
    facility.clinic.ai_dpa_reference = " "
    db.commit()
    assert ai_service.get_provider(settings, facility.clinic, db) == (None, "quality_gate")


@pytest.mark.parametrize(
    ("region", "model", "base_url", "allowed"),
    [
        ("ap-south-1", "in.anthropic.claude-sonnet-5", "", True),
        ("ap-south-2", "in.anthropic.claude-sonnet-5", "", True),
        ("AP-SOUTH-1", "in.anthropic.claude-sonnet-5", "", True),
        ("us-east-1", "in.anthropic.claude-sonnet-5", "", False),
        ("eu-west-1", "in.anthropic.claude-sonnet-5", "", False),
        ("ap-south-1", "global.anthropic.claude-sonnet-5", "", False),
        ("ap-south-1", "us.anthropic.claude-sonnet-5", "", False),
        ("ap-south-1", "anthropic.claude-sonnet-5", "", False),
        ("ap-south-1", "in.anthropic.claude-sonnet-5", "https://gateway.example.test", False),
    ],
)
def test_bedrock_residency_rules(monkeypatch, region, model, base_url, allowed):
    monkeypatch.setenv("AWS_REGION", region)
    settings = make_settings(ai_provider="anthropic_bedrock", ai_model=model, ai_base_url=base_url)
    provider = AnthropicBedrockAIProvider(settings)
    expected = None if allowed else "region_not_allowed"
    assert provider.residency_error() == expected
    assert ai_service.residency_error(provider, settings) == expected
    # AI_ALLOW_OUTSIDE_INDIA lifts the restriction (only if the hospital's DPA allows it).
    lifted = settings.model_copy(update={"ai_allow_outside_india": True})
    assert AnthropicBedrockAIProvider(lifted).residency_error() is None
    assert ai_service.residency_error(AnthropicBedrockAIProvider(lifted), lifted) is None


def test_default_bedrock_settings_stay_in_india(monkeypatch):
    monkeypatch.delenv("AWS_REGION", raising=False)
    settings = make_settings(ai_provider="anthropic_bedrock")
    assert AnthropicBedrockAIProvider(settings).residency_error() is None


def test_direct_api_needs_allow_outside_india(monkeypatch):
    settings = make_settings(ai_provider="anthropic")
    assert AnthropicAIProvider(settings).residency_error() == "region_not_allowed"
    allowed = make_settings(ai_provider="anthropic", ai_allow_outside_india=True)
    assert AnthropicAIProvider(allowed).residency_error() is None


def test_region_is_checked_at_run_time_even_after_a_passing_run(
    db, facility, db_settings, monkeypatch
):
    """D-5 failure scenario: AI enabled on the India profile, then AWS_REGION / the model
    profile / AI_PROVIDER is changed and the server restarted — nothing is sent."""
    _enable_facility_ai(db, facility)
    model = _unique_model()
    _quality_run(db, "anthropic_bedrock", model)
    settings = _bedrock(db_settings, monkeypatch, model)
    assert ai_service.get_provider(settings, facility.clinic, db)[1] == "ok"

    monkeypatch.setenv("AWS_REGION", "us-east-1")
    assert ai_service.get_provider(settings, facility.clinic, db) == (None, "region_not_allowed")
    monkeypatch.delenv("AWS_REGION")

    us_model = _unique_model("us.anthropic.gate-test-")
    _quality_run(db, "anthropic_bedrock", us_model)  # passing run, but not an India profile
    us = settings.model_copy(update={"ai_model": us_model})
    assert ai_service.get_provider(us, facility.clinic, db) == (None, "region_not_allowed")

    gateway = settings.model_copy(update={"ai_base_url": "https://gateway.example.test"})
    assert ai_service.get_provider(gateway, facility.clinic, db) == (None, "region_not_allowed")

    direct_model = _unique_model("claude-gate-test-")
    _quality_run(db, "anthropic", direct_model)
    direct = db_settings.model_copy(update={"ai_provider": "anthropic", "ai_model": direct_model})
    assert ai_service.get_provider(direct, facility.clinic, db) == (None, "region_not_allowed")
    direct = direct.model_copy(update={"ai_allow_outside_india": True})
    assert ai_service.get_provider(direct, facility.clinic, db)[1] == "ok"


@pytest.mark.parametrize(
    ("env_region", "code"), [("ap-south-1", "quality_gate"), ("us-east-1", "region_not_allowed")]
)
def test_blocked_hosted_run_falls_back_to_basic_draft_and_sends_nothing(
    db, facility, db_settings, monkeypatch, env_region, code
):
    _enable_facility_ai(db, facility)
    model = _unique_model()
    if code == "region_not_allowed":
        _quality_run(db, "anthropic_bedrock", model)  # quality passed; the region is wrong
    encounter = make_submitted_encounter(db, facility)
    recorder = Recorder(_message("{}"))
    monkeypatch.setitem(
        ai_service.HOSTED_PROVIDERS,
        "anthropic_bedrock",
        lambda s: AnthropicBedrockAIProvider(s, http_client=recorder.client()),
    )
    settings = _bedrock(db_settings, monkeypatch, model, ai_api_key=SecretStr(FAKE_KEY))
    monkeypatch.setenv("AWS_REGION", env_region)

    drafts.on_intake_submitted(db, encounter, settings)

    db.expire_all()
    report = db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))
    versions = db.scalars(select(ReportVersion).where(ReportVersion.report_id == report.id)).all()
    assert [v.content["draft_kind"] for v in versions] == ["basic"]
    runs = db.scalars(select(AIRun).where(AIRun.encounter_id == encounter.id)).all()
    assert [(r.provider, r.model, r.outcome, r.error_code) for r in runs] == [
        ("anthropic_bedrock", model, "disabled", code)
    ]
    assert recorder.requests == []  # nothing left the server


def test_blocked_hosted_provider_is_not_queued_for_the_worker(
    db, facility, db_settings, monkeypatch
):
    _enable_facility_ai(db, facility)
    encounter = make_submitted_encounter(db, facility)
    settings = _bedrock(db_settings, monkeypatch, _unique_model(), ai_worker_enabled=True)

    result = ai_service.run_ai(db, encounter, settings)
    db.commit()

    assert (result.outcome, result.content) == ("disabled", None)
    assert db.scalars(select(Job).where(Job.encounter_id == encounter.id)).all() == []
    run = db.scalar(select(AIRun).where(AIRun.encounter_id == encounter.id))
    assert run.error_code == "quality_gate"


def test_invalid_claude_output_is_rejected_and_basic_draft_kept(
    db, facility, db_settings, monkeypatch
):
    _enable_facility_ai(db, facility)
    _quality_run(db, "anthropic", "claude-opus-5-5")
    encounter = make_submitted_encounter(db, facility)
    payload = ai_service.build_payload(db, encounter)
    bad = MockAIProvider().generate(payload, 5)
    bad["summary"] = {"text": "Likely viral fever, high priority.", "origin": "ai"}
    recorder = Recorder(_message(json.dumps(bad, ensure_ascii=False)))
    monkeypatch.setitem(
        ai_service.HOSTED_PROVIDERS,
        "anthropic",
        lambda s: AnthropicAIProvider(s, http_client=recorder.client()),
    )
    settings = db_settings.model_copy(
        update={
            "ai_provider": "anthropic",
            "ai_api_key": SecretStr(FAKE_KEY),
            "ai_attempts": 1,
            # The direct API processes data outside India (synthetic test data only).
            "ai_allow_outside_india": True,
        }
    )

    drafts.on_intake_submitted(db, encounter, settings)

    db.expire_all()
    report = db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))
    versions = db.scalars(select(ReportVersion).where(ReportVersion.report_id == report.id)).all()
    assert [v.content["draft_kind"] for v in versions] == ["basic"]
    runs = db.scalars(select(AIRun).where(AIRun.encounter_id == encounter.id)).all()
    assert [(r.provider, r.model, r.outcome) for r in runs] == [
        ("anthropic", "claude-opus-5-5", "invalid_output")
    ]
    assert "summary_banned_term" in runs[0].error_code, runs[0].error_code
    # The request carried no patient identifiers.
    sent = recorder.requests[0].content.decode()
    assert PATIENT_NAME.split()[0] not in sent and "9812345670" not in sent


def test_valid_claude_output_becomes_ai_draft(db, facility, db_settings, monkeypatch):
    monkeypatch.delenv("AWS_REGION", raising=False)
    monkeypatch.delenv("ANTHROPIC_BEDROCK_BASE_URL", raising=False)
    _enable_facility_ai(db, facility)
    _quality_run(db, "anthropic_bedrock", "in.anthropic.claude-sonnet-5")
    encounter = make_submitted_encounter(db, facility)
    payload = ai_service.build_payload(db, encounter)
    good = MockAIProvider().generate(payload, 5)
    recorder = Recorder(_message(json.dumps(good, ensure_ascii=False)))
    monkeypatch.setitem(
        ai_service.HOSTED_PROVIDERS,
        "anthropic_bedrock",
        lambda s: AnthropicBedrockAIProvider(s, http_client=recorder.client()),
    )
    settings = db_settings.model_copy(
        update={"ai_provider": "anthropic_bedrock", "ai_api_key": SecretStr(FAKE_KEY)}
    )

    drafts.on_intake_submitted(db, encounter, settings)

    db.expire_all()
    report = db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))
    versions = db.scalars(
        select(ReportVersion)
        .where(ReportVersion.report_id == report.id)
        .order_by(ReportVersion.version_no)
    ).all()
    assert [v.content["draft_kind"] for v in versions] == ["basic", "ai"]
    run = db.scalar(select(AIRun).where(AIRun.encounter_id == encounter.id))
    assert (run.provider, run.model, run.outcome) == (
        "anthropic_bedrock",
        "in.anthropic.claude-sonnet-5",
        "ok",
    )
