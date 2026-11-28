"""Load and performance test: one busy OPD morning peak against a running MediDesk API.

Synthetic data only. Point it at a SCRATCH installation (its own database and API process),
never at a demo or production database: it registers hundreds of synthetic patients, fills the
audit log (append-only, cannot be cleaned up) and, with --seed-history-days, writes directly
into the database.

Scenario (all actors run concurrently, each with its own HTTP client and cookie jar):
- Registration desks: search the patient, register them (confirming a possible duplicate when
  the warning appears), create the visit (token + Intake Code) and hand the code to a patient.
- Patients (--patients = concurrent intake slots, i.e. kiosks + phones in use at once): start
  with code + year of birth (kiosk or phone), accept consent, answer ~10 questions one per
  screen with think time, confirm the critical answers, submit. A share (--assisted-share) is
  done staff-assisted instead (registration staff start the session, read-back confirmed).
  A share (--alert-share) reports chest pain / breathlessness, which opens a Safety Alert.
- Clinicians: review queue, open the review, poll the AI job like the review page (5 s),
  switch to the newer AI draft when offered, approve (identity + content confirmed) and open
  the PDF.
- Staff screens (--staff): badge polling every 15 s (/alerts/summary, /messages/unread,
  background header), plus the page each role keeps open (OPD queue 15 s, review queue 30 s,
  dashboard 30 s).
- One Alert Station: polls /alerts + /alerts/summary every 5 s, acknowledges, attends and
  resolves each alert with human-like delays.

Rate limits: the intake-start limiter counts FAILED attempts per client address only (wrong
code / year of birth, 20 per 10 minutes). All simulated patients come from 127.0.0.1, but they
always use valid codes, so successful starts are not limited and the limiter stays enabled. Any
429 is reported as an error. Staff sign-in happens once per simulated screen at setup.

Results: per-endpoint count, error rate, p50/p95/p99/max latency (client-side, steady state
after ramp-up), throughput; and, with --pg-dsn, database connections of the API (sampled from
pg_stat_activity every second), AI job queue lag (submit -> AI draft done, from the jobs table)
and Safety Alert acknowledgement time.

Usage (PowerShell, from backend/):
  uv run python -m scripts.load_test --base-url http://127.0.0.1:8002 --patients 20 `
      --staff 20 --duration 300 --ramp-up 60 --pg-dsn $env:PERF_DSN --json out.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import statistics
import sys
import threading
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

API = "/api/v1"
CSRF = {"X-Requested-With": "medidesk"}
BACKGROUND = {"X-Background-Request": "1"}
DEFAULT_PASSWORD = "Demo-Password-2026"
REVIEWABLE = ("intake_submitted", "awaiting_review", "review_in_progress")

FIRST = [
    "Ramesh", "Sunita", "Kamla", "Imran", "Priya", "Arjun", "Meena", "Suresh", "Anita", "Ravi",
    "Pooja", "Mohan", "Geeta", "Vijay", "Lakshmi", "Rahul", "Farida", "Sanjay", "Rekha", "Amit",
    "Neha", "Deepak", "Savitri", "Harish", "Nasreen", "Gopal", "Usha", "Manoj", "Kavita", "Ashok",
]  # fmt: skip
MIDDLE = ["", "", "Kumar", "Devi", "Lal", "Bai", "Prasad", "Rani", "Singh", "Chand"]
LAST = [
    "Verma", "Sharma", "Yadav", "Qureshi", "Gupta", "Patel", "Khan", "Mishra", "Joshi", "Reddy",
    "Iyer", "Das", "Nair", "Chauhan", "Pandey", "Ansari", "Tiwari", "Saxena", "Pillai", "Bose",
]  # fmt: skip
TEXTS = {
    "q_concern": [
        "Pet mein dard teen din se hai, khana khane ke baad badhta hai",
        "Ghutne mein dard aur sujan, seedhi chadhne mein takleef",
        "बुखार और खांसी पिछले चार दिन से",
        "Headache every evening for two weeks, worse with screen work",
    ],
    "q_associated": [
        "Ulti jaisa lagta hai",
        "थकान रहती है",
        "No other problem",
        "Neend kam aati hai",
    ],
    "q_history": ["Sugar ki bimari 5 saal se", "BP high, 2019 se", "Appendix operation 2010"],
    "q_meds": ["Metformin 500 subah shaam", "Amlodipine 5 mg", "Paracetamol jab bukhar ho"],
    "q_allergy": ["Penicillin se khujli hoti hai", "Sulfa dawa se rashes"],
    "q_visits": ["Pichle mahine clinic gaye the, dawa di thi", "नहीं"],
    "q_other": ["Kuch nahi", "Mujhe injection se dar lagta hai"],
}


# ---------------------------------------------------------------------------
# Measurement
# ---------------------------------------------------------------------------


@dataclass
class Sample:
    t: float
    ms: float
    status: int
    ok: bool
    code: str | None


class Recorder:
    def __init__(self) -> None:
        self.samples: dict[str, list[Sample]] = defaultdict(list)
        self.measure_from = math.inf  # monotonic time; set when ramp-up ends
        self.events: Counter = Counter()

    def add(self, name: str, sample: Sample) -> None:
        self.samples[name].append(sample)


def pct(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    k = (len(ordered) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


class Api:
    """One simulated device/screen: its own connection pool and cookie jar."""

    def __init__(self, base_url: str, rec: Recorder, timeout: float) -> None:
        self.client = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + API,
            timeout=timeout,
            # Drop idle connections before uvicorn does (timeout_keep_alive 5 s), like a
            # browser; otherwise a request can race the server closing the connection.
            limits=httpx.Limits(
                max_connections=4, max_keepalive_connections=4, keepalive_expiry=4.0
            ),
        )
        self.rec = rec

    async def call(
        self,
        name: str,
        method: str,
        path: str,
        *,
        expect: tuple[int, ...] = (200,),
        json_body: dict | None = None,
        headers: dict | None = None,
        params: dict | None = None,
        record: bool = True,
    ) -> httpx.Response | None:
        hdrs = dict(headers or {})
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            hdrs.update(CSRF)
        started = time.perf_counter()
        try:
            response = await self.client.request(
                method, path, json=json_body, headers=hdrs, params=params
            )
        except (httpx.HTTPError, OSError) as exc:
            if record:
                self.rec.add(
                    name,
                    Sample(
                        started,
                        (time.perf_counter() - started) * 1000,
                        0,
                        False,
                        type(exc).__name__,
                    ),
                )
            return None
        elapsed = (time.perf_counter() - started) * 1000
        ok = response.status_code in expect
        code = None
        if not ok:
            try:
                code = (response.json().get("error") or {}).get("code")
            except ValueError:
                code = None
        if record:
            self.rec.add(name, Sample(started, elapsed, response.status_code, ok, code))
        return response

    async def login(self, username: str, password: str, *, alert_station: bool = False) -> None:
        response = await self.call(
            "POST /auth/login (setup)",
            "POST",
            "/auth/login",
            json_body={"username": username, "password": password, "alert_station": alert_station},
        )
        if response is None or response.status_code != 200:
            status = None if response is None else response.status_code
            raise SystemExit(f"Sign-in failed for {username} (status {status}).")

    async def close(self) -> None:
        await self.client.aclose()


# ---------------------------------------------------------------------------
# Shared scenario state
# ---------------------------------------------------------------------------


@dataclass
class Visit:
    encounter_id: str
    code: str | None
    birth_year: int
    assisted: bool


@dataclass
class World:
    args: argparse.Namespace
    rec: Recorder
    stop: asyncio.Event
    visits: asyncio.Queue
    departments: list[str] = field(default_factory=list)
    claimed: set[str] = field(default_factory=set)
    submitted_at: dict[str, float] = field(default_factory=dict)
    alerts_seen: set[str] = field(default_factory=set)
    counters: Counter = field(default_factory=Counter)

    async def pause(self, low: float, high: float) -> bool:
        """Sleep a random time; False when the run is stopping."""
        try:
            await asyncio.wait_for(self.stop.wait(), timeout=random.uniform(low, high))
            return False
        except TimeoutError:
            return True


# ---------------------------------------------------------------------------
# Actors
# ---------------------------------------------------------------------------


def synthetic_name() -> str:
    parts = [random.choice(FIRST), random.choice(MIDDLE), random.choice(LAST)]
    return " ".join(p for p in parts if p)


async def registration_desk(world: World, api: Api) -> None:
    args = world.args
    while not world.stop.is_set():
        if world.visits.qsize() >= world.visits.maxsize:
            if not await world.pause(0.5, 1.5):
                return
            continue
        name = synthetic_name()
        birth_year = random.randint(1945, 2003)
        surname = name.split()[-1].lower()
        await api.call(
            "POST /patients/search", "POST", "/patients/search", json_body={"query": surname}
        )
        body = {
            "full_name": name,
            "birth_year": birth_year,
            "sex": random.choice(["female", "male"]),
            "preferred_language": random.choice(["hi", "hi", "en"]),
            "mobile": f"9{random.randint(100000000, 999999999)}",
        }
        response = await api.call(
            "POST /patients", "POST", "/patients", json_body=body, expect=(201, 409)
        )
        if response is None or response.status_code not in (201, 409):
            await world.pause(1, 2)
            continue
        if response.status_code == 409:
            world.counters["duplicate_warnings"] += 1
            body["confirm_not_duplicate"] = True
            response = await api.call(
                "POST /patients (confirmed)", "POST", "/patients", json_body=body, expect=(201,)
            )
            if response is None or response.status_code != 201:
                continue
        patient_id = response.json()["id"]
        response = await api.call(
            "POST /encounters",
            "POST",
            "/encounters",
            json_body={"patient_id": patient_id, "department_id": random.choice(world.departments)},
            expect=(201,),
        )
        if response is None or response.status_code != 201:
            continue
        detail = response.json()
        intake = detail.get("intake") or {}
        world.counters["visits_created"] += 1
        await world.visits.put(
            Visit(
                encounter_id=detail["id"],
                code=intake.get("code"),
                birth_year=birth_year,
                assisted=random.random() < args.assisted_share,
            )
        )
        if not await world.pause(args.desk_think_min, args.desk_think_max):
            return


def answer_for(question: dict, raise_alert: bool) -> tuple[str, dict | None]:
    qid, qtype = question.get("id"), question.get("type")
    if qid == "q_urgent":
        if raise_alert:
            return "answered", {"choices": [random.choice(["chest_pain", "breathing"])]}
        return "answered", {"choices": ["none"]}
    if qtype in ("long_text", "short_text"):
        texts = TEXTS.get(qid) or ["Theek hai"]
        return "answered", {"text": random.choice(texts)}
    if qtype == "single_choice":
        options = [o["value"] for o in question.get("options") or []]
        return "answered", {"choice": random.choice(options)}
    if qtype == "multi_choice":
        options = [o["value"] for o in question.get("options") or [] if o["value"] != "none"]
        return "answered", {"choices": random.sample(options, k=min(len(options), 1))}
    if qtype == "yes_no_unknown":
        roll = random.random()
        if roll < 0.08:
            return "dont_know", None
        return "answered", {"choice": "yes" if roll < 0.45 else "no"}
    if qtype == "duration":
        units = question.get("units") or ["days"]
        return "answered", {"amount": random.randint(1, 14), "unit": random.choice(units)}
    if qtype == "number":
        low = question.get("min") if isinstance(question.get("min"), int | float) else 1
        return "answered", {"amount": low}
    return "dont_know", None


async def intake(world: World, patient: Api, staff: Api, visit: Visit) -> None:
    args = world.args
    if visit.assisted:
        response = await staff.call(
            "POST /intake/staff-start",
            "POST",
            "/intake/staff-start",
            json_body={"encounter_id": visit.encounter_id, "respondent": "patient"},
        )
    else:
        if visit.code is None:
            world.counters["visit_without_code"] += 1
            return
        if not await world.pause(args.think_min, args.think_max):  # walks to the kiosk, types
            return
        response = await patient.call(
            "POST /intake/start",
            "POST",
            "/intake/start",
            json_body={
                "code": visit.code,
                "birth_year": visit.birth_year,
                "channel": random.choice(["kiosk", "patient_phone"]),
            },
        )
    if response is None or response.status_code != 200:
        world.counters["intake_start_failed"] += 1
        return
    started = response.json()
    token = {"X-Intake-Token": started["intake_token"]}
    view = started["session"]
    questions = {q["id"]: q for q in view["questionnaire"]["questions"]}
    raise_alert = random.random() < args.alert_share

    if not await world.pause(args.think_min, args.think_max):  # reads the privacy notice
        return
    response = await patient.call(
        "POST /intake/consent",
        "POST",
        "/intake/consent",
        json_body={"decision": "accepted", "language": "hi"},
        headers=token,
    )
    if response is None or response.status_code != 200:
        world.counters["intake_aborted"] += 1
        return
    next_id = response.json().get("next_question_id")
    answered = 0
    while next_id and answered < 40:
        if not await world.pause(args.think_min, args.think_max):
            return
        state, value = answer_for(questions[next_id], raise_alert)
        response = await patient.call(
            "PUT /intake/answers/{qid}",
            "PUT",
            f"/intake/answers/{next_id}",
            json_body={"answer_state": state, "value": value},
            headers=token,
        )
        if response is None or response.status_code != 200:
            world.counters["intake_aborted"] += 1
            return
        answered += 1
        body = response.json()
        if body.get("safety_instructions"):
            world.counters["safety_instructions_shown"] += 1
        next_id = body.get("next_question_id")
    world.counters["answers_saved"] += answered

    response = await patient.call("GET /intake/session", "GET", "/intake/session", headers=token)
    if response is None or response.status_code != 200:
        world.counters["intake_aborted"] += 1
        return
    view = response.json()
    to_confirm = [q for q in view["critical_question_ids"] if q in view["answers"]]
    if to_confirm:
        if not await world.pause(args.think_min, args.think_max):
            return
        response = await patient.call(
            "POST /intake/confirm",
            "POST",
            "/intake/confirm",
            json_body={"question_ids": to_confirm},
            headers=token,
        )
        if response is None or response.status_code != 200:
            world.counters["intake_aborted"] += 1
            return
    response = await patient.call(
        "POST /intake/submit",
        "POST",
        "/intake/submit",
        json_body={"read_back_confirmed": visit.assisted},
        headers=token,
    )
    if response is not None and response.status_code == 200:
        world.submitted_at[visit.encounter_id] = time.time()
        world.counters["intakes_submitted"] += 1
        if raise_alert:
            world.counters["intakes_with_alert"] += 1


async def patient_slot(world: World, patient: Api, staff: Api) -> None:
    while not world.stop.is_set():
        try:
            visit = await asyncio.wait_for(world.visits.get(), timeout=2)
        except TimeoutError:
            continue
        await intake(world, patient, staff, visit)


async def clinician(world: World, api: Api) -> None:
    args = world.args
    while not world.stop.is_set():
        response = await api.call("GET /reviews", "GET", "/reviews", params={"page_size": 25})
        if response is None or response.status_code != 200:
            if not await world.pause(5, 10):
                return
            continue
        # Includes reviews left open (review_in_progress), e.g. by an earlier run: a clinician
        # continues them. Each visit is taken by one simulated clinician per run.
        candidates = [
            item
            for item in response.json()["items"]
            if item["encounter_status"] in REVIEWABLE and item["encounter_id"] not in world.claimed
        ]
        if not candidates:
            if not await world.pause(8, 12):
                return
            continue
        item = candidates[0]
        encounter_id = item["encounter_id"]
        world.claimed.add(encounter_id)
        review = await api.call(
            "GET /encounters/{id}/review", "GET", f"/encounters/{encounter_id}/review"
        )
        if review is None or review.status_code != 200:
            continue
        data = review.json()
        waited = 0.0
        while (data.get("ai_job") or {}).get("status") in ("queued", "running") and waited < 60:
            if not await world.pause(5, 5):
                return
            waited += 5
            review = await api.call(
                "GET /encounters/{id}/review (AI poll)",
                "GET",
                f"/encounters/{encounter_id}/review",
                headers=BACKGROUND,
            )
            if review is None or review.status_code != 200:
                break
            data = review.json()
        report = data["report"]
        if data.get("newer_ai_draft"):
            response = await api.call(
                "POST /reports/{id}/use-draft",
                "POST",
                f"/reports/{report['id']}/use-draft",
                json_body={"draft_id": data["newer_ai_draft"]["id"]},
            )
            if response is not None and response.status_code == 200:
                report = response.json()
        if not await world.pause(args.review_think_min, args.review_think_max):
            return
        response = await api.call(
            "POST /reports/{id}/approve",
            "POST",
            f"/reports/{report['id']}/approve",
            json_body={
                "version_id": report["current_version"]["id"],
                "identity_confirmed": True,
                "content_checked": True,
                "alerts_acknowledged": True,
            },
        )
        if response is None or response.status_code != 200:
            continue
        world.counters["reports_approved"] += 1
        await api.call("GET /reports/{id}/pdf", "GET", f"/reports/{report['id']}/pdf")


async def staff_screen(world: World, api: Api, role_page: str) -> None:
    """Badges every 15 s plus the page this screen keeps open."""
    await world.pause(0, 15)  # screens were opened at different times
    tick = 0
    while not world.stop.is_set():
        await api.call("GET /alerts/summary", "GET", "/alerts/summary", headers=BACKGROUND)
        await api.call("GET /messages/unread", "GET", "/messages/unread", headers=BACKGROUND)
        if role_page == "queue":
            await api.call(
                "GET /encounters (queue)",
                "GET",
                "/encounters",
                params={"page_size": 25},
                headers=BACKGROUND,
            )
        elif role_page == "reviews" and tick % 2 == 0:
            await api.call("GET /reviews (page)", "GET", "/reviews", headers=BACKGROUND)
        elif role_page == "dashboard" and tick % 2 == 0:
            await api.call("GET /dashboard/today", "GET", "/dashboard/today", headers=BACKGROUND)
        elif role_page == "messages":
            await api.call("GET /messages/threads", "GET", "/messages/threads", headers=BACKGROUND)
        tick += 1
        if not await world.pause(15, 15):
            return


async def handle_alert(world: World, api: Api, alert_id: str) -> None:
    if not await world.pause(10, 50):  # nurse walks over, sees the screen
        return
    response = await api.call(
        "POST /alerts/{id}/acknowledge", "POST", f"/alerts/{alert_id}/acknowledge"
    )
    if response is None or response.status_code != 200:
        return
    if not await world.pause(10, 30):
        return
    await api.call("POST /alerts/{id}/attend", "POST", f"/alerts/{alert_id}/attend")
    if not await world.pause(15, 45):
        return
    response = await api.call(
        "POST /alerts/{id}/resolve",
        "POST",
        f"/alerts/{alert_id}/resolve",
        json_body={"action_note": "Seen at the bedside, sent to emergency triage (synthetic)."},
    )
    if response is not None and response.status_code == 200:
        world.counters["alerts_resolved"] += 1


async def alert_station(world: World, api: Api) -> None:
    handlers: list[asyncio.Task] = []
    while not world.stop.is_set():
        response = await api.call(
            "GET /alerts (station)",
            "GET",
            "/alerts",
            params={"status": "active"},
            headers=BACKGROUND,
        )
        await api.call(
            "GET /alerts/summary (station)", "GET", "/alerts/summary", headers=BACKGROUND
        )
        if response is not None and response.status_code == 200:
            for item in response.json()["items"]:
                if item["status"] == "open" and item["id"] not in world.alerts_seen:
                    world.alerts_seen.add(item["id"])
                    handlers.append(asyncio.create_task(handle_alert(world, api, item["id"])))
        if not await world.pause(5, 5):
            break
    for task in handlers:
        task.cancel()


# ---------------------------------------------------------------------------
# Database observation (optional, read-only except --seed-history-days)
# ---------------------------------------------------------------------------


def libpq_dsn(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


class DbSampler:
    """Samples the API's connections to its database once per second (pg_stat_activity)."""

    QUERY = """
        SELECT count(*),
               count(*) FILTER (WHERE state = 'active'),
               count(*) FILTER (WHERE state LIKE 'idle in transaction%'),
               count(*) FILTER (WHERE wait_event_type = 'Lock')
        FROM pg_stat_activity
        WHERE datname = current_database() AND backend_type = 'client backend'
          AND pid <> pg_backend_pid() AND application_name <> 'medidesk-loadtest'
    """

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn
        self.rows: list[tuple[float, int, int, int, int]] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        import psycopg

        with psycopg.connect(
            self.dsn, autocommit=True, application_name="medidesk-loadtest"
        ) as conn:
            while not self._stop.is_set():
                total, active, idle_tx, lock_wait = conn.execute(self.QUERY).fetchone()
                self.rows.append((time.perf_counter(), total, active, idle_tx, lock_wait))
                self._stop.wait(1.0)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)


