---
name: MediDesk AI architecture
type: architecture-spine
purpose: build-substrate and hospital IT review
altitude: initiative
paradigm: modular monolith, layered (routes, services, providers and models), ports and adapters for AI and speech-to-text
scope: the whole MediDesk AI system as built on 2026-11-18 (v1 and v2), plus the rules for future work
status: final
created: 2026-11-18
updated: 2026-11-18
sources:
  - CLAUDE.md
  - docs/design/v2-features.md
  - _bmad-output/planning-artifacts/prds/prd-medidesk-ai-2026-10-31/prd.md (revision 2)
  - _bmad-output/planning-artifacts/prds/prd-medidesk-ai-2026-10-31/addendum.md
  - _bmad-output/planning-artifacts/research/technical-medidesk-ai-india-clinic-intake-2026-10-31/report.md
  - _bmad-output/planning-artifacts/research/domain-medidesk-ai-india-clinic-intake-2026-10-31/report.md
  - _bmad-output/planning-artifacts/research/competitive-medidesk-ai-india-clinic-intake-2026-10-31/report.md
  - docs/deployment.md
  - docs/operations.md
  - backend/app, backend/alembic/versions, frontend/src, deploy
memlog: _bmad-output/planning-artifacts/architecture/architecture-medidesk-ai-2026-11-18/.memlog.md
---

# MediDesk AI — Architecture

## 0. About this document

**Who it is for.** Engineers joining the project, and the hospital IT team or security reviewer
who must decide whether MediDesk AI can run on their network.

**What it is.** A description of the system as it is built today, checked against the code on
2026-11-18. It also sets the rules that new work must follow so that separately built parts stay
consistent. Each rule is an architecture decision (`AD-n`). AD numbers are stable: later edits
change a rule in place or add a new number; they never renumber.

**What it is not.** It is not a requirements document (see the PRD), an operations runbook (see
[operations.md](operations.md)) or an installation guide (see [deployment.md](deployment.md)).
It does not mean MediDesk AI is clinically validated or legally approved. Nothing is. Only
synthetic data may be used until the approvals in PRD §11.2 and `CLAUDE.md` §15 are complete.

**How it was made.** This document records what the code already does. The BMAD architecture
workflow was run headless (no questions to the user). Decisions and assumptions are logged in the
memlog named in the front matter. Where the code and the documents disagree, the code was taken
as the truth, and the difference is listed in section 12.

Short names used below: **Facility** = one hospital tenant (table `clinics`). **Encounter** =
one OPD visit. **Original Answer** = what the patient (or a helper) entered, kept unchanged.
**Report Version** = one immutable snapshot of the intake report. PRD references look like
`FR-37`, `NFR-12` or `OQ 13` (PRD §15 open question 13).

---

## 1. Context and constraints

### 1.1 What the system does

MediDesk AI is a patient intake and clinical documentation assistant for hospital outpatient
departments (OPDs) in India. While patients wait, they answer a clinician-approved, scripted
questionnaire in Hindi or English, one question at a time. They can use a waiting-hall
**kiosk**, **their own phone** (QR code), or answer **with a staff member's help**. They can type,
or speak if they agree to voice. A spoken answer is always shown as text and saved only after
the speaker confirms it.

The system then builds an **Intake Draft**. This is either a non-AI **Basic Draft** (the answers
as given) or an **AI Draft** (the answers organised by a language model). Every statement in a
draft links back to the Original Answer it came from. A clinician reviews the draft next to the
original answers, edits it, and approves it. Only an approved version can be printed as a PDF.
Deterministic, clinician-approved **Safety Rules** alert staff when an answer matches a
configured pattern. Staff coordinate on each visit in a staff-only **care-team thread**.

### 1.2 What the system must never do (intended-use boundary)

PRD §7.2 states the intended use: *MediDesk AI collects patient-reported information with a
scripted questionnaire, organises it for clinician review with every statement linked to the
patient's answer, and alerts staff when a clinician-defined answer pattern occurs. It does not
diagnose, triage, prioritise or recommend treatment.*

The intended use sets the boundary for Indian medical-device regulation (CDSCO software-as-a-
medical-device guidance, PRD §9.4, OQ 4). The architecture keeps every feature inside it:

- The language model only rearranges what the patient said. Its output is a draft and is checked
  by a validator that rejects diagnosis, advice, reassurance and triage or urgency wording
  (AD-5).
- Safety Alerts come only from deterministic rules that a clinician approved. They never come
  from the language model (AD-8).
- No screen orders the queue by urgency, and no screen tells a patient they are safe.
- Any future feature that interprets clinical meaning (urgency, likely condition, priority) needs
  a new regulatory assessment **before** it is built (PRD §7.2).

### 1.3 Constraints

| Constraint | Source | Effect on the architecture |
| --- | --- | --- |
| Runs **on-premise** on one hospital server; no MediDesk cloud | PRD §10, `deployment.md` | Single host running Docker Compose. The database is never reachable from the LAN. No outbound internet is needed in normal running. |
| Indian data protection: DPDP Act 2023 and Rules 2025 (core duties from 13 May 2027); IT Act SPDI Rules apply now; CERT-In 6-hour reporting; logs kept at least 1 year | PRD §9.1–9.2, domain report | Data minimisation, no patient data in logs, URLs or browser storage, append-only audit, clocks synced to NIC/NPL time servers, India-only processing for any hosted AI. |
| Real patient data goes only to processors the hospital approved in writing, inside India | PRD §7.3, FR-74 | Hosted AI is off by default. It is gated per Facility by a recorded data processing agreement (DPA) reference and a passing quality-suite run. Production refuses non-India AI unless explicitly allowed (AD-12). |
| Not a medical device by intent | PRD §7.2, §9.4 | Validator bans triage and diagnosis wording; safety rules are deterministic; approval is by a human. |
| Patient phones need HTTPS with a publicly trusted certificate to use the microphone | PRD NFR-5, technical report R8 | Caddy at the edge with three TLS modes (ACME DNS-01, internal CA, files). |
| Must keep working when AI, speech-to-text or the network to a provider fails | PRD NFR-17 | Basic Draft first; typing is always possible; manual paper procedure when the server is down. |
| Small team, no rebuilds | `CLAUDE.md` §2 | Brownfield rules: no architecture swaps, schema changes only through new Alembic migrations, API stays compatible, avoid new dependencies. |
| Load: one OPD, about 300–800 visits a day (PRD NFR-1 assumes up to 1,500) | PRD NFR-1, `deployment.md` §2 | One API process is enough. Not yet load-tested. |

### 1.4 Clinical safety invariants (never relaxed)

These come from `CLAUDE.md` §2 and the PRD. Every component in this document must keep them.

1. Original Answers are never changed. A correction inserts a new row; a wrong-patient answer is
   voided with a reason.
2. AI output is always an unapproved draft. Only a Clinician approves, explicitly, one report
   version at a time. There is no bulk approval, and no automated process can approve.
3. Every draft statement is traceable to Original Answers. Missing, contradictory and uncertain
   items are shown, not hidden.
4. Safety Alerts are deterministic rules, never the language model.
5. An AI failure never blocks intake or review (the Basic Draft is always there).
6. A voice transcript is never saved, never checked by Safety Rules and never shown to a clinician
   as an answer until the speaker confirms it.
7. Patient screens never imply safety or a diagnosis. Placeholder rules are labelled
   "Placeholder — not clinically validated".
8. PDFs say "approved electronically", never "digitally signed".

### 1.5 System context

```mermaid
flowchart LR
  patient["Patient or helper<br/>kiosk / own phone"]
  staff["Staff<br/>registration, clinicians, nurses, admins"]
  it["Hospital IT<br/>operator"]
  md["MediDesk AI<br/>on the hospital server"]
  ai["Hosted AI provider<br/>optional, India region only,<br/>needs hospital DPA"]
  stt["Speech-to-text engine<br/>optional, on-prem sidecar<br/>or approved hosted"]
  nas["Backup storage<br/>NAS / separate disk"]
  ntp["NIC / NPL time servers"]
  acme["ACME CA and DNS API<br/>only for TLS option A"]

  patient -- "HTTPS on hospital Wi-Fi or kiosk LAN" --> md
  staff -- "HTTPS on staff LAN" --> md
  it -- "SSH or RDP from IT network" --> md
  md -- "de-identified Q and A only" --> ai
  md -- "short audio clips" --> stt
  md -- "encrypted dumps" --> nas
  md -- "time sync" --> ntp
  md -- "certificate renewal" --> acme
```

The hospital information system (HIS), ABDM, single sign-on, SMS and WhatsApp are **not**
connected. Approved PDFs are printed or uploaded to the HIS by hand (PRD §6).

---

## 2. Design paradigm

MediDesk AI is a **modular monolith** with **layers**, and **ports and adapters** at the two
places where it talks to outside engines (AI and speech-to-text).

- One backend process (FastAPI, Python 3.12) serves the whole API and also runs one background
  worker thread for AI drafting and clean-up.
- One frontend (React single-page app) holds two kinds of screens: the staff app and the patient
  screens. They share the build but not their code paths at runtime (staff pages are loaded on
  demand).
- One PostgreSQL database holds all state, including the job queue.

### 2.1 Layers and where they live

| Layer | Folder | Responsibility | May depend on |
| --- | --- | --- | --- |
| Edge | `deploy/Caddyfile`, `frontend/Dockerfile` | TLS, static files, `/api/*` proxy, body limits, security headers, redacted access log | API over HTTP |
| HTTP routes | `backend/app/api/routes/*.py` | Parse requests, apply auth and role dependencies, call one service function, return JSON | `api/deps.py`, `schemas`, `services`, `core` |
| Request dependencies | `backend/app/api/deps.py` | Session loading, MFA gates, role and permission checks, Facility-scoped fetch (`get_owned`) | `models`, `services/mfa`, `core` |
| Schemas | `backend/app/schemas/*.py` | Pydantic request and response shapes, shared draft content shape | nothing app-specific |
| Services | `backend/app/services/*.py` | Business rules, state transitions, audit records, transactions | `models`, `providers`, `core`, other services |
| Providers (adapters) | `backend/app/providers/*.py` | AI (`ai_base`, `ai_mock`, `ai_anthropic`) and STT (`stt_base`, `stt_mock`, `stt_openai_compatible`) | `core/config` only |
| Models | `backend/app/models/*.py` | SQLAlchemy tables, constants and CHECK vocabularies | `db/base.py` |
| Core | `backend/app/core/*.py` | Settings, errors, logging, middleware, security helpers, rate limiter | nothing app-specific |
| Database | PostgreSQL 18 | Storage, constraints, partial unique indexes, audit trigger, job queue | — |

