# CLAUDE.md — MediDesk AI (single source of truth)

This file is the permanent project handover. Every session: **read this first**, inspect only the files a task needs, continue from the latest verified state below, and **update this file** after significant progress or decisions. A feature is complete only when it is implemented and tested — never just because it is listed here.

Last updated: 2026-11-18 (load test + performance fixes, migration 0007; v2 built, integrated and tested: voice, chat-style intake, care-team messages, MFA + approval fingerprint, background AI + Claude adapters + AI quality suite, system status; deep research done). **Checkpoint 2026-11-18 evening: see "Resume here" below.**

---

## ▶ Kiosk AI interview (owner direction 2026-11-18) — STORIES 1–8 DONE (7–8 added 2026-11-19)

**What it is:** an ATM-like kiosk that talks with the patient (voice or touch, Hindi/English), asks AI-written follow-up questions under guardrails after the main complaint, and prints an A4 **patient sheet** for the doctor. The sheet carries AI-suggested tests from a doctor-approved list, each with "Needed" / "Not needed" boxes. The doctor side is paper only. The patient starts with a reception token. The laboratory module was removed.

**Owner decisions (override earlier rules for this sheet only):**
- The AI writes follow-ups.
- Suggested tests are printed on the patient sheet.
- The sheet prints unapproved, with the labels "Prepared by AI from the patient's own answers · NOT checked by a doctor · Not a diagnosis · Suggested tests are not orders".

Every other §2 rule still applies. The CDSCO position on AI test suggestions is an open regulatory risk.

**BMAD artifacts:** `_bmad-output/specs/spec-kiosk-ai-interview/`
- `SPEC.md` (CAP-1..9), `interview-guardrails.md`, `printed-sheet.md`, `brownfield.md`
- `stories.yaml` + `stories/1..6-*.md`, each with a review triage log
- `.memlog.md`
- Deferred items: `_bmad-output/implementation-artifacts/deferred-work.md`

**Built and reviewed** (BMAD 3-layer review + fix loop per story):
1. **Interviewer backend**
   - Migration **0008**: `interview_turns`, `interview_answers`, `clinics.kiosk_interview_enabled|interview_followup_cap`, `intake_sessions` interview state, `ai_runs.purpose`.
   - `services/interview_service.py`; endpoints `GET /intake/interview/next`, `POST /intake/interview/turns/{id}/answer`.
   - Guardrail validator (EN/HI banned terms with stem matching, identity terms, one question ≤140 characters, language check, no second sentence).
   - Fallback to fixed questions: timeout `INTERVIEW_AI_TIMEOUT_SECONDS`=4; 3 failures stop follow-ups.
   - The AI call runs outside the session row lock.
   - Interviewer prompt `kiosk-interview-v1` with its own quality suite (`scripts.ai_quality_suite --suite interview`, 28 cases).
   - Interview payload also redacts Aadhaar and email.
2. **Kiosk conversation UI** (`features/interview/`)
   - Browser text-to-speech (`hi-IN`/`en-IN`), Repeat, Mute, Speak/Type, choices, voice via `turn:<id>`.
   - Follow-ups in chat history and the review step; fallbacks; no speech while recording.
3. **Test catalogue**
   - Migration **0009** (lead): `test_catalogue_entries`, `printed_sheets`, `clinics.test_suggestion_cap`.
   - `/test-catalogue` create / approve (Clinician Approver, four-eyes) / retire; admin page `/admin/test-catalogue`.
   - 12 sample tests seeded (`scripts.seed_demo_tests`).
4. **Report from the conversation**
   - Draft field `history_of_present_illness` from follow-up answers; `suggested_tests[]` only from the approved catalogue.
   - Each suggestion is dropped if:
     - its code is unknown;
     - its reason is not grounded (every quoted span must appear in a cited answer, with a ≥4-letter content word);
     - its symptom was denied (negated);
     - it uses banned words (no condition names / "rule out" / urgency);
     - it is over the cap.
   - Draft prompt is now **`intake-draft-v3`** (hosted providers need a new quality run). Mock suite 65/65.
   - Follow-up answer changes trigger `answers_changed`.
   - The approved PDF prints the history but never the suggestions.
5. **Patient sheet**
   - `report_pdf.build_patient_sheet_pdf`.
   - Kiosk submit returns a one-time 10-min `sheet_token`; `POST /intake/sheet` (`X-Sheet-Token`) waits ≤`SHEET_AI_WAIT_SECONDS` (25) for the AI draft (commits between polls, max 8 concurrent waits), then prints.
   - Kiosk silent print via hidden iframe; the reset is held until printing settles.
   - Staff "Print/Reprint sheet" on the visit page (`POST /encounters/{id}/sheet/reprint`).
   - Audit `sheet.printed|reprinted`.

**Verified:** backend **997** tests, frontend **370**, ruff/tsc/oxlint/build clean. The dev DB is at **0009** (backups `medidesk-before-0008-…`, `medidesk-before-0009-20261118-151244.dump`). The demo Facility has `kiosk_interview_enabled=true` and the 12 approved sample tests.

**Story 6 (done):** live demo checks: English API 28/28, Hindi PASS, fixed-questions fallback 26/26, kiosk browser 14/15 (only the benign `/auth/me` 401 probe), regression 47/47 + 16/16 + 8/8; the sheet now prints each follow-up question next to its answer; docs updated (deployment §5.6 kiosk printing, clinical-safety and threat-model addenda). Open owner/clinical items:
- clinician-approved test list and follow-up wording
- fluent Hindi review
- CDSCO position
- real kiosk printer/Chrome `--kiosk-printing` and Hindi TTS voice testing
- hosted-AI quality runs for `kiosk-interview-v1` and `intake-draft-v3`

**Stories 7–8 (2026-11-19, from deferred work; reviewed + patched):**
- **7 Housekeeping:**
  - One shared, bounded pool (8 workers) for AI provider calls. When it is full, calls get `AIProviderBusy`, a fallback that does not count towards the 3-failure stop.
  - `kiosk_interview_status {enabled, can_run, reason_code, message}` on `GET /facility` and `/health/status`, informational only. `KioskInterviewCard` (switch + warning) on the Facility page.
  - Housekeeping purges unclaimed, expired kiosk sheet tokens (more than 24 h past expiry).
- **8 Free-text danger signs:**
  - Deterministic rule op `mentions_any` with phrases (a trailing `*` makes the last word a prefix). It applies to one text question, or to the reserved id `free_text` (every text answer + kiosk follow-up answers).
  - The same normalisation in Python and TS (NFC, casefold, Cf/nukta/apostrophes removed, chandrabindu→anusvara), with shared vectors in `tests/data/free_text_vectors.json`.
  - **No negation suppression** (decision).
  - Migration **0010**: `safety_alerts.trigger_interview_answer_id`.
  - The follow-up answer is committed with its alert before the next AI call, and the follow-up response returns `safety_instructions`.
  - Client fallback for failed follow-up saves.
  - Alert Station and the sheet re-check superseded triggers against current answers.
  - Placeholder rule `danger_words_free_text` (42 EN/HI/romanised phrases); `scripts.seed_demo_free_text_rule` adds it to the demo (done).
