# ruff: noqa: F811
"""Story 7: bounded AI threads, kiosk-interview run-ability feedback, sheet-token purge."""

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from app.core.config import get_settings
from app.models import PrintedSheet
from app.providers.ai_base import AIProviderBusy, AIProviderTimeout
from app.services import ai_quality, ai_service, interview_service, session_cleanup, voice_service
from app.services.ai_service import PROMPT_VERSION
from app.services.clock import utcnow
from app.services.interview_service import INTERVIEW_PROMPT_VERSION
from tests.conftest import make_settings
from tests.test_interview import (  # noqa: F401 - fixture reuse
    _next,
    _patch_interviewer,
    _session,
    _with_complaint,
    setup,
)

# ---------------------------------------------------------------------------
# Bounded provider threads
# ---------------------------------------------------------------------------


PREFIX = "test-pool"


def _pool_threads(prefix=PREFIX):
    return [t for t in threading.enumerate() if t.name.startswith(prefix)]


@pytest.fixture
def small_pool(monkeypatch):
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix=PREFIX)
    monkeypatch.setattr(ai_service, "_pool", pool)
    monkeypatch.setattr(ai_service, "_pool_slots", threading.BoundedSemaphore(2))
    yield pool
    pool.shutdown(wait=False, cancel_futures=True)


def _hang(release):
    def fn(payload, timeout):
        release.wait(5)
        return {}

    return fn


def test_provider_hang_times_out_and_pool_stays_bounded(small_pool):
    release = threading.Event()
    before = len(_pool_threads())
    try:
        for _ in range(2):
            with pytest.raises(AIProviderTimeout) as caught:
                ai_service.run_bounded(_hang(release), {"a": 1}, 0.1)
            assert not isinstance(caught.value, AIProviderBusy)
        # Both workers are now busy with abandoned calls: the next call fails fast as "busy".
        started = time.monotonic()
        with pytest.raises(AIProviderBusy):
            ai_service.run_bounded(lambda p, t: {"ok": True}, {}, 5)
        assert time.monotonic() - started < 1.5
        assert len(_pool_threads()) - before == 2  # the injected pool really ran the calls
    finally:
        release.set()
    # Abandoned calls end: capacity returns.
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        try:
            assert ai_service.run_bounded(lambda p, t: {"ok": True}, {}, 1) == {"ok": True}
            break
        except AIProviderTimeout:
            time.sleep(0.05)
    else:
        pytest.fail("pool did not recover")


def test_many_timeouts_create_no_new_threads(small_pool):
    release = threading.Event()
    before = len(_pool_threads())
    try:
        for _ in range(10):
            with pytest.raises(AIProviderTimeout):
                ai_service.run_bounded(_hang(release), {}, 0.05)
        assert len(_pool_threads()) - before <= 2
    finally:
        release.set()


def test_both_call_paths_run_on_the_shared_pool_with_a_payload_copy(small_pool):
    names = []

    def fn(payload, timeout):
        payload["x"] = 2
        names.append(threading.current_thread().name)
        return {"done": True}

    original = {"x": 1}
    assert interview_service._call_with_timeout(fn, original, 3) == {"done": True}
    assert original == {"x": 1}

    class P:
        def generate(self, payload, timeout):
            names.append(threading.current_thread().name)
            return {"gen": True}

    assert ai_service._call_with_timeout(P(), {}, 3) == {"gen": True}
    assert len(names) == 2 and all(n.startswith(PREFIX) for n in names)


def test_release_uses_the_semaphore_that_was_acquired(small_pool, monkeypatch):
    first = threading.BoundedSemaphore(1)
    monkeypatch.setattr(ai_service, "_pool_slots", first)
    started, release = threading.Event(), threading.Event()

    def fn(payload, timeout):
        started.set()
        release.wait(5)
        return {}

    with pytest.raises(AIProviderTimeout):
        ai_service.run_bounded(fn, {}, 0.1)
    assert started.wait(2)
    monkeypatch.setattr(ai_service, "_pool_slots", threading.BoundedSemaphore(1))  # swapped
    release.set()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if first.acquire(blocking=False):
            return  # released on the original object (a wrong release would raise ValueError)
        time.sleep(0.02)
    pytest.fail("original semaphore was never released")


