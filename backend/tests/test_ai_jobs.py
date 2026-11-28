"""Background AI drafting jobs: enqueue idempotency, claiming with SKIP LOCKED, retries with
backoff, stale recovery, the opened-report rule for late jobs, heartbeat and the worker."""

import time
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import sessionmaker

from app.models import AIRun, Encounter, Heartbeat, IntakeDraft, IntakeReport, Job, ReportVersion
from app.models.constants import CANCELLED
from app.providers import ai_mock
from app.providers.ai_base import AIProviderError
from app.services import ai_jobs, ai_service, drafts
from app.services.clock import utcnow
from tests.report_helpers import PATIENT_NAME, make_submitted_encounter


@pytest.fixture
def factory(db_engine):
    return sessionmaker(bind=db_engine, expire_on_commit=False)


@pytest.fixture
def worker_settings(db_settings):
    return db_settings.model_copy(update={"ai_worker_enabled": True, "ai_attempts": 1})


def _jobs(db, encounter):
    db.expire_all()
    return db.scalars(
        select(Job).where(Job.encounter_id == encounter.id).order_by(Job.created_at)
    ).all()


def _versions(db, encounter):
    db.expire_all()
    report = db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))
    return report, db.scalars(
        select(ReportVersion)
        .where(ReportVersion.report_id == report.id)
        .order_by(ReportVersion.version_no)
    ).all()


def _runs(db, encounter):
    return db.scalars(select(AIRun).where(AIRun.encounter_id == encounter.id)).all()


def _make_due(db, job_id):
    db.execute(update(Job).where(Job.id == job_id).values(run_after=func.now()))
    db.commit()


def _db_now(db):
    return db.scalar(select(func.now()))


# ---------------------------------------------------------------------------
# Submit -> queue -> worker
# ---------------------------------------------------------------------------


def test_submit_with_worker_queues_job_and_keeps_basic_draft(
    db, facility, factory, worker_settings
):
    encounter = make_submitted_encounter(db, facility)

    drafts.on_intake_submitted(db, encounter, worker_settings)

    report, versions = _versions(db, encounter)
    assert [v.content["draft_kind"] for v in versions] == ["basic"]
    assert _runs(db, encounter) == []  # nothing ran in the request
    [job] = _jobs(db, encounter)
    assert (job.kind, job.status, job.attempts, job.clinic_id) == (
        "ai_draft",
        "queued",
        0,
        facility.clinic.id,
    )

    summary = ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id)

    assert summary.processed == 1 and summary.statuses == {"done": 1}
    [job] = _jobs(db, encounter)
    assert job.status == "done" and job.finished_at is not None and job.locked_by is None
    report, versions = _versions(db, encounter)
    assert [v.content["draft_kind"] for v in versions] == ["basic", "ai"]
    assert report.current_version_id == versions[1].id
    assert [(r.provider, r.outcome) for r in _runs(db, encounter)] == [("mock", "ok")]
    # Nothing left to do.
    assert (
        ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id).processed == 0
    )


def test_worker_disabled_keeps_inline_v1_behaviour(db, facility, db_settings):
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)
    _report, versions = _versions(db, encounter)
    assert [v.content["draft_kind"] for v in versions] == ["basic", "ai"]
    assert _jobs(db, encounter) == []


def test_enqueue_is_idempotent(db, facility, worker_settings):
    encounter = make_submitted_encounter(db, facility)
    for _ in range(3):
        ai_jobs.enqueue_ai_draft(db, encounter)
        db.commit()
    result = ai_service.run_ai(db, encounter, worker_settings)  # e.g. clinician's retry
    db.commit()

    assert result.outcome == "queued" and result.content is None
    jobs = _jobs(db, encounter)
    assert len(jobs) == 1 and jobs[0].status == "queued"


def test_enqueue_makes_a_backed_off_job_due_now(db, facility, factory, worker_settings):
    encounter = make_submitted_encounter(db, facility)
    ai_jobs.enqueue_ai_draft(db, encounter)
    db.commit()
    [job] = _jobs(db, encounter)
    db.execute(
        update(Job).where(Job.id == job.id).values(run_after=func.now() + timedelta(hours=1))
    )
    db.commit()

    ai_jobs.enqueue_ai_draft(db, encounter)
    db.commit()

    [job] = _jobs(db, encounter)
    assert job.run_after <= _db_now(db)


