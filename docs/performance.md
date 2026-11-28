# MediDesk AI — load and performance test (busy OPD morning peak)

Work package PERF, 2026-11-18. Covers PRD NFR-1 (one Facility, up to 1,500 OPD Encounters a
day, 20 concurrent patient sessions, 30 concurrent Staff Users — to be sized for the morning
peak), the AI-draft latency target (NFR-3), the near-real-time polling of AD-17 / section 3.2 of
[architecture.md](architecture.md), SM-7 (Safety Alert acknowledgement time) and the hardware
sizing in [deployment.md](deployment.md) section 2 (300–800 patients a day).

> Synthetic data only, on a developer PC, against a scratch database. These numbers show where
> the limits and bottlenecks are; they are **not** a substitute for a load test on the real
> pilot server and network (see section 8).

**Result in short.** One API process (one uvicorn worker, AD-16) on this PC carried 120
concurrent patient intakes plus 40 polling staff screens, 12 clinicians, 12 registration desks
and an Alert Station — about 30 requests per second, roughly 4× the total request rate and more
than 10× the patient-intake traffic of the NFR-1 morning peak — with **no errors** and an
overall p95 of 51 ms after the fixes below, using about a third of one CPU core. Three findings:

1. **Review queue** (`GET /reviews`): an N+1 query pattern plus a query that hash-joined every
   visit ever made with every report on each poll. At 120 patients it reached p95 648 ms and
   failed 7 times with HTTP 500 (`DiskFull`: PostgreSQL ran out of shared memory for the parallel
   hash join in the 64 MB `/dev/shm` of the development container). Fixed: p95 95 ms, no errors.
2. **Overload cliff.** Pushed far beyond any OPD (300 patients answering every 1–3 s), the API
   with 30 database connections **stalled** — CPU idle, 743 requests failing after 30–60 s —
   because a patient request holds a connection while waiting for a thread, and the thread pool
   (40) was larger than the connection pool. Fixed by sizing the pool above the thread count:
   the same load then ran at **95 requests/s with no errors** (slow, p95 2.6 s, as expected when
   CPU-bound). The code-level cause is for the lead (section 5).
3. **Growth over months**: four polled queries still scan whole tables and slow down as history
   accumulates; they need indexes (section 6, for the lead — no migration written here).

---

## 1. Method

### 1.1 Isolation

The test never touched the demo installation (API on port 8000, database `medidesk`):

| | Used for the test |
| --- | --- |
| Database | `medidesk_perf` on the same PostgreSQL 18.6 container (`medidesk-db-1`), created with `CREATE DATABASE`, migrated with `alembic upgrade head`, seeded with `python -m scripts.seed_demo`, **dropped afterwards** |
| API | a second uvicorn process on `127.0.0.1:8002` (`DATABASE_URL` = `.env` URL with database `medidesk_perf`, `DEMO_MODE=true`, `AI_PROVIDER=mock`, background AI worker on), stopped afterwards |
| Load generator | `backend/scripts/load_test.py` (asyncio + httpx, already a dependency; no new packages), on the same PC |

### 1.2 Six months of history first

A new database is unrealistically fast: every "scan the whole table" query is cheap when the
table is empty. Before the runs, `load_test.py --seed-history-days 180 --history-per-day 800`
bulk-inserted six months of synthetic history (refuses to run unless the database name ends in
`_perf`):

| Table | Rows |
| --- | ---: |
| patients, encounters, intake sessions, intake reports, AI jobs, chat (system) messages | 144,000 each |
| intake answers | 1.58 million |
| audit events | 4.32 million |
| resolved safety alerts | 2,880 |

