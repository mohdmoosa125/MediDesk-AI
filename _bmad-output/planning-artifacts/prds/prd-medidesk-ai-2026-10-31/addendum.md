# Addendum — MediDesk AI PRD

Depth that belongs to architecture, UX or business planning rather than the PRD itself.

## A. Existing implementation (Milestones 0–1; superseded — see `CLAUDE.md` for the current build, v1 + v2 as of 2026-11-18)

- Backend: Python 3.12, FastAPI 0.162, SQLAlchemy 2.1, Alembic 1.20, pydantic-settings, psycopg 3, pytest, ruff. App factory `app.main:create_app`; request-ID and security-header middleware; consistent error envelope that never echoes submitted values; `/api/v1/health` and `/api/v1/health/ready`; production start refuses weak secrets, Demo Mode, mock AI and wildcard CORS.
- Database: PostgreSQL 18 (Docker Compose, localhost-only port 5434, separate `medidesk_test` database). Migration `0001` creates `clinics` (the Facility table: id, name, timezone, supported_languages, timestamps).
- Frontend: React 19, Vite 8, TypeScript 7, Tailwind 4, React Router 8, Vitest 5. App shell with Demo Mode banner, dashboard empty state, live System Status page. Vite proxies `/api` to the backend; no secrets in the bundle.
- The table name `clinics` predates the "Facility" glossary term. Architecture should decide whether to rename it (cheap now, one migration) or keep the name and map it.
- Current state (2026-11-18, revision 3): migrations `0001`–`0005` applied in development (`0004` safety fixes, `0005` audit index); `0006` (WebAuthn) written, not applied. Deployment package in `deploy/` (Caddy 2.11.9 web image, internal `edge` network, opt-in Squid egress proxy, owner/runtime database logins). Authoritative detail: `CLAUDE.md` §5–§7, `docs/architecture.md`.

## B. Mechanism notes for architecture (not requirements)

- **Sessions:** server-side sessions with HttpOnly cookies suit a single-origin on-premise deployment and make FR-2's "end sessions within 1 minute" simple. JWTs would need a revocation list.
- **Real-time updates (FR-16, FR-26, FR-41):** polling every few seconds is the simplest; Server-Sent Events give faster alert delivery on the LAN. Alert delivery under 5 seconds suggests SSE for the Alerts panel at least.
- **Safety Rule evaluation (FR-40):** runs synchronously in the answer-save transaction, so the patient instruction is in the same response; never via a queue that could delay it.
- **AI calls (FR-30, FR-31, FR-73):** built as a PostgreSQL job table claimed with `FOR UPDATE SKIP LOCKED`, retries with backoff, stale-job recovery after 10 min and an `ai_worker` heartbeat; Basic Draft + report v1 created synchronously.
- **Provenance (FR-30):** require each AI statement to cite Question IDs; validate that cited answers exist and, for medicines and allergies, that the quoted text appears in the answer.
- **Audit immutability (FR-46):** separate database role with INSERT-only rights on the audit table; consider hash-chaining rows.
- **PDF with Devanagari and regional scripts (FR-29, FR-45):** built with ReportLab + uharfbuzz shaping for body text (Nirmala UI on Windows; `PDF_UNICODE_FONT_PATH` elsewhere). Header/footer not yet shaped. The 2026-11-18 technical report did not answer the PDF comparison question.
- **On-premise AI (Open Question 3):** options are (a) outbound call to an India-region hosted LLM with a zero-retention agreement, approved by the hospital — recommended route (not yet approved): Claude Sonnet 5 on Amazon Bedrock via the `in.anthropic.claude-sonnet-5` India inference profile (Mumbai + Hyderabad), called from ap-south-1, thinking off, structured output, verify destinations with `GetInferenceProfile` at start-up, never `global.*` [T §2 / R5]; (b) a local open-weight model on a hospital GPU server (not in pilot scope); (c) AI disabled, Basic Draft only.
- **Intake Code and QR (FR-5, FR-14):** QR encodes `https://<host>/i/<code>`; the code alone is never enough to see Patient name without the identity check.

## B2. v2 mechanism notes (from `docs/design/v2-features.md` and the technical report)