def _round(value) -> float | None:
    return None if value is None else round(float(value), 2)


def db_outcomes(dsn: str, since: datetime) -> dict:
    import psycopg

    with psycopg.connect(dsn, autocommit=True, application_name="medidesk-loadtest") as conn:
        jobs = conn.execute(
            """
            SELECT count(*),
                   count(*) FILTER (WHERE status = 'done'),
                   count(*) FILTER (WHERE status = 'failed'),
                   count(*) FILTER (WHERE status IN ('queued', 'running')),
                   percentile_cont(ARRAY[0.5, 0.95, 0.99]) WITHIN GROUP
                       (ORDER BY extract(epoch FROM finished_at - created_at))
                       FILTER (WHERE finished_at IS NOT NULL),
                   max(extract(epoch FROM finished_at - created_at))::float
            FROM jobs WHERE created_at >= %s
            """,
            (since,),
        ).fetchone()
        alerts = conn.execute(
            """
            SELECT count(*),
                   count(*) FILTER (WHERE acknowledged_at IS NULL),
                   percentile_cont(ARRAY[0.5, 0.95]) WITHIN GROUP
                       (ORDER BY extract(epoch FROM acknowledged_at - created_at))
                       FILTER (WHERE acknowledged_at IS NOT NULL),
                   max(extract(epoch FROM acknowledged_at - created_at))::float,
                   max(escalation_level)
            FROM safety_alerts WHERE created_at >= %s
            """,
            (since,),
        ).fetchone()
    p = jobs[4] or [None, None, None]
    a = alerts[2] or [None, None]
    return {
        "ai_jobs": {
            "created": jobs[0],
            "done": jobs[1],
            "failed": jobs[2],
            "unfinished_at_end": jobs[3],
            "lag_s_p50": _round(p[0]),
            "lag_s_p95": _round(p[1]),
            "lag_s_p99": _round(p[2]),
            "lag_s_max": _round(jobs[5]),
        },
        "alerts": {
            "raised": alerts[0],
            "unacknowledged_at_end": alerts[1],
            "ack_s_p50": _round(a[0]),
            "ack_s_p95": _round(a[1]),
            "ack_s_max": _round(alerts[3]),
            "max_escalation_level": alerts[4],
        },
    }