The database was 1.6 GB after seeding. All runs below include this history; the live runs add
their own visits on top (today's date), so later runs also see a larger "today".

### 1.3 Scenario (one OPD morning peak)

All actors run at the same time, each with its own HTTP connection and cookie jar, like
separate devices:

| Actor | What it does | How many |
| --- | --- | --- |
| Registration desk | `POST /patients/search` → `POST /patients` (confirms a possible-duplicate warning when it appears, as staff would) → `POST /encounters` (token + Intake Code); 5–15 s between patients | patients ÷ 10 (min 2) |
| Patient (kiosk or own phone, 50/50) | `POST /intake/start` (code + year of birth) → `POST /intake/consent` → one `PUT /intake/answers/{id}` per screen following `next_question_id` (10–12 screens of the sample questionnaire, with branching) → `GET /intake/session` → `POST /intake/confirm` (critical answers) → `POST /intake/submit`. Think time 4–12 s per screen. 15 % of visits are staff-assisted instead (`POST /intake/staff-start`, `read_back_confirmed`). 5 % answer chest pain / breathlessness, which opens a Safety Alert | "concurrent patients" = intake slots in use at once |
| Clinician (approver) | `GET /reviews` → `GET /encounters/{id}/review` → polls the review every 5 s while the AI job is queued or running (like the review page) → `use-draft` when a newer AI draft is offered → 20–60 s reading → `POST /reports/{id}/approve` → `GET /reports/{id}/pdf` | patients ÷ 10 (min 2) |
| Staff screen | every 15 s `GET /alerts/summary` and `GET /messages/unread` (badges, `X-Background-Request: 1`) plus the page kept open: OPD queue (`GET /encounters`, 15 s), review queue (30 s), dashboard (30 s) or message threads (15 s) | 20 / 30 / 40 |
| Alert Station (`alert_station` sign-in) | `GET /alerts?status=active` + `GET /alerts/summary` every 5 s; acknowledges each new alert after 10–50 s, attends after 10–30 s more, resolves with a note after 15–45 s more | 1 |

Each level ran 60 s ramp-up (patients start one after another) and then **300 s measured**;
latencies in the tables are from the measured window only, errors are counted over the whole
run. Staff sign in once at setup (scrypt is deliberately slow; sign-in is not part of the mix).

**Think time is compressed.** Real patients need 20–40 s per screen on a kiosk; the script uses
4–12 s. One simulated patient therefore sends about 3× the requests of a real one, so each level
is harsher than its patient count suggests:

| Level | Concurrent patients | Staff screens | Patients finishing intake | Equivalent real load |
| --- | ---: | ---: | --- | --- |
| L1 | 20 | 20 | ~8 per minute | NFR-1 "20 concurrent sessions" (the daily average), at ~3× the request rate |
| L2 | 60 | 30 | ~25 per minute | NFR-1 sized for the morning peak (3× average, ~350 registrations per hour), at ~3× the request rate |
| L3 | 120 | 40 | ~50 per minute | about 2× the NFR-1 peak at ~3× the request rate (~3,000 intakes an hour — more than a whole busy day at the 300–800-patient OPD of deployment.md in one hour) |
| L4 (saturation probe) | 300 | 40 | think time 1–3 s | far beyond any OPD; shows where one process saturates |

### 1.4 Rate limits (not disabled)

The intake-start limiter counts **failed** attempts per client address (wrong code or year of
birth; 20 per 10 minutes). All simulated patients come from `127.0.0.1`, but they always use a
valid code and year of birth, so no attempt fails and the limiter never triggers; it stayed
enabled. A 429 would have been reported as an error (none occurred). The login limiter likewise
counts failures only. Note for real sites: behind Docker Desktop on Windows all phones share one
address (deployment.md section 2), so many patients mistyping codes at once can still hit the
shared limit — that is a deployment issue, not a capacity one.

### 1.5 What was measured

- **Latency** per endpoint, client-side (request sent → full response read), p50 / p95 / p99 /
  max, plus count, errors (any unexpected status or connection error) and requests per second.
- **AI job queue lag**: from the `jobs` table, `finished_at − created_at` of every AI-draft job
  created during the run (submit → AI draft done). The provider is the deterministic mock, so
  this is the queue + worker overhead, not hosted-model latency.
- **Database connections of the API**: `pg_stat_activity` sampled every second (total, active,
  idle in transaction, waiting on a lock), excluding the sampler.
- **Safety Alert acknowledgement time** (`acknowledged_at − created_at`, the SM-7 measure) and the
  highest escalation level reached. The simulated nurse waits 10–50 s on purpose, so this mainly
  proves the station shows new alerts promptly under load.
- **CPU and memory**: the API process (Windows performance counters, % of one core) and the
  database container (`docker stats`) every 4 s.
- **Per-request SQL and profile**: a one-off in-process run (FastAPI `TestClient` against the
  scratch database) counting SQL statements per endpoint with a SQLAlchemy event listener, and
  `cProfile` around 104 answer saves.

### 1.6 Hardware and software of this PC

| | |
| --- | --- |
| CPU | 13th Gen Intel Core i5-13400F, 10 cores / 16 threads, 2.5 GHz base |
| Memory | 15.8 GB |
| OS | Windows 11 Pro (build 26300) |
| Database | PostgreSQL 18.6 in Docker Desktop (WSL 2), development `docker-compose.yml`: default settings (`shared_buffers` 128 MB, `max_connections` 100, `/dev/shm` 64 MB) |
| API | Python 3.12, one uvicorn process, no `--reload`, uvicorn access log on (production turns it off), app request log at INFO |
| Load generator | same PC, same CPU (it competes with the server — a conservative setup) |

Docker Desktop adds about 1 ms per database round trip (the API runs on Windows, the database in
the WSL 2 VM). The profile shows that waiting for PostgreSQL is most of each request's time
(section 3.1), so a Linux server with the API and database on the same host should be faster,
not slower.

---

## 2. Results

"Before" = the code as it was at the start of this work package; "after" = with the fixes of
section 3 (a final run of each level after all fixes; an intermediate run with only part of the
fixes is not shown). Same script, same random seeds, same server settings. Each run adds its own
visits to "today", so later runs face a slightly longer queue — the "after" runs are not
favoured.

### 2.1 Summary per level

| Level | | Requests | Steady req/s | Errors | p50 ms | p95 ms | p99 ms | max ms | Intakes submitted | Reports approved | AI lag p95 (s) | DB connections max (active max) | API CPU mean / max (% of 1 core) | DB CPU mean / max |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| L1 — 20 patients, 20 screens | before | 2,680 | 7.7 | 0 | 25 | 80 | 159 | 213 | 45 | 10 | 2.0 | 10 (5) | – | – |
| | **after** | 2,680 | 7.7 | **0** | 25 | **43** | **72** | **83** | 47 | 14 | 2.0 | 7 (3) | 9 / 14 | 7 / 20 |
| L2 — 60 patients, 30 screens | before | 5,705 | 16.7 | 2 | 26 | 78 | 188 | 950 | 136 | 48 | 2.0 | 10 (4) | – | – |
| | **after** | 5,789 | 16.9 | **0** | 26 | **50** | **77** | **137** | 137 | 54 | 1.9 | 14 (2) | 19 / 26 | 12 / 30 |
| L3 — 120 patients, 40 screens | before | 9,990 | 29.4 | 7 | 28 | 115 | 234 | 1,291 | 282 | 103 | 1.9 | 16 (10) | – | – |
| | **after** | 10,047 | 29.6 | **0** | 26 | **51** | **75** | **132** | 278 | 105 | 2.0 | 21 (2) | 31 / 40 | 22 / 44 |
| | **final code** (confirmation) | 10,077 | 29.6 | **0** | 26 | **48** | **72** | **138** | 275 | 104 | 1.9 | 28 (3) | 31 / 40 | 21 / 37 |
| L4 — 300 patients, think 1–3 s, 40 screens, 30 desks, 30 clinicians (saturation probe, after) | pool 20 + 10 | 5,146 | 1.7 | **743** | 60,010 | 60,028 | 85,837 | 119,945 | 58 | 89 | 2.0 | 31 (3), 30 idle in transaction | 4 / 69 (stalled) | 2 / 37 |
| | **pool 40 + 10** | 22,983 | **95.4** | **0** | 1,517 | 2,561 | 3,299 | 6,170 | 920 | 390 | 6.7 | 51 (4) | ≈ 115 (saturated) | 50 / 95 |

AI jobs: every submitted intake got an AI draft at every level (0 failed, 0 left in the queue).
Safety Alerts: 2–23 raised per run, all shown on the Alert Station at its next poll,
acknowledged after the simulated 10–50 s (p95 24–50 s), highest escalation level 0. API memory
stayed at 160–175 MB (≤ 230 MB at L4). "Final code" is one more L3 run with exactly the code and
pool defaults delivered (final F-1 query form, pool 40 + 10); its `GET /reviews` was p50 45 /
p95 65 ms (vs 69 / 95 in the "after" run). CPU of "before" runs was not sampled. L4 measured 240 s
(pool 20 + 10) and 180 s (pool 40 + 10) after the ramp-up. L1–L3 never used more than ~20
connections, so their results are the same with the final pool default (40 + 10).

**L4 — where one process ends.** With 300 simulated patients answering every 1–3 s the offered
load (~120 requests/s) is above what one Python process can serve. With the pool at 20 + 10 the
API did not slow down gracefully, it **stalled**: CPU fell to ~4 %, all 30 connections sat
"idle in transaction", 446 requests failed on the server with `QueuePool limit … timed out` after 30 s and
the client saw 60-s timeouts (cause and fix: F-5). With the pool at 40 + 10 the same load ran
at **95 requests/s with no errors**: the API process was CPU-bound at ≈ 115 % of one core (the
GIL), latency rose to p95 2.6 s, and the AI queue lag rose to p95 6.7 s because the worker thread
shares that CPU. **≈ 95 requests/s is the capacity of one API process on this PC** — about 12×
the NFR-1 peak's total request rate (≈ 8 req/s: ~2 from intakes, ~1 from registration and
review, ~5 from 30–40 open staff screens polling).