### 2.2 Dependency direction

```mermaid
flowchart TD
  routes["api/routes"] --> deps["api/deps"]
  routes --> schemas["schemas"]
  routes --> services["services"]
  deps --> models["models"]
  deps --> mfa["services/mfa"]
  services --> models
  services --> providers["providers"]
  services --> schemas
  providers --> core["core (config, errors, logging)"]
  models --> db["db/base"]
  services --> core
  routes --> core
  worker["services/ai_jobs worker thread"] --> services
  main["main.py create_app"] --> routes
  main --> worker
```

Rules that follow from the diagram (enforced by review, see AD-1):

- Routes never import providers. In **new** code, routes do not build SQL for business rules
  beyond simple lookups; they call services. (Older route modules still hold business logic, see
  AD-1.)
- Providers never import models or open database sessions. They receive a de-identified payload
  or raw audio and return a result or raise a provider error.
- Services may call other services (for example `drafts` calls `ai_service` and `ai_jobs`), but
  a service never imports a route module.

---

## 3. Component view

### 3.1 Containers

```mermaid
flowchart LR
  subgraph lan["Hospital LAN and patient Wi-Fi"]
    browser["Browsers<br/>staff PCs, kiosks, phones"]
  end
  subgraph host["MediDesk server (Docker Compose project medidesk-prod)"]
    subgraph edge["network: edge"]
      web["web<br/>Caddy 2.11.9 + built React app<br/>ports 443 and 80"]
    end
    subgraph back["network: backend (internal, no internet)"]
      api["api<br/>FastAPI + uvicorn, 1 worker<br/>+ AI worker thread"]
      db[("db<br/>PostgreSQL 18.6<br/>WAL archiving")]
      backup["backup<br/>nightly pg_dump,<br/>weekly base backup"]
      stt["stt (optional profile)<br/>OpenAI-compatible<br/>speech-to-text server"]
    end
  end
  hosted["Hosted AI provider<br/>(optional, India region)"]

  browser -- "HTTPS 443" --> web
  web -- "HTTP /api/*" --> api
  api --> db
  api -- "HTTP /v1/audio/transcriptions" --> stt
  backup --> db
  api -. "HTTPS via edge network,<br/>only when enabled" .-> hosted
```

The API container is on both networks: `backend` to reach the database and the STT sidecar, and
`edge` so that Caddy can reach it and so that it can reach an approved hosted AI provider. The
`backend` network is marked `internal`, so the database, backup and STT containers have no route
to the LAN or the internet.

### 3.2 Frontend

`frontend/src` — React 19, Vite 8, TypeScript 7, Tailwind 4, React Router 8, Vitest.

| Part | Where | Notes |
| --- | --- | --- |
| Routing and app shell | `app/App.tsx`, `components/AppShell.tsx`, `components/RequireAuth.tsx` | Patient routes `/kiosk` and `/i/:code` sit outside the staff shell and need no staff session. All staff pages are `lazy()` imports, so patient screens download only what they use. |
| API client | `lib/api.ts` | One `apiFetch` for every call: same-origin cookies, `X-Requested-With: medidesk` on unsafe methods, error envelope turned into `ApiError`, `api.upload` for raw audio. Broadcasts 401 and MFA-enrolment events. |
| Feature areas | `features/<area>/` with its own `api.ts` and co-located `*.test.tsx` | `admin`, `alerts`, `audit`, `auth`, `dashboard`, `encounters`, `intake`, `messages`, `patients`, `review`, `status`, `voice`. |
| Patient intake | `features/intake/` | Kiosk, phone and staff-assisted flows; one-question-per-screen and chat view (same scripted questions, presentation only); inactivity reset; client-side safety instruction fallback. The intake token lives only in React state. |
| Voice | `features/voice/` | `useRecorder` (MediaRecorder, webm/opus or mp4, 30 s limit with countdown, secure-context check), `VoiceInput` (transcript shown for confirm, say again, or type instead). Nothing written to browser storage, no object URLs kept. |
| Near-real-time | polling | Alert Station every 5 s, AI job status on the review page every 5 s, care-team chat every 10 s, unread and alert badges every 15 s. No SSE or WebSockets yet (AD-17). |

### 3.3 Backend routes and their services

All routes are under `/api/v1`. Interactive API docs exist only outside production.

| Route module | Main paths | Services used | Who can call |
| --- | --- | --- | --- |
| `health` | `/health`, `/health/ready`, `/health/status` | `system_status` | anyone (status: facility_admin, technical_admin) |
| `auth` | `/auth/login`, `logout`, `me`, `change-password`, `reauthenticate`, `/auth/mfa/*` | `mfa`, `audit`, `presence` | public (login) or signed-in staff |
| `users` | `/users`, `/users/{id}/reset-password`, `/users/{id}/mfa/reset`, `/users/clinicians` | `mfa`, `audit` | facility_admin (`GET /users/clinicians`: all staff) |
| `facility` | `/facility`, `/facility/ai`, `/departments` | `ai_quality`, `audit` | changes: facility_admin; `GET /facility` and `GET /departments`: all staff |
| `patients` | `/patients/search`, `/patients`, `/patients/{id}` | `patients` | staff roles |
| `encounters` | `/encounters`, `/encounters/{id}/status`, `intake-code` | `encounters`, `encounter_status`, `intake_codes` | staff roles |
| `dashboard` | `/dashboard/today` | `presence` | staff roles |
| `intake` | `/intake/start`, `session`, `language`, `consent`, `answers/{qid}`, `help`, `confirm`, `submit`, `end`, `/intake/staff-start`; also staff answer `correct` and `void` (`/encounters/{id}/answers/{answer_id}/…`) | `intake_service`, `questionnaire_engine`, `safety_rules`, `voice_service`, `drafts` | patient (`X-Intake-Token`) or staff for staff-start, correct and void |
| `voice` | `/intake/voice-consent`, `/intake/voice/{qid}`, `/intake/voice-transcripts/{id}/discard`, `/encounters/{id}/voice`, `/voice-transcripts/{id}/discard` | `voice_service` | patient token, or clinician for dictation |
| `questionnaires` | `/questionnaires`, versions, approve, publish | `questionnaire_engine` | facility_admin; approve needs clinician + `clinician_approver` |
| `privacy_notices` | `/privacy-notices`, `/privacy-notices/current` | — | facility_admin (`current`: all staff) |
| `safety` | `/safety-rules` (+ approve, retire), `/alerts`, `/alerts/summary`, acknowledge, attend, resolve, manual alerts (`POST /encounters/{id}/alerts`) | `safety_rules`, `presence` | rules: facility_admin and clinician view, `clinician_approver` approves; alert actions: `clinician` role or `alert_responder` permission; manual alerts: facility_admin, registration_staff, clinician |
| `reports` | `/reviews`, `/encounters/{id}/review`, drafts retry, `/reports/{id}/versions`, `use-draft`, `approve`, `reject`, `follow-up`, `verify`, `pdf` | `report_service`, `report_pdf`, `drafts`, `ai_jobs` | clinician (PDF also other staff for approved reports) |
| `messages` | `/encounters/{id}/messages`, `/messages/read`, `/messages/unread`, `/messages/threads` | `messages` | facility_admin, registration_staff, clinician |
| `ai_quality` | `/ai-quality/runs` | `ai_quality`, `ai_quality_cases` | facility_admin, technical_admin |
| `audit_events` | `/audit-events`, `/audit-events/export` | `audit` | facility_admin (technical_admin sees `auth.*` and `system.*` only) |

### 3.4 Providers (ports and adapters)

| Port | Protocol | Adapters | Selected by |
| --- | --- | --- | --- |
| AI drafting | `AIProvider` in `providers/ai_base.py` (prompt version `intake-draft-v2`) | `mock` (deterministic, offline), `disabled` (no adapter; Basic Draft only), `anthropic_bedrock` (Claude on Amazon Bedrock, default profile `in.anthropic.claude-sonnet-5`, region `ap-south-1`), `anthropic` (direct API, outside India; synthetic tests only) | `AI_PROVIDER`; hosted adapters listed in `ai_service.HOSTED_PROVIDERS` run only when the Facility has `ai_enabled` and a DPA reference (AD-12) |
| Speech-to-text | `STTProvider` in `providers/stt_base.py`: `transcribe(audio, content_type, language) -> STTResult`; errors `timeout`, `provider_error`, `no_speech`, `audio_too_short` | `mock`, `disabled`, `openai_compatible` (`POST {STT_BASE_URL}/v1/audio/transcriptions`, temperature 0, fixed language) | `STT_PROVIDER`; unknown names fall back to `disabled` with a warning |