def test_real_lazy_pool_is_created_once_under_concurrent_first_calls(monkeypatch):
    monkeypatch.setattr(ai_service, "_pool", None)
    monkeypatch.setattr(ai_service, "_pool_slots", threading.BoundedSemaphore(8))
    barrier = threading.Barrier(6)
    pools = []

    def grab():
        barrier.wait(2)
        pools.append(ai_service._provider_pool())

    threads = [threading.Thread(target=grab) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(3)
    try:
        assert len(pools) == 6 and len({id(p) for p in pools}) == 1
        assert ai_service.run_bounded(lambda p, t: {"ok": 1}, {}, 2) == {"ok": 1}
    finally:
        pools[0].shutdown(wait=False, cancel_futures=True)


def test_drafting_treats_busy_as_a_timeout(small_pool, monkeypatch):
    semaphore = threading.BoundedSemaphore(1)
    monkeypatch.setattr(ai_service, "_pool_slots", semaphore)
    assert semaphore.acquire(blocking=False)  # all capacity taken

    class P:
        def generate(self, payload, timeout):
            return {}

        def next_question(self, payload, timeout):
            return {}

    assert ai_service.attempt_provider(P(), {}, 0.1) == ("timeout", None, "timeout")
    assert interview_service.attempt_followup(P(), {}, 0.1) == ("timeout", None, "busy")


def test_busy_pool_does_not_count_towards_the_three_failure_stop(
    make_client,
    setup,
    db,
    monkeypatch,
):
    def busy(self, payload, timeout):
        raise AIProviderBusy()

    _patch_interviewer(monkeypatch, busy)
    client, headers = _with_complaint(make_client, setup)
    for _ in range(4):
        assert _next(client, headers)["kind"] == "questionnaire"
    session = _session(db, setup)
    assert (session.interview_failures or 0, session.interview_state) == (0, None)


# ---------------------------------------------------------------------------
# Run-ability feedback
# ---------------------------------------------------------------------------


def _store_run(db, provider, model, prompt_version):
    result = ai_quality.SuiteResult(provider=provider, model=model, prompt_version=prompt_version)
    result.results = [{"case_id": "x", "passed": True, "failed_checks": [], "error_codes": []}]
    result.started_at = result.finished_at = utcnow()
    ai_quality.store_run(db, result, None)
    db.commit()


def _override(db_app, db_engine, **kwargs):
    settings = make_settings(
        database_url=db_engine.url.render_as_string(hide_password=False), **kwargs
    )
    db_app.dependency_overrides[get_settings] = lambda: settings
    return settings


def _facility(client):
    return client.get("/api/v1/facility").json()


def test_mock_provider_can_run(make_client, facility, db):
    facility.clinic.kiosk_interview_enabled = True
    db.commit()
    body = _facility(make_client(facility.admin))
    assert body["kiosk_interview_status"] == {
        "enabled": True,
        "can_run": True,
        "reason_code": None,
        "message": None,
    }


def test_switch_off_is_reported_as_not_enabled(make_client, facility):
    status = _facility(make_client(facility.admin))["kiosk_interview_status"]
    assert status["enabled"] is False
    assert status["can_run"] is True


def test_disabled_provider_reports_reason(make_client, facility, db, db_app, db_engine):
    facility.clinic.kiosk_interview_enabled = True
    db.commit()
    _override(db_app, db_engine, ai_provider="disabled")
    status = _facility(make_client(facility.admin))["kiosk_interview_status"]
    assert status["enabled"] and not status["can_run"]
    assert status["reason_code"] == "disabled"
    assert status["message"]


def test_hosted_without_gate_reports_quality_gate_then_passes(
    make_client, facility, db, db_app, db_engine, monkeypatch
):
    monkeypatch.delenv("AWS_REGION", raising=False)
    model = f"in.anthropic.house-{uuid.uuid4().hex[:8]}"
    _override(db_app, db_engine, ai_provider="anthropic_bedrock", ai_model=model)
    clinic = facility.clinic
    clinic.kiosk_interview_enabled = True
    clinic.ai_enabled = True
    clinic.ai_dpa_reference = "Synthetic DPA 1"
    db.commit()
    client = make_client(facility.admin)

    status = _facility(client)["kiosk_interview_status"]
    assert status["can_run"] is False and status["reason_code"] == "quality_gate"

    _store_run(db, "anthropic_bedrock", model, PROMPT_VERSION)  # drafting gate
    status = _facility(client)["kiosk_interview_status"]
    assert status["reason_code"] == "quality_gate"  # interviewer prompt still has no run
    _store_run(db, "anthropic_bedrock", model, INTERVIEW_PROMPT_VERSION)
    status = _facility(client)["kiosk_interview_status"]
    assert status["can_run"] is True and status["reason_code"] is None


def test_hosted_facility_ai_off_reports_reason(
    make_client, facility, db, db_app, db_engine, monkeypatch
):
    monkeypatch.delenv("AWS_REGION", raising=False)
    _override(db_app, db_engine, ai_provider="anthropic_bedrock", ai_model="in.anthropic.house-x")
    facility.clinic.kiosk_interview_enabled = True
    db.commit()
    status = _facility(make_client(facility.admin))["kiosk_interview_status"]
    assert status["reason_code"] == "facility_ai_disabled"


def test_health_status_check_is_informational(make_client, facility, db, db_app, db_engine):
    facility.clinic.kiosk_interview_enabled = True
    db.commit()
    client = make_client(facility.tech)
    good = client.get("/api/v1/health/status").json()
    assert good["kiosk_interview"]["can_run"] is True
    assert good["kiosk_interview"]["check"] == "ok"

    _override(db_app, db_engine, ai_provider="disabled")
    body = client.get("/api/v1/health/status").json()
    check = body["kiosk_interview"]
    assert check["check"] == "attention" and check["reason_code"] == "disabled"
    assert body["overall"] == good["overall"]  # information only, never degrades


def test_health_status_hosted_missing_quality_run(
    make_client, facility, db, db_app, db_engine, monkeypatch, caplog
):
    monkeypatch.delenv("AWS_REGION", raising=False)
    _override(db_app, db_engine, ai_provider="anthropic_bedrock", ai_model="in.anthropic.house-q")
    clinic = facility.clinic
    clinic.kiosk_interview_enabled = True
    clinic.ai_enabled = True
    clinic.ai_dpa_reference = "Synthetic DPA 1"
    db.commit()
    client = make_client(facility.tech)
    with caplog.at_level("WARNING"):
        body = client.get("/api/v1/health/status").json()
    check = body["kiosk_interview"]
    assert check["reason_code"] == "quality_gate" and check["check"] == "attention"
    assert "blocked by the runtime gate" not in caplog.text  # status checks stay quiet


def test_status_matches_runtime_gate(db, facility, db_settings):
    from app.services.interview_status import kiosk_interview_status

    provider, _ = interview_service.resolve_provider(db, db_settings, facility.clinic)
    status = kiosk_interview_status(db, facility.clinic, db_settings)
    assert (provider is not None) == status["can_run"]


# ---------------------------------------------------------------------------
# Sheet-token purge
# ---------------------------------------------------------------------------


@pytest.fixture
def encounter(db, facility):
    from tests.report_helpers import make_patient, make_submitted_encounter

    patient = make_patient(db, facility.clinic, uhid=f"UH{uuid.uuid4().hex[:8]}")
    return make_submitted_encounter(db, facility, patient=patient)


def _sheet(db, facility, encounter_id, *, expired_hours_ago, used=False, kind="kiosk"):
    row = PrintedSheet(
        id=uuid.uuid4(),
        clinic_id=facility.clinic.id,
        encounter_id=encounter_id,
        printed_by_kind=kind,
        sheet_token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        token_expires_at=utcnow() - timedelta(hours=expired_hours_ago),
        token_used_at=utcnow() if used else None,
        printed_at=utcnow() if used else None,
    )
    db.add(row)
    db.commit()
    return row.id


def _exists(db, sheet_id):
    db.expire_all()
    return db.get(PrintedSheet, sheet_id) is not None


def test_purges_only_unclaimed_expired_kiosk_tokens(db, facility, encounter):
    old = _sheet(db, facility, encounter.id, expired_hours_ago=25)
    fresh_expired = _sheet(db, facility, encounter.id, expired_hours_ago=2)
    unexpired = _sheet(db, facility, encounter.id, expired_hours_ago=-1)
    claimed = _sheet(db, facility, encounter.id, expired_hours_ago=48, used=True)
    staff = _sheet(db, facility, encounter.id, expired_hours_ago=48, kind="staff")

    assert session_cleanup.purge_unused_sheet_tokens(db) >= 1
    db.commit()

    assert not _exists(db, old)
    for kept in (fresh_expired, unexpired, claimed, staff):
        assert _exists(db, kept)


def test_purge_keeps_claimed_rows_without_printed_at_and_null_expiry(db, facility, encounter):
    claimed_unprinted = _sheet(db, facility, encounter.id, expired_hours_ago=48)
    db.get(PrintedSheet, claimed_unprinted).token_used_at = utcnow()  # printed_at stays null
    no_expiry = _sheet(db, facility, encounter.id, expired_hours_ago=48)
    db.get(PrintedSheet, no_expiry).token_expires_at = None
    db.commit()

    session_cleanup.purge_unused_sheet_tokens(db)
    db.commit()

    assert _exists(db, claimed_unprinted)
    assert _exists(db, no_expiry)


def test_housekeeping_purges_and_reports(db, facility, encounter, db_settings):
    old = _sheet(db, facility, encounter.id, expired_hours_ago=30)
    result = voice_service.run_housekeeping(db, db_settings)
    db.commit()
    assert result.sheet_tokens_purged >= 1
    assert not _exists(db, old)


def test_voice_cleanup_script_totals(db, facility, encounter, db_settings, db_engine):
    from sqlalchemy.orm import Session

    from scripts import voice_cleanup

    old = _sheet(db, facility, encounter.id, expired_hours_ago=30)
    total = voice_cleanup.cleanup(lambda: Session(db_engine), db_settings)
    assert total.sheet_tokens_purged >= 1
    assert not _exists(db, old)