def test_disabled_provider_with_worker_runs_inline_without_job(db, facility, worker_settings):
    settings = worker_settings.model_copy(update={"ai_provider": "disabled"})
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, settings)
    assert _jobs(db, encounter) == []
    assert [r.outcome for r in _runs(db, encounter)] == ["disabled"]


def test_enqueue_while_running_runs_once_more(db, facility, factory, worker_settings):
    encounter = make_submitted_encounter(db, facility)
    ai_jobs.enqueue_ai_draft(db, encounter)
    db.commit()
    with factory() as session:
        claimed = ai_jobs.claim_job(session, "test-worker", clinic_id=facility.clinic.id)
        session.commit()
        job_id = claimed.id

    ai_jobs.enqueue_ai_draft(db, encounter)  # answers changed while the job was running
    db.commit()
    [job] = _jobs(db, encounter)
    assert job.status == "running" and job.payload == {"requeue": True}

    assert ai_jobs._run_job(factory, worker_settings, job_id) == "done"
    jobs = _jobs(db, encounter)
    assert [j.status for j in jobs] == ["done", "queued"]
    assert (
        ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id).processed == 1
    )
    assert [j.status for j in _jobs(db, encounter)] == ["done", "done"]


# ---------------------------------------------------------------------------
# Failures, retries, backoff
# ---------------------------------------------------------------------------


def test_backoff_grows_and_is_capped():
    assert [ai_jobs.backoff_seconds(n) for n in (1, 2, 3, 4)] == [30, 60, 120, 240]
    assert ai_jobs.backoff_seconds(20) == ai_jobs.BACKOFF_MAX_SECONDS


def test_failures_retry_with_backoff_then_fail(db, facility, factory, worker_settings, monkeypatch):
    def broken(self, payload, timeout):
        raise AIProviderError("synthetic_outage")

    monkeypatch.setattr(ai_mock.MockAIProvider, "generate", broken)
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, worker_settings)
    [job] = _jobs(db, encounter)

    for attempt, delay in ((1, 30), (2, 60)):
        summary = ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id)
        assert summary.statuses == {"queued": 1}
        [job] = _jobs(db, encounter)
        assert job.status == "queued" and job.attempts == attempt
        assert job.last_error_code == "error"
        wait = (job.run_after - _db_now(db)).total_seconds()
        assert delay - 5 < wait <= delay + 1
        # Not due yet: nothing is claimed.
        assert (
            ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id).processed
            == 0
        )
        _make_due(db, job.id)

    summary = ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id)
    assert summary.statuses == {"failed": 1}
    [job] = _jobs(db, encounter)
    assert job.status == "failed" and job.attempts == 3 and job.finished_at is not None
    # The Basic Draft stays; every attempt was recorded with an error code only.
    _report, versions = _versions(db, encounter)
    assert [v.content["draft_kind"] for v in versions] == ["basic"]
    runs = _runs(db, encounter)
    assert [(r.outcome, r.error_code) for r in runs] == [("error", "synthetic_outage")] * 3
    # A later request (e.g. clinician's retry) starts a fresh job.
    ai_jobs.enqueue_ai_draft(db, encounter)
    db.commit()
    assert [j.status for j in _jobs(db, encounter)] == ["failed", "queued"]
    _make_due(db, _jobs(db, encounter)[1].id)
    monkeypatch.undo()
    assert ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id).statuses == {
        "done": 1
    }


def test_retry_succeeds_after_a_failure(db, facility, factory, worker_settings, monkeypatch):
    calls = {"n": 0}
    real = ai_mock.MockAIProvider.generate

    def flaky(self, payload, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError()
        return real(self, payload, timeout)

    monkeypatch.setattr(ai_mock.MockAIProvider, "generate", flaky)
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, worker_settings)

    ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id)
    [job] = _jobs(db, encounter)
    assert job.status == "queued" and job.last_error_code == "timeout"
    _make_due(db, job.id)
    ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id)

    [job] = _jobs(db, encounter)
    assert job.status == "done" and job.attempts == 2 and job.last_error_code is None
    _report, versions = _versions(db, encounter)
    assert [v.content["draft_kind"] for v in versions] == ["basic", "ai"]