- **Verified:** backend **1130**, frontend **425**, ruff/tsc/lint/build clean, live check 11/11.
- Dev DB at **0010** (backup `medidesk-before-0010-20261119-002413.dump`).
- Browser sweep of all 6 demo users / 42 pages: no errors.

**Demo quick access + kiosk machine kit (2026-11-19, owner request "demo without username/password; machine to integrate"):**
- `api/routes/demo.py`: `GET /demo/accounts`, `POST /demo/sign-in {username}` (no password), `POST /demo/kiosk-visit` (synthetic patient + visit + code). The endpoints are 404 unless `DEMO_MODE` and `DEMO_QUICK_ACCESS` (default true) are on outside production, and only inside `DEMO_CLINIC_NAME`. Accounts with two-step sign-in are excluded. Audited (`demo_quick_access: true`).
- UI: `features/auth/DemoAccess.tsx` (panel on the sign-in page); `StartForm` gets `demoVisit` ("Try a demo visit" on the kiosk).
- Kit: `deploy/kiosk/{start-demo,start-kiosk,install-kiosk-autostart}.ps1` (Chrome/Edge `--kiosk --kiosk-printing`, relaunch loop, logon task); buyer and set-up guide `docs/kiosk-machine.md`.
- Verified: backend demo/auth/config 48, frontend 428 (41 files), lint/build clean, browser check 5/5. **Not tested:** the scripts on real kiosk hardware or a printer, the autostart task, `start-demo.ps1` end-to-end on a fresh PC.

**Full project audit (2026-11-25, owner "Master Project Update Prompt" Part 2; no code changed):** `_bmad-output/planning-artifacts/medidesk-audit/` (11 files).
- Backend 1139 and frontend 428 tests pass. Frontend tests are flaky under CPU load (5 s timeout).
- Fix first:
  - demo quick access is on by default (Security F-01);
  - SQL parameters can reach the logs (F-02);
  - DB-level immutability (F-03);
  - Technical Admin lands on a no-access page (Frontend F-1);
  - compose omits `SHEET_AI_WAIT_SECONDS`, `INTERVIEW_AI_TIMEOUT_SECONDS`, `VOICE_RETAIN_HOURS` (Deployment F-01);
  - backups sit on the same host (Deployment F-02).
- Requested, not built: appointments, visit lifecycle (arrival/departure/close), HOD and department RBAC, kiosk and printer registry, family-history question.
- **Conflicts with PRD §7.1/§12 and §2, owner decision needed:** diagnosis, signed prescriptions, test orders, follow-up plans, HOD access to clinical records.
- The owner's prompt was cut off at Part 4 Step 10.
- **Phase A fixes done (2026-11-25):**
  - Security F-01: demo quick access defaults off (`DEMO_QUICK_ACCESS=true` set in the local `.env`), loopback-only (`DEMO_QUICK_ACCESS_LOOPBACK_ONLY`), and the kiosk-visit is rate-limited (30 per 10 min).
  - F-02: `hide_parameters=True` on both engines, plus the log filter `core/logging.DatabaseErrorRedactionFilter` that hides database error text.
  - F-03: **migration 0011** adds triggers that refuse UPDATE/DELETE/TRUNCATE on 9 clinical tables (only supersede, void and turn-status columns may change). The dev DB is at 0011 (backup `medidesk-before-0011-20261125-150337.dump`).
  - Technical Admin now lands on /status.
  - Vitest timeout raised to 20 s.
  - Patient sheet: bilingual "NOT CHECKED BY A DOCTOR" banner on every page; "Patient said: none" vs "Not answered — ask the patient"; AI follow-up text no longer exempt from banned terms.
  - Deployment:
    - compose passes `SHEET_AI_WAIT_SECONDS`, `INTERVIEW_AI_TIMEOUT_SECONDS`, `VOICE_RETAIN_HOURS`, and sets `DEMO_QUICK_ACCESS=false`;
    - go-live blockers added: separate backup disk, off-host copy of PITR material, disk encryption;
    - `.bak` secret copies are restricted and removed after rotation;
    - kiosk profile moved to `%LOCALAPPDATA%`; kiosk lock-down documented.
  - Verified: backend **1158**, frontend **429**, ruff/tsc/lint/build clean.
  - Not done: Deployment F-06 and F-07 (they need a live stack drill).
- **Story 9 done (2026-11-25), patient language (`stories/9-bilingual-chatbot.md`):**
  - Patients see **only the language they chose**; the "हिन्दी | English" switch mid-chat changes the whole screen. The start and language-choice screens stay bilingual.
  - AI follow-ups carry a guarded translation (prompt **`kiosk-interview-v2`**, so hosted AI needs a new quality run). The translation check covers choice order/numbers and romanised-Hindi banned terms.
  - `choice_index` stores the original option.
  - Migrations **0012** (`interview_turns.translation`) and **0013** (`interview_answers.language`). The dev DB is at **0013**.
  - Verified: backend **1207**, frontend **445**, mock suites interview 39/39 and main 65/65, live 10/10, browser 5/5.
- Next: visit steps (arrived → at kiosk → waiting for doctor → done), then HOD with department access.

**Per-patient cost estimate given to the owner:** about ₹3–7 with hosted AI; hardware ₹0.5–1.3 over 5 years (estimates, not quotes).


---

## 1. Project overview

MediDesk AI is a **patient intake and clinical documentation assistant** for **hospital outpatient departments (OPDs) in India**. Patients answer a clinician-approved questionnaire (Hindi, English, + one regional language later) on a waiting-hall **kiosk**, their **own phone via QR code**, or **with staff help** — by typing or, if they agree, **by voice** (the transcript is always confirmed by the speaker). The system builds an **Intake Draft** (AI-organised, or a non-AI **Basic Draft**) that links every statement to the patient's original answer. A clinician reviews it beside the original answers, edits (also by dictation), and **approves electronically** (identity + recent sign-in + optional two-step code + acknowledgement of open safety alerts); only then is a PDF printable. Deterministic, clinician-approved **Safety Rules** alert staff. Staff coordinate per visit in a **care-team chat**.

**It is not an AI doctor.** It never diagnoses, prescribes, orders tests, triages, decides treatment, or tells a patient they are safe. Synthetic data only; nothing is clinically validated or legally approved.