HISTORY_SQL = """
-- Synthetic history: {days} past days x {per_day} visits (patients, visits, sessions,
-- ~11 answers each, approved reports, AI jobs, a system chat message, 2 percent resolved alerts,
-- ~30 audit events per visit). Bulk insert; the API is not involved.
CREATE TEMP TABLE h AS
SELECT gen_random_uuid() AS pid, gen_random_uuid() AS eid, gen_random_uuid() AS sid,
       gen_random_uuid() AS rid, n,
       (current_date - 1 - (n / {per_day}))::date AS vdate,
       mod(n, {per_day}) AS slot
FROM generate_series(0, {days} * {per_day} - 1) AS n;

INSERT INTO patients (id, clinic_id, patient_number, full_name, normalized_name, birth_year, sex,
                      preferred_language, mobile, created_at, updated_at)
SELECT pid, %(clinic)s, 'H' || lpad(n::text, 9, '0'),
       (ARRAY['Ramesh','Sunita','Kamla','Imran','Priya','Arjun','Meena','Suresh'])[1 + mod(n, 8)]
         || ' ' || (ARRAY['Verma','Sharma','Yadav','Qureshi','Gupta','Patel','Khan','Mishra',
                          'Joshi','Reddy','Iyer','Das'])[1 + mod(n / 8, 12)] || ' ' || n,
       lower((ARRAY['Ramesh','Sunita','Kamla','Imran','Priya','Arjun','Meena','Suresh'])
               [1 + mod(n, 8)]
         || ' ' || (ARRAY['Verma','Sharma','Yadav','Qureshi','Gupta','Patel','Khan','Mishra',
                          'Joshi','Reddy','Iyer','Das'])[1 + mod(n / 8, 12)] || ' ' || n),
       1940 + mod(n, 60), (ARRAY['female','male'])[1 + mod(n, 2)], 'hi',
       '8' || lpad(n::text, 9, '0'),
       vdate + time '09:00', vdate + time '09:00'
FROM h;

INSERT INTO encounters (id, clinic_id, patient_id, department_id, visit_date, token_number, status,
                        questionnaire_version_id, row_version, created_at, updated_at)
SELECT eid, %(clinic)s, pid, (%(depts)s::uuid[])[1 + mod(slot, 2)], vdate,
       'H-' || lpad(slot::text, 4, '0'), 'reviewed', (%(qvs)s::uuid[])[1 + mod(slot, 2)], 5,
       vdate + time '09:00', vdate + time '11:00'
FROM h;

INSERT INTO intake_sessions (id, clinic_id, encounter_id, code, channel, status, language,
                             respondent, identity_attempts, expires_at, started_at,
                             last_activity_at,
                             submitted_at, confirmed_question_ids, created_at, updated_at)
SELECT sid, %(clinic)s, eid, 'H' || lpad(n::text, 11, '0'), 'kiosk', 'submitted', 'hi',
       'patient', 0,
       vdate + time '11:00', vdate + time '09:05', vdate + time '09:15', vdate + time '09:15',
       '[]'::jsonb, vdate + time '09:00', vdate + time '09:15'
FROM h;

INSERT INTO intake_answers (id, clinic_id, encounter_id, intake_session_id, question_id,
                            answer_state, value, language, channel, created_at, input_mode)
SELECT gen_random_uuid(), %(clinic)s, eid, sid, q, 'answered',
       '{{"text": "synthetic"}}'::jsonb, 'hi', 'kiosk', vdate + time '09:10', 'typed'
FROM h, unnest(ARRAY['q_urgent','q_concern','q_onset','q_change','q_associated','q_history_any',
                     'q_meds_any','q_allergy_any','q_visits','q_other','q_extra']) AS q;

INSERT INTO intake_reports (id, clinic_id, encounter_id, status, opened_by_clinician_at,
                            created_at, updated_at)
SELECT rid, %(clinic)s, eid, 'approved', vdate + time '10:00', vdate + time '09:16',
       vdate + time '10:30'
FROM h;

INSERT INTO jobs (id, clinic_id, kind, encounter_id, status, attempts, max_attempts, run_after,
                  locked_at, payload, created_at, finished_at)
SELECT gen_random_uuid(), %(clinic)s, 'ai_draft', eid, 'done', 1, 3, vdate + time '09:15',
       vdate + time '09:15', '{{}}'::jsonb, vdate + time '09:15', vdate + time '09:16'
FROM h;

INSERT INTO encounter_messages (id, clinic_id, encounter_id, kind, body, urgent, created_at)
SELECT gen_random_uuid(), %(clinic)s, eid, 'system', 'Report approved (synthetic history).', false,
       vdate + time '10:30'
FROM h;

INSERT INTO safety_alerts (id, clinic_id, encounter_id, kind, reason, status, escalation_level,
                           acknowledged_at, resolved_at, action_note, created_at, updated_at)
SELECT gen_random_uuid(), %(clinic)s, eid, 'manual', 'synthetic history', 'resolved', 0,
       vdate + time '09:12', vdate + time '09:20', 'synthetic', vdate + time '09:11',
       vdate + time '09:20'
FROM h WHERE mod(n, 50) = 0;

INSERT INTO audit_events (id, clinic_id, actor_type, action, target_type, target_id, details,
                          created_at)
SELECT gen_random_uuid(), %(clinic)s, 'patient',
       (ARRAY['intake.answer_saved','report.view','encounter.view','patient.search',
              'auth.login','intake.start','report.pdf_download'])[1 + mod(k, 7)],
       'encounter', eid::text, '{{}}'::jsonb, vdate + time '09:00' + k * interval '1 minute'
FROM h, generate_series(1, 30) AS k;
"""