- **Speech-to-text:** `STTProvider` protocol with `mock`, `disabled`, `openai_compatible` (`/v1/audio/transcriptions`, temperature 0, fixed language). Accepted types webm/ogg/mp4/aac/mpeg/wav; 4 MB, 1–30 s; 30 recordings per session. Research options [T §1]: Indic-Transcribe-Flex (self-reported 4.1 Hindi WER; 4.6 GB fp16 checkpoint, 9.2 GiB GPU memory at batch 8, a ≥ 8 GB GPU suggested (inferred) [T §1.1, R2]; Indic Open Model Licence needs a legal reading for vendor installs), IndicConformer-600M (MIT, ONNX CPU/GPU), Sarvam `saaras:v4` (hosted India, ₹0.49/min; workspace data kept indefinitely until an Owner sets a period, zero retention for speech-to-text unconfirmed, training terms disputed, no DPA found, native adapter needed [T §1.2, §2, R1]; 39% Hindi WER on real clinical audio [C §5]), Azure Speech centralindia. Plain Whisper large-v3: 27–62 % Hindi WER and silence hallucination — dev plumbing only. Neither Indic model ships an OpenAI-compatible server, so a sidecar is needed.
- **Browser recording:** `getUserMedia` needs a secure context; record `audio/webm;codecs=opus`, else `audio/mp4`; kiosk Chromium can pre-allow the microphone with the `AudioCaptureAllowedUrls` policy.
- **TOTP:** RFC 6238, SHA-1, 6 digits, 30 s, ±1 step, last-used step stored for replay protection; secrets Fernet-encrypted with `MFA_ENCRYPTION_KEY`; 8 recovery codes stored as SHA-256 hashes. The research recommends a salted password-hash (for example scrypt) for recovery codes with under 112 bits of entropy, and AES-GCM for secrets [T §3.1]; whether the built SHA-256 storage is adequate depends on the codes' entropy and is for the architecture review. WebAuthn is FR-91 (in progress, `docs/design/v2-features.md` §8).
- **Approval fingerprint:** SHA-256 of `json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`; PDF shows the first 16 hex characters; `GET /reports/{id}/verify?fingerprint=`. The competitive report also suggests a hash chain with a facility signing key [C §10 / A4] and the domain report a hash of the PDF [D §4 / F2] — not built.
- **Care-team messages:** PostgreSQL, append-only, polling 10–15 s now; research recommends SSE with `Last-Event-ID` resume and a 5 s polling fallback, no WebSockets [T R10].
- **Backups:** base backup + WAL archiving (PITR) plus nightly `pg_dump`, encrypted off-server copy [T R9]. TLS: ACME DNS-01 on a hospital-controlled domain with split-horizon DNS; Caddy in the deployment package.
- **Competitive context [C]:** doctor-side scribes (EkaScribe/NHA Voice Scribe, Augnito, HealthPlix, TatvaPractice) are crowded; EkaCare is the riskiest potential entrant into pre-visit intake; TatvaPractice "pre-visit history" is the closest claimed overlap. Real-OPD Hindi WER: Gemini-2.5-pro 18.5 %, Sarvam 39 %, Whisper-large-v3 71.7 %, Google STT 85.6 % [C §5].

## B3. Kiosk interview mechanism notes (revision 4; detail in `_bmad-output/specs/spec-kiosk-ai-interview/` and `CLAUDE.md`)

- **Migrations:**
  - `0008`: `interview_turns`, `interview_answers`, the Facility switch and cap, `ai_runs.purpose`;
  - `0009`: `test_catalogue_entries`, `printed_sheets`, `clinics.test_suggestion_cap`;
  - `0010`: `safety_alerts.trigger_interview_answer_id`.

  The development database is at 0010.
- **Interviewer:** `services/interview_service.py`, prompt `kiosk-interview-v1`, a 28-case interview quality suite (`scripts.ai_quality_suite --suite interview`). Endpoints `GET /intake/interview/next` and `POST /intake/interview/turns/{id}/answer`.
- **AI calls:** a shared bounded pool (`ai_service.run_bounded`, 8 workers, non-blocking semaphore). When it is saturated it raises `AIProviderBusy` after at most 0.5 s.
- **Drafting:** prompt `intake-draft-v3`, field `history_of_present_illness`, `suggested_tests[]`; mock suite 65/65.
- **Patient Sheet:** `report_pdf.build_patient_sheet_pdf`; `POST /intake/sheet` with an `X-Sheet-Token` header; staff `POST /encounters/{id}/sheet/reprint`. The kiosk prints silently through a hidden iframe plus Chrome `--kiosk-printing`.
- **Danger-word normalisation:** Python `questionnaire_engine.normalise_free_text` and its TypeScript twin, kept in step by `tests/data/free_text_vectors.json`.
- **Demo Quick Access:** `api/routes/demo.py`; settings `DEMO_QUICK_ACCESS` and `DEMO_CLINIC_NAME`.
- **Kiosk kit:** `deploy/kiosk/*.ps1`; `docs/kiosk-machine.md`. Rough per-patient cost given to the owner: ₹3–7 with hosted AI, plus ₹0.5–1.3 of hardware over 5 years (estimates).
- **Deferred:** an index for the `printed_sheets` purge query; rule-key dedupe across rule versions (`_bmad-output/implementation-artifacts/deferred-work.md`).

## C. Business notes

- Blueprint pricing hypotheses (₹2,499–₹25,000/month SaaS tiers) assume small clinics on cloud hosting. A hospital OPD on-premise deployment likely needs an annual licence plus support/installation fee instead. No hospital on-prem pricing data exists in the competitive report; signals: EkaScribe ~USD 20–25/month, DocBot kiosk ~₹6.79 lakh one-time, ABDM Scan & Share free [C §2]. Open Question 11.
- Blueprint §18 recommended small clinics first; the product owner chose hospital OPD as the beachhead on 2026-10-31 (recorded in the memlog).

## D. Sources

- `docs/source/MediDesk_AI_Master_Software_Prompt.md`
- `docs/source/MediDesk_AI_Complete_Project_Blueprint.md`
- `docs/source/README.md`
- Research reports (2026-11-18): `_bmad-output/planning-artifacts/research/{technical,domain,competitive}-medidesk-ai-india-clinic-intake-2026-10-31/report.md`
- v2 design contract: `docs/design/v2-features.md`; build state: `CLAUDE.md`
