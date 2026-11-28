# MediDesk AI

AI-assisted patient intake and clinical documentation assistant for clinics and outpatient departments in India.

Patients answer a clinic-approved questionnaire (Hindi and English) before the consultation. The system organises the answers into a draft intake report. A qualified doctor reviews, edits and approves it.

> **MediDesk AI is not an AI doctor.** It does not diagnose, prescribe, order tests or decide treatment. Every AI summary is a draft that requires clinician review. The software is under development and is **not** clinically validated, certified or approved for live patient use. Use synthetic data only.

## Status

| Milestone | State |
| --- | --- |
| 0 — Repository assessment | Done (repo was empty) |
| 1 — Foundation and visual shell | Done |
| 2 — Authentication and roles | **Done** |
| 3 — Patients and encounters | **Done** |
| 4 — Text-first intake | **Done** |
| 5 — Reports and clinician review | **Done** |
| 6 — AI adapter (mock first) | **Done** (mock provider only) |
| 7 — Safety escalation | **Done** (placeholder rules pending clinician approval) |
| 8 — Voice | **Done** (mock speech-to-text; real engine to be benchmarked) |
| 9 — Hardening and pilot readiness | Partly (MFA, background AI, deployment packaging in v2) |
| v2 — voice, chat-style intake, care-team chat, MFA + approval fingerprint, background AI, AI quality suite | **Done** |

What exists today: the full OPD workflow — staff sign-in and roles, patient registration with duplicate warnings, visits with OPD tokens and queue, patient intake on kiosk / own phone (QR) / with staff in Hindi and English, consent, deterministic safety alerts with an Alert Station, AI-organised drafts with a non-AI fallback, clinician review and approval, approved-report PDFs, and an append-only audit log. v2 adds voice answers (patient confirms the transcript), clinician dictation, a chat-style view of the scripted questions, care-team chat per visit, two-step sign-in, a stronger approval (open-alert acknowledgement, approval fingerprint), background AI drafting, Claude adapters (India-only Bedrock route) and a 41-case AI quality suite. Tested: 718 backend and 281 frontend automated tests, a load test of a busy OPD morning (docs/performance.md), live end-to-end workflows and browser smoke tests.

What is mocked or missing: the AI provider is the built-in **mock** (no external AI service); questionnaires and safety rules are **samples/placeholders** that need clinician approval; voice, HIS/ABDM integration and SSO are not built. **Full status, decisions and known issues: [CLAUDE.md](CLAUDE.md).**

## Stack