def seed_history(dsn: str, days: int, per_day: int) -> None:
    import psycopg

    database = urlsplit(dsn).path.lstrip("/")
    if not database.endswith("_perf"):
        raise SystemExit("--seed-history-days only runs against a scratch database named *_perf.")
    with psycopg.connect(dsn, application_name="medidesk-loadtest") as conn:
        clinic = conn.execute("SELECT id FROM clinics ORDER BY created_at LIMIT 1").fetchone()[0]
        pairs = conn.execute(
            "SELECT d.id, max(v.id::text)::uuid FROM departments d "
            "JOIN questionnaire_versions v ON v.questionnaire_id = d.questionnaire_id "
            "WHERE d.clinic_id = %s AND v.status = 'published' GROUP BY d.id ORDER BY d.id",
            (clinic,),
        ).fetchall()
        depts = ([p[0] for p in pairs] * 2)[:2]
        qvs = ([p[1] for p in pairs] * 2)[:2]
        sql = HISTORY_SQL.format(days=days, per_day=per_day)
        sql = "\n".join(line for line in sql.splitlines() if not line.startswith("--"))
        for statement in [part for part in sql.split(";") if part.strip()]:
            conn.execute(statement, {"clinic": clinic, "depts": depts, "qvs": qvs})
        conn.commit()
        conn.autocommit = True
        conn.execute("ANALYZE")
    print(f"Seeded {days * per_day} historical visits ({days} days x {per_day}).")