### 2.2 Key endpoints, p95 in ms (before → after)

| Endpoint | Polled / used by | L1 | L2 | L3 |
| --- | --- | --- | --- | --- |
| `PUT /intake/answers/{id}` | every patient screen (NFR-2: p95 < 1 s) | 71 → **38** | 58 → **38** | 80 → **37** |
| `POST /intake/submit` | end of intake (NFR-3: < 2 s) | 42 → **38** | 57 → **45** | 186 → **62** |
| `GET /reviews` (clinician) | between patients | 184 → **71** | 360 (2 × 500) → **86** | 648 (7 × 500) → **95** |
| `GET /reviews` (open review-queue screen) | every 30 s | 200 → **74** | 247 → **91** | 579 → **82** |
| `GET /alerts?status=active` | Alert Station, every 5 s | 67 → **44** | 138 → **49** | 183 → **51** |
| `GET /alerts/summary` | every staff screen, 15 s | 59 → **33** | 65 → **40** | 72 → **35** |
| `GET /messages/unread` | every staff screen, 15 s | 33 → **28** | 43 → **31** | 78 → **38** |
| `GET /messages/threads` | messages page, 15 s | 79 → **80** | 80 → **84** | 176 → **90** |
| `POST /patients/search` | registration | 85 → **56** | 84 → **64** | 116 → **55** |
| `GET /encounters` (OPD queue) | registration screens, 15 s | 30 → **25** | 49 → **30** | 81 → **44** |
| `POST /reports/{id}/approve` | clinician | 74 → **42** | 75 → **58** | 77 → **49** |
| `GET /reports/{id}/pdf` | after approval | 45 → **42** | 87 → **50** | 102 → **47** |

