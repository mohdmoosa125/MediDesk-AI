"""Background AI drafting jobs (database job queue + one worker thread).

- `enqueue_ai_draft(db, encounter)`: at most one open (queued/running) job per Encounter
  (unique partial index). Enqueuing again is idempotent: a queued job is made due now; a
  running job is flagged to run once more when it finishes (the answers may have changed
  after it read them). Caller commits.
- `run_pending(session_factory, settings, limit)`: re-queues stale `running` jobs (locked
  for more than 10 minutes, e.g. after a crash), then claims due jobs one at a time with
  `SELECT ... FOR UPDATE SKIP LOCKED` and runs the AI draft step. Failures (timeout,
  provider error, invalid output) are retried with exponential backoff up to
  `max_attempts`, then the job is `failed` — the Basic Draft stays in place either way.
- `start_worker(settings)` / `stop_worker(worker)`: daemon thread polling every
  `AI_WORKER_POLL_SECONDS`; writes the `ai_worker` Heartbeat every poll (and while a long job
  runs); survives database outages (logs the error class, sleeps, tries again).

Only error codes are stored or logged — never patient text.
"""

import logging
import os
import socket
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import case, create_engine, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models import Encounter, Heartbeat, Job
from app.models.constants import (
    CANCELLED,
    JOB_AI_DRAFT,
    JOB_DONE,
    JOB_FAILED,
    JOB_QUEUED,
    JOB_RUNNING,
)

# Background housekeeping interval (voice transcript and retained-audio cleanup).
HOUSEKEEPING_SECONDS = 600

logger = logging.getLogger("app.ai_jobs")

HEARTBEAT_COMPONENT = "ai_worker"
DEFAULT_MAX_ATTEMPTS = 3
STALE_AFTER = timedelta(minutes=10)
BACKOFF_BASE_SECONDS = 30
BACKOFF_MAX_SECONDS = 15 * 60
# Outcomes worth another attempt later; "disabled" (AI off for the Facility) is final.
RETRYABLE_OUTCOMES = ("timeout", "error", "invalid_output")
_OPEN_STATUSES = text("status IN ('queued', 'running')")


def backoff_seconds(attempts: int) -> int:
    """Delay before the next attempt after `attempts` failed ones: 30 s, 60 s, 120 s, ..."""
    return min(BACKOFF_BASE_SECONDS * 2 ** max(0, attempts - 1), BACKOFF_MAX_SECONDS)


def default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"[:80]


# ---------------------------------------------------------------------------
# Enqueue
# ---------------------------------------------------------------------------


def enqueue_ai_draft(db: Session, encounter: Encounter) -> None:
    """Queue an AI draft job for the Encounter (idempotent; caller commits)."""
    statement = pg_insert(Job).values(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        kind=JOB_AI_DRAFT,
        encounter_id=encounter.id,
        status=JOB_QUEUED,
        attempts=0,
        max_attempts=DEFAULT_MAX_ATTEMPTS,
        run_after=func.now(),
        payload={},
    )
    statement = statement.on_conflict_do_update(
        index_elements=[Job.kind, Job.encounter_id],
        index_where=_OPEN_STATUSES,
        set_={
            # Queued (maybe waiting for a backoff): run it now.
            "run_after": case(
                (Job.status == JOB_QUEUED, func.least(Job.run_after, func.now())),
                else_=Job.run_after,
            ),
            # Running: it may have read the answers before this request; run once more.
            "payload": case(
                (
                    Job.status == JOB_RUNNING,
                    Job.payload.op("||")(text("""'{"requeue": true}'::jsonb""")),
                ),
                else_=Job.payload,
            ),
        },
    )
    db.execute(statement)


# ---------------------------------------------------------------------------
# Claiming and running
# ---------------------------------------------------------------------------


def requeue_stale(db: Session) -> int:
    """Running jobs locked longer than STALE_AFTER go back to the queue (or fail when out of
    attempts). Caller commits."""
    out_of_attempts = Job.attempts >= Job.max_attempts
    result = db.execute(
        update(Job)
        .where(Job.status == JOB_RUNNING, Job.locked_at < func.now() - STALE_AFTER)
        .values(
            status=case((out_of_attempts, JOB_FAILED), else_=JOB_QUEUED),
            finished_at=case((out_of_attempts, func.now()), else_=None),
            run_after=func.now(),
            locked_at=None,
            locked_by=None,
            last_error_code="stale",
        )
        .execution_options(synchronize_session=False)
    )
    return result.rowcount or 0