# ---------------------------------------------------------------------------
# Run and report
# ---------------------------------------------------------------------------


def summarize(world: World, sampler: DbSampler | None, measured_s: float) -> dict:
    rec = world.rec
    endpoints = {}
    total_steady = 0
    for name, samples in sorted(rec.samples.items()):
        steady = [s for s in samples if s.t >= rec.measure_from]
        lat = [s.ms for s in steady]
        errors = [s for s in samples if not s.ok]
        total_steady += len(steady)
        endpoints[name] = {
            "count": len(samples),
            "steady_count": len(steady),
            "errors": len(errors),
            "error_rate": round(len(errors) / len(samples), 4) if samples else 0.0,
            "error_codes": dict(Counter(f"{s.status}:{s.code}" for s in errors)),
            "p50_ms": round(pct(lat, 0.50), 1) if lat else None,
            "p95_ms": round(pct(lat, 0.95), 1) if lat else None,
            "p99_ms": round(pct(lat, 0.99), 1) if lat else None,
            "max_ms": round(max(lat), 1) if lat else None,
            "rps": round(len(steady) / measured_s, 2) if measured_s else None,
        }
    all_samples = [s for samples in rec.samples.values() for s in samples]
    steady_all = [s.ms for s in all_samples if s.t >= rec.measure_from]
    result = {
        "endpoints": endpoints,
        "overall": {
            "requests": len(all_samples),
            "errors": sum(1 for s in all_samples if not s.ok),
            "steady_requests": total_steady,
            "steady_rps": round(total_steady / measured_s, 2) if measured_s else None,
            "p50_ms": round(pct(steady_all, 0.5), 1) if steady_all else None,
            "p95_ms": round(pct(steady_all, 0.95), 1) if steady_all else None,
            "p99_ms": round(pct(steady_all, 0.99), 1) if steady_all else None,
            "max_ms": round(max(steady_all), 1) if steady_all else None,
        },
        "counters": dict(world.counters),
    }
    if sampler is not None and sampler.rows:
        rows = sampler.rows
        result["db_connections"] = {
            "max_total": max(r[1] for r in rows),
            "mean_total": round(statistics.mean(r[1] for r in rows), 1),
            "max_active": max(r[2] for r in rows),
            "mean_active": round(statistics.mean(r[2] for r in rows), 2),
            "p95_active": pct([r[2] for r in rows], 0.95),
            "max_idle_in_transaction": max(r[3] for r in rows),
            "max_lock_waits": max(r[4] for r in rows),
        }
    return result