Endpoints that were not changed also got faster at L2/L3: with the review queue no longer
hogging the database (parallel hash joins of 144,000 rows several times a minute) and no
connection churn, everything else waits less.

### 2.3 All endpoints at L3 after the fixes (120 patients, 40 staff screens, 12 clinicians, 12 desks)

| Endpoint | Requests | Errors | p50 ms | p95 ms | p99 ms | max ms | req/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `PUT /intake/answers/{qid}` | 3,680 | 0 | 23 | 37 | 56 | 101 | 11.75 |
| `GET /alerts/summary` (staff screens) | 957 | 0 | 21 | 35 | 49 | 69 | 2.66 |
| `GET /messages/unread` | 957 | 0 | 25 | 38 | 50 | 91 | 2.66 |
| `POST /patients/search` | 437 | 0 | 42 | 55 | 71 | 82 | 1.19 |
| `POST /patients` | 437 | 0 | 22 | 40 | 54 | 113 | 1.19 |
| `POST /patients` (duplicate warning confirmed) | 62 | 0 | 22 | 29 | 60 | 78 | 0.13 |
| `POST /encounters` | 437 | 0 | 32 | 50 | 58 | 86 | 1.19 |
| `GET /encounters` (OPD queue) | 382 | 0 | 23 | 44 | 57 | 84 | 1.06 |
| `POST /intake/consent` | 375 | 0 | 31 | 47 | 62 | 92 | 1.04 |
| `POST /intake/start` | 324 | 0 | 29 | 46 | 62 | 76 | 0.87 |
| `GET /intake/session` | 283 | 0 | 19 | 36 | 48 | 67 | 0.94 |
| `POST /intake/confirm` | 278 | 0 | 33 | 50 | 89 | 106 | 0.93 |
| `POST /intake/submit` | 278 | 0 | 38 | 62 | 102 | 132 | 0.93 |
| `GET /messages/threads` | 192 | 0 | 42 | 90 | 104 | 115 | 0.53 |
| `GET /encounters/{id}/review` | 117 | 0 | 42 | 66 | 80 | 82 | 0.30 |
| `GET /reviews` (clinician) | 117 | 0 | 69 | 95 | 122 | 123 | 0.30 |
| `POST /reports/{id}/approve` | 105 | 0 | 32 | 49 | 60 | 62 | 0.30 |
| `GET /reports/{id}/pdf` | 105 | 0 | 37 | 47 | 54 | 64 | 0.30 |
| `GET /dashboard/today` | 96 | 0 | 17 | 27 | 38 | 60 | 0.27 |
| `GET /reviews` (review-queue screen) | 96 | 0 | 68 | 82 | 99 | 121 | 0.27 |
| `GET /alerts?status=active` (Alert Station) | 72 | 0 | 31 | 51 | 60 | 65 | 0.20 |
| `GET /alerts/summary` (Alert Station) | 72 | 0 | 14 | 26 | 50 | 75 | 0.20 |
| `POST /intake/staff-start` | 60 | 0 | 30 | 46 | 51 | 53 | 0.16 |
| `POST /alerts/{id}/acknowledge` / `attend` / `resolve` | 22 / 21 / 17 | 0 | 26–31 | 36–54 | 38–78 | 39–84 | 0.07 |
| **All** | **10,047** | **0** | **26** | **51** | **75** | **132** | **29.57** |

The review page's 5-second AI-job poll was hardly exercised at L3: the mock AI draft was
ready (≈ 1–2 s) before clinicians opened the review.

### 2.4 Against the PRD targets

| Target | Result on this PC |
| --- | --- |
| NFR-1: 1,500 visits/day, 20 concurrent patient sessions, 30 staff — sized for the morning peak | Met with margin: L2 (≈ NFR-1 peak) and L3 (≈ 2× peak), both at 3× real request rate, ran without errors |
| NFR-2: answer save p95 ≤ 1 s | 37–38 ms server + LAN-local client (hospital Wi-Fi and TLS not included) |
| NFR-3: submit ≤ 2 s with a Basic Draft; AI draft p95 ≤ 60 s | Submit p95 45–62 ms; AI draft p95 ≈ 2 s with the mock provider (hosted provider not tested) |
| NFR-4: phone first screen ≤ 5 s on slow 3G | Not measured (front-end / network test) |
| SM-7 / FR-41: alert shown promptly, escalation at 2 min | Alerts appeared on the next 5-s station poll under every load; no escalation |

---

## 3. Bottlenecks found and fixed

All fixes are query-level or pool settings; behaviour, permissions and API responses are
unchanged, and the full backend suite passes (section 7).