def test_unexpected_worker_error_is_recorded(db, facility, factory, worker_settings, monkeypatch):
    def explode(*args, **kwargs):
        raise RuntimeError("synthetic")

    monkeypatch.setattr(drafts, "run_ai_draft_now", explode)
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, worker_settings)

    ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id)

    [job] = _jobs(db, encounter)
    assert job.status == "queued" and job.last_error_code == "worker_error"


def test_cancelled_visit_job_is_skipped(db, facility, factory, worker_settings):
    encounter = make_submitted_encounter(db, facility)
    ai_jobs.enqueue_ai_draft(db, encounter)
    db.get(Encounter, encounter.id).status = CANCELLED
    db.commit()

    ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id)

    [job] = _jobs(db, encounter)
    assert (job.status, job.last_error_code) == ("done", "skipped")
    assert _runs(db, encounter) == []


# ---------------------------------------------------------------------------
# Stale recovery and claiming
# ---------------------------------------------------------------------------


def test_stale_running_jobs_are_requeued_or_failed(db, facility, factory, worker_settings):
    first = make_submitted_encounter(db, facility)
    second = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, first, worker_settings)
    drafts.on_intake_submitted(db, second, worker_settings)
    stale = func.now() - timedelta(minutes=11)
    db.execute(
        update(Job)
        .where(Job.encounter_id == first.id)
        .values(status="running", attempts=1, locked_at=stale, locked_by="crashed")
    )
    db.execute(
        update(Job)
        .where(Job.encounter_id == second.id)
        .values(status="running", attempts=3, locked_at=stale, locked_by="crashed")
    )
    db.commit()

    summary = ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id)

    assert summary.stale_requeued >= 2
    [job] = _jobs(db, first)
    assert job.status == "done" and job.attempts == 2
    [job] = _jobs(db, second)
    assert (job.status, job.last_error_code) == ("failed", "stale")


def test_recently_locked_running_job_is_left_alone(db, facility, factory, worker_settings):
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, worker_settings)
    db.execute(
        update(Job)
        .where(Job.encounter_id == encounter.id)
        .values(status="running", attempts=1, locked_at=func.now(), locked_by="busy")
    )
    db.commit()
    ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id)
    [job] = _jobs(db, encounter)
    assert job.status == "running" and job.locked_by == "busy"
    db.execute(update(Job).where(Job.id == job.id).values(status="failed"))  # tidy up
    db.commit()


def test_claim_skips_jobs_locked_by_another_worker(db, facility, factory, worker_settings):
    first = make_submitted_encounter(db, facility)
    second = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, first, worker_settings)
    drafts.on_intake_submitted(db, second, worker_settings)

    session_a, session_b, session_c = factory(), factory(), factory()
    try:
        job_a = ai_jobs.claim_job(session_a, "worker-a", clinic_id=facility.clinic.id)
        job_b = ai_jobs.claim_job(session_b, "worker-b", clinic_id=facility.clinic.id)
        job_c = ai_jobs.claim_job(session_c, "worker-c", clinic_id=facility.clinic.id)
        assert job_a is not None and job_b is not None and job_c is None
        assert job_a.id != job_b.id
        assert {job_a.encounter_id, job_b.encounter_id} == {first.id, second.id}
        session_a.commit()
        session_b.commit()
        ids = (job_a.id, job_b.id)
    finally:
        for session in (session_a, session_b, session_c):
            session.rollback()
            session.close()

    for job_id in ids:
        assert ai_jobs._run_job(factory, worker_settings, job_id) == "done"


# ---------------------------------------------------------------------------
# Clinical rule: a late AI draft never replaces a report a clinician has opened
# ---------------------------------------------------------------------------


def test_late_job_does_not_replace_an_opened_report(db, facility, factory, worker_settings):
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, worker_settings)
    report, versions = _versions(db, encounter)
    report.opened_by_clinician_at = utcnow()
    db.commit()

    ai_jobs.run_pending(factory, worker_settings, clinic_id=facility.clinic.id)

    report, versions_after = _versions(db, encounter)
    assert [v.id for v in versions_after] == [v.id for v in versions]
    assert report.current_version_id == versions[0].id
    # The AI draft is kept as a "newer AI draft" the clinician may switch to.
    kinds = db.scalars(select(IntakeDraft.kind).where(IntakeDraft.encounter_id == encounter.id))
    assert sorted(kinds) == ["ai", "basic"]