def print_report(result: dict, args: argparse.Namespace) -> None:
    print()
    print(
        f"Level: {args.patients} concurrent patients, {args.staff} staff screens, "
        f"{args.clinicians} clinicians, {args.desks} registration desks; "
        f"{args.duration}s measured after {args.ramp_up}s ramp-up"
    )
    header = (
        f"{'endpoint':<42}{'n':>7}{'err%':>7}{'p50':>8}{'p95':>8}{'p99':>8}{'max':>8}{'rps':>7}"
    )
    print(header)
    print("-" * len(header))
    for name, e in result["endpoints"].items():

        def f(v):
            return "-" if v is None else f"{v:.0f}"

        print(
            f"{name[:41]:<42}{e['count']:>7}{e['error_rate'] * 100:>6.1f}%"
            f"{f(e['p50_ms']):>8}{f(e['p95_ms']):>8}{f(e['p99_ms']):>8}{f(e['max_ms']):>8}"
            f"{(e['rps'] or 0):>7.2f}"
        )
        if e["error_codes"]:
            print(f"{'':<4}errors: {e['error_codes']}")
    o = result["overall"]
    print("-" * len(header))
    print(
        f"overall: {o['requests']} requests, {o['errors']} errors, steady {o['steady_rps']} req/s, "
        f"p50 {o['p50_ms']} ms, p95 {o['p95_ms']} ms, p99 {o['p99_ms']} ms, max {o['max_ms']} ms"
    )
    print(f"counters: {result['counters']}")
    for key in ("db_connections", "ai_jobs", "alerts"):
        if key in result:
            print(f"{key}: {result[key]}")