- **Frontend:** React 19, Vite 8, TypeScript 7, Tailwind CSS 4, React Router 8, Vitest 5
- **Backend:** Python 3.12, FastAPI 0.162, SQLAlchemy 2.1, Alembic 1.20, Pydantic Settings 2, psycopg 3, pytest 9, ruff
- **Database:** PostgreSQL 18 (Docker Compose)
- **Tooling:** [uv](https://docs.astral.sh/uv/) for Python, npm for Node, [BMAD Method](https://bmadcode.com/) 6.12 for planning (`_bmad/`, `.claude/skills/`)

## Prerequisites (Windows)

| Tool | Version used | Check |
| --- | --- | --- |
| Node.js | 24.x | `node --version` |
| npm | 11.x | `npm --version` |
| uv | 0.13+ | `uv --version` (installs Python 3.12 itself) |
| Docker Desktop | 29.x | `docker --version` |
| Git | any recent | `git --version` |

You do **not** need Python on your PATH; `uv` manages it.

## First-time setup

All commands are PowerShell, run from the repository root unless stated.

```powershell
# 1. Local configuration (never commit .env)
Copy-Item .env.example .env
# Edit .env: set POSTGRES_PASSWORD, put the same password into DATABASE_URL and
# TEST_DATABASE_URL (replace REPLACE_PASSWORD), and set SESSION_SECRET to a long random value:
#   uv run --directory backend python -c "import secrets; print(secrets.token_urlsafe(48))"

# 2. Start PostgreSQL (localhost-only, port 5434)
docker compose up -d db

# 3. Backend dependencies and database migrations
cd backend
uv sync
uv run alembic upgrade head
# Create your Facility and its first admin (prints a temporary password once)
uv run python -m scripts.setup_facility --name "Your Hospital OPD"
# Or, for a synthetic demo instead (needs DEMO_MODE=true): uv run python -m scripts.seed_demo
cd ..

# 4. Frontend dependencies
cd frontend
npm install
cd ..
```

## Running the app

Open two terminals.

```powershell
# Terminal 1 — API on http://127.0.0.1:8000
cd backend
uv run uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000
```

```powershell
# Terminal 2 — UI on http://localhost:5173
cd frontend
npm run dev
```

Then open <http://localhost:5173> and sign in as `admin` with the temporary password. Change it, create staff in **Admin > Users** (one clinician with the *Clinician approver* permission), let that clinician approve the questionnaire and safety rules, and publish the questionnaire; then visits can be registered. With a seeded demo, sign in with a demo account (development only; password `Demo-Password-2026`): `reception.demo` (registration), `nurse.demo` (registration + alert responder), `doctor.demo` / `lead.demo` (clinician; `lead.demo` can approve questionnaires and rules), `admin.demo` (facility admin), `tech.demo` (technical admin). Patients use `/kiosk` (intake code + year of birth) or the QR link on the visit page (`/i/<code>`). The **System status** page shows live API and database checks. Interactive API docs are at <http://127.0.0.1:8000/api/v1/docs> (development only; disabled in production).

## Tests and checks

```powershell
# Backend (718 tests; needs the Docker database running)
cd backend
uv run pytest
uv run ruff check .
uv run ruff format --check .

# Frontend
cd frontend
npm test
npm run typecheck
npm run lint
npm run build
```

## Configuration

See [.env.example](.env.example) for every variable. Key points:

- `DATABASE_URL` uses `127.0.0.1`, not `localhost`. On Windows, `localhost` resolves to IPv6 first and the Docker port only listens on IPv4, which makes every connection wait out a timeout.
- `APP_ENV=production` refuses to start with a placeholder or short `SESSION_SECRET`, `DEMO_MODE=true`, `AI_PROVIDER=mock`, or `ALLOWED_ORIGINS=*`.
- Secrets live only in `.env` on the server side. Never put API keys in `VITE_` variables; they end up in the browser bundle.

## Project layout

```text
backend/
  app/
    main.py            FastAPI app factory (CORS, middleware, error handlers, routers)
    core/              config, logging, request-ID middleware, error envelope
    api/routes/        health endpoints (more routers arrive per milestone)
    db/                engine/session, declarative base
    models/            SQLAlchemy models (clinics so far)
  alembic/             migrations (env.py reads DATABASE_URL from settings)
  tests/
frontend/
  src/
    app/               routes
    components/        AppShell, StatusBadge
    features/          dashboard, status
    lib/api.ts         typed fetch wrapper and error classes
    styles/index.css   Tailwind + design tokens
    tests/
infra/postgres/init/   creates the medidesk_test database on first start
docker-compose.yml
_bmad/, .claude/skills/   BMAD Method planning toolkit
_bmad-output/          planning artefacts (research prompts live here)
```

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `alembic upgrade` or tests hang | `DATABASE_URL` uses `localhost`; change to `127.0.0.1`. |
| `password authentication failed` | The password in `DATABASE_URL` differs from `POSTGRES_PASSWORD`. If you changed it after the first start, run `docker compose down -v` (deletes local dev data) and start again. |
| Port 5434 in use | Change `POSTGRES_PORT` in `.env` and the port in both database URLs. |
| `uv` builds `pyyaml` from source and fails | uv picked Python 3.15. `backend/.python-version` pins 3.12; run `uv sync` inside `backend/`. |
| Status page says database **Unavailable** | Run `docker compose up -d db` and click Re-check. |
| Frontend calls fail with network error | The API is not running on 127.0.0.1:8000, or the Vite proxy in `frontend/vite.config.ts` points elsewhere. |

## Security and privacy notes (current state)

- No patient data exists yet. Keep it that way until the privacy, security and clinical reviews described in the planning documents are complete.
- Error responses carry a request ID and never include stack traces, secrets or submitted values.
- Request logs record method, path, status and duration only; never query strings or bodies.
- Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control: no-store`) are set on every response.
- The database port is bound to `127.0.0.1` only.

## Planning with BMAD

Research prompts for the domain, competitive, market and technical questions are in [`_bmad-output/planning-artifacts/research/README.md`](_bmad-output/planning-artifacts/research/README.md). Run them in a deep-research tool, drop the reports into each folder's `imports/`, and ask the coding agent to "process the <type> report". The product brief, PRD, architecture and stories are produced with the installed `bmad-*` skills from those results.

## Licence

Not yet decided. Treat as all rights reserved until a licence file is added.