| # | Where | Problem (measured) | Fix |
| --- | --- | --- | --- |
| F-1 | `services/report_service.py` `review_queue` (`GET /reviews`, polled by every review-queue screen every 30 s and by clinicians between patients) | The filter `status IN (review statuses) OR report.status = 'needs_rereview'` sat across the outer join, so PostgreSQL hash-joined **all** 144,000 visits with all 144,000 reports on every call (46 ms for the count alone, run twice per call — count and page). Then 4–5 extra queries per row (patient, department, latest intake session, current report version, open-alert count): about 100 statements for a full page of 25. p50 123–207 ms, p95 up to 648 ms, and 7 HTTP 500s at L3: the parallel hash join needs dynamic shared memory and the development container's 64 MB `/dev/shm` ran out (`DiskFull: could not resize shared memory segment`) | The visits are now selected as `id IN (visits of this Facility in a review status UNION ALL visits whose report needs re-review)` (same rows: a report belongs to exactly one visit; the cancelled filter stays), the count no longer joins reports, and patients, departments, report versions, latest sessions (`DISTINCT ON`, same order as before) and open-alert counts are loaded once per page. 11 statements per call; the count went 46 → 8 ms (the review-status branch uses `ix_encounters_queue`; only the small `intake_reports` scan remains). No parallel hash join any more, so no shared-memory failures. The load runs of section 2 used an intermediate form of this query (`status IN (…) OR id IN (re-review subquery)`, 17–21 ms); the final form was confirmed with an extra L3 run (section 2.1) |
| F-2 | `api/routes/safety.py` `list_alerts` (`GET /alerts`, the Alert Station every 5 s) | `alert_item` fetched encounter, patient, department, rule, triggering answer, questionnaire version and the active session's channel one by one: about 5 statements per active alert (roughly 55 with 10 active alerts); station p50 grew with the number of open alerts (34 ms at L1 before; 92 ms in an intermediate run with more alerts left open) | Rows are loaded in six batch queries before building the page (they then come from the session's identity map) and the locations in one query. 14 statements with 10 active alerts; p50 36 ms at L1 with about 10 active alerts. Single-alert responses are unchanged |
| F-3 | `api/routes/intake.py` `save_answer` (`PUT /intake/answers/{id}`, the most frequent request: ~37 % of all traffic) | Re-read all current answers after saving, although the only change is the row just written (the intake session row is locked for the whole request) | The in-memory map is updated with the saved row; 10 → 9 statements per save. Response unchanged |
| F-4 | `db/session.py` connection pool | SQLAlchemy defaults (5 connections + 10 overflow). FastAPI runs sync endpoints in a 40-thread pool and each request holds a connection until it ends: at L3 the API reached its limit of 15 (16 sampled, with the AI worker's connection), and every connection beyond 5 was closed when returned and reopened on the next burst (connection set-up on each burst; in production also two log lines each, `log_connections=on`) | `pool_size` 40, `max_overflow` 10 (see F-5 for why above 40), `pool_timeout` 30 s (unchanged default), overridable with `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`. Connections are opened on demand: at L3 the API and worker held a steady 21 (no new connections during bursts). Worst case 50 + the AI worker's 4 — under `max_connections` 100. `get_db` also no longer builds a new `sessionmaker` per request |
| F-5 | `db/session.py` pool size vs. thread pool (found at L4) | FastAPI runs each sync dependency and the sync endpoint as separate hops on AnyIO's 40-thread pool. The patient dependency `get_intake_session` (`X-Intake-Token`) locks the intake session row (`SELECT … FOR UPDATE`) and keeps that connection and transaction open while the request waits for a thread to run the endpoint. When more requests arrive than one process can serve, all 40 threads end up waiting for a connection (in their first dependency) while all connections are held by requests waiting for a thread: nothing runs until `pool_timeout` (30 s) fails them. Measured with 20 + 10 connections at L4: CPU ~4 %, 30 connections idle in transaction, 446 server-side pool time-outs, 743 failed requests in total | Pool (40 + 10 = 50) larger than the thread pool (40): threads always find a connection, so work continues and overload shows as queueing (L4: 95 req/s, 0 errors). This removes the stall seen, but it is a mitigation, not a cure: the cross-hop connection hold remains (lead action in section 5) |

Effect at L3 (120 patients), before → after: overall p95 115 → 51 ms, p99 234 →
75 ms, max 1,291 → 132 ms, errors 7 → 0; `GET /reviews` p95 648 →
95 ms; `POST /intake/submit` p95 186 → 62 ms;
`PUT /intake/answers` p95 80 → 37 ms. With the final code (confirmation run): overall p95 48 ms,
`GET /reviews` p95 65 ms.

Looked at and left alone (fine at these volumes): sign-in lockout queries (use the
`ix_audit_events_action_time` index from migration 0005: 0.03 ms on 4.3 million audit rows),
`/alerts/summary` counts (`ix_safety_alerts_open`), the OPD queue and dashboard (`ix_encounters_queue`),
the AI worker (`FOR UPDATE SKIP LOCKED` on `ix_jobs_status_run_after`), `user_sessions` updates on
every request (99.9 % HOT updates, table stays small), the PDF (≈ 35–40 ms, CPU-light).

### 3.1 Per-request cost after the fixes (in-process profile, scratch database with history)

| Endpoint | SQL statements | Median ms (in-process) |
| --- | ---: | ---: |
| `PUT /intake/answers/{id}` | 9 | 15–22 |
| `GET /intake/session` | 12 | 16 |
| `POST /intake/consent` | 16 | 22 |
| `POST /intake/submit` (incl. Basic Draft + job enqueue) | 37 | 44 |
| `POST /encounters` | 23 | 30 |
| `POST /patients` / `POST /patients/search` | 11 / 7 | 20 / 31 |
| `GET /reviews` (25 rows, ~1,500 visits waiting) | 11 | 43 |
| `GET /encounters/{id}/review` | 23 | 41–49 |
| `GET /alerts` (10 active alerts) | 14 | 22 |
| `GET /alerts/summary` / `GET /messages/unread` | 6 / 5 | 13 / 22 |
| `GET /messages/threads` | 7 | 37 |
| `POST /reports/{id}/approve` / PDF | 16 / 12 | 26 / 35 |
| Sign-in (scrypt) | 8 | 345 |

Every staff request starts with 4 statements for the session (look up the session, user and
Facility, then `UPDATE user_sessions` + commit for the idle timer and presence). The cProfile of
104 answer saves shows about 60 % of the endpoint's time waiting for PostgreSQL (socket
`select`); the rest is SQLAlchemy, FastAPI/pydantic and the test client. The API is bound by
database round trips, not by CPU.