async def run(args: argparse.Namespace) -> dict:
    rec = Recorder()
    world = World(
        args=args,
        rec=rec,
        stop=asyncio.Event(),
        visits=asyncio.Queue(maxsize=max(4, args.patients // 2)),
    )
    apis: list[Api] = []

    def new_api() -> Api:
        api = Api(args.base_url, rec, args.timeout)
        apis.append(api)
        return api

    # Setup: sign in every simulated screen (scrypt is deliberately slow; done up front).
    admin = new_api()
    await admin.login("admin.demo", args.password)
    departments = (await admin.call("GET /departments (setup)", "GET", "/departments")).json()
    items = departments["items"] if isinstance(departments, dict) else departments
    world.departments = [d["id"] for d in items if d.get("is_active", True)]

    desks = [new_api() for _ in range(args.desks)]
    for api in desks:
        await api.login("reception.demo", args.password)
    assist = new_api()
    await assist.login("nurse.demo", args.password)
    clinicians = [new_api() for _ in range(args.clinicians)]
    for api in clinicians:
        await api.login("lead.demo", args.password)
    pages = ["queue", "reviews", "queue", "dashboard", "messages"]
    users = {
        "queue": "reception.demo",
        "reviews": "doctor.demo",
        "dashboard": "admin.demo",
        "messages": "nurse.demo",
    }
    screens = []
    for i in range(args.staff):
        page = pages[i % len(pages)]
        api = new_api()
        await api.login(users[page], args.password)
        screens.append((api, page))
    station = new_api()
    await station.login("nurse.demo", args.password, alert_station=True)
    patients = [new_api() for _ in range(args.patients)]

    sampler = DbSampler(libpq_dsn(args.pg_dsn)) if args.pg_dsn else None
    run_started_wall = datetime.now(UTC)
    if sampler:
        sampler.start()
    started = time.perf_counter()
    rec.measure_from = started + args.ramp_up

    tasks = [asyncio.create_task(registration_desk(world, api)) for api in desks]
    tasks += [asyncio.create_task(clinician(world, api)) for api in clinicians]
    tasks += [asyncio.create_task(staff_screen(world, api, page)) for api, page in screens]
    tasks.append(asyncio.create_task(alert_station(world, station)))

    async def ramp_patients() -> None:
        for i, api in enumerate(patients):
            tasks.append(asyncio.create_task(patient_slot(world, api, assist)))
            if args.ramp_up and i < len(patients) - 1:
                await asyncio.sleep(args.ramp_up / len(patients))

    await ramp_patients()
    remaining = started + args.ramp_up + args.duration - time.perf_counter()
    while remaining > 0:
        await asyncio.sleep(min(remaining, 30))
        remaining = started + args.ramp_up + args.duration - time.perf_counter()
        print(
            f"  t={time.perf_counter() - started:5.0f}s"
            f" submitted={world.counters['intakes_submitted']}"
            f" approved={world.counters['reports_approved']}"
            f" requests={sum(len(v) for v in rec.samples.values())}",
            flush=True,
        )
    measured_end = time.perf_counter()
    world.stop.set()
    done, pending = await asyncio.wait(tasks, timeout=30)
    for task in pending:
        task.cancel()
    if sampler:
        sampler.stop()
    # Samples after the end of the measured window are not steady state.
    for samples in rec.samples.values():
        samples[:] = [s for s in samples if s.t <= measured_end]
    result = summarize(world, sampler, measured_end - rec.measure_from)
    if args.pg_dsn:
        await asyncio.sleep(args.settle)  # let the worker finish queued drafts
        result.update(db_outcomes(libpq_dsn(args.pg_dsn), run_started_wall))
    result["parameters"] = {k: v for k, v in vars(args).items() if k not in ("password", "pg_dsn")}
    for api in apis:
        await api.close()
    return result


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8002")
    parser.add_argument("--password", default=os.environ.get("DEMO_PASSWORD", DEFAULT_PASSWORD))
    parser.add_argument("--patients", type=int, default=20, help="concurrent intake sessions")
    parser.add_argument("--staff", type=int, default=20, help="open staff screens polling badges")
    parser.add_argument("--clinicians", type=int, default=0, help="default: max(2, patients/10)")
    parser.add_argument("--desks", type=int, default=0, help="default: max(2, patients/10)")
    parser.add_argument("--duration", type=int, default=300, help="measured seconds after ramp-up")
    parser.add_argument("--ramp-up", type=int, default=60)
    parser.add_argument("--think-min", type=float, default=4.0, help="seconds per patient screen")
    parser.add_argument("--think-max", type=float, default=12.0)
    parser.add_argument("--desk-think-min", type=float, default=5.0)
    parser.add_argument("--desk-think-max", type=float, default=15.0)
    parser.add_argument("--review-think-min", type=float, default=20.0)
    parser.add_argument("--review-think-max", type=float, default=60.0)
    parser.add_argument("--assisted-share", type=float, default=0.15)
    parser.add_argument("--alert-share", type=float, default=0.05)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--settle", type=float, default=10.0, help="wait before reading AI lag")
    parser.add_argument("--pg-dsn", default=os.environ.get("PERF_DSN", ""))
    parser.add_argument("--seed-history-days", type=int, default=0)
    parser.add_argument("--history-per-day", type=int, default=800)
    parser.add_argument("--seed", type=int, default=None, help="random seed")
    parser.add_argument("--json", default="", help="write the results to this file")
    args = parser.parse_args(argv)
    args.clinicians = args.clinicians or max(2, args.patients // 10)
    args.desks = args.desks or max(2, args.patients // 10)
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.seed is not None:
        random.seed(args.seed)
    if args.seed_history_days:
        if not args.pg_dsn:
            raise SystemExit("--seed-history-days needs --pg-dsn.")
        seed_history(libpq_dsn(args.pg_dsn), args.seed_history_days, args.history_per_day)
        return 0
    result = asyncio.run(run(args))
    print_report(result, args)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2, default=str)
    errors = result["overall"]["errors"]
    return 1 if errors and errors / max(1, result["overall"]["requests"]) > 0.01 else 0


if __name__ == "__main__":
    sys.exit(main())