Hosted adapters use the official `anthropic` SDK with structured JSON output. Extended thinking
is disabled where the model allows it; on models where it cannot be switched off (for example
the direct adapter's default `claude-opus-5-5`) the adapter sets the lowest effort instead
(`ai_anthropic.thinking_options`). The Bedrock adapter authenticates with a Bedrock API key in
`AI_API_KEY` (AWS-credential signing needs boto3, which is not installed), and the production
compose file passes no `AWS_REGION`, so the default `ap-south-1` applies. The profile name
`in.anthropic.claude-sonnet-5` must be confirmed in the hospital's Bedrock console before use.
The adapters have been tested only with mocked HTTP. No real provider has been called.

### 3.5 Background worker

`services/ai_jobs.py` starts one daemon thread from the app lifespan when `AI_WORKER_ENABLED`
(always on in production; off in tests, where `run_pending` runs jobs explicitly). Each poll
(default every 2 s) it:

1. re-queues `running` jobs locked for more than 10 minutes (crash recovery);
2. claims one due job with `SELECT … FOR UPDATE SKIP LOCKED` and runs the AI draft step;
3. on failure, schedules a retry with exponential backoff up to `max_attempts` (3), then marks
   the job `failed`; the Basic Draft stays in place either way;
4. writes the `ai_worker` heartbeat (also while a long job runs);
5. every 10 minutes, discards voice transcripts nobody confirmed within 24 hours
   (`voice_service.discard_stale`; text cleared, audited with reason `expired`).

The worker survives database outages (logs the error class, sleeps, retries). It stores and
logs error codes only, never patient text.

### 3.6 Database

PostgreSQL 18 (Docker image `postgres:18.6`). One database per installation. In development it
listens on `127.0.0.1:5434`; in production it is only on the internal `backend` network.
SQLAlchemy 2.1 with psycopg 3; Alembic migrations `0001`–`0003`. The production compose file
defines two logins: a schema owner used only by migrations and restores
(`MIGRATION_DATABASE_URL`, `POSTGRES_OWNER_PASSWORD`) and a runtime login with data-only rights
that cannot alter tables, truncate or disable the audit trigger
(`deploy/scripts/container/db-roles.sh`; existing installs convert with
`deploy/scripts/upgrade-db-roles.*`). Some documents still describe the older one-login
packaging (section 12).

### 3.7 Edge (Caddy)

The `web` container is the only published service (TCP 443, and TCP 80 for redirects). It:

- terminates TLS in one of three modes: `acme-dns` (publicly trusted certificate through the ACME
  DNS-01 challenge and split-horizon DNS; needed for voice on patient phones), `internal` (Caddy's
  own CA, trusted only on managed devices; default), or `files` (hospital CA or purchased
  certificate). `acme-dns` needs the web image built with `MEDIDESK_CADDY_FLAVOR=dns` and a DNS
  provider module; the default `stock` image has none, and this build is **not tested**;
- serves the built React app and proxies `/api/*` to `api:8000`;
- limits request bodies to 8 MB on voice upload paths and 2 MB elsewhere;
- sends a strict Content-Security-Policy, `Permissions-Policy: microphone=(self)`, and HSTS for
  one year;
- writes an access log with query strings, intake codes (`/i/<code>`) and credential headers
  removed.

### 3.8 Optional speech-to-text sidecar

Compose profile `stt` starts any server that exposes the OpenAI-compatible
`/v1/audio/transcriptions` route (for example a faster-whisper server). It sits only on the
internal network, so audio never leaves the hospital. Models are downloaded once by connecting
the container to `edge` temporarily. The research recommends an Indic speech model behind this
sidecar on a GPU server, and never plain Whisper for Hindi in production (technical report R2;
OQ 13). The sidecar is **not tested** in this release.

---

## 4. Data model

### 4.1 Tables by area

| Area | Tables | Notes |
| --- | --- | --- |
| Tenancy and staff | `clinics` (the Facility), `departments`, `users`, `user_sessions`, `counters` | Users belong to one Facility. Roles, permissions and department ids are JSONB lists on `users`. Sessions store a hash of the opaque token, `authenticated_at`, `alert_station`, `mfa_pending`, `mfa_verified_at`. `counters` are row-locked sequences for patient numbers and OPD tokens. |
| Patients and visits | `patients`, `encounters`, `encounter_status_events` | Encounter holds status, token (for example `GM-001`), questionnaire version, `row_version` for optimistic concurrency. Status changes are logged as events. |
| Questionnaires and consent | `questionnaires`, `questionnaire_versions`, `privacy_notices`, `consent_records` | Version definition is JSONB (format in `services/sample_content.py`), status draft, approved, published or retired. Consent has a `scope` (section 4.5). |
| Intake | `intake_sessions`, `intake_answers`, `voice_transcripts` | Sessions carry code, channel, device token hash, respondent. Answers carry state, value, `input_mode` (`typed` or `voice`) and an optional transcript link. |
| Drafts and reports | `intake_drafts`, `ai_runs`, `intake_reports`, `report_versions`, `clinical_reviews` | One report per Encounter, with pointers to the current and the approved version. Reviews store decision, identity confirmation, `content_sha256`, `alerts_acknowledged`, `mfa_verified`. `ai_runs` hold outcome, timings and error codes, never patient text. |
| Safety | `safety_rules`, `safety_alerts` | Rules are versioned by `rule_key` and `version_no`, status placeholder, approved or retired. Alerts are rule-based or manual, with acknowledge, attend and resolve steps. |
| Care-team | `encounter_messages`, `encounter_message_reads` | Messages are staff-only, kind `message` or `system`, with an `urgent` flag (not a Safety Alert). Read marks are per user and Encounter. |
| Operations | `jobs`, `heartbeats`, `ai_quality_runs`, `audit_events` | Job queue for AI drafting; worker heartbeat; AI quality suite results (server-wide, no `clinic_id`); append-only audit trail. |

### 4.2 Core relationships

```mermaid
erDiagram
  clinics ||--o{ departments : has
  clinics ||--o{ users : employs
  users ||--o{ user_sessions : opens
  clinics ||--o{ patients : registers
  patients ||--o{ encounters : visits
  departments ||--o{ encounters : hosts
  encounters ||--o{ encounter_status_events : logs
  questionnaire_versions ||--o{ encounters : "asked in"
  questionnaires ||--o{ questionnaire_versions : versions
  encounters ||--o{ intake_sessions : "intake via"
  intake_sessions ||--o{ consent_records : records
  privacy_notices ||--o{ consent_records : "agreed to"
  encounters ||--o{ intake_answers : answers
  intake_answers ||--o| intake_answers : "superseded by"
  voice_transcripts |o--o| intake_answers : "confirmed into"
  encounters ||--o{ voice_transcripts : records
  encounters ||--o{ intake_drafts : drafts
  encounters ||--o{ ai_runs : runs
  encounters ||--|| intake_reports : "report for"
  intake_reports ||--o{ report_versions : versions
  intake_drafts |o--o{ report_versions : "source of"
  intake_reports ||--o{ clinical_reviews : decisions
  report_versions ||--o{ clinical_reviews : "decided on"
  safety_rules ||--o{ safety_alerts : raises
  encounters ||--o{ safety_alerts : "alerts on"
  intake_answers |o--o{ safety_alerts : triggers
  encounters ||--o{ encounter_messages : thread
  encounters ||--o{ jobs : "AI job"
  clinics ||--o{ audit_events : audits
```

**Tenant column.** Every table that holds Facility data carries `clinic_id`, except child rows
reached only through a parent that has it: `user_sessions` (through `users`),
`encounter_status_events` (through `encounters`), `report_versions` (through `intake_reports`),
`questionnaire_versions` (through `questionnaires`) and `encounter_message_reads` (through
`encounters`). `counters` has no `clinic_id` column; the Facility or department id is part of
its `scope` key. `ai_quality_runs` and `heartbeats` are
server-wide by design. `audit_events.clinic_id` is nullable for system events and failed
sign-ins with an unknown username.

**Naming.** The Facility table keeps the name `clinics` (it predates the glossary term). Code uses
`Clinic` and `clinic_id`; screens and documents say "Facility". This is decided (AD-19); do not
rename.

### 4.3 Immutability and append-only rules

| Data | Rule | Enforced by |
| --- | --- | --- |
| `audit_events` | Append-only. No UPDATE, DELETE or TRUNCATE. | Database triggers `audit_events_append_only` and `audit_events_no_truncate` (migration `0002`), plus the runtime login having no TRUNCATE or ownership in the two-login packaging. |
| `intake_answers` (Original Answers) | Never updated in place. A correction inserts a new row and sets `superseded_by_id` on the old one. A void sets `voided_at`, `voided_by_id` and a reason. An identical re-save adds no row. | `intake_service.insert_answer` and the encounter correct and void services; partial unique index (section 4.4). |
| `report_versions` | Immutable snapshots. Every edit creates a new version; a stale edit gets 409. | `report_service.create_version` and `drafts.add_version`. No database trigger. |
| `clinical_reviews` | Insert-only decision records. | `report_service._review`. No database trigger. |
| `encounter_messages` | No edit or delete; a correction is a new message. No endpoint exists to change one. | `services/messages`. No database trigger. |
| `consent_records` | Insert-only; a new decision is a new row. | Intake consent in `routes/intake.py`; voice consent in `voice_service.record_voice_consent`. |
| `questionnaire_versions` | Immutable once approved; a change is a new version. | `routes/questionnaires.py`. No database trigger. |
| `encounter_status_events` | Insert-only history of status changes. | `encounter_status.change_status`. |
| `voice_transcripts` | The text may be cleared when discarded (on decline, discard, submit or end without confirmation, or expiry after 24 h). It is never changed into different text. | `voice_service.discard`. |

PRD NFR-26 says clinical records are never hard-deleted except by an audited retention job.
The retention job (FR-80) is not built yet, so nothing is deleted today.

### 4.4 Partial unique indexes (database-enforced invariants)

| Index | Table and columns | Condition | Guarantees |
| --- | --- | --- | --- |
| `uq_intake_sessions_one_live` | `intake_sessions(encounter_id)` | `status IN ('issued','active')` | At most one live intake session per Encounter. |
| `uq_intake_answers_current` | `intake_answers(encounter_id, question_id)` | `superseded_by_id IS NULL AND voided_at IS NULL` | Exactly one current answer per question. History rows are unlimited. |
| `uq_safety_alerts_open_rule` | `safety_alerts(encounter_id, rule_id)` | `rule_id IS NOT NULL AND status <> 'resolved'` | The same rule firing again on the same Encounter does not open a second alert. |
| `uq_jobs_one_open_per_encounter` | `jobs(kind, encounter_id)` | `status IN ('queued','running')` | At most one unfinished AI job per Encounter. |

Other uniqueness: `patients(clinic_id, patient_number)` and `patients(clinic_id, uhid)`;
`encounters(department_id, visit_date, token_number)`; `report_versions(report_id, version_no)`;
`intake_reports(encounter_id)`; `questionnaire_versions(questionnaire_id, version_no)`;
`privacy_notices(clinic_id, version_no)`; `departments(clinic_id, name)`; `users(username)`
(global, not per Facility).

Vocabularies (statuses, roles, channels, answer states, consent scopes, voice purposes, job
statuses) are plain strings with CHECK constraints generated from `models/constants.py`.

### 4.5 Consent scopes

`consent_records.scope` is either `intake` (the privacy notice for the intake itself) or `voice`
(the separate consent to record voice). Both are tied to an intake session and to the current
privacy notice version.

- Declining **intake** consent sends the visit to manual intake.
- Declining **voice** consent never blocks intake; the patient types. Declining also discards
  any unconfirmed transcripts and retained audio for that session.
- Voice consent is needed per intake session, including staff-assisted sessions.
- **Every consent query must filter by `scope`.** A bug where a voice decline appeared as the
  intake consent was found and fixed on 2026-11-18 (`CLAUDE.md` §13).

### 4.6 Draft and report content shape

Drafts and report versions share one JSON shape, defined once in `backend/app/schemas/draft.py`
and mirrored in `frontend/src/features/review/types.ts`:

`{draft_kind, label, fields{chief_concern, onset_and_duration, change_over_time, medications[],
allergies[], history[], associated[], other[]}, missing[], contradictions[], uncertain[],
summary{text, origin}|null, clinician_note, clinician_assessment}`

Each statement: `{id, text, quote, source_answer_ids, source_question_ids, origin:
patient|ai|clinician, marked_incorrect}`.

Changes to this shape must be **additive** (new optional keys), because approved versions and
their fingerprints are stored forever. A non-additive change needs a `schema_version` key added
first, and readers that handle every stored version.

---

## 5. Key runtime flows

### 5.1 Intake on a patient phone, with a voice answer

```mermaid
sequenceDiagram
  autonumber
  actor P as Patient phone
  participant W as Caddy
  participant A as API intake and voice routes
  participant S as STT provider
  participant D as PostgreSQL
  Note over P,A: Registration staff created the Encounter and printed the QR slip with the intake code
  P->>W: open https host /i/code
  W->>P: React app, patient screens only
  P->>A: POST /intake/start with code and year of birth
  A->>D: check code TTL, device binding, attempt counters
  A-->>P: intake token, kept in React memory only
  P->>A: POST /intake/consent accepted
  P->>A: POST /intake/voice-consent accepted
  A->>D: insert consent rows with scope intake and scope voice
  P->>A: POST /intake/voice/qid with raw audio
  A->>A: check voice enabled, consent, question type, size, type, 30 recordings limit
  A->>S: transcribe audio with fixed language
  S-->>A: text
  A->>A: refuse empty or silence text as no_speech
  A->>D: insert voice_transcripts row status completed, delete audio unless retention allowed
  A-->>P: transcript id and text
  P->>P: patient reads, edits, then taps Correct - use this
  P->>A: PUT /intake/answers/qid with confirmed text and transcript id
  A->>D: insert intake_answers row input_mode voice, mark transcript used
  A->>D: evaluate Safety Rules on the confirmed answer in the same transaction
  A-->>P: next question, plus patient instruction if a rule matched
```

Notes:
- Speech failures return a code (`stt_failed`, `no_speech`, `audio_too_short`) and the screen
  offers "Say again" or "Type instead". After three failures the microphone is hidden.
- Typed answers follow the same path from step 14 without a transcript.
- On plain HTTP, or without a microphone, the app hides voice and asks the patient to type.

### 5.2 Submit, Basic Draft and the background AI job

```mermaid
sequenceDiagram
  autonumber
  actor P as Patient
  participant A as API intake submit
  participant R as drafts service
  participant D as PostgreSQL
  participant K as AI worker thread
  participant V as ai_service validator
  participant M as AI provider
  P->>A: POST /intake/submit
  A->>D: mark session submitted, discard unconfirmed transcripts, audit intake.submitted, commit
  A->>R: on_intake_submitted
  R->>D: Basic Draft, report version 1, Encounter to awaiting_review
  R->>D: enqueue ai_draft job, one open job per Encounter
  A-->>P: submitted, in about 50 ms
  loop every 2 s
    K->>D: requeue stale running jobs, then claim one job with SKIP LOCKED
  end
  K->>V: build de-identified payload
  V->>M: payload with question ids, texts, answer states, redacted free text
  M-->>V: draft JSON
  V->>V: validate provenance, verbatim medicines and allergies, negation, banned terms
  alt valid
    V->>D: store AI Draft and ai_runs row
    V->>D: new report version only if no clinician has opened the report yet
  else timeout, provider error or invalid output
    V->>D: ai_runs row with error code, job retried with backoff, then failed
  end
  K->>D: heartbeat ai_worker
```

If drafting raises an unexpected error after the submission was committed, the submission
stays saved and the patient sees success (`routes/intake.py` catches and logs it). With
`AI_WORKER_ENABLED=false` (tests only) the AI step runs inline in the same request instead of
being queued. A clinician can press "Retry AI" (`POST /encounters/{id}/drafts/retry`), which
enqueues the same way. If an AI draft arrives after the clinician opened the report, the review
page shows "use newer draft" instead of replacing what the clinician is reading.

### 5.3 Approval with MFA step-up and fingerprint

```mermaid
sequenceDiagram
  autonumber
  actor C as Clinician
  participant UI as Review page
  participant A as API reports approve
  participant D as PostgreSQL
  C->>UI: Approve
  UI->>C: dialog shows medicines and allergies, open alerts, confirmations
  C->>UI: confirm identity in person, checked content, acknowledge alerts, enter code if asked
  UI->>A: POST /reports/id/approve with version_id, identity_confirmed, alerts_acknowledged, mfa_code
  A->>A: identity_confirmed must be true, else 422
  A->>A: report status draft or needs_rereview and version_id equals current version, else 409
  A->>A: Encounter awaiting_review or review_in_progress, else 409
  A->>A: password sign-in or re-auth within 120 min, else 401 reauth_required
  A->>D: load unresolved Safety Alerts
  A->>A: if any, alerts_acknowledged must be true, else 422 alerts_not_acknowledged
  A->>A: if approver has MFA, TOTP check within 10 min or valid code, else 403 mfa_step_up_required
  A->>A: SHA-256 of canonical JSON of the version content
  A->>D: Encounter to reviewed, report approved, clinical_reviews row with hash and flags
  A->>D: audit report.approve with version and first 16 hex of the hash, no content
  A->>D: system message in the visit thread - Report version N approved by name
  A-->>UI: approved state
  C->>A: GET /reports/id/pdf
  A-->>C: PDF with Approved electronically by name and Approval fingerprint
```

The canonical JSON is `json.dumps(content, sort_keys=True, separators=(",", ":"),
ensure_ascii=False)`. Anyone with staff access can check a printed fingerprint with
`GET /reports/{id}/verify?fingerprint=<hex>`. The MFA code is checked last, so a valid code is
used up only when everything else allows the approval. If the Original Answers change after
approval (correction or void), the report moves to `needs_rereview` (`drafts.on_answers_changed`).

### 5.4 Safety alert loop

```mermaid
sequenceDiagram
  autonumber
  participant A as API answer save
  participant R as safety_rules service
  participant D as PostgreSQL
  actor N as Alert Responder at Alert Station
  actor P as Patient
  A->>R: evaluate_answer on each saved or corrected answer
  R->>D: active rules - approved always, placeholders only in Demo Mode
  alt rule matches
    R->>D: insert safety_alert unless an unresolved one exists for this rule and Encounter
    R-->>A: patient instruction text
    A-->>P: instruction shown, never reassuring, never promises staff are coming
  end
  loop every 5 s
    N->>A: GET /alerts and /alerts/summary
    A-->>N: open alerts with escalation level, responders_online
  end
  N->>A: acknowledge, then attend, then resolve with a note
  A->>D: update alert step with user and time, audit each step
```

Escalation level is computed when alerts are read: it rises every 2 minutes while an alert is
not acknowledged. Alert delivery is "degraded" when no responder is signed in or an open alert
is unacknowledged for more than 5 minutes. Every staff screen then shows: "If MediDesk is
unavailable, follow the hospital's standard OPD escalation." Facility Admins, Registration Staff
and Clinicians can also raise a manual alert (`POST /encounters/{id}/alerts`). Alerts can be
acted on by Clinicians and by users with the `alert_responder` permission. Alert Station
sessions have no idle timeout and are allowed only for users with the `alert_responder`
permission. If saving an answer fails,
the patient screen still shows the matching instruction from a client-side copy of the rules
and sends a help request. It cannot create a server alert in that case.

### 5.5 Care-team message

```mermaid
sequenceDiagram
  autonumber
  actor S1 as Staff A
  actor S2 as Staff B
  participant A as API messages
  participant D as PostgreSQL
  S1->>A: POST /encounters/id/messages with body and urgent flag
  A->>A: role check, Encounter in the same Facility else 404, body 1 to 2000 chars
  A->>D: insert encounter_messages row
  A->>D: audit message.post with urgent and length only, never the body
  A-->>S1: 201 message
  loop every 15 s
    S2->>A: GET /messages/unread
    A-->>S2: total unread in the last 7 days
  end
  loop every 10 s while the thread is open
    S2->>A: GET /encounters/id/messages?after=time
    A-->>S2: new messages, oldest first
  end
  S2->>A: POST /encounters/id/messages/read
  A->>D: upsert read mark
```

Messages are staff-only. A chat between a patient and a clinician would fall under the
Telemedicine Practice Guidelines (PRD §9.5) and is out of scope. Other features post `system`
messages through `services.messages.post_system_message` (approve, reject, follow-up) and never
include patient answers or the reason text.

---

## 6. Architecture decisions

Decisions tagged `[ADOPTED]` are already followed by the code. AD-1 lists its legacy
exceptions, and AD-3, AD-7, AD-12 and AD-18 name known gaps. AD-22 is `[DECIDED, not built]`: a
rule for future work. New work must keep all of them.

### AD-1 — Modular monolith with layers; thin routes for new code [ADOPTED with legacy exceptions]

- **Binds:** all backend code.
- **Prevents:** business rules spread across routes and providers; providers that read patient
  data straight from the database; two places committing one unit of work.
- **Rule:** follow the layer table (2.1) and dependency diagram (2.2). Providers get
  de-identified payloads or audio only and never touch the database (true today). New external
  engines get a protocol in `providers/` and an adapter selected by a setting. **New** endpoints
  are thin: the route calls one service function, and that function owns the state change, the
  audit record and the single `db.commit()`. Service helpers called by other services never
  commit. The worker (`ai_jobs`) manages its own sessions.
- **Legacy exceptions (do not copy):** business logic, `audit.record` and `db.commit()` still
  sit in the route modules `intake.py`, `auth.py`, `safety.py`, `encounters.py`, `patients.py`,
  `users.py`, `facility.py` and `questionnaires.py`. When one of these is changed for other
  reasons, move the touched logic into its service. No big-bang refactor (`CLAUDE.md` §2).

### AD-2 — Facility isolation from the session only [ADOPTED]

- **Binds:** every staff endpoint, every query on a Facility table.
- **Prevents:** one hospital (or a guessed id) seeing another Facility's data.
- **Rule:** the Facility is always `current.clinic_id` from the session, never from the client.
  Load Facility rows with `deps.get_owned` or an explicit `clinic_id ==` filter. Another
  Facility's row returns **404** (the same as missing). An other-Facility id inside a request
  body returns **422**. New Facility tables carry `clinic_id` unless they hang off a parent that
  has it (4.2).

### AD-3 — Server-side sessions, CSRF header, patient token in memory [ADOPTED]

- **Binds:** auth, every unsafe request, patient intake.
- **Prevents:** stolen or forged sessions, cross-site requests, patient data left on shared
  kiosks.
- **Rule:** staff sessions are opaque random tokens stored hashed, in an HttpOnly, SameSite=Strict
  cookie (`Secure` required in production). Idle limit 30 min, absolute limit 8 h, Alert Station
  sessions exempt from idle. Unsafe requests to `/api` must carry `X-Requested-With: medidesk`
  (middleware). Lockout after 5 failures in 15 minutes, shared by passwords and MFA codes.
  Patients authenticate with a single-use intake code plus year of birth and then send
  `X-Intake-Token`. The token, answers and transcripts live only in React memory, never in
  browser storage or URLs.
- **Known defect:** `deps._load_session` updates `last_seen_at` on every request, and the staff
  shell polls badges every 15 s, so an open staff screen never reaches the 30-minute idle
  timeout. Rule for the fix and for all future polling or streaming: background refreshes must
  not count as user activity (for example a header such as `X-Background: 1` that skips the
  `last_seen_at` update). See section 12.

### AD-4 — Clinical records are insert-only [ADOPTED]

- **Binds:** `intake_answers`, `report_versions`, `clinical_reviews`, `encounter_messages`,
  `consent_records`, `encounter_status_events`, `audit_events`.
- **Prevents:** silent changes to what a patient said or what a clinician approved.
- **Rule:** never UPDATE the content of these rows and never DELETE them. A change is a new row
  (supersede, void, new version, new message). The only allowed updates are lifecycle markers
  that 4.3 lists (for example `superseded_by_id`, `voided_at`, transcript discard). Any new
  record table that a clinician or patient relies on follows the same rule. Removing content
  for retention or a data-principal request goes only through AD-22.

### AD-5 — De-identified payload and validator gate for all AI output [ADOPTED]

- **Binds:** `services/ai_service.py`, every AI adapter, the AI quality suite.
- **Prevents:** patient identifiers reaching a provider; invented facts, diagnoses, advice,
  reassurance or triage wording reaching a clinician as if it were patient data.
- **Rule:** the payload contains only question ids, question text and type, options, answer
  states and values. Name, UHID, mobile, patient number and birth year are never sent. Phone
  numbers, Aadhaar-like numbers, emails and name tokens in free text are replaced by
  `[redacted]`. Every provider result passes `validate_output` before storage: each statement
  cites existing answers, medicines and allergies quote the answer verbatim, negations are
  kept, required fields are complete, and banned English and Hindi terms (diagnosis, advice,
  reassurance, triage and urgency) are refused outside verbatim patient quotes. Invalid output is
  an error, never stored. `ai_runs` keep outcome and error codes, never patient text.

### AD-6 — Basic Draft first, AI second, AI never blocks [ADOPTED]

- **Binds:** `drafts.on_intake_submitted`, review screens.
- **Prevents:** a slow or failed provider stopping intake or review; an AI draft replacing what a
  clinician is already reading.
- **Rule:** on submit, the Basic Draft and report version 1 are created synchronously and the
  Encounter moves to `awaiting_review`. AI runs afterwards. An AI draft becomes the current
  version only if `opened_by_clinician_at` is still empty; otherwise the clinician must choose
  "use newer draft". AI and STT failures never fail the patient's request.

### AD-7 — Database job queue with SKIP LOCKED [ADOPTED]

- **Binds:** `services/ai_jobs.py`, any future background work.
- **Prevents:** duplicate AI runs per visit, lost jobs after a crash, a second queue technology.
- **Rule:** background work is a row in `jobs` (add a new `kind` to `JOB_KINDS` with its CHECK
  constraint). Claim with `SELECT … FOR UPDATE SKIP LOCKED`, at most one open job per kind and
  Encounter (partial unique index), exponential backoff up to `max_attempts`, stale `running`
  jobs re-queued after 10 minutes, heartbeat written every poll. Store only error codes. Do not
  add Redis, Celery or another broker without a new decision.
- **Rule for the second job kind:** today `_run_job` handles only `ai_draft` and needs an
  `encounter_id`; the unique index does not stop duplicates when `encounter_id` is NULL; and the
  voice clean-up runs as a timer inside the worker, outside `jobs`. Before adding another kind,
  the lead adds a small registry in `ai_jobs` (kind → handler, scope, deduplication key) so that
  every kind is deduplicated, periodic work is enqueued as jobs, and handlers that can run longer
  than 10 minutes refresh `locked_at` or work in batches.

### AD-8 — Safety Rules are deterministic and run in the save transaction [ADOPTED]

- **Binds:** `services/safety_rules.py`, intake answer save, answer correction.
- **Prevents:** a missed or delayed alert; the language model deciding what is urgent.
- **Rule:** rules are JSON conditions (`question_id`, `op` of `includes`, `equals` or `is_yes`,
  `value`) evaluated synchronously on every saved or corrected answer, in the same transaction,
  so the patient instruction returns in the same response. Never evaluate rules in a queue or
  with the LLM. Approved rules are always active; placeholder rules only in Demo Mode; one
  active version per `rule_key` (approved wins). Patient instructions must not reassure or
  promise that staff are coming (checked by `reassurance_problem`).

### AD-9 — Speech-to-text is an input method behind a protocol, confirmed before saving [ADOPTED]

- **Binds:** `providers/stt_*`, `services/voice_service.py`, `features/voice`, intake answer save,
  clinician dictation.
- **Prevents:** an unconfirmed or hallucinated transcript becoming a clinical fact; audio kept
  without a reason.
- **Rule:** a transcript is a draft (`completed`) until the speaker confirms it. Only
  `PUT /intake/answers/{qid}` with a matching `voice_transcript_id` turns the confirmed text into
  an Original Answer (`input_mode="voice"`) and marks the transcript `used`. The confirmed text
  may differ from the transcript. Empty or silence-like output is refused as `no_speech`. Voice is
  allowed only for `short_text` and `long_text` questions, clips of 1–30 s and at most 4 MB, from
  a whitelist of audio types, and at most 30 recordings per session. Audio is deleted after
  transcription unless the Facility enables retention, `VOICE_AUDIO_DIR` is set and the patient
  gave voice consent. Clinician dictation is never retained. Transcripts and audio never go to
  logs or audit details.

### AD-10 — Approval binds a person, a version and a fingerprint [ADOPTED]

- **Binds:** `report_service.approve`, `report_pdf`, `ReviewActions.tsx`.
- **Prevents:** approving a version other than the one on screen; approval without a recent,
  strong sign-in; ignoring open alerts; later doubt about what was approved.
- **Rule:** follow the checks in 5.3, in that order (MFA last). Store `content_sha256` of the
  canonical JSON in `clinical_reviews`. The PDF footer shows "Approved electronically by …" and
  the first 16 hex characters as "Approval fingerprint". Never use the words "digitally signed"
  (password plus TOTP is not a statutory electronic signature, PRD §9.3). Only the `clinician`
  role can approve, one version per request. Second factors are checked only through
  `services/mfa` (enrolment, verification, step-up, lockout). A future factor such as WebAuthn
  plugs in there, sets the same `mfa_verified_at`, and counts towards the same lockout; the
  review should then record which method was used, not only `mfa_verified`.

### AD-11 — Audit design [ADOPTED]

- **Binds:** every sensitive action in every service.
- **Prevents:** unrecorded access or changes; patient data leaking through the audit trail.
- **Rule:** write audit events with `services/audit.record` in the **same transaction** as the
  action. Action names are dotted (`area.verb`, for example `report.approve`, `voice.transcribed`,
  `auth.mfa_failed`). Details hold ids, counts, flags and codes only. `record` refuses the keys
  `password`, `token`, `api_key`, `secret`, `answer`, `answers`, `content` and `text`, and callers
  must not put answer, transcript or message text under other keys either. The table is
  append-only at database level. Technical Admins see only `auth.*` and `system.*` events. CSV
  export is protected against formula injection and is itself audited.

### AD-12 — Hosted engines only with Facility approval, India processing and a quality pass [ADOPTED]

- **Binds:** `ai_service.get_provider`, `POST /facility/ai`, `core/config.py` production checks,
  future STT hosted adapters.
- **Prevents:** patient data reaching an unapproved processor or leaving India.
- **Rule:** a hosted AI adapter runs only when the Facility has `ai_enabled` and a recorded DPA
  reference. Enabling a hosted provider requires the latest AI quality run for that provider,
  model and prompt version to have passed (409 `quality_suite_required` otherwise). Production
  refuses `AI_PROVIDER=anthropic` (outside India) unless `AI_ALLOW_OUTSIDE_INDIA=true`. A hosted
  STT adapter, when one is added, gets its **own** Facility approval (its own DPA reference),
  not the AI one (technical report R2).
- **Known gap:** the quality gate is checked only when AI is switched on
  (`routes/facility.py`). At run time `ai_service.get_provider` checks only `ai_enabled` and a
  DPA reference; nothing stores which provider, model and prompt version were approved. Until
  that binding is built (AQ-7), operating rule: after any change to `AI_PROVIDER`, `AI_MODEL` or
  `AI_BASE_URL`, a Facility Admin turns AI off and on again, which re-runs the gate.

### AD-13 — PDFs only for approved versions, with shaped Indic text [ADOPTED]

- **Binds:** `services/report_pdf.py`, `GET /reports/{id}/pdf`.
- **Prevents:** printing an unapproved draft; broken Devanagari in printed reports.
- **Rule:** generate PDFs on request with ReportLab, only for the approved version, with a random
  file name; every download is audited. Body text is shaped with uharfbuzz. The font comes from
  `PDF_UNICODE_FONT_PATH`, then Nirmala UI on Windows, and the production image ships GNU
  FreeSans (Latin and Devanagari in one font). Every page has patient identifiers, "Page x of y",
  the footer "AI-assisted intake draft — not a diagnosis or treatment plan." and the approval
  line.

### AD-14 — Patient screens stay small and separate from staff code [ADOPTED]

- **Binds:** `frontend/src/app/App.tsx`, `features/intake`, `features/voice`.
- **Prevents:** slow patient pages on phones over weak Wi-Fi; staff code or data reaching patient
  devices.
- **Rule:** patient routes (`/kiosk`, `/i/:code`) are imported eagerly and use only intake,
  voice and shared UI code. Every staff page is a `lazy()` import. Patient screens never call
  staff endpoints and never store anything in `localStorage`, `sessionStorage` or IndexedDB.

### AD-15 — One error envelope and API style [ADOPTED]

- **Binds:** all endpoints and `frontend/src/lib/api.ts`.
- **Prevents:** screens that handle errors differently; error messages that echo patient data.
- **Rule:** errors are `{"error": {"code", "message", "request_id", "details"?}}`. Raise them with
  `core.errors.api_error(status, message, code, details)` and a stable snake_case `code`.
  Validation errors list fields and reasons, never submitted values. Paged lists return `{items,
  total, page, page_size}` with `page_size` at most 100; short bounded lists (message threads,
  messages of one visit, alert lists) return `{items}` only. Do not invent a third shape. Search is a POST so terms stay out of URLs.
  Status codes: 401 sign-in (`mfa_pending`, `reauth_required`), 403 role or policy
  (`mfa_enrollment_required`, `mfa_step_up_required`), 404 missing or other Facility, 409 conflict
  or stale (`row_version`, report version), 413 and 415 audio, 422 validation, 429 limits, 502
  `stt_failed`.

### AD-16 — One API process per installation [ADOPTED]

- **Binds:** `backend/Dockerfile`, `core/rate_limit.py`, `services/ai_jobs.py`.
- **Prevents:** split rate-limit counters and duplicate worker threads when scaling out by
  accident.
- **Rule:** the API image runs **one** uvicorn worker with proxy headers trusted only from the
  edge subnet. The intake-code guessing limiter is in memory. Running more than one API process
  needs a new decision first: move the limiter to the database and run the worker as a separate
  process (the queue already supports several workers).

### AD-17 — Polling for near-real-time updates [ADOPTED]

- **Binds:** alerts, review AI status, care-team chat, badges.
- **Prevents:** a second real-time channel appearing per feature.
- **Rule:** use plain polling of normal list endpoints (intervals in 3.2). If push is added, use
  **one** Server-Sent Events stream for the whole app, with `Last-Event-ID` resume and polling as
  the fallback (technical report R10), applied to alerts first. Events carry only a signal
  (`type`, resource, id, `row_version`), never patient data; clients refetch through the normal
  list endpoints. Event ids come from a database sequence, not from UUIDs (which have no order).
  Values that depend on time (alert escalation level) still come from a slow poll. Streams and
  background polls never extend the session idle timer (AD-3). Do not add WebSockets.

### AD-18 — Production refuses unsafe configuration [ADOPTED]

- **Binds:** `core/config.py`, `deploy/docker-compose.prod.yml`.
- **Prevents:** a demo or insecure setting reaching real patients.
- **Rule:** with `APP_ENV=production` the app will not start if `SESSION_SECRET` is weak, Demo
  Mode is on, `AI_PROVIDER` or `STT_PROVIDER` is `mock`, `ALLOWED_ORIGINS` contains `*`,
  `COOKIE_SECURE` is false, `MFA_ENCRYPTION_KEY` is missing, or `AI_PROVIDER=anthropic` without
  `AI_ALLOW_OUTSIDE_INDIA=true`. API docs are off. The seed script refuses production. New
  security-relevant settings get a production check here. Two checks are missing today and
  should be added here (not only in the compose file): `AI_WORKER_ENABLED` must be true in
  production (otherwise AI runs inside the patient's submit request), and for
  `anthropic_bedrock` the `AI_MODEL` must be an India-only (`in.`) profile.

### AD-19 — Keep the `clinics` table name for the Facility [ADOPTED]

- **Binds:** models, migrations, code naming.
- **Prevents:** a costly rename migration and mixed names in code.
- **Rule:** the Facility is `clinics` / `Clinic` / `clinic_id` in code and the database, and
  "Facility" in screens, documents and audit text. (This settles the question raised in PRD
  addendum A.)

### AD-20 — Time and identifiers [ADOPTED]

- **Binds:** all models and services.
- **Prevents:** wrong visit dates near midnight; guessable ids.
- **Rule:** store timestamps as UTC `timestamptz` (`services/clock.utcnow`). Compute Facility-local
  dates (OPD tokens, queues, message windows) with the Facility time zone (`local_today`).
  Primary keys are random UUIDs. Intake codes are 6 characters, single-use, valid 2 hours.
  Escalation and limits use server time; the host is synced to NIC/NPL time servers.

### AD-21 — The backend is the source of truth for vocabularies and rule logic [ADOPTED]

- **Binds:** `models/constants.py`, `services/questionnaire_engine.py`, `services/safety_rules.py`,
  and their frontend copies.
- **Prevents:** a patient screen that branches or warns differently from the server; a new
  status that one screen does not know.
- **Rule:** the backend defines statuses, answer states, roles, branching operators
  (`questionnaire_engine.SHOW_IF_OPS`) and rule operators (`safety_rules.RULE_OPS`). The frontend
  keeps hand-made copies in `features/intake/rules.ts` (branching and the client-side safety
  fallback), `features/*/types.ts`, `components/StatusBadge.tsx` and `features/review/labels.ts`.
  Any change to a vocabulary or operator changes the backend and every copy in the same piece
  of work, with matching tests on both sides.

### AD-22 — One path for removing content (retention and data-principal requests) [DECIDED, not built]

- **Binds:** the future retention job (FR-80), data-principal requests (FR-83), voice audio
  expiry.
- **Prevents:** one feature hard-deleting rows while another blanks them, leaving dangling
  `source_answer_ids`, two audit styles, and approved fingerprints that no longer match.
- **Rule:** all removal goes through one lead-owned service (for example `services/erasure.py`)
  with a per-table policy: keep the row, its ids and hashes; clear the content; record when and
  on what basis; write one audit action. Retention and data-principal features only call it.
  An approved version whose content was cleared still verifies against the stored
  `content_sha256`. Hard DELETE of clinical rows needs a new decision.

### AD-23 — One owner for each status field [ADOPTED]

- **Binds:** `encounters.status`, `intake_reports.status`, `intake_sessions.status`,
  `safety_alerts.status`, `jobs.status`.
- **Prevents:** two features moving the same record through different, incompatible transitions.
- **Rule:** Encounter status changes only through `encounter_status.change_status` (allowed
  transitions in its `ALLOWED` table; other moves get 409). Report status is set only in
  `services/drafts.py` and `services/report_service.py`. Job status only in `ai_jobs`. A new
  feature that needs a status change calls the owner; it never assigns the field directly. A new
  status value means a migration for the CHECK constraint plus AD-21 updates.

---

## 7. Consistency rules for future work

### 7.1 Where things go

| Adding… | Put it in | Also |
| --- | --- | --- |
| A new endpoint | `backend/app/api/routes/<area>.py` (new module registered in `main.py` by the lead) | Use `Staff`, `require_roles(...)` or the intake token dependency; never trust a client Facility id. |
| Business logic | `backend/app/services/<area>.py` | Owns the transaction, `audit.record`, status changes through `encounter_status.change_status`. |
| Request or response shapes | `backend/app/schemas/` | Pydantic; never include patient data in error details. |
| A table or column | `backend/app/models/` **and** a new Alembic migration | See 7.2. Lead-owned files. |
| An external engine | `backend/app/providers/<kind>_<name>.py` behind the existing protocol | Selected by a setting; unknown value falls back to disabled with a log line; production check if it can leak data. |
| Background work | new `kind` in the `jobs` queue (AD-7) | Not a new thread or library. |
| Backend tests | `backend/tests/test_<area>.py`; shared helpers in `conftest.py`, `factories.py`, `*_helpers.py` (lead-owned) | Each test creates its own Facility (no truncation, because the audit table is append-only). Tests run with `ai_worker_enabled=False`. |
| A screen | `frontend/src/features/<area>/` with its own `api.ts` and co-located `*.test.tsx` | Route added in `App.tsx` as a `lazy()` import (lead-owned). Shared UI only in `src/components`, shared client code only in `src/lib`. |
| Operator tooling | `backend/scripts/` (Python, run with `python -m scripts.<name>`) or `deploy/scripts/` (PowerShell and shell twins) | Document in `deployment.md` or `operations.md`. |
| An integration that sends **identified** data out (FHIR export, ABDM, HIS) | a new `backend/app/integrations/` package, not `providers/` | Providers receive de-identified data only (AD-5). Integrations need their own Facility approval, audit action and decision record. |
| Patient-facing or printed text | static screen text in `features/intake/strings.ts` (and `features/voice/strings.ts`); question text in the questionnaire definition JSON; safety instructions in the rule's per-language JSON; PDF labels in `services/report_pdf.py` | Every new string exists in every supported language, or the language cannot be offered. |

Files changed only by the lead agent: models, migrations, `api/deps.py`, `main.py`,
`core/config.py`, `tests/conftest.py` and factories, `src/lib`, `src/components`, `App.tsx`,
`AppShell` (`CLAUDE.md` §2).

### 7.2 Migrations

- Schema changes only through a **new** Alembic migration (`uv run alembic revision
  --autogenerate -m "..."`). Never edit an applied migration. Never reset the dev database; back
  it up before migrating.
- Review the generated file. CHECK constraints on existing tables and partial indexes must be
  added by hand. Data-changing steps must not rewrite Original Answers, report versions,
  messages or audit rows (AD-4).
- Test upgrade, downgrade, upgrade and `alembic check` on a scratch database
  (`backend/tests/test_migrations.py` covers the chain).
- Production applies migrations automatically when the API starts (with the schema-owner login
  where configured). Rollback after a migration means restoring the pre-upgrade dump, never an
  Alembic downgrade on live data (`deployment.md` §8).

### 7.3 Data handling rules

- **No patient data** (names, answers, transcripts, messages, report text) in application logs,
  audit details, error messages, URLs or query strings, browser storage, analytics, job payloads
  or `ai_runs`. Request logs carry method, path, status, time and request id only.
- Identifiers in URLs are random UUIDs or the intake code. Caddy removes intake codes from access
  logs.
- New audit actions follow `area.verb` and use only ids, counts, flags and codes in details.
- Every new Facility-scoped query filters by `clinic_id` from the session (AD-2).
- Consent checks always filter `scope` (4.5).
- System messages and notifications never quote patient answers or free-text reasons.
- Patient-facing text never reassures, never implies a diagnosis, and is reviewed in every
  supported language. Placeholder content stays labelled.

### 7.4 Frontend rules

- All HTTP through `lib/api.ts` (or a feature `api.ts` that uses it).
- Every data view has loading, empty, error and retry states (PRD NFR-31).
- Status and alerts use text plus icon, never colour alone (NFR-20).
- No patient data in `localStorage`, `sessionStorage`, IndexedDB, object URLs kept after use, or
  URLs.

---

## 8. Stack

Versions are taken from `backend/uv.lock`, `frontend/package-lock.json`, the Dockerfiles and the
compose files on 2026-11-18.

| Name | Version |
| --- | --- |
| Python | 3.12 (`python:3.12-slim-trixie`; `requires-python >=3.12,<3.15`) |
| FastAPI | 0.162.0 |
| SQLAlchemy | 2.1.6 |
| Alembic | 1.20.1 |
| psycopg | 3.3.6 |
| anthropic SDK | 2.10.0 |
| cryptography (Fernet for MFA secrets) | 50.0.2 |
| ReportLab | 5.1.0 |
| uharfbuzz | 0.57.0 |
| PostgreSQL | 18.6 |
| Caddy | 2.10 |
| React | 19.3.1 |
| React Router | 8.5.1 |
| Vite | 8.3.5 |
| TypeScript | 7.0.2 |
| Tailwind CSS | 4.3.3 |
| Vitest | 5.0.5 |

---

## 9. Deployment view

### 9.1 Topology

One Linux host (Ubuntu Server 24.04 LTS or Debian 13 with Docker Engine 27+), or a Linux VM on
Windows Server. Docker Desktop on Windows 10/11 is acceptable only for tests or a short supervised
pilot, because it hides real client addresses (all patients would share one intake-guessing
limit). Full sizing, TLS and install steps are in [deployment.md](deployment.md).

| Container | Networks | Published | Storage | Hardening |
| --- | --- | --- | --- | --- |
| `web` (Caddy + React build) | edge | 443, 80 | `caddy_data` (certificates, internal CA key) | non-root, read-only, capabilities dropped |
| `api` (FastAPI, 1 worker + AI worker thread) | backend, edge | none | `voice_audio` (always mounted; written only when retention is on), tmpfs `/tmp` | non-root, read-only, capabilities dropped, 2 CPU / 1.5 GB limit |
| `db` (PostgreSQL 18.6) | backend | none | `pgdata`; WAL archive to the backup folder | runtime login is not a superuser |
| `backup` and `backup-init` | backend | none | `MEDIDESK_BACKUP_DIR` on a separate physical disk | non-root (`backup-init` runs once as root to prepare the folder) |
| `stt` (optional, profile `stt`) | backend | none | `stt_models` | 4 CPU / 6 GB limit by default |

```mermaid
flowchart TB
  subgraph Host["Hospital server"]
    subgraph Edge["edge network 172.30.250.0/24"]
      web["web :443 :80"]
    end
    subgraph Backend["backend network - internal"]
      api["api :8000"]
      db[("db :5432")]
      bk["backup"]
      stt["stt :8000 optional"]
    end
    vols[("volumes: pgdata, caddy_data,<br/>voice_audio, stt_models")]
    bdisk[("backup disk:<br/>dumps, base backups, WAL")]
  end
  lan["Staff LAN, kiosks, patient Wi-Fi VLAN"] -->|"443"| web
  web --> api
  api --> db
  api --> stt
  bk --> db
  db -->|"WAL archive"| bdisk
  bk --> bdisk
  bdisk -->|"GPG-encrypted copy, host task 03:00"| nas["NAS / off-server storage"]
  api -.->|"only if hosted AI approved"| internet["Internet: hosted AI in India"]
```

### 9.2 Operations envelope

- **TLS:** option A (public domain, ACME DNS-01, split-horizon DNS) for patient phones and voice;
  option B (Caddy internal CA) for managed devices only; option C (files). The health check warns
  21 days before expiry.
- **Backups:** continuous WAL archiving (a segment at least every 5 minutes, so about 5 minutes
  of data at risk), weekly base backup, nightly `pg_dump` at 01:30, GPG-encrypted off-server copy
  daily, restore drill before the pilot and quarterly, point-in-time recovery rehearsed yearly.
  Retained voice audio is **not** in the database backups.
- **Monitoring:** hourly `health-check` (containers healthy, HTTPS answers, last dump under 26 h,
  WAL archiving, disk below 85 %, certificate and CA expiry); in-app System Status
  (`/health/status`: database, AI provider and worker heartbeat within 30 s, queue, STT, alert
  delivery).
- **Logs:** container logs rotated and archived daily, kept at least 400 days (CERT-In 180 days,
  PRD NFR-23 one year). Database logs omit row values.
- **Upgrades:** versioned images (`MEDIDESK_VERSION`), backup first, migrations on start, rollback
  by restoring the pre-upgrade dump.
- **Incidents:** CERT-In report within 6 hours, DPDP Board report within 72 hours, "sign everyone
  out" command (`scripts.revoke_sessions`), key rotation scripts (`operations.md` §6–§8).
- **Failure modes:** server down means the paper intake form and verbal escalation; AI down means
  the Basic Draft; STT down means typing; alert delivery degraded means the banner plus nurse
  rounds (PRD NFR-17).

### 9.3 Environments

| Environment | How it runs | Data |
| --- | --- | --- |
| Development | `docker compose up -d db`, uvicorn `--reload` on 127.0.0.1:8000, Vite dev server on 5173 with `/api` proxy | Demo Facility (synthetic) plus a real-Facility rehearsal; `DEMO_MODE=true` |
| Test | pytest against `medidesk_test` (or one database per agent), Vitest with jsdom | Each test creates its own Facility |
| Production / pilot | `deploy/docker-compose.prod.yml` behind Caddy | Real Facility via `scripts.setup_facility`; never seeded; synthetic only until approvals |
| Staging | not defined yet; deployment.md asks for a staging server only for the ACME DNS build (AQ-14) | synthetic |

---

## 10. Security and privacy controls (summary for IT review)

| Concern | Control | Where |
| --- | --- | --- |
| Network exposure | Only Caddy published; API, database, backup and STT on an internal network | `deploy/docker-compose.prod.yml` |
| Transport | HTTPS everywhere, HSTS 1 year, `Secure` cookies required in production | `deploy/Caddyfile`, `core/config.py` |
| Passwords | scrypt hashing; temporary passwords must be changed; lockout 5 per 15 min | `core/security.py`, `routes/auth.py` |
| Second factor | TOTP (RFC 6238, ±1 step, replay blocked), secret encrypted with Fernet (`MFA_ENCRYPTION_KEY`, rotation supported), 8 single-use recovery codes stored as SHA-256 hashes; Facility can require it for admins and clinician approvers | `services/mfa.py`, `api/deps.py` |
| Sessions | Hashed opaque tokens; absolute 8 h; idle 30 min (not effective while a staff screen is open, see section 12 item 10); pending-MFA sessions limited to 10 min and three paths; re-auth for approval | `api/deps.py` |
| CSRF | Custom header required on unsafe requests plus SameSite=Strict | `core/middleware.py` |
| Authorization | Role and permission dependencies on every endpoint; Facility from the session; 404 across Facilities | `api/deps.py`, routes |
| Patient access | Single-use 6-character code, 2 h, device-bound, year-of-birth check, 5 attempts per code, 20 failures per address per 10 min | `services/intake_codes.py`, `core/rate_limit.py` |
| Headers | CSP, `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, `Cache-Control: no-store`, microphone allowed only for self | `core/middleware.py`, `deploy/Caddyfile` |
| Logs | Path-only request logs with request id; redacted Caddy access log; terse database errors | `core/middleware.py`, `deploy/Caddyfile`, compose |
| Audit | Append-only table with database triggers; sensitive keys refused; export audited | `services/audit.py`, migration `0002` |
| Database least privilege | Separate schema-owner and data-only runtime logins | `deploy/scripts/container/db-roles.sh`, `deploy/scripts/upgrade-db-roles.*` |
| Outbound traffic | API has **no** internet route (`edge`/`backend`/`egress` are internal); hosted AI or a remote STT engine only through the `egress-proxy` (Squid allow-list, compose profile `egress`) | done 2026-11-18 (AQ-13 resolved) |
| AI data flow | De-identified payload, validator gate, Facility DPA gate, quality-suite gate, India-only default | `services/ai_service.py`, `routes/facility.py` |
| Voice data flow | Audio deleted by default; retention needs three conditions; transcripts never logged | `services/voice_service.py` |
| Secrets | Server-side environment only; generated by `generate-secrets` scripts; env file restricted to administrators | `deploy/scripts/` |

---

## 11. Known limitations and open architecture questions

### 11.1 Known limitations (from the code, 2026-11-18)

1. Speech-to-text is mock-only. No engine has been measured on Hindi or drug names. Do not enable
   voice for real patients before the benchmark (FR-60, OQ 13, OQ 14).
2. Hosted AI adapters have never called a real API. The Bedrock adapter does not yet check at
   start that the inference profile only routes to Indian regions (technical report R5), and
   production does not check that `AI_MODEL` is an India-only (`in.`) profile.
3. PDF header and footer text is not shaped. Devanagari names there render incorrectly. Body text
   is shaped.
4. One API process only (AD-16). No load test has been run (NFR-1 to NFR-4 unverified).
5. Near-real-time updates use polling. The Alert Station polls every 5 s, which is at the edge of
   the 5-second delivery target in FR-41.
6. Immutability of report versions, reviews and messages is enforced by services, not by database
   triggers (only the audit table has triggers).
7. No retention job (FR-80). Retained voice audio of confirmed answers has no expiry, is not
   encrypted at rest by MediDesk, and is not in backups (NFR-25 planned; research R4 suggested a
   72-hour maximum).
8. `ai_quality_runs` is server-wide (no `clinic_id`). The quality-suite POST is synchronous; use the
   CLI for hosted providers.
9. The client-side safety fallback cannot create a server alert when saving fails.
10. Application logs are plain text lines with a request id, not JSON (NFR-22 asks for
    structured logs).
11. Only English and Hindi exist (`models/constants.LANGUAGES`); a regional language needs code
    and content changes (OQ 1).
12. The 30-minute staff idle timeout does not fire while a staff screen is open, because
    background polls count as activity (AD-3, section 12).
13. The AI quality gate is not bound to the provider and model at run time (AD-12).
14. The API container is always on the `edge` network, which is not internal, so it has
    unrestricted outbound internet access even when AI is off (AQ-13). **Resolved 2026-11-18:** internal networks + opt-in egress proxy with a host allow-list.
15. **Updated 2026-11-18 to Caddy 2.11.9.** Previously the web image used Caddy 2.10 (`frontend/Dockerfile`); the maintained line is 2.11.x with
    security fixes. There is no written patch cadence for base images and dependencies beyond
    the monthly check in `operations.md`, and no staging environment is defined (AQ-14).
16. Safety Rules are Facility-wide and match only by `question_id`; a second department with a
    different questionnaire could reuse an id and get the wrong rule (AQ-15). `department_ids` on
    users filters the review queue; it is not an access boundary.

### 11.2 Open architecture questions

| # | Question | Why it matters | Linked PRD items |
| --- | --- | --- | --- |
| AQ-1 | Should every clinician who can approve reports be covered by the Facility's two-step requirement? Today any `clinician` can approve (`routes/reports.py`), but `mfa_required` forces enrolment only for Facility Admins and `clinician_approver` users (`services/mfa.py`). Step-up applies only to approvers who chose to enrol. | Approval is the clinical-record moment; research R6 asked for MFA on approval. | FR-37, FR-67, FR-69, NFR-8 |
| AQ-2 | Should the "checked medicines, allergies, missing items and contradictions" confirmation be sent to and stored by the server? Today it is enforced only in the approve dialog (`frontend/src/features/review/ReviewActions.tsx`); `ApproveRequest` has no such field. | Evidence of a deliberate review; API callers can skip it. | FR-68 |
| AQ-3 | Push for alerts and chat: SSE (research R10) or keep polling? | Alert delivery target of 5 s; server load with many open screens. | FR-41, FR-62, NFR-1 |
| AQ-4 | Add database triggers that refuse UPDATE and DELETE on `report_versions`, `clinical_reviews`, `encounter_messages` and `intake_answers` content columns, like the audit table? | Defence in depth now that the runtime login is data-only. | FR-46, NFR-26 |
| AQ-5 | Tamper evidence beyond the per-approval hash: hash-chain audit rows, sign with a Facility key, or hash the PDF? | Court evidence under BSA s.63; research suggested both. | FR-70, PRD §9.3 |
| AQ-6 | Which speech engine, and will it need a custom sidecar that exposes the OpenAI-compatible route (Indic models do not ship one)? | Hindi accuracy and hardware (GPU) choice. | FR-60, OQ 13, OQ 14, OQ 18 |
| AQ-7 | Bedrock start-up check (`GetInferenceProfile`), an allowlist of India-only model ids, and storing the approved provider, model and prompt version on the Facility so a configuration change cannot skip the quality gate. | Data residency promise in FR-74; AD-12 gap. | FR-33, FR-74, OQ 3 |
| AQ-8 | Retention design: an audited retention job, retained-audio expiry and encryption, and whether messages and audio are part of the medical record. | DPDP minimisation and record-keeping duties. | FR-57, FR-80, NFR-13, NFR-25, OQ 16 |
| AQ-9 | Scale beyond one process (database-backed limiter, separate worker container) if the pilot volume or a second department needs it. | AD-16 limits throughput. | NFR-1, OQ 7 |
| AQ-10 | Directory sign-in or SSO, and a phishing-resistant factor (WebAuthn). | Hospital IT policy. | FR-67, OQ 6 |
| AQ-11 | Patient phone access: hospital Wi-Fi only, or an externally published intake address? | Changes the network design and TLS option. | FR-76, OQ 5 |
| AQ-12 | ABDM Scan & Share at intake start and FHIR export of approved reports. | Needed only if the hospital is an ABDM user. | OQ 17 |
| AQ-13 | **Resolved 2026-11-18** (internal networks + `egress-proxy` allow-list, see `docs/deployment.md` §3.1). Was: limit the API's outbound traffic: put it on an internal network when AI is not hosted, or allow only the approved provider's address (egress proxy or firewall rule). | Today the API can reach the whole internet. | NFR-30, FR-74 |
| AQ-14 | Caddy part **done** (2.11.9); still open: patch and release policy,  base-image and dependency scanning on every build (NFR-10), and a staging server for upgrades and the untested ACME DNS and STT builds. | Security fixes; safe upgrades. | NFR-10, FR-76 |
| AQ-15 | Should Safety Rules name the questionnaire they apply to, and should publishing a questionnaire version fail if an active rule targets a question id or option it no longer has? | A second department or a new questionnaire version could silently break an alert. | FR-21, FR-39, FR-88 |
| AQ-16 | Audit trail per patient: add a patient reference to patient-related audit events, and keep a registry of action names, to answer access requests and breach investigations. | DPDP rights and breach reports. | FR-46, FR-83 |

The full PRD open-question list (OQ 1–18, owners and deadlines) is in PRD §15.

---

## 12. Differences found between documents and code (2026-11-18)

These were found while writing this document. The code was treated as the truth.

1. **Database logins: code is ahead of the documents.** `deploy/docker-compose.prod.yml`
   requires a schema-owner login (`POSTGRES_OWNER_PASSWORD`, `MIGRATION_DATABASE_URL`) and a
   data-only runtime login (`deploy/scripts/container/db-roles.sh`,
   `deploy/scripts/upgrade-db-roles.{sh,ps1}`; `generate-secrets` writes the owner password). But
   `docs/operations.md` ("Separate migration login (optional hardening)") still says the default
   packaging uses one owning login, `CLAUDE.md` §5, §12 and §15 still list the wiring as in
   progress or not done, and `docs/deployment.md` (§5.2 configure, §7 upgrade) never mentions
   the owner password or running `upgrade-db-roles` on existing installs.
   **Update 2026-11-18:** the documents now match. Since then, a one-shot `migrate` service is
   the only container with the owner login; `api` waits for it and never receives
   `MIGRATION_DATABASE_URL` or the owner password, and the runtime login can only read
   `alembic_version` (`db-roles.sh verify` checks 17–19, health check fails on an owner login in
   the api container).
2. **STT image pinning.** `docs/deployment.md` §6 (and a comment in the compose file) say to pin
   the STT image and avoid `latest`, but the default value in `deploy/docker-compose.prod.yml`
   (`stt` service) is still `ghcr.io/speaches-ai/speaches:latest-cpu`. A safer default would make
   `STT_IMAGE` required when the `stt` profile is used.
3. **Approval content check is client-only.** PRD FR-68 says the clinician must confirm that
   medicines, allergies, missing items and contradictions were checked. Only
   `frontend/src/features/review/ReviewActions.tsx` enforces this; `backend/app/schemas/report.py`
   `ApproveRequest` has no field for it, and `clinical_reviews` does not record it (AQ-2).
4. **Transcript clean-up is done but still listed as pending.** `CLAUDE.md` §5 "Pending" and §12
   say transcripts of idle-expired sessions are not auto-discarded. But
   `backend/app/services/voice_service.py` `discard_stale` (called by the AI worker every 10
   minutes) discards every unconfirmed transcript older than 24 hours, whatever the session
   state. `CLAUDE.md` §5 "Voice cleanup (done)" agrees with the code.
5. **Restore drill status.** `CLAUDE.md` §11 lists "backup/restore drill (deployment agent
   pending)" as not tested, while `CLAUDE.md` §5 says restore and PITR drills were verified on a
   throwaway stack.
6. **Test counts.** PRD §0.2 says "backend 548 tests" citing `CLAUDE.md`; `CLAUDE.md` §3 says
   552 (final run).
7. **Bedrock residency check.** PRD addendum B and technical report R5 describe verifying
   destinations with `GetInferenceProfile` at start-up. `backend/app/providers/ai_anthropic.py`
   does not do this, and `core/config.py` does not restrict `AI_MODEL` for `anthropic_bedrock`
   (AQ-7). `CLAUDE.md` §4 does not claim it is built, but the addendum reads as if it is.
8. **Structured logs.** PRD NFR-22 asks for structured logs; `backend/app/core/logging.py` writes
   plain-text lines (with a request id).
9. **MFA scope.** Technical report R6 asks for MFA on Technical Admins and on approval; the
   Facility requirement in `backend/app/services/mfa.py` (`required_for`) covers Facility Admins
   and `clinician_approver` only, and report approval is open to every `clinician`
   (`backend/app/api/routes/reports.py`). The PRD (FR-67, NFR-8) marks Technical Admin coverage as
   planned, so this is a known gap, not a bug (AQ-1).
10. **Idle timeout claimed but not effective.** `CLAUDE.md` §4 and PRD FR-1 describe a 30-minute
    idle timeout. `backend/app/api/deps.py` (`_load_session`) sets `last_seen_at` on every
    request, and `frontend/src/components/AppShell.tsx` polls `/messages/unread` and the alert
    summary every 15 s, so an open staff screen never goes idle. This is a defect to fix (AD-3).
11. **Thin routes.** `CLAUDE.md` §6 presents a clean routes → services layering. In practice
    several route modules hold business logic, audit calls and commits (AD-1 legacy list).
12. **AI quality gate at run time.** `CLAUDE.md` §4 and v2-features §6 say enabling a hosted
    provider needs a passing run for that provider and model. True at enable time
    (`backend/app/api/routes/facility.py`), but `backend/app/services/ai_service.py`
    (`get_provider`) does not re-check it, so a later change of `AI_MODEL` is not gated (AD-12).
13. **Worker in production.** `CLAUDE.md` §9 says `AI_WORKER_ENABLED` defaults to true; production
    only enforces it through the compose file (`AI_WORKER_ENABLED: "true"`), not in
    `backend/app/core/config.py` (AD-18).

---

## 13. Deferred

Decided not to decide now, with the condition to revisit:

| Item | Revisit when |
| --- | --- |
| Push transport (SSE) for alerts and chat | FR-41 delivery is measured on hospital hardware, or the pilot asks for faster chat (AQ-3). |
| Horizontal scaling and a separate worker container | Load test shows one process is not enough, or a second department goes live (AQ-9). |
| Regional language support beyond `en` and `hi` | The pilot hospital names the language (OQ 1). |
| HIS, ABDM, FHIR, SSO, SMS and WhatsApp integrations | Hospital requirement confirmed (OQ 6, OQ 17); each needs its own decision. |
| Retention job and data-principal requests (FR-80, FR-83) | Medical-records committee and counsel answer OQ 2 and OQ 16. |
| Choice of speech engine and hosted STT adapter | Benchmark on about 200 synthetic Hindi clips (FR-60). |
| WebAuthn second factor | After the pilot's MFA rollout, or if hospital IT requires it (OQ 6). |
| Aadhaar eSign or DSC for approvals | Only after legal review (PRD §9.3). |
| Patient merge tool | Not planned; duplicates are warned about, never merged. |

---

## Appendix A. Source tree (top levels)

```text
E:\MediDesk AI\
  backend\
    app\
      api\deps.py            session, MFA gates, roles, get_owned
      api\routes\            one module per area (section 3.3)
      core\                  config, errors, logging, middleware, security, rate_limit
      db\                    declarative base (naming convention), engine and session
      models\                tables and constants (CHECK vocabularies)
      providers\             AI and STT protocols and adapters
      schemas\               Pydantic shapes, draft content shape
      services\              business logic, audit, worker
      main.py                app factory, middleware, routers, worker lifespan
    alembic\versions\        0001 clinics, 0002 core OPD schema and audit trigger, 0003 v2
    scripts\                 setup_facility, seed_demo, ai_quality_suite, revoke_sessions, rotate_mfa_key
    tests\                   test_<area>.py, conftest, factories, helpers
    Dockerfile
  frontend\
    src\app\App.tsx          routes, lazy staff pages
    src\components\          AppShell, RequireAuth, shared UI
    src\features\<area>\     screens, api.ts, tests per area
    src\lib\                 api client, formatting
    Dockerfile               Caddy image with the built app
  deploy\
    docker-compose.prod.yml  production stack
    Caddyfile                edge configuration
    postgres-init\           first-start database role hook
    scripts\                 operator scripts (.ps1 and .sh), container helpers
  docs\
    architecture.md          this document
    deployment.md, operations.md
    design\v2-features.md    v2 design contract
  docker-compose.yml         development database
```