---

## 4. Database observations

### 4.1 Connections

See the "DB connections" column of the results table. Up to L3 the sampled number of *active*
statements stayed at 0–1 most of the time (mean ≤ 0.3); there were no lock waits. PostgreSQL is
never the busy side: connections are mostly "idle in transaction" (up to 13 at L3) — held by a
request while Python works or while the request waits for a thread (F-5). At L4 with the final
pool all 50 connections were in that state while PostgreSQL itself averaged half a core.

### 4.2 AI job queue

Every submitted intake got its AI draft; none failed. Submit → AI draft done was p50 ≈ 1 s,
p95 ≈ 2 s and max ≈ 2.1 s at every level, i.e. it is the worker's poll interval
(`AI_WORKER_POLL_SECONDS` = 2) — the mock provider takes milliseconds and the worker drains the
queue between polls (282 jobs in 6 minutes at L3 never built a backlog). At L4 (≈ 5 submissions
a second) the lag rose to p95 6.7 s, max 8.5 s, because the worker thread shares the saturated
API process's CPU. With a hosted provider add its latency per job: the worker runs jobs one after
another, so it is busy `submissions per second × provider seconds per job` of the time, and the
queue grows without limit once that reaches 1. At NFR-1's peak (~0.1 submissions/s) a provider
answering in 10 s already keeps the worker ~100 % busy — **measure this before enabling a hosted
provider**; a second worker process (AQ-9) or concurrent jobs would then be needed.

### 4.3 Safety Alerts

All alerts raised during each run were picked up by the Alert Station on its next 5-second poll
and acknowledged at the delay the simulated nurse chose (10–50 s); the highest escalation level
reached was 0 (nothing waited 2 minutes). Load did not delay alert delivery. SM-7's real-world
value depends on people, not on the server.

---

## 5. Remaining risks

1. **Growth over months (needs indexes, section 6).** Four polled queries still scan whole
   tables and grow linearly with history: `GET /reviews` (still scans all `intake_reports`
   for the re-review branch, ~5 ms of the 8 ms count after six months), the AI-job lookup in every review
   payload and every 5-second AI poll (sequential scan of all jobs, ~10 ms), `GET /messages/unread`
   and `/messages/threads` (sequential scan of all chat messages — every approval writes one;
   13–37 ms, polled by every staff screen every 15 s), and patient search (`LIKE '%…%'` on all
   patients, ~12 ms). After two years each is roughly 4× slower; nothing fails, but every staff
   screen pays it every 15–30 s.
2. **Development `docker-compose.yml` has the 64 MB `/dev/shm` default.** That is what caused
   the 500s before F-1. Production (`deploy/docker-compose.prod.yml`) already sets
   `shm_size: 256mb`; the dev/test compose file should too (lead-owned file, not changed).
3. **One process, one GIL.** At L3 the API used 31 % (peak 40 %) of one core; one process
   saturates at ≈ 95 requests/s on this PC (L4), ≈ 12× the NFR-1 peak. The in-memory rate
   limiters and the AI worker thread are why AD-16 keeps one process; see section 8 before adding
   workers.
4. **A patient request holds a database connection between thread hops (lead action).**
   `get_intake_session` (dependency of every `/intake/*` patient endpoint) runs `SELECT … FOR
   UPDATE` on the intake session and returns with the transaction open; FastAPI then runs the
   endpoint on another thread-pool hop. Under overload this is what stalled the API (F-5). The
   pool sizing removes the measured stall, but the robust fix is structural — options for the
   lead: (a) resolve and lock the session inside the endpoint (same thread) instead of in a
   dependency — mind that FastAPI then reports body-validation errors (422) before an invalid
   token (401); (b) cap concurrency at the server, e.g. uvicorn `--limit-concurrency 150`
   (returns 503 instead of stalling; Dockerfile is lead-owned); (c) raise AnyIO's thread limit
   only together with the pool (`anyio.to_thread.current_default_thread_limiter().total_tokens`
   in the lifespan) and keep pool + overflow above it.