Inputs: `docs/source/` (master prompt, blueprint). PRD: `_bmad-output/planning-artifacts/prds/prd-medidesk-ai-2026-10-31/prd.md` (**revision 4**, 2026-11-25, draft; adds kiosk FR-92–FR-101, UJ-9; validation report `validation-report.md` covers rev 3 only; decisions needing humans — PRD open questions 4, 13, 14, 19–35). **Research reports (2026-11-18, cited):** `_bmad-output/planning-artifacts/research/{technical,domain,competitive}-medidesk-ai-india-clinic-intake-2026-10-31/report.md`. v2 design contract: `docs/design/v2-features.md`.

## 2. How to work on this project (binding)

- **User preferences:** do not ask questions — make safe, reasonable decisions, record them (section 13), mention them at the end. Stop only for destructive/irreversible/outward-facing actions. Keep working until the user says stop. **Everything downloaded goes on the E: drive** (npm cache and uv cache on E:; Playwright browsers in `E:\dev-cache\ms-playwright`; dev DB backups in `E:\dev-cache\medidesk-backups`). Give PowerShell commands. Never claim tests passed unless run.
- **Preserve the project:** no rebuilds, no architecture swaps, no deleting working features or data, never reset the dev database (back it up before migrating), schema changes only via new Alembic migrations, keep API compatibility, keep folder structure and naming, avoid new dependencies unless clearly needed.
- **Multi-agent work:** split by file ownership (backend routes/services/tests per area; frontend `src/features/<area>`), give each backend agent its own test database (`docker exec medidesk-db-1 psql -U medidesk -d medidesk -c "CREATE DATABASE medidesk_test_x"`; point `TEST_DATABASE_URL` at it; drop it afterwards). Shared files (models, migrations, deps, main.py, config, conftest/factories, `src/lib`, `src/components`, `App.tsx`, `AppShell`) are changed only by the lead agent. Write a contract first (as `docs/design/v2-features.md`). Subagents cannot write report files into `_bmad-output` (harness rule) — they return the text and the lead saves it.
- **Clinical safety rules (never relax):** original answers preserved (corrections insert new rows); AI output is an unapproved draft; only Clinicians approve (explicit, identity-confirmed, recently authenticated, open alerts acknowledged); statements traceable to answers; missing/contradictory info shown; safety alerts are deterministic rules, never the LLM; AI text must not contain diagnosis/advice/reassurance/**triage-urgency** wording; AI failure never blocks intake (Basic Draft); voice transcripts are never saved without the speaker's confirmation; patient screens never imply safety or a diagnosis; placeholder rules labelled "Placeholder — not clinically validated"; PDFs say "approved electronically", **never "digitally signed"**.
- **Security rules:** server-side permissions on every endpoint; Facility scope from the session only (other-Facility rows → 404); no secrets in Git/frontend/logs; no patient data (answers, transcripts, messages) in logs, URLs, audit details or browser storage; audit every sensitive action; production refuses insecure settings.

## 3. Project status

| Area | Status |
| --- | --- |
| M0–M7 (foundation, auth & roles, patients/encounters/queue, text intake, review + PDF + audit, AI adapter, safety alerts) | **Done, tested** (placeholder safety rules; mock AI) |
| M8 voice | **Done, tested (v2)** with the **mock** speech-to-text provider; real engine not chosen/benchmarked |
| v2: chat-style intake, care-team messages, MFA + approval fingerprint, background AI jobs, Claude adapters, AI quality suite (41 cases), system status | **Done, tested** |
| v2: on-prem deployment packaging (Docker, Caddy TLS, backups, PITR, runbooks) | **Done, verified on a throwaway stack** — `docs/deployment.md`, `docs/operations.md`, `deploy/` |
| PRD revision 2 (v2 + research + review fixes; FR-1..FR-88, NFR-1..NFR-31, built/planned labels) | **Done** (status draft; reviewer pass not re-run) |
| M9 pilot readiness | Not done — approvals in section 15 |

**Dev database state (2026-11-18):** migration **0003 applied** (backup before it: `E:\dev-cache\medidesk-backups\medidesk-before-0003-20261118-040043.dump`). `DEMO_MODE=true`; demo Facility "Demo City Hospital (synthetic)" active with **voice enabled**; six demo accounts active (password-only; `lead.demo` MFA was enabled in the live test and then reset). Real Facility **"MediDesk Hospital OPD"** also exists (first admin `admin`, temporary password given to the user once; questionnaire draft + placeholder rules awaiting clinician approval). API runs with the background AI worker on.

**Verified 2026-11-18 (after the performance fixes, migration 0007, route focus, intake-session sweep, sign-in pruning, shaped PDF header/footer and the Users pager):** backend **718 tests passed**, frontend **281 passed** (33 files), ruff/tsc/oxlint/build clean (main bundle 357 kB); live v2 workflow **47/47**, browser smoke **16/16**, passkey **8/8** and route-focus keyboard check **4/4** against the demo at migration **0007**. Earlier (safety/security fix round): same suites with migration **0004** applied (backup before it: `E:\dev-cache\medidesk-backups\medidesk-before-0004-20261118-051340.dump`). Earlier v2 integration: backend 552, ruff + format clean; frontend **227 tests passed** (28 files), tsc + oxlint clean, production build OK (main bundle 346 kB after lazy-loading staff pages); **live v2 API end-to-end 48/48** (voice consent → mock transcription → confirmed voice answer, background AI job, clinician dictation, care-team chat, MFA enrol → pending login → verify, approval refused without alert acknowledgement → approved with fingerprint + history + verify, system status, AI quality suite 41/41, audit has no transcript/message text); **headless browser smoke 16/16** incl. a real Chromium fake-microphone recording → transcript → confirm on a 390 px phone, chat view, care-team chat, messages badge, status and facility cards. Earlier v1 checks: live workflow 54/54, UI smoke 11/11, non-demo go-live rehearsal 33/33.

## 4. Completed features (implemented and tested)

**Key:** ✅ implemented + automated tests + live check · ☑️ implemented + automated tests · ◐ partial.

v1 (unchanged, see code): ✅ staff sign-in/sessions/lockout/re-auth/Alert Station · ✅ roles + Facility isolation + CSRF · ☑️ user management · ☑️ facility settings/departments/AI toggle (DPA) · ✅ patients (duplicate warning never merges) · ✅ encounters/tokens/queue/dashboard · ✅ intake (codes, QR, kiosk, phone, staff-assisted, consent, branching, answer states, help, confirm, submit, nothing in browser storage) · ✅ deterministic safety alerts + Alert Station · ✅ AI drafting with de-identification, strict validation, Basic Draft fallback · ✅ clinician review/edit/versions/approve/reject/follow-up/re-review · ✅ approved-only PDFs with shaped Hindi body · ✅ append-only audit log + export · ✅ Demo Mode, seed, `setup_facility.py` (`--close-demo`).

v2:
- ✅ **Voice answers** — STT providers `mock` / `disabled` / `openai_compatible` (any `/v1/audio/transcriptions` server, e.g. self-hosted); Facility switch `voice_enabled`; separate voice consent (`consent_records.scope="voice"`), declining never blocks intake; tap-to-talk, 30 s clips (countdown from 25 s), < 1 s refused, 4 MB cap, audio types whitelist; empty / silence-hallucination transcripts → `no_speech`; transcript shown as editable draft with "Correct — use this / Say again / Type instead"; medicine-name check prompt; mic hidden after 3 failed tries; voice only for text questions; answer saved with `input_mode="voice"` + transcript link; unconfirmed transcripts discarded on submit/end; audio never stored unless `voice_retain_audio` + `VOICE_AUDIO_DIR` + voice consent; 30 recordings per session; HTTPS/secure-context detection ("please type instead").
- ✅ **Clinician dictation** into clinician note/assessment (review screen, shown when the Facility has voice on).
- ✅ **Chat-style intake view** (same scripted questions; default on for patient phones, off on kiosk/staff-assisted; "Automated questions from the hospital — not a doctor"; "Change" on earlier answers; no AI chat).
- ✅ **Care-team messages** per visit (staff only, immutable, audited without body, urgent flag ≠ Safety Alert, unread badge, Messages page, panel on visit and review pages, system messages on approve/reject/follow-up).
- ✅ **Two-step sign-in (TOTP)** — RFC 6238, replay protection, Fernet-encrypted secrets, 8 single-use recovery codes, pending sessions, Facility switch `mfa_required` forcing enrolment for admins and **all clinicians**, admin reset, lockout shared with passwords, "My security" page with QR rendered locally.
- ✅ **Stronger approval** — approve dialog shows medicines/allergies and requires: identity confirmed, "checked medicines/allergies/missing/contradictions", acknowledgement of open safety alerts (server-enforced 422); MFA step-up within 10 min or code; content SHA-256 fingerprint stored + printed ("Approved electronically by … · Approval fingerprint"); `GET /reports/{id}/verify`; approval history with auth method.
- ✅ **Background AI jobs** (DB queue, `SKIP LOCKED`, retries/backoff, stale recovery, heartbeat; submit returns in ~50 ms; late AI draft never replaces an opened report; review page polls and offers "use newer draft").
- ☑️ **Hosted Claude adapters** (official `anthropic` SDK, structured outputs, no extended thinking): `anthropic_bedrock` (India-only profile `in.anthropic.claude-sonnet-5`, `AWS_REGION=ap-south-1`, Bedrock API key; AWS-credential auth needs boto3, not installed) and `anthropic` (direct — processes data outside India, synthetic tests only; production refuses it unless `AI_ALLOW_OUTSIDE_INDIA=true`). Tested with mocked HTTP only — **never called a real API**.
- ✅ **AI quality suite** — 41 synthetic cases (EN/HI/Hinglish, injection, triage, contradictions, verbatim medicines…), runs stored, `POST/GET /ai-quality/runs`, CLI `scripts.ai_quality_suite`; enabling a hosted provider requires a passing run for that provider+model+prompt version. Validator now also rejects triage/urgency/likely-condition wording in AI text (patient quotes exempt).
- ✅ **System status** (`GET /health/status`, admin/tech): DB, AI provider + worker health + queue, STT, alert delivery; degraded banner with the manual escalation text.

## 5. In progress / pending

- **Least-privilege DB logins (done, verified on a throwaway stack):** production uses a schema owner (`POSTGRES_OWNER_USER`, default `medidesk_owner`; Alembic via `MIGRATION_DATABASE_URL`, removed from the server process by the entrypoint) and a data-only runtime login (`DATABASE_URL`: CONNECT, schema USAGE, SELECT/INSERT/UPDATE/DELETE, sequence USAGE/SELECT via default privileges). Runtime login cannot ALTER/DROP/TRUNCATE/CREATE/disable triggers/`session_replication_role`. Logic in `deploy/scripts/container/db-roles.sh` (`logins|apply|verify`); existing installs: `deploy/scripts/upgrade-db-roles.{ps1,sh}` (idempotent); restore/PITR re-apply + verify grants; health-check has a least-privilege section. Production config refuses a `MIGRATION_DATABASE_URL` with the same user as `DATABASE_URL`. **One-shot `migrate` service (2026-11-18):** same image, entrypoint `migrate`; the only container with the owner login (`alembic/env.py` reads `MIGRATION_DATABASE_URL`/`DATABASE_URL` from the environment first, so it runs with `APP_ENV=production` and no server secrets); `api` depends on it (`service_completed_successfully`), `RUN_MIGRATIONS=false`, no `MIGRATION_DATABASE_URL`; runtime login has SELECT only on `alembic_version` (`db-roles.sh verify` checks 17–19); health check fails if the api container holds owner credentials or migrate did not exit 0. Existing installs: `compose up -d`, then `upgrade-db-roles` once. Verified on a throwaway stack (old→new upgrade, fresh install, restore --replace-live, owner rotation, failed migrate blocks the api); not run: PITR, `first-run.ps1`.
- **Design & assurance docs (done):** `docs/architecture.md` (AD-1..AD-23, consistency rules, open questions AQ-1..AQ-16), `docs/clinical-safety.md` (21 hazards, 5×5 scale, 33 scenario tests, approvals still needed), `docs/threat-model.md` (STRIDE, 34 threats, DPDP threats, remediation backlog). Both safety documents carry a "Fix status update" listing the 15 defects fixed on 2026-11-18.
- **Safety/security fix round (done, 2026-11-18):** idle timeout no longer defeated by polling (`X-Background-Request: 1` on background requests; `user_sessions.last_poll_at` = screen open); presence = poll within 2 min, excluding sessions awaiting the code; approval requires `content_checked` (stored); answer changes rebuild a flagged Basic version and approval of older versions → 409 `answers_changed`; report row locked during approval/answer changes; lockout per username per device + 30 failures/15 min per device (`app.state.login_limiter`) + 50 global cap, fingerprints instead of raw usernames/IPs; Alert Station sessions limited to alert endpoints (403 `alert_station_only`); admins cannot change their own roles; four-eyes for questionnaire/rule approval (409 `same_person_not_allowed`); Facility two-step requirement covers all clinicians; hosted AI re-checked every run (`quality_gate`, `region_not_allowed`; prompt `intake-draft-v2` → hosted models need a new quality run); audio retention follows the patient's consent (`consent_records.retain_audio`), kept audio encrypted and deleted after `VOICE_RETAIN_HOURS` (72); more banned AI terms; conservative minor rule; server idle expiry for kiosk/phone (10 min) and staff-assisted (30 min); in-use codes count towards the intake limiter; production refuses non-India AI settings, hosted AI without the worker, and a migration login equal to the runtime login.
- **PRD revision 2 (done, draft):** `_bmad-output/planning-artifacts/prds/prd-medidesk-ai-2026-10-31/prd.md` — v2 FR-51..FR-80, review-gap FR-81..FR-88, regulatory §9, approvals checklist, open questions 1–18 (speech engine, voice threshold, CERT-In owner, messages/audio as medical records, ABDM, voice as biometric). Research facts to re-check by 2026-12-01 (cloud/model) and Jan 2027 (DPDP dates).
- **Voice + intake cleanup (done):** the AI worker (or `scripts.voice_cleanup` on a schedule) every 10 min closes active intake sessions past their idle limit or code expiry even if the device never returns (`voice_service.expire_idle_sessions`: visit back to "waiting for intake", unconfirmed transcripts discarded with `reason: session_expired`, actor system; the same discard now also happens on the expired session's next request via `intake_service.close_expired`), and discards any unconfirmed transcript older than 24 h (`discard_stale`, `reason: expired`). The same housekeeping deletes staff sign-in sessions that ended over 30 days ago (`services/session_cleanup.py`; history stays in the audit log), which replaces load-test index I-5.
- **Deployment (done):** `backend/Dockerfile` (non-root, migrations on start, proxy headers, FreeSans font), `frontend/Dockerfile` (Caddy, TLS internal / files / ACME DNS-01, CSP, mic Permissions-Policy, body limits, redacted access log), `deploy/docker-compose.prod.yml` (project `medidesk-prod`; db internal; WAL archiving + weekly base backup + nightly `pg_dump` + GPG off-site copy; healthchecks, limits, log rotation), `deploy/scripts/*.{ps1,sh}` (first-run, backup, restore, PITR, health-check, archive-logs ≥400 days, rotate-secret, export-ca, offsite-copy). Verified: HTTPS, headers, migrations, per-client rate limit, restore + PITR drills, health checks. Not tested: ACME DNS build, STT service, real phones, Windows Server.
- **Deployment hardening (done, 2026-11-18):** web image on Caddy **2.11.9** (CVE fixes); API container has **no internet route** by default (`edge` network internal); hosted AI / remote STT only via the opt-in `egress-proxy` (Squid, compose profile `egress`, `EGRESS_ALLOWED_HOSTS` default `bedrock-runtime.ap-south-1.amazonaws.com`, loopback/link-local/IP literals refused); `AWS_REGION` now passed through compose; health-check reports egress state and misconfigurations. Verified on a throwaway stack (old layout upgraded in place).
- **Speech engine acceptance benchmark (tool done, 2026-11-18):** `uv run python -m scripts.stt_benchmark <manifest> --provider mock|openai_compatible [--max-wer % --max-keyword-error % --max-hallucination % --max-failure % --check-groups]` → JSON + Markdown report (WER/CER with Devanagari-aware normalisation, keyword error rate for drug names/numbers, hallucination on silence via `voice_service.is_no_speech`, failure rate, latency p50/p95, breakdowns by language/environment/speaker bands; no reference text unless `--show-text`). Guide for collecting ~200 consented/synthetic clips and sign-off: `docs/voice-acceptance-test.md`. No thresholds by default (clinical safety lead sets them, PRD OQ14); **no real engine has been run**.
- **Security keys / passkeys (WebAuthn) (done, 2026-11-18):** second factor next to TOTP (either satisfies pending sign-in, approval step-up and the Facility requirement); `webauthn` 3.0.1; `webauthn_credentials` table + session challenge columns (migration **0006**, applied to the dev DB; backup before it `E:\dev-cache\medidesk-backups\medidesk-before-0006-20261118-062420.dump`); endpoints `/auth/webauthn/register/options|verify`, `/credentials`, `/credentials/{id}/remove`, `/authenticate/options|verify`; `me.mfa.methods`; single-use 5-min challenges, sign-count check, failures count towards the per-device lockout; max 5 keys; admin reset removes keys; adding another method needs a second step within 10 min (403 `mfa_step_up_required`); production needs a real https domain (`WEBAUTHN_RP_ID`/`WEBAUTHN_ORIGINS` or from `PUBLIC_BASE_URL`, else 503). UI: login "Use security key or passkey", My security key list/add/remove, approval step-up with a key. Verified in a real browser with Chromium's virtual authenticator (register → sign out → sign in with key): 8/8.
- **Load and performance test (done, 2026-11-18):** `docs/performance.md`, tool `backend/scripts/load_test.py` (scratch DB with six months of synthetic history: 144k visits, 1.58M answers, 4.3M audit rows; second API port; mock AI). One API process: 120 patients + 40 staff screens ≈ 30 req/s, 0 errors, p95 ~50 ms, ~⅓ CPU core; max ≈ 95 req/s (~12× NFR-1 peak). Fixed: review queue (UNION instead of OR over an outer join, batch loading; it gave 500s from `/dev/shm` exhaustion), Alert Station list batch loading, answer save one query fewer, DB pool 40 + 10 (`DB_POOL_SIZE`/`DB_MAX_OVERFLOW`/`DB_POOL_TIMEOUT`; must stay above the 40 AnyIO threads or overload deadlocks), one sessionmaker. Migration **0007** indexes I-1..I-3 (`ix_jobs_encounter_created`, `ix_intake_reports_needs_rereview`, `ix_encounters_clinic_status`, `ix_encounter_messages_clinic_created`) + redundant `created_at` floor in `services/messages.py`; dev compose `shm_size: 256mb`. Not done: pg_trgm search index (needs extension privilege), `user_sessions(expires_at)` index, uvicorn `--limit-concurrency` (keep-alive connections would cause false 503s). Keep one uvicorn worker (in-memory limiters, AI worker thread). Before the pilot: repeat level L2 on the pilot server with real think time and the hosted AI provider (one AI worker is ~100 % busy at 10 s/job).
- **Accessibility (WCAG 2.2 AA audit + fixes, done 2026-11-18):** axe-core 4.12 in Chromium on 101 patient states (kiosk/phone, EN/HI, 1366/390 px, 200 % text) and 58 staff states: 570 + 2 violation nodes → **0**; Hindi marked `lang="hi"`; phone idle warning 2 min before the server limit with "I am still here"; main landmarks/h1/skip link, distinct page titles (never the patient name), focus-trapped approval dialog, keyboard-scrollable regions, ≥48 px patient / ≥24 px staff targets, contrast-fixed outlines, announced new alerts. Report `docs/accessibility.md`; focus moves to the page `h1` on staff route changes (A-24, `components/useFocusMainOnNavigate.ts`); open: 14–16 px secondary labels on phone, `lang` inside `<option>`, untagged PDFs; still needs real screen-reader (NVDA/TalkBack), elderly/low-literacy and Hindi-reader testing.
- **PRD revision 3 (done):** validation applied (four review lenses; `validation-report.md`); FR-89 DB logins, FR-90 egress allow-list, FR-91 WebAuthn; pilot-blocker tags; open questions 19–29 need human decisions.
- **Operator commands:** `scripts.revoke_sessions --all|--username` (sign everyone out), `scripts.rotate_mfa_key` (with `MFA_ENCRYPTION_KEY_PREVIOUS`), `MIGRATION_DATABASE_URL` for a separate schema-owner login (runtime login can be data-only so it cannot disable the audit trigger — not yet wired into the packaging).
- **Pending (next):** choose + benchmark a real speech engine on ~200 synthetic Hindi clips incl. drug names (WER + keyword error rate) before enabling voice; Bedrock DPA/pricing confirmation; regional language + fluent translation review; clinician-approved questionnaires and rules; SSE for chat (polling now); Facility retention settings (≥3 years floor); ABDM Scan & Share / FHIR export later.
- **Not built:** patient merge tool (by design), HIS/ABDM integration, SSO, document uploads, WhatsApp/SMS, patient↔staff chat (would be telemedicine), Aadhaar eSign/DSC.

## 6. Architecture

```
Browser (React 19 + Vite 8 + TS 7 + Tailwind 4 + React Router 8; staff pages lazy-loaded)
  ├─ Staff app (AppShell, role nav, unread + alert badges)  ──┐
  └─ Patient screens /kiosk, /i/:code (voice, chat view)  ────┤  /api/v1 (same origin)
                                                              ▼
FastAPI (Python 3.12): middleware (request ID, security headers, CSRF, path-only logs)
  → routes: auth (+mfa), users, facility, patients, encounters, dashboard, intake (+voice),
    voice, messages, questionnaires, privacy_notices, safety, reports (+verify), ai_quality,
    audit_events, health (+status)
  → services: intake_service, voice_service, questionnaire_engine, safety_rules, drafts,
    ai_service, ai_jobs (worker thread), ai_quality(+cases), report_service, report_pdf,
    messages, mfa, system_status, audit, patients, encounters, presence, …
  → providers: AI (mock, anthropic, anthropic_bedrock) · STT (mock, openai_compatible)
  → SQLAlchemy 2.1 → PostgreSQL 18 (Docker, 127.0.0.1:5434)
App lifespan starts the AI worker when AI_WORKER_ENABLED (tests: off → inline AI).
```

Key flows: registration → encounter (token + code) → intake (privacy consent → optional voice consent → answers typed or spoken+confirmed → safety rules → confirm → submit) → Basic Draft + report v1 → **AI job queued** → worker drafts v2 if not opened → clinician review (dictation, chat) → approve (alerts ack + MFA step-up) → fingerprint → PDF.

Folders: `backend/app/{api,core,db,models,schemas,services,providers}`, `backend/alembic/versions`, `backend/tests`, `backend/scripts/{seed_demo,setup_facility,ai_quality_suite}.py`; `frontend/src/{app,components,features/<area>,lib,styles,tests}` (new areas: `voice`, `messages`); `docs/design`; `deploy/` (packaging); `_bmad`, `_bmad-output`.

## 7. Database

Migrations: `0001` clinics · `0002` core OPD schema (+ audit append-only trigger) · `0003` v2 · `0004` safety fixes (`clinical_reviews.content_checked`, `consent_records.retain_audio`, `user_sessions.last_poll_at`) · `0005` index `audit_events(action, created_at)` for sign-in lockout lookups · `0006` WebAuthn (`webauthn_credentials`, `user_sessions.webauthn_challenge|webauthn_purpose|webauthn_expires_at`) · `0007` performance indexes (load test) · `0008` kiosk AI interview (turns, answers, facility switch/cap, `ai_runs.purpose`) · `0009` test catalogue, printed sheets, `clinics.test_suggestion_cap` · `0010` `safety_alerts.trigger_interview_answer_id` · `0011` clinical-record immutability triggers · `0012` `interview_turns.translation` · `0013` `interview_answers.language`. Dev DB is at **0013** (backup before it: `E:\dev-cache\medidesk-backups\medidesk-before-0007-20261118-081348.dump`). Tables (v1): `clinics`, `users`, `user_sessions`, `departments`, `counters`, `patients`, `encounters`, `encounter_status_events`, `questionnaires`, `questionnaire_versions`, `privacy_notices`, `intake_sessions`, `consent_records`, `intake_answers`, `intake_drafts`, `ai_runs`, `intake_reports`, `report_versions`, `clinical_reviews`, `safety_rules`, `safety_alerts`, `audit_events` (append-only).
v2 (`0003`): `voice_transcripts` · `encounter_messages` (immutable) · `encounter_message_reads` · `jobs` (one open AI job per encounter) · `ai_quality_runs` · `heartbeats`; columns `clinics.voice_enabled|voice_retain_audio|mfa_required`, `users.mfa_*`, `user_sessions.mfa_pending|mfa_verified_at`, `consent_records.scope`, `intake_answers.input_mode|voice_transcript_id`, `clinical_reviews.content_sha256|alerts_acknowledged|mfa_verified`; plus the report current/approved version foreign keys 0002 never created. **Consent queries must filter `scope`** (intake vs voice).

Schema change: new migration (`uv run alembic revision --autogenerate -m "..."`), check constraints on existing tables must be added by hand, test upgrade/downgrade/upgrade + `alembic check` on a scratch DB, back up the dev DB, never edit applied migrations.

## 8. APIs (`/api/v1`, JSON, cookie auth, `X-Requested-With: medidesk` on unsafe requests)

Errors: `{"error": {"code", "message", "request_id", "details"?}}`; 401 sign-in (`mfa_pending`), 403 role (`mfa_enrollment_required`, `mfa_step_up_required`), 404 missing/other Facility, 409 conflict, 413/415 audio, 422 validation, 429 rate limit, 502 `stt_failed`. Lists: `{items, total, page, page_size}` (page_size ≤ 100).

- Auth: `POST /auth/login|logout|change-password|reauthenticate {password, code?}`, `GET /auth/me` (+`mfa`, `clinic.voice_enabled`), `POST /auth/mfa/verify|setup|enable|disable`
- Users: `GET/POST /users`, `PATCH /users/{id}`, `POST /users/{id}/reset-password|mfa/reset|unlock` (unlock: another admin ends a sign-in lockout; audited `user.unlocked` with a username fingerprint), `GET /users/clinicians`
- Facility: `GET/PATCH /facility` (+voice/mfa fields), `POST /facility/ai` (hosted → quality suite gate), departments
- Patients, Encounters, Dashboard, Questionnaires, Privacy notices, Safety: as v1
- Intake (patient, `X-Intake-Token`): v1 + `POST /intake/voice-consent`, `POST /intake/voice/{question_id}?language=` (raw audio), `POST /intake/voice-transcripts/{id}/discard`; `PUT /intake/answers/{qid}` accepts `voice_transcript_id`
- Voice (staff): `POST /encounters/{id}/voice?purpose=clinician_note&language=`, `POST /voice-transcripts/{id}/discard`
- Messages: `GET/POST /encounters/{id}/messages`, `POST /encounters/{id}/messages/read`, `GET /messages/unread`, `GET /messages/threads`
- Reports: v1 + approve body `{version_id, identity_confirmed, content_checked, alerts_acknowledged, mfa_code}` (422 `content_check_required`, 409 `answers_changed`), `GET /reports/{id}/verify?fingerprint=`; review payload adds `approval_history`, `unresolved_alerts_count`, `ai_job`, `answers[].input_mode`; retry may return `outcome: "queued"`
- AI quality: `GET/POST /ai-quality/runs`
- Audit: `GET /audit-events`, `/export` · Health: `GET /health`, `/health/ready`, `/health/status`

Interactive docs (dev only): http://127.0.0.1:8000/api/v1/docs

## 9. AI and speech systems

- `AI_PROVIDER`: `mock` (default), `disabled`, `anthropic_bedrock` (recommended hosted route: India-only inference), `anthropic` (direct, outside India — synthetic tests only). Hosted providers need `clinics.ai_enabled` + DPA reference + a passing quality run. `AI_WORKER_ENABLED` (default true) runs drafting in a background worker. Timeout `AI_TIMEOUT_SECONDS` (20; use 60 for hosted), `AI_ATTEMPTS` (2) × job attempts (3).
- Payload: de-identified question/answer data only; never audio. Validation: provenance, verbatim medicines/allergies, negation, completeness, banned diagnosis/advice/reassurance/**triage** terms (EN + HI).
- Draft/report content shape (shared with the frontend): `{draft_kind, label, fields{…}, missing[], contradictions[], uncertain[], summary, clinician_note, clinician_assessment}`; Statement `{id, text, quote, source_answer_ids, source_question_ids, origin, marked_incorrect}`.
- `STT_PROVIDER`: `mock` (default), `disabled`, `openai_compatible` (`STT_BASE_URL`, `STT_MODEL`, `STT_API_KEY`). Research: plain Whisper is 27–62 % WER on Hindi and hallucinates on silence — dev plumbing only; GPU hospitals → self-hosted Indic model behind an OpenAI-compatible sidecar; no GPU → Sarvam (after written zero-retention + DPA). Benchmark before enabling.

## 10. Security & privacy controls

v1 controls (scrypt, hashed session tokens, HttpOnly SameSite=Strict cookies, CSRF header, lockout, intake guessing limits, generic errors, security headers, path-only logs, audit key filter, append-only audit, DB on 127.0.0.1, API docs off in production) plus v2: TOTP MFA with encrypted secrets and replay protection; approval step-up; content fingerprints; voice audio deleted by default; transcripts/messages never in audit or logs; production additionally refuses `STT_PROVIDER=mock`, missing `MFA_ENCRYPTION_KEY`, and `AI_PROVIDER=anthropic` without `AI_ALLOW_OUTSIDE_INDIA=true`.

## 11. Testing

```powershell
cd backend; uv run pytest; uv run ruff check .; uv run ruff format --check .
cd frontend; npm test; npm run typecheck; npm run lint; npm run build
```
Backend tests need Postgres (`docker compose up -d db`) and `TEST_DATABASE_URL` (`medidesk_test`); each test creates its own Facility; `ai_worker_enabled=False` in tests (jobs run via `ai_jobs.run_pending`). Live scripts (kept in the session scratchpad, re-create if lost): v1 workflow, v2 workflow (`e2e_v2.py`), browser smoke (`ui_smoke_v2.py`, run with `uv run --with playwright` and Chromium 1248 + `--use-fake-device-for-media-stream`). Results: section 3. **Not tested:** real speech engine, real hosted AI, real phones over hospital Wi-Fi/HTTPS, printers, load, screen readers. (Backup/restore and PITR drills were run on throwaway production stacks — see `docs/operations.md`.)

## 12. Known issues & limitations

- Speech-to-text is mock only; no engine has been measured on Hindi drug names — do not enable voice for real patients before the benchmark.
- PDF text is shaped with HarfBuzz everywhere (since 2026-11-18 also the header/footer names: `report_pdf.draw_line`, one line that shrinks to 6.5 pt, then cuts whole words with "…"; checked visually with Devanagari Facility/patient/approver names). Non-Windows servers need `PDF_UNICODE_FONT_PATH` pointing to a font with **both Latin and Devanagari** (the image uses GNU FreeSans; Noto Sans Devanagari alone loses English text).
- Phones need HTTPS for the microphone; over plain http the app tells patients to type.
- Rate limiters are in-memory per process (the image runs one worker with proxy headers from the edge subnet). Docker Desktop does not pass real client IPs — production host should be Linux (or a Linux VM), otherwise all patients share one intake limit.
- Retained voice audio (volume `voice_audio`) is not in the database backups.
- Care-team chat polls (10–15 s), no push (background polls send `X-Background-Request: 1` so they do not reset the idle timeout); unconfirmed transcripts are discarded after 24 h only while the AI worker runs (or via the cleanup script); `AIQualityRun` is server-wide (no clinic_id); quality-suite POST is synchronous (use the CLI for hosted providers).
- Changing `SESSION_SECRET` in dev without `MFA_ENCRYPTION_KEY` invalidates MFA enrolments.
- Hindi strings and the sample questionnaire need fluent and clinical review. Regional language not chosen.
- The client-side safety fallback cannot create a server alert when saving fails.

## 13. Decisions log (latest first)

- 2026-11-25 (owner answers to the audit questions):
  1. Fix every audit finding first (Phase A).
  2. **Prescriptions and test orders stay on paper.** MediDesk does no diagnosis entry, prescribing or ordering, so PRD §7.1/§12 stand.
  3. Walk-in visits with simple visit steps (arrived → at kiosk → waiting for doctor → done); no appointment slots.
  4. **HOD sees statistics and patient records** of their department. Every record view is audited, and a written privacy (DPDP purpose) policy is needed before real use.
  5. **Kiosk chatbot:** show Hindi and English together for every question and option, and let the patient switch language mid-chat. No extra languages for now. To be built as Story 9 after Phase A.
  6. **Superseded later on 2026-11-25 (owner):** **show only the language the patient chose** (English → English only, Hindi → Hindi only), with no second-language line. The mid-chat switch stays: it changes the whole screen to the other language. The start and language-choice screens stay bilingual because no language is chosen yet. Backend story 9 stays useful: AI follow-ups carry a guarded translation, so after a switch earlier and current follow-ups appear in the new language.

- 2026-11-18 (kiosk AI interview, owner): AI-written follow-ups under guardrails; AI test suggestions only from a Clinician-Approver-approved catalogue, printed on an unapproved patient sheet with mandatory labels (paper-only doctor side); patient starts with a reception token; laboratory module removed. Lead/agent decisions: follow-up answers stored in their own append-only tables (not fake questionnaire ids); suggestions are dropped individually (never fail the draft); suggestions never printed on the approved report; resolved alerts kept on the sheet (no "dismissed" status exists); kiosk reset held until printing settles; staff may print the current version when the kiosk print failed. Deferred: free-text red-flag rules, abandoned timeout threads, facility-switch feedback, unused sheet-token purge.
- 2026-11-18 (packaging): migrations moved to a one-shot `migrate` service; `alembic/env.py` prefers environment URLs over full settings. Bug found and fixed: restore's scratch check set `MIGRATION_DATABASE_URL` = runtime URL, which production settings refuse, so restore drills failed at step 2 since the fix round; it now passes an empty `MIGRATION_DATABASE_URL`.
- 2026-11-18 (performance + a11y): applied load-test indexes I-1..I-3 as migration 0007 with plain `CREATE INDEX` + `if_not_exists` (pilot tables are small; large installs pre-create them CONCURRENTLY); skipped pg_trgm (extension privilege on the least-privilege layout; search already ~12 ms); no uvicorn `--limit-concurrency` (Caddy keep-alive connections count → false 503s; the 40 + 10 pool fixed the stall); dev compose `shm_size: 256mb`; staff route change focuses the page `h1` (overrode the a11y agent's "wait for NVDA" — same pattern as patient steps, still flagged for NVDA confirmation).
- 2026-11-18 (v2 integration): consent queries filtered by `scope` (bug found by the voice agent: a voice decline could show as the intake consent); `httpx` moved to runtime deps; chat-view "not a doctor" banner made non-sticky (it covered the first answer option, found by the browser test); staff pages lazy-loaded; `clinic.voice_enabled` added to `/auth/me`; production refuses direct `anthropic` provider without `AI_ALLOW_OUTSIDE_INDIA`.
- 2026-11-18 (v2 research → design): 30 s voice clips (technical research); tap-to-talk only, 3-failure fallback, confirm/say-again/type-instead (competitive research: Hindi OPD WER 18.5–72 %); chat view default on phones only; approval must show medicines/allergies and require an explicit check (Ontario audit: 12/20 approved AI notes had wrong drug info); "approved electronically" wording, fingerprint = SHA-256 of approved content as evidence anchor (BSA s.63), no "digitally signed"; validator rejects triage-like wording (CDSCO SaMD risk); Bedrock India-only route proposed for hosted LLM; logs ≥ 1 year, NIC/NPL NTP, CERT-In 6 h + DPDP 72 h runbooks (deployment).
- 2026-11-18 (v2 scope): voice (STT abstraction, confirm-before-save, audio deleted by default), chat-style scripted intake (no free LLM chat), staff care-team chat (immutable, polling), TOTP MFA + approval fingerprint + alert acknowledgement, DB job queue for AI (inline when worker disabled), Claude adapters via official SDK, AI quality suite gate, system status, on-prem packaging. New deps: `cryptography`, `anthropic`.
- Agent build decisions (v2): voice consent needed per intake session (also staff-assisted, purpose `staff_entry`); identical voice re-save adds no row; discarded transcripts lose their text; MFA wrong code → 400 (not 401); pending MFA session expires after 10 min; recovery codes accepted wherever a code is asked except first enable; enabling MFA ends other sessions; `alerts_acknowledged` stored true only if alerts existed; step-up code checked last; quality gate requires the current prompt version; refusal fallbacks to other models disabled (they never passed the gate); message `GET` does not mark read; `/health/status` `overall` degrades on DB/worker/alert delivery, not on AI/STT failures (fallbacks exist).
- 2026-11-18: "close the demo" → real Facility via `setup_facility.py`; later demo reopened at the user's request (demo accounts reactivated, audited).
- 2026-11-18 (v1): read-back confirmation required for staff-assisted submit; `responders_online` for all staff; `uharfbuzz` + `reportlab`; `PUBLIC_BASE_URL`; intake start limiter.
- Earlier: see PRD (hospital OPD beachhead, on-premise, standalone, three channels, Hindi + English + one regional, hosted AI only with DPA, approved-only PDFs, no bulk approve, scripted intake).

## 14. Run instructions (Windows PowerShell, repo root `E:\MediDesk AI`)

```powershell
Copy-Item .env.example .env          # first time only; set passwords, SESSION_SECRET (and MFA_ENCRYPTION_KEY)
docker compose up -d db              # PostgreSQL 18 on 127.0.0.1:5434
cd backend
uv sync
uv run alembic upgrade head          # back up the DB first when new migrations arrive
uv run python -m scripts.setup_facility --name "Hospital name" [--close-demo]   # real Facility + first admin
# (demo only, DEMO_MODE=true: uv run python -m scripts.seed_demo)
uv run uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000
# second terminal
cd frontend; npm install; npm run dev   # http://localhost:5173
uv run python -m scripts.ai_quality_suite --provider mock   # optional: AI quality suite
```
Demo accounts (password `Demo-Password-2026`): `admin.demo`, `reception.demo`, `nurse.demo` (alert responder), `doctor.demo`, `lead.demo` (clinician approver), `tech.demo`. Patient screens: `/kiosk`, `/i/<code>`. Voice: Admin > Facility > "Voice answers" (on for the demo). Two-step sign-in: "My security". Stop: Ctrl+C, then `docker compose stop`. Use `127.0.0.1` (not `localhost`) in DB URLs.

## 15. Development roadmap & production readiness

Deployment: follow `docs/deployment.md` (install, first run, go-live checklist) and `docs/operations.md` (daily/weekly checks, backups, restore drill, incidents: CERT-In 6 h / DPDP 72 h, key rotation, sign everyone out).

Next tasks (priority): 1) clinical safety lead runs the 33 scenario tests in `docs/clinical-safety.md` §6 and owns the hazard log; remaining threat-model backlog is small (WebAuthn, admin unlock, Caddy 2.11.9, egress control are done); decide PRD open questions 19–29 (e.g. whether keys are required before the pilot); 2) run the PRD rev 2 reviewer pass (architecture, clinical-safety and threat-model docs are done); 3) run the speech engine benchmark (tool ready) on ~200 consented/synthetic Hindi/English clips with drug names against candidate engines, then choose; 4) Bedrock DPA + India pricing confirmation, then quality-suite run on the real provider; 5) regional language; 6) ABDM Scan & Share + FHIR export.

**Before any real patient use (none done):** clinician approval of questionnaires, safety rules (neutral "patient answered X" wording), patient instructions and translations; trilingual privacy notice with separate voice/AI lines reviewed by a lawyer (DPDP: core duties from 13 May 2027; SPDI/CERT-In apply now); processor contracts/DPAs (hosting, STT, LLM); CDSCO SaMD position (safety alerts are the main risk); ethics committee; hospital IT security review + penetration test; HTTPS with a trusted certificate; MFA on for admins and all clinicians; backup + restore drill; incident tabletop (CERT-In 6 h, DPDP 72 h); Hindi voice accuracy test; staff told to use in-app chat instead of WhatsApp; supervised pilot with go/no-go and stop criteria. Development completion is not clinical or regulatory approval.