# ---------------------------------------------------------------------------
# Heartbeat and the worker thread
# ---------------------------------------------------------------------------


def _heartbeat(db):
    db.expire_all()
    return db.get(Heartbeat, ai_jobs.HEARTBEAT_COMPONENT)


def test_worker_thread_processes_jobs_writes_heartbeat_and_stops(
    db, facility, factory, worker_settings
):
    settings = worker_settings.model_copy(update={"ai_worker_poll_seconds": 0.05})
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, settings)
    started = _db_now(db)

    worker = ai_jobs.start_worker(settings, session_factory=factory)
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            jobs = _jobs(db, encounter)
            beat = _heartbeat(db)
            if jobs[0].status == "done" and beat is not None and beat.last_seen_at >= started:
                break
            time.sleep(0.05)
        assert worker.thread.is_alive()
    finally:
        began = time.monotonic()
        ai_jobs.stop_worker(worker)
        assert time.monotonic() - began < 6
    assert not worker.thread.is_alive()

    assert _jobs(db, encounter)[0].status == "done"
    beat = _heartbeat(db)
    assert beat.last_seen_at >= started
    assert set(beat.details) <= {"worker_id", "processed", "busy"}
    assert PATIENT_NAME not in str(beat.details)


def test_heartbeat_upsert_records_error_codes_only(db, factory):
    ai_jobs.write_heartbeat(factory, "test-worker", error_code="OperationalError")
    beat = _heartbeat(db)
    assert beat.last_error_code == "OperationalError" and beat.last_error_at is not None
    ai_jobs.write_heartbeat(factory, "test-worker")
    beat = _heartbeat(db)
    assert beat.details == {"worker_id": "test-worker"}
    assert beat.last_error_code == "OperationalError"  # kept until the next error


def test_worker_survives_database_outage(worker_settings):
    from sqlalchemy.exc import OperationalError

    def broken_factory():
        raise OperationalError("SELECT 1", {}, Exception("synthetic outage"))

    settings = worker_settings.model_copy(update={"ai_worker_poll_seconds": 0.05})
    worker = ai_jobs.start_worker(settings, session_factory=broken_factory)
    try:
        deadline = time.monotonic() + 5
        while worker.consecutive_errors < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert worker.consecutive_errors >= 2
        assert worker.thread.is_alive()
    finally:
        ai_jobs.stop_worker(worker)
    assert not worker.thread.is_alive()


def test_stop_worker_accepts_none():
    ai_jobs.stop_worker(None)


def test_worker_housekeeping_runs_both_voice_cleanups(factory, worker_settings, monkeypatch):
    """D-7: every 10 minutes the worker discards stale transcripts AND deletes retained audio
    older than VOICE_RETAIN_HOURS (one call: voice_service.run_housekeeping)."""
    from app.services import voice_service

    calls = []

    def fake(db, settings):
        calls.append(settings)
        return voice_service.HousekeepingResult(stale_discarded=1, audio_deleted=2)

    monkeypatch.setattr(voice_service, "run_housekeeping", fake)
    worker = ai_jobs.AIWorker(worker_settings, factory)
    worker.last_housekeeping = float("-inf")  # due now, whatever the machine uptime
    worker.housekeeping()
    worker.housekeeping()  # within the interval: not again
    assert calls == [worker_settings]
    worker.last_housekeeping -= ai_jobs.HOUSEKEEPING_SECONDS + 1
    worker.housekeeping()
    assert len(calls) == 2


def test_worker_housekeeping_failure_never_stops_the_worker(factory, worker_settings, monkeypatch):
    from app.services import voice_service

    def explode(db, settings):
        raise OSError("synthetic disk error")

    monkeypatch.setattr(voice_service, "run_housekeeping", explode)
    worker = ai_jobs.AIWorker(worker_settings, factory)
    worker.last_housekeeping = float("-inf")
    worker.housekeeping()  # must not raise