5. **Hosted AI provider not tested.** Queue lag with a real provider (section 4.2), and
   `AI_TIMEOUT_SECONDS` × `AI_ATTEMPTS` per failing job, block the single worker thread.
6. **Not tested here:** real hospital Wi-Fi and phones (TLS through Caddy, packet loss), the
   production container limits (API 2 CPU / 1.5 GB, database 2 CPU / 2 GB), a Linux host,
   voice/speech-to-text load, a long soak (memory growth over a full 6-hour OPD day), backup
   jobs running during the peak, and the browser itself (page rendering).
7. **Polling is cheap but constant.** 40 staff screens make ~5 badge requests per second, each
   with a session `UPDATE` + commit. CPU-wise this is nothing, but it writes WAL all day: the
   whole test series wrote ≈ 245 MB of WAL for ≈ 23,000 requests (≈ 10 KB per request including
   full-page writes; a rough cluster-wide figure). Check the archived-WAL volume in the first pilot
   week against the "few GB per week" budget of deployment.md. SSE (AQ-3) would remove most of
   the polling.

---

## 6. Index recommendations — I-1 to I-3 applied (migration `0007`)

**Status (2026-11-18):** I-1, I-2 and I-3 are created by migration
`backend/alembic/versions/0007_performance_indexes.py` (`ix_jobs_encounter_created`,
`ix_intake_reports_needs_rereview`, `ix_encounters_clinic_status`,
`ix_encounter_messages_clinic_created`), and the redundant time condition for I-3 is in
`services/messages.py` (`_created_floor`: UTC midnight one day before the window's first visit
date, safe for every timezone). The migration uses plain `CREATE INDEX` because pilot tables are
small; on a large existing database create the same names beforehand with
`CREATE INDEX CONCURRENTLY` and the migration skips them (`if_not_exists`). I-4 is **not** applied:
`CREATE EXTENSION pg_trgm` needs extra database privileges on the least-privilege layout and
search is already fast enough (12.5 ms on six months of history). I-5 is replaced by pruning: ended sign-in sessions older than 30 days are deleted by housekeeping (`services/session_cleanup.py`), so `user_sessions` stays small. The dev
database also got `shm_size: 256mb` (as production). The overload stall is handled by the
larger connection pool; uvicorn `--limit-concurrency` was not added because idle keep-alive
connections from Caddy count towards that limit and could cause false 503s.

Original measurements:

Measured on the six-month history (each index was created inside a transaction on the scratch
database, timed with `EXPLAIN ANALYZE`, then rolled back); each turns a sequential scan in a
polled path into an index scan. Exact columns:

| # | Index | Serves | Today (6 months) → with the index |
| --- | --- | --- | --- |
| I-1 | `jobs (encounter_id, created_at)` — or `(encounter_id, kind, created_at)` | `review_payload`: latest AI job of a visit (`WHERE encounter_id = ? AND kind = 'ai_draft' ORDER BY created_at DESC LIMIT 1`), on every review open and every 5-s AI poll. The only existing index on `encounter_id` is the partial unique index for *open* jobs, which finished jobs do not use | Seq scan of 144,000 jobs, 9.6 ms → 0.03 ms with the index |
| I-2 | partial index `intake_reports (encounter_id) WHERE status = 'needs_rereview'`, and `encounters (clinic_id, status)` | `review_queue` count and page after F-1: both UNION branches become small index scans (measured in a rolled-back transaction: count 8 → 5 ms, page 6.6 ms, with ~1,500 visits in review statuses) | Seq scan of all 144,000 reports in the re-review branch, plus a skip scan of `ix_encounters_queue` |
| I-3 | `encounter_messages (clinic_id, created_at)` | `/messages/unread` and `/messages/threads`: together with a redundant `EncounterMessage.created_at >= <start of the window's first day>` condition in `services/messages.py` (valid because a visit's messages are never older than the visit) the planner reads only the 7-day window | Seq scan of all 144,000 messages, 13.5 ms → 3.4 ms with index + condition (unread count); every staff screen every 15 s |
| I-4 | `CREATE EXTENSION pg_trgm;` + GIN `patients USING gin (normalized_name gin_trgm_ops)` | `POST /patients/search` (`normalized_name LIKE '%term%'`) and, for 3-letter terms, the same | Seq scan of 144,000 patients, 12.5 ms → 4.6 ms with the index |
| I-5 (later) | `user_sessions (expires_at)` | `presence.responders_online` on every `/alerts/summary` and dashboard poll filters unexpired sessions; `user_sessions` grows by one row per sign-in and is never pruned | 344 rows now (0.06 ms); seq scan once it reaches tens of thousands |

I-1 to I-3 are the ones that matter for a pilot of several months. Migrations must create them
with `CREATE INDEX CONCURRENTLY` (outside a transaction) on an installed system.

---

## 7. Tests

- `uv run pytest` (backend, default `TEST_DATABASE_URL` = `medidesk_test`): **710 passed**.
- `uv run ruff check .` and `uv run ruff format` on the changed files: clean.
- The load test itself is the integration check of the fixes (no errors at any level after the
  fixes; same response shapes, the clinician flow approves and prints).

---

## 8. Recommended production sizing and settings

**Hardware (deployment.md section 2) is confirmed with a large margin for text intake.** The
"4 cores / 8 GB" row is enough for 300–800 patients a day and for the NFR-1 peak: the whole L3
load (≈ 4× the NFR-1 peak's total request rate, > 10× its intake traffic) needed about a third
of one core for the API, a quarter to half of one core for PostgreSQL and < 200 MB of API memory;
one process tops out at ≈ 95 requests/s (≈ 12× the NFR-1 peak). The production container limits
(API 2 CPU / 1.5 GB, database 2 CPU / 2 GB) are therefore adequate; keep them. A 2-CPU limit for
the API is right: one Python process uses one core plus a little (≈ 115 % at saturation).

**API process.** Keep **one uvicorn worker** (AD-16). The measured headroom does not justify
more, and more workers would (a) split the in-memory intake-code and sign-in failure limiters
(each worker would allow its own 20 failed code attempts per address per 10 minutes, and its own
30 failed sign-ins), weakening the guessing protection, and (b) start one AI worker thread per
process (safe thanks to `SKIP LOCKED`, but duplicate heartbeats and housekeeping). If a much
larger site ever needs more, first move the limiters into the database and run the worker as its
own process (AQ-9), then add workers. Keep `--proxy-headers --forwarded-allow-ips <proxy>` so
the per-address limiter sees real phone addresses. Turning off uvicorn's access log
(production already does) also saves a little CPU per request.

**Connection pool.** `DB_POOL_SIZE=40`, `DB_MAX_OVERFLOW=10` (the new defaults) for the single
API process; the AI worker uses 2 + 2. Keep pool + overflow **above** 40 (AnyIO's thread count,
F-5) — never lower it to save connections. Budget: `(pool + overflow) × API processes + 4 +
backup/admin (≈ 5) < max_connections`; with the default `max_connections = 100` that is 59.
Connections open only when needed (≈ 20 at OPD loads); 50 idle PostgreSQL backends would use a
few hundred MB at most, within the database container's 2 GB.

**PostgreSQL.** The production compose settings (`shared_buffers=512MB`,
`effective_cache_size=1536MB`, `work_mem=8MB`, `maintenance_work_mem=128MB`, `shm_size: 256mb`)
fit this workload: the hot data of six months (≈ 1.6 GB including the audit log) mostly fits in
cache. Keep `shm_size` ≥ 256 MB whenever parallel query is on (it is by default), and add it to
the development compose file too. Keep `synchronous_commit` on (patient answers are committed
per screen). Add the indexes of section 6 before the pilot. Autovacuum defaults are fine; the
append-only audit table only needs the default insert-triggered vacuum/analyze.

**Before go-live, repeat on the pilot server** (same script, scratch database, from a second
machine on the hospital LAN): L2 at least, with `--think-min 20 --think-max 40` for a realistic
kiosk pace plus one run with the hosted AI provider (if approved) to measure the real AI queue
lag; check p95 of `PUT /intake/answers` < 1 s (NFR-2 "p95 1 s save") and of `GET /alerts` well
under the 5 s Alert Station poll.

---

## 9. How to rerun

```powershell
# Scratch database (never the demo database 'medidesk')
docker exec medidesk-db-1 psql -U medidesk -d medidesk -c "CREATE DATABASE medidesk_perf"
cd backend
$env:DATABASE_URL = "<the .env DATABASE_URL with /medidesk_perf at the end>"
$env:DEMO_MODE = "true"
uv run alembic upgrade head
uv run python -m scripts.seed_demo
# Optional: six months of synthetic history (only runs against a database named *_perf)
uv run python -m scripts.load_test --pg-dsn $env:DATABASE_URL --seed-history-days 180
# Second API on port 8002 (separate terminal, same two environment variables)
uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8002
# Run a level (JSON with every number is written to --json)
uv run python -m scripts.load_test --base-url http://127.0.0.1:8002 --pg-dsn $env:DATABASE_URL `
    --patients 60 --staff 30 --duration 300 --ramp-up 60 --json perf-L2.json
# Afterwards: stop the API (Ctrl+C) and drop the scratch database
docker exec medidesk-db-1 psql -U medidesk -d medidesk -c "DROP DATABASE medidesk_perf"
```

Options: `--clinicians`, `--desks` (default patients ÷ 10, minimum 2), `--think-min/--think-max`,
`--assisted-share` (0.15), `--alert-share` (0.05), `--review-think-min/max`, `--seed`. The
script exits 1 when more than 1 % of requests fail.