def claim_job(db: Session, worker_id: str, *, clinic_id: uuid.UUID | None = None) -> Job | None:
    """Lock one due queued job (FOR UPDATE SKIP LOCKED) and mark it running. Concurrent
    workers never get the same job. Caller commits."""
    query = (
        select(Job)
        .where(Job.status == JOB_QUEUED, Job.run_after <= func.now())
        .order_by(Job.run_after, Job.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if clinic_id is not None:
        query = query.where(Job.clinic_id == clinic_id)
    job = db.scalar(query)
    if job is None:
        return None
    job.status = JOB_RUNNING
    job.attempts = (job.attempts or 0) + 1
    job.locked_at = func.now()
    job.locked_by = worker_id[:80]
    # This run reads the current answers, so an earlier "run once more" request is covered.
    job.payload = {k: v for k, v in (job.payload or {}).items() if k != "requeue"}
    db.flush()
    return job


def _finish(db: Session, job: Job, *, outcome: str, error_code: str | None) -> str:
    """Set the job's final/next state after a run. Returns the new status."""
    db.refresh(job, with_for_update=True)  # read a "requeue" flag set while running
    requeue = bool((job.payload or {}).get("requeue"))
    job.locked_at = None
    job.locked_by = None
    job.last_error_code = (error_code or None) and error_code[:80]
    if outcome in RETRYABLE_OUTCOMES and job.attempts < job.max_attempts:
        job.status = JOB_QUEUED
        job.run_after = func.now() + timedelta(seconds=backoff_seconds(job.attempts))
        job.payload = {k: v for k, v in (job.payload or {}).items() if k != "requeue"}
        db.flush()
        return JOB_QUEUED
    job.status = JOB_DONE if outcome not in RETRYABLE_OUTCOMES else JOB_FAILED
    job.finished_at = func.now()
    db.flush()
    if requeue and job.encounter_id is not None:
        encounter = db.get(Encounter, job.encounter_id)
        if encounter is not None and encounter.status != CANCELLED:
            enqueue_ai_draft(db, encounter)
    return job.status


def _run_job(session_factory, settings: Settings, job_id: uuid.UUID) -> str:
    """Run one claimed job in its own session. Never raises for AI problems."""
    from app.services import drafts  # local import: drafts -> ai_service -> ai_jobs

    with session_factory() as db:
        job = db.get(Job, job_id)
        if job is None:
            return "missing"
        encounter = db.get(Encounter, job.encounter_id) if job.encounter_id else None
        if encounter is None or encounter.status == CANCELLED or job.kind != JOB_AI_DRAFT:
            status = _finish(db, job, outcome="skipped", error_code="skipped")
            db.commit()
            return status
        try:
            result = drafts.run_ai_draft_now(db, encounter, settings)
            outcome = result.outcome
            error_code = None if outcome == "ok" else outcome
            status = _finish(db, job, outcome=outcome, error_code=error_code)
            db.commit()
            return status
        except Exception as exc:
            db.rollback()
            logger.error("AI job %s failed (%s)", job_id, type(exc).__name__)
    # Record the failure in a fresh session (the first one may be broken).
    with session_factory() as db:
        job = db.get(Job, job_id)
        if job is None:
            return "missing"
        status = _finish(db, job, outcome="error", error_code="worker_error")
        db.commit()
        return status


@dataclass
class RunSummary:
    stale_requeued: int = 0
    processed: int = 0
    statuses: dict[str, int] = field(default_factory=dict)
    job_ids: list[uuid.UUID] = field(default_factory=list)


def run_pending(
    session_factory,
    settings: Settings,
    limit: int = 20,
    *,
    worker_id: str | None = None,
    clinic_id: uuid.UUID | None = None,
    on_job_start=None,
) -> RunSummary:
    """Process up to `limit` due jobs (tests, CLI and the worker loop). `clinic_id` limits
    claiming to one Facility (tests)."""
    worker_id = worker_id or default_worker_id()
    summary = RunSummary()
    with session_factory() as db:
        summary.stale_requeued = requeue_stale(db)
        db.commit()
    for _ in range(max(0, limit)):
        with session_factory() as db:
            job = claim_job(db, worker_id, clinic_id=clinic_id)
            job_id = job.id if job is not None else None
            db.commit()
        if job_id is None:
            break
        if on_job_start is not None:
            on_job_start(job_id)
        status = _run_job(session_factory, settings, job_id)
        summary.processed += 1
        summary.statuses[status] = summary.statuses.get(status, 0) + 1
        summary.job_ids.append(job_id)
    return summary


# ---------------------------------------------------------------------------
# Heartbeat
# ---------------------------------------------------------------------------


def write_heartbeat(
    session_factory,
    worker_id: str,
    *,
    error_code: str | None = None,
    details: dict | None = None,
) -> None:
    """Upsert the `ai_worker` heartbeat (error codes only, never patient text)."""
    values: dict = {
        "component": HEARTBEAT_COMPONENT,
        "last_seen_at": func.now(),
        "details": {"worker_id": worker_id, **(details or {})},
    }
    update_values = {"last_seen_at": func.now(), "details": values["details"]}
    if error_code:
        values["last_error_at"] = func.now()
        values["last_error_code"] = error_code[:80]
        update_values["last_error_at"] = func.now()
        update_values["last_error_code"] = error_code[:80]
    statement = pg_insert(Heartbeat).values(**values)
    statement = statement.on_conflict_do_update(
        index_elements=[Heartbeat.component], set_=update_values
    )
    with session_factory() as db:
        db.execute(statement)
        db.commit()


@contextmanager
def _keepalive(session_factory, worker_id: str, interval: float):
    """Keep the heartbeat fresh while one (possibly slow) job runs."""
    stop = threading.Event()

    def beat() -> None:
        while not stop.wait(interval):
            try:
                write_heartbeat(session_factory, worker_id, details={"busy": True})
            except Exception as exc:
                logger.warning("AI worker heartbeat failed (%s)", type(exc).__name__)

    thread = threading.Thread(target=beat, name="ai-worker-keepalive", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=interval + 1)


# ---------------------------------------------------------------------------
# Worker thread
# ---------------------------------------------------------------------------


class AIWorker:
    """Handle returned by start_worker."""

    def __init__(self, settings: Settings, session_factory, engine=None):
        self.settings = settings
        self.session_factory = session_factory
        self.engine = engine
        self.worker_id = default_worker_id()
        self.poll_seconds = max(0.05, float(settings.ai_worker_poll_seconds))
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._loop, name="ai-worker", daemon=True)
        self.consecutive_errors = 0
        self.last_housekeeping = 0.0

    def housekeeping(self) -> None:
        """Every 10 minutes: close idle intake sessions, discard voice transcripts nobody
        confirmed (of those sessions, and any older than 24 h), and delete
        retained audio older than VOICE_RETAIN_HOURS (installs without the worker run
        ``python -m scripts.voice_cleanup`` on a schedule instead)."""
        now = time.monotonic()
        if now - self.last_housekeeping < HOUSEKEEPING_SECONDS:
            return
        self.last_housekeeping = now
        from app.services import voice_service

        try:
            with self.session_factory() as db:
                result = voice_service.run_housekeeping(db, self.settings)
                db.commit()
            if result.sessions_expired:
                logger.info("Closed %d idle or expired intake session(s)", result.sessions_expired)
            if result.stale_discarded:
                logger.info("Discarded %d stale voice transcript(s)", result.stale_discarded)
            if result.audio_deleted:
                logger.info("Deleted %d expired retained voice recording(s)", result.audio_deleted)
            if result.sign_in_sessions_pruned:
                logger.info("Pruned %d ended sign-in session(s)", result.sign_in_sessions_pruned)
        except Exception as exc:  # never let housekeeping stop the AI worker
            logger.warning("Voice housekeeping failed (%s)", type(exc).__name__)

    def start(self) -> "AIWorker":
        self.thread.start()
        return self

    def poll_once(self) -> RunSummary:
        write_heartbeat(self.session_factory, self.worker_id)
        self.housekeeping()
        summary = RunSummary()
        with _keepalive(self.session_factory, self.worker_id, self.poll_seconds):
            # Small batches so stop requests are honoured between jobs.
            summary = run_pending(
                self.session_factory, self.settings, limit=5, worker_id=self.worker_id
            )
        if summary.processed:
            write_heartbeat(
                self.session_factory, self.worker_id, details={"processed": summary.processed}
            )
        return summary

    def _loop(self) -> None:
        logger.info("AI worker started")
        while not self.stop_event.is_set():
            delay = self.poll_seconds
            try:
                summary = self.poll_once()
                self.consecutive_errors = 0
                if summary.processed:
                    delay = 0  # more work may be waiting
            except Exception as exc:  # database outage etc.: log, back off, keep going
                self.consecutive_errors += 1
                code = type(exc).__name__
                logger.error("AI worker poll failed (%s)", code)
                try:
                    write_heartbeat(self.session_factory, self.worker_id, error_code=code)
                except Exception:
                    pass
                delay = min(self.poll_seconds * (2 ** min(self.consecutive_errors, 4)), 30.0)
            self.stop_event.wait(delay)
        logger.info("AI worker stopped")

    def stop(self, timeout: float = 5.0) -> None:
        self.stop_event.set()
        self.thread.join(timeout=timeout)
        if self.engine is not None:
            self.engine.dispose()


def start_worker(settings: Settings, session_factory=None) -> AIWorker:
    """Start the background worker thread with its own database sessions."""
    engine = None
    if session_factory is None:
        engine = create_engine(
            settings.database_url,
            pool_pre_ping=True,
            pool_size=2,
            max_overflow=2,
            connect_args={"connect_timeout": 3},
            hide_parameters=True,  # no patient values in logged database errors
        )
        session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    return AIWorker(settings, session_factory, engine).start()


def stop_worker(worker: AIWorker | None, timeout: float = 5.0) -> None:
    if worker is not None:
        worker.stop(timeout=timeout)
