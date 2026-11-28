# MediDesk AI — Threat Model (STRIDE, draft 0.1)

| | |
| --- | --- |
| Status | Draft for hospital IT security, the DPO and the vendor lead. Not approved. Not a penetration test |
| Date | 2026-11-18 |
| Scope | The repository as it stands: `backend/app/**`, `frontend/src/**`, `deploy/**`, and `docs/deployment.md` and `docs/operations.md` |
| Method | STRIDE per element and per data flow. Every listed mitigation was checked in the code at the `file:line` given. "Tested" names an automated test that exercises the control. **[DEFECT D-n]** marks a defect found during this review (§10) |
| Companion | `docs/clinical-safety.md` (hazard log). Where a security threat causes a clinical hazard, the IDs are cross-referenced |

Abbreviations:
- B = `backend/app/`
- F = `frontend/src/`
- D = `deploy/`
- DOM, TEC, COM = the domain, technical and competitive research reports under `_bmad-output/planning-artifacts/research/`
- PRD = PRD revision 2

---

> **Fix status update (2026-11-18, after this review).** All 15 defects reported in this document have been fixed in code and covered by automated tests (backend 631 passed, frontend 231 passed; live v2 workflow 47/47; browser smoke 16/16):
> D-1 presence now uses a 2-minute poll window and excludes sessions awaiting the two-step code (`services/presence.py`, `user_sessions.last_poll_at`) ·
> D-2 any answer change rebuilds a flagged Basic Draft version and approval of an older version is refused (409 `answers_changed`) — scenarios S-24/S-25 tested ·
> D-3 lockout per username **per device** (keyed fingerprints, no raw IPs) + 30 failures/15 min per device + 50/username global cap ·
> D-4 Alert Station sessions limited to alert endpoints (403 `alert_station_only`) ·
> D-5 hosted AI checked on every run: DPA, India-only route (Bedrock `ap-south-1/2`, `in.` model, no custom base URL unless `AI_ALLOW_OUTSIDE_INDIA`), passing quality run for provider + model + prompt version (`intake-draft-v2`) ·
> D-6 audio kept only if the patient's own voice consent said so (`consent_records.retain_audio`) ·
> D-7 kept audio encrypted (Fernet, key derived from the MFA key material) and deleted after `VOICE_RETAIN_HOURS` (worker housekeeping or `scripts.voice_cleanup`) ·
> D-8 unknown usernames stored only as fingerprints in the audit log ·
> D-9 minors judged conservatively (`year − birth_year − 1 < 18`) on server and staff screen ·
> D-10 admins cannot change their own roles; four-eyes on questionnaire and safety-rule approval ·
> D-11 "red flag", "stable", "probable" (+ Hindi) banned in AI text ·
> D-12 approval and answer changes serialise on the report row ·
> D-13 server-side idle expiry for kiosk/phone (10 min) and staff-assisted (30 min) sessions ·
> D-14 in-use intake codes count towards the per-device limit ·
> D-15 pending two-step sessions do not count as responders.
> Also fixed from the architecture review: idle timeout defeated by background polling (polls send `X-Background-Request`); server-side "content checked" requirement for approval (`clinical_reviews.content_checked`); two-step requirement now covers every clinician. Hazards that depend on **clinical approvals, translations, a real speech engine, legal review and the pilot** are unchanged — the system is still **not ready for real patients**.

> **Deployment hardening (2026-11-18, Infra-3):** web server updated to Caddy 2.11.9 (CVE fixes); the API container has no outbound internet route by default — hosted AI / remote speech-to-text only through an opt-in Squid egress proxy with a host allow-list (default `bedrock-runtime.ap-south-1.amazonaws.com`), loopback/link-local/IP-literal destinations refused; health-check verifies both states. Verified on a throwaway stack.

## 1. Assets

| ID | Asset | Why it matters | Where it lives |
| --- | --- | --- | --- |
| A1 | Patient identity: name, birth year, mobile, UHID, patient number | DPDP personal data; SPDI under IT Act s.43A until 2027 | `patients` table, review payload, PDFs, alert cards, chat thread list |
| A2 | Original Answers (health data, free text) | The clinical source of truth; sensitive | `intake_answers` (append-only by design) |
| A3 | Drafts, Report Versions, Approved Reports, approval fingerprints | Part of the medical record and the medico-legal evidence | `intake_drafts`, `report_versions`, `clinical_reviews`, PDFs |
| A4 | Safety Rules and Safety Alerts (**integrity and availability**) | Patient safety (clinical-safety H-02, H-03) | `safety_rules`, `safety_alerts`, Alert Station |
| A5 | Audit trail | Accountability, incident evidence, CERT-In and DPDP duties | `audit_events` (trigger refuses UPDATE, DELETE and TRUNCATE) |
| A6 | Voice audio and transcripts | Health data, and possibly "voice pattern" data under SPDI (DOM:158-160) | `voice_transcripts.transcript`; audio in memory, or in the `voice_audio` volume when kept |
| A7 | Staff credentials: password hashes, session tokens, TOTP secrets, recovery codes | Account takeover leads to false approvals | `users`, `user_sessions` (hashed tokens), Fernet-encrypted TOTP |
| A8 | Intake codes and intake tokens | Access to one patient's intake | `intake_sessions` (code in clear, token hashed), QR slip, `/i/<code>` URL |
| A9 | Secrets: `SESSION_SECRET`, `MFA_ENCRYPTION_KEY`, database passwords, backup passphrase, AI and STT keys, DNS token, Caddy CA key | Compromising these compromises everything | `deploy/.env.production`, the `caddy_data` volume |
| A10 | Backups: dumps, base backups, WAL, off-site copies | A full copy of A1–A6 | `${MEDIDESK_BACKUP_DIR}`, off-site target |
| A11 | Clinical configuration: questionnaires, privacy notices, Facility switches (AI, voice, MFA) | Changing it changes patient safety and privacy | `questionnaire_versions`, `privacy_notices`, `clinics` |
| A12 | Care-team messages | Personal data about patients; may be relied on clinically | `encounter_messages` |

## 2. Actors

**Legitimate actors:**
- Patient; companion or guardian.
- Registration Staff; Clinician and Clinician Approver; Alert Responder at the Alert Station.
- Facility Admin.
- Technical Admin: has no clinical access and sees only `auth.*` and `system.*` audit events.
- Hospital IT or host administrator: has OS and Docker access.
- Vendor developer: no remote access by default (PRD §10).

**Third parties:**
- Hosted AI provider (`anthropic_bedrock` or `anthropic`).
- STT provider (self-hosted container or any OpenAI-compatible URL).
- Off-site backup custodian.
- ACME/DNS provider.
- Package registries and image registries.

**Adversaries considered:**
- (a) A curious or malicious person on the **patient Wi-Fi**.
- (b) Another patient at the **kiosk**.
- (c) A malicious or careless **insider** (staff or admin).
- (d) Malware on a **staff PC**.
- (e) An attacker with **host or backup** access (theft, or an IT insider).
- (f) A compromised **dependency or image**.
- (g) A **processor** misusing data (AI or STT provider).
- (h) **Prompt-injection text** in patient answers.

## 3. Trust boundaries

```
            Patient Wi-Fi VLAN (untrusted)            Staff LAN / IT VLAN (semi-trusted)
   ┌──────────────────────────────────┐        ┌─────────────────────────────────────┐
   │ Patient phone (own browser)      │        │ Staff PCs, Alert Station, kiosk*    │
   │  - code+YOB -> X-Intake-Token     │        │  - cookie session (HttpOnly,        │
   │  - token in React memory only     │        │    SameSite=Strict) + CSRF header   │
   └───────────────┬──────────────────┘        └──────────────────┬──────────────────┘
        TB1 TLS 443 (Caddy cert: internal CA default ⚠)   TB2 TLS 443
                    └──────────────┬──────────────────────────────┘
                                   ▼
 ┌────────────────────────── Hospital server (Docker host) ────────────────────────────┐
 │  web (Caddy 2.11.9): TLS, CSP for SPA, body limits, access-log filter               │
 │      │  edge network (bridge, has internet egress)                                  │
 │      ▼                                                                              │
 │  api (FastAPI, 1 uvicorn worker + AI worker thread, read-only FS, non-root)        │
 │      │ TB3 backend network (internal: no internet, no LAN)                           │
 │      ├──► db (PostgreSQL 18, never published; runtime login data-only)             │
 │      ├──► stt (optional faster-whisper, no API key, backend network only)           │
 │      └──► backup (pg_dump nightly, base weekly, WAL continuous)                     │
 │  Host: deploy/.env.production (all secrets), backup disk, voice_audio volume,       │
 │        Windows tasks as SYSTEM / root crontab                                       │
 └───────────────┬───────────────────────────────┬────────────────────────────────────┘
      TB4 egress via edge (HTTPS)        TB5 off-site copy (GPG AES-256 dumps only)
                 ▼                                ▼
   Hosted AI (Bedrock ap-south-1 /        Off-site storage (hospital-chosen)
   Anthropic direct = outside India)
   [optional] external STT URL (TB6)
```
\* The kiosk is usually on the staff LAN but is used by patients, so it is a patient-trust device.

**Boundaries:**
- **TB1, TB2:** browser to server. The patient channel and the staff channel share one origin and one host. Nothing at the network level separates `/api/v1/auth/*` from the patient VLAN.
- **TB3:** the API to the database, STT and backup (an internal Docker network).
- **TB4:** the API to the hosted AI provider. **TB6:** the API to an external STT provider. Both are cross-organisation and possibly cross-border.
- **TB5:** backups leaving the server.
- **TB0 (implicit):** the host. Anyone with Docker or OS administrator rights can read every secret and every volume.

## 4. Data flows per channel

1. **Kiosk** (`/kiosk`):
   - The patient types the code and year of birth, which calls `POST /intake/start` (`B/api/routes/intake.py:106-190`).
   - The server answers with an `X-Intake-Token`, held only in React memory (`F/features/intake/KioskPage.tsx:20-32`).
   - Answers go through `PUT /intake/answers/{qid}`. Rules are evaluated and an alert is created if one matches.
   - Then `confirm` and `submit`, which build the Basic Draft and queue the AI job.
   - After 90 s of inactivity the kiosk calls `/intake/end` (`F/features/intake/IntakeFlow.tsx:135-143`).
   - The server applies **no idle limit** to kiosk sessions (`B/services/intake_service.py:110-117`).
2. **Phone over hospital Wi-Fi** (`/i/<code>` from the QR slip):
   - Same API. The code is in the URL path; the Caddy access log redacts it (`D/Caddyfile:91`).
   - TLS uses the internal CA by default, so patient phones show certificate warnings (DEP:138-157). The microphone needs a secure context (TEC:31).
   - The phone session expires after 10 min idle (`B/services/intake_service.py:110-117`).
3. **Staff browser:**
   - Cookie session (`B/api/routes/auth.py:109-118`). The CSRF header is required on unsafe methods (`B/core/middleware.py:32-62`).
   - Role checks on every route (`B/api/deps.py:141-160`). Facility scope comes from the session (`B/api/deps.py:168-173`).
   - The Alert Station is a 24 h session with no idle timeout (`B/api/routes/auth.py:161-162`, `B/api/deps.py:66-68`).
4. **AI provider:**
   - Only the background worker calls out (`B/services/ai_jobs.py`).
   - The payload holds the question id, English question text, the options, and answer states and values. Free text is redacted (`B/services/ai_service.py:161-287`).
   - The provider runs only if `clinics.ai_enabled` is set and a DPA reference is recorded (`B/services/ai_service.py:146-154`).
   - Output is strictly validated (`:339-490`). Each attempt is logged in an AIRun with no text.
5. **STT provider:**
   - The patient or clinician sends raw audio to `POST /intake/voice/{qid}` or `/encounters/{id}/voice`.
   - The provider is `openai_compatible`, posting multipart to `STT_BASE_URL` (`B/providers/stt_openai_compatible.py`).
   - The transcript is stored in `voice_transcripts`. Audio is discarded unless kept (`B/services/voice_service.py:331-349`).
6. **Backups:**
   - A nightly `pg_dump`, GPG AES-256 encrypted, goes to `offsite/` and is copied off-site daily.
   - Weekly base backups and continuous WAL are **unencrypted** on the server's backup disk (OPS:66-73).
   - Not backed up: `voice_audio`, `caddy_data` (the CA key) and `.env.production` (OPS:76-78).

---

## 5. Threat register

Priority:
- **P1:** fix before any real patient data, or a direct path to patient harm.
- **P2:** fix before pilot go-live sign-off.
- **P3:** hardening and backlog.

### Spoofing

#### T-01 Staff password brute force or credential stuffing from the patient Wi-Fi
- **Component:** `/auth/login`
- **Existing mitigations:**
  - Lockout after 5 failures in 15 min per username, with password and TOTP failures counted together: `B/services/mfa.py:302-316`, `B/api/routes/auth.py:137-138`.
  - scrypt with N=2^15: `B/core/security.py:7-46`.
  - Equal timing for unknown users: `B/api/routes/auth.py:142`.
- **Gaps:**
  - No per-client throttle.
  - The login endpoint is reachable from the patient VLAN.
  - Optional MFA leaves ordinary clinicians on password only (`B/services/mfa.py:222-226`).
- **Recommended action:**
  1. Throttle per (username, client IP), with progressive delay.
  2. Use Caddy or the firewall to allow `/api/v1/auth/*` only from staff subnets.
  3. Require MFA for every approving clinician.
- **Priority:** P1
- **Tested:** `test_lockout_after_repeated_failures`, `test_password_and_code_failures_add_up`

#### T-02 Targeted lockout of responders and approvers (also Denial of service) **[DEFECT D-3]**
- **Component:** `/auth/login`, MFA step-up
- **Existing mitigations:** the same per-username counter (`B/services/mfa.py:302-316`). Existing sessions keep working.
- **Gaps:**
  - Any anonymous client can lock any account with 5 requests every 15 min.
  - A locked user also cannot re-authenticate with MFA or step up for approval (`B/api/routes/auth.py:267-268`, `B/services/report_service.py:770-771`).
  - Usernames are guessable (`nurse.*`).
- **Recommended action:** as for T-01, plus an admin unlock (FR-1 **[Planned]**) and an alert to IT on lockout spikes.
- **Priority:** P1
- **Tested:** no test of abuse resistance

#### T-03 Intake-code guessing
- **Component:** `/intake/start`
- **Existing mitigations:**
  - 6 characters from a 25-symbol alphabet (about 2.4×10^8 codes): `B/core/security.py:15,63-64`.
  - Year-of-birth check; wrong code and wrong year look identical.
  - 5 identity failures cancel the code: `B/api/routes/intake.py:146-162`.
  - 20 failures per client IP in 10 min: `B/api/routes/intake.py:106-121`, `B/core/rate_limit.py`.
  - Real client IPs via `--proxy-headers` from the edge subnet only: `D/docker-compose.prod.yml:190`, `backend/Dockerfile:96`.
- **Gaps:**
  - The limiter lives in memory and resets on restart.
  - Docker Desktop on Windows hides client IPs (DEP:68-75).
  - The 409 `code_in_use` reply is an existence oracle and is not counted as a failure (`B/api/routes/intake.py:119-136`) **[DEFECT D-14]**.
- **Recommended action:**
  1. Count 409 replies as failures.
  2. Use a Linux host in production.
  3. Consider a global ceiling on start attempts.
- **Priority:** P3
- **Tested:** `test_code_guessing_is_rate_limited_per_client`, `test_identity_attempts_lock_the_code`, `test_wrong_code_and_wrong_year_get_identical_response`

#### T-04 A stolen or photographed slip is used by someone else
- **Component:** the patient intake
- **Existing mitigations:** the code binds to the first device; a single live session per visit; a 2 h lifetime (`B/services/intake_codes.py:22-61`); the slip says "Do not share or photograph".
- **Gaps:** the year of birth is guessable from appearance; there is no "not me" button (FR-5 **[Planned]**).
- **Recommended action:** add a masked-name "not me" step; staff reissue the code when in doubt.
- **Priority:** P3
- **Tested:** `test_code_in_use_is_refused`

#### T-05 A hijacked unattended session, especially the Alert Station **[DEFECT D-4]**
- **Component:** staff sessions
- **Existing mitigations:**
  - 30 min idle and 8 h absolute limits: `B/api/deps.py:65-71`.
  - Re-authentication within 120 min before approval: `B/services/report_service.py:822-824`.
- **Gaps:**
  - The Alert Station session is a **full-privilege** session for the responder's every role, has **no idle timeout** and lasts 24 h (`B/api/routes/auth.py:161-162`, `B/api/deps.py:66-68`). It is not limited to alert endpoints.
  - On a shared nursing PC this exposes patient search, reports and chat under the responder's identity.
- **Recommended action:** limit Alert Station sessions to `/alerts*`, `/auth/me` and `/auth/logout` (server side), or create a dedicated station account type.
- **Priority:** P1
- **Tested:** `test_alert_station_session_does_not_idle_out` (confirms there is no idle timeout; nothing tests the scope)

#### T-06 Phishing of TOTP, and an MFA enrolment race
- **Component:** MFA
- **Existing mitigations:**
  - RFC 6238 with replay blocked: `B/services/mfa.py:91-114,268-278`.
  - Secrets encrypted with Fernet: `:137-186`.
  - Recovery codes hashed and single use.
  - Login pending until the code is entered: `B/api/deps.py:98-111`.
- **Gaps:**
  - TOTP is not phishing-resistant (COM:266-277).
  - When a Facility requires MFA, a user who is not yet enrolled can enrol from a **password-only** session. An attacker who holds the password first can bind their own authenticator.
  - Technical Admins are not covered (`B/services/mfa.py:222-226`).
- **Recommended action:**
  1. Admin-issued, one-time enrolment tokens.
  2. Extend the requirement to the technical_admin role and all approving clinicians.
  3. Plan WebAuthn (FR-67 **[Planned]**).
- **Priority:** P2
- **Tested:** `test_enrollment_flow`, `test_window_replay_and_format`, `test_facility_requirement_forces_enrollment`

#### T-07 An admin takes over a clinician account (insider)
- **Component:** user administration
- **Existing mitigations:**
  - Password reset and MFA reset each revoke the target's sessions and are audited: `B/api/routes/users.py:234-283`.
  - Neither works on one's own account.
- **Gaps:** one admin can reset **both** another user's password and MFA, sign in as them and approve reports. The user is not notified, and there is no four-eyes check.
- **Recommended action:**
  1. Notify the user out of band.
  2. Require a second admin for an MFA reset of an approver.
  3. Add a weekly CSO and DPO digest of `user.*` events.
- **Priority:** P2
- **Tested:** `test_admin_reset_rules`

#### T-08 Spoofed `channel` in intake start **[DEFECT D-13]**
- **Component:** `/intake/start`
- **Existing mitigations:** the value is limited to `kiosk` or `patient_phone` (`B/schemas/intake.py:21`).
- **Gaps:** a phone that claims to be a `kiosk` escapes the 10 min server idle expiry (`B/services/intake_service.py:110-113`), and the kiosk has no server idle limit at all.
- **Recommended action:** derive the channel from the server side (registered kiosk device cookie), and add an idle limit for every channel.
- **Priority:** P3
- **Tested:** `test_kiosk_session_is_not_expired_by_phone_idle_rule`

### Tampering

#### T-09 Audit trail altered or deleted
- **Component:** `audit_events`
- **Existing mitigations:**
  - A trigger refuses UPDATE, DELETE and TRUNCATE: `backend/alembic/versions/0002_core_opd_schema.py:929-948`.
  - The runtime database login has data-only rights; the owner login is used only for migrations and is unset before uvicorn starts: `D/docker-compose.prod.yml:148-153`, `backend/Dockerfile:93`, `D/postgres-init/10-medidesk-app-role.sh`.
  - Audit details refuse sensitive keys: `B/services/audit.py:10-28`.
- **Gaps:**
  - The owner and superuser (whose passwords are in `.env.production`) can drop the trigger.
  - No hash chain and no external anchoring.
  - Logs and audit are not shipped off the host.
  - OPS:275 still describes a single owning login (an out-of-date document).
- **Recommended action:**
  1. Hash-chain the audit rows (each row stores the SHA-256 of the previous one), with a daily anchor to off-host storage.
  2. Forward to the hospital SIEM.
  3. Correct OPS:275.
- **Priority:** P2
- **Tested:** `test_audit_events_cannot_be_deleted`

#### T-10 An approved report is tampered with after approval
- **Component:** reports
- **Existing mitigations:**
  - Report versions are immutable. Approval is bound to `version_id`.
  - `content_sha256` of the canonical JSON is stored: `B/services/report_service.py:74-77,838`.
  - The fingerprint is printed, and a verify endpoint exists: `:977-1037`.
- **Gaps:**
  - The hash is not keyed or signed and is stored in the same database, so a database writer can recompute it.
  - The PDF bytes are not hashed (DOM F2, COM A4).
- **Recommended action:** HMAC or a signature with a Facility key held outside the database; hash the PDF bytes; chain the versions.
- **Priority:** P3
- **Tested:** `test_content_hash_is_canonical_json`, `test_history_and_verify_after_approval`

#### T-11 Prompt injection through patient free text (AI output manipulated)
- **Component:** AI drafting
- **Existing mitigations:**
  - The AI cannot change permissions, status, alerts or approvals; its output is data only.
  - Strict schema and provenance checks, verbatim medicines and allergies, banned terms: `B/services/ai_service.py:339-490`.
  - The quality suite includes prompt-injection cases: `B/services/ai_quality_cases.py`.
- **Gaps:** AI statements outside medicines and allergies are not checked for support (clinical-safety H-06), so injected wording can pass if it avoids banned terms.
- **Recommended action:** add a support check (key tokens and numbers must appear in the cited answer); expand the injection cases.
- **Priority:** P2
- **Tested:** `test_ai_quality.py`, `test_ai_validation.py`

#### T-12 CSRF on staff endpoints
- **Component:** the API
- **Existing mitigations:**
  - SameSite=Strict cookie: `B/api/routes/auth.py:109-118`.
  - The `X-Requested-With: medidesk` header is required on unsafe methods: `B/core/middleware.py:27-62`.
  - The CORS allow-list: `B/main.py:70-77`.
- **Gaps:** none significant.
- **Recommended action:** none.
- **Priority:** —
- **Tested:** `test_unsafe_request_without_csrf_header_is_refused`

#### T-13 XSS or HTML injection through patient or staff text
- **Component:** the SPA, PDF
- **Existing mitigations:**
  - React escapes output.
  - A strict CSP on the SPA (`script-src 'self'`): `D/Caddyfile:139`.
  - JSON API responses with `nosniff`: `B/core/middleware.py:19-24`.
  - PDF paragraphs are escaped (`_p` in `B/services/report_pdf.py:130`).
- **Gaps:** no CSP on `/api/*` (needed for inline PDFs); no Trusted Types.
- **Recommended action:** add `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` to JSON API responses.
- **Priority:** P3
- **Tested:** partly (frontend rendering tests)

#### T-14 Malicious audio upload that exploits the STT decoder
- **Component:** voice
- **Existing mitigations:**
  - Content-type allow-list: `B/services/voice_service.py:162-172`.
  - 4 MB API limit and 8 MB Caddy limit: `D/Caddyfile:76-83`.
  - The STT container sits on the internal network only and is hardened: `D/docker-compose.prod.yml:299-317`.
- **Gaps:** the STT image defaults to `latest-cpu` (unpinned); audio is not transcoded or validated before decoding.
- **Recommended action:** pin the STT image by digest; transcode with a sandboxed ffmpeg step, or validate the container format.
- **Priority:** P3
- **Tested:** `test_accepted_audio_types`, `test_too_large_audio_is_413`

### Repudiation

#### T-15 A clinician denies having approved a report
- **Component:** approval
- **Existing mitigations:**
  - The ClinicalReview stores the clinician, version, hash, `identity_confirmed`, `alerts_acknowledged` and `mfa_verified`: `B/services/report_service.py:699-726,847-857`.
  - The `report.approve` audit event.
  - NTP is set up in the deployment (DEP:99-109).
- **Gaps:**
  - Password plus TOTP is not an IT Act e-signature (DOM:310-315).
  - Without MFA, the evidence is only "password within 120 min".
  - Read-back for Staff-Assisted intake is self-attested.
- **Recommended action:** require MFA for all approvers; get legal advice on whether eSign is needed; add an NTP offset check to the health check.
- **Priority:** P2
- **Tested:** `test_approve_happy_path`, `test_review_payload_has_history_alert_count_input_mode_and_job`

#### T-16 Patient-side actions cannot be attributed
- **Component:** the intake
- **Existing mitigations:** the audit records `actor_type="patient"` with the session id and channel; the ConsentRecord stores the notice version, language, channel and respondent (`B/api/routes/intake.py:308-338`).
- **Gaps:** acceptable.
- **Recommended action:** none.
- **Priority:** —
- **Tested:** `test_status_history_records_patient_actor`

### Information disclosure

#### T-17 Cross-Facility access (IDOR)
- **Component:** all clinic-scoped routes
- **Existing mitigations:** `get_owned` returns 404 for rows from another Facility (`B/api/deps.py:163-173`); queries are clinic-filtered.
- **Gaps:** low.
- **Recommended action:** keep the tests in CI.
- **Priority:** —
- **Tested:** `test_review_of_other_facility_is_404`, `test_alerts_are_facility_scoped`, `test_other_facility_visit_is_404`, `test_other_facility_events_are_not_visible`, and others

#### T-18 Patient data in logs, URLs or audit details
- **Component:** logging
- **Existing mitigations:**
  - Request logs record the path only: `B/core/middleware.py:77-85`.
  - The Caddy filter strips the query string, `/i/<code>`, cookies and the intake token: `D/Caddyfile:87-100`.
  - Terse database errors: `D/docker-compose.prod.yml` (`log_error_verbosity=terse`).
  - Audit refuses forbidden keys: `B/services/audit.py:10-28`.
  - Generic error envelopes.
- **Gaps:**
  - **[DEFECT D-8]** `auth.sign_in_failed` stores the **raw submitted username even for unknown users** (`B/api/routes/auth.py:140-150`) in an append-only table. Passwords typed into the username field are kept forever, and anonymous clients can write arbitrary strings.
  - Access logs contain client IPs, and the log archive is not encrypted (OPS:56-58).
  - The PDF filename is random, but the PDF itself is not marked "confidential".
- **Recommended action:** for unknown users, record a salted hash or a truncated prefix only; encrypt the log archive.
- **Priority:** P2
- **Tested:** `test_audit_never_contains_answer_text`, `test_audit_never_contains_transcript_or_answer_text`, `test_validation_error_does_not_echo_submitted_values`

#### T-19 Health data sent to the AI provider (cross-border transfer, retention, training) **[DEFECT D-5]**
- **Component:** AI
- **Existing mitigations:**
  - De-identified payload: no name, UHID, mobile or birth year; phone numbers, Aadhaar-like numbers, emails and name tokens are redacted (`B/services/ai_service.py:161-226`).
  - The provider runs only with `ai_enabled` and a DPA reference (`:146-154`).
  - The quality suite must pass when AI is switched on (`B/api/routes/facility.py:157-169`).
  - Production refuses the direct `anthropic` provider unless `AI_ALLOW_OUTSIDE_INDIA` is set (`B/core/config.py:130-134`).
  - Prompts and responses are not logged.
- **Gaps:**
  - The quality and DPA gate is checked **only when AI is switched on**. Changing `AI_PROVIDER`, `AI_MODEL`, `AWS_REGION` or `AI_BASE_URL` and restarting sends data to an unvalidated model or region (`B/services/ai_service.py:146-154`, `B/providers/ai_anthropic.py:374-375,400-402`).
  - No start-up region or profile check (FR-74 **[Planned]**).
  - Redaction misses Devanagari forms of Latin-script names, relatives' names and addresses.
  - The data is still personal data even after redaction (DOM:155-157).
- **Recommended action:**
  1. At every run, re-check that a passing quality run exists for the *current* provider, model and prompt version, and that the region is in India.
  2. Refuse `AI_BASE_URL` or an `AWS_REGION` outside `ap-south-1/2` in production.
  3. Bind the DPA reference to the provider.
  4. Restrict API egress to the provider's endpoints.
- **Priority:** P1 (before any hosted AI)
- **Tested:** `test_hosted_provider_needs_facility_ai_enabled`, `test_hosted_ai_needs_a_passing_quality_run`, `test_payload_never_contains_patient_identifiers`, `test_redaction_of_phones_aadhaar_emails_and_name_tokens`

#### T-20 Voice audio and transcripts disclosed, or kept beyond consent **[DEFECTS D-6, D-7]**
- **Component:** voice
- **Existing mitigations:**
  - Separate voice consent.
  - Audio stays in memory unless the Facility keeps audio, a folder is set and consent was given: `B/services/voice_service.py:216-272`.
  - Discarded on decline, submit, end, or after 24 h if unconfirmed: `:480-645`.
  - Never in logs or audit.
- **Gaps:**
  - Whether audio is kept follows the Facility's *current* setting, not the consent (D-6).
  - Kept audio of confirmed answers is never purged and is **unencrypted** on the volume (`:331-349`); it is also not backed up (D-7).
  - The stale purge runs only inside the AI worker (`B/services/ai_jobs.py:327-337`).
  - `STT_BASE_URL` may point to an external host with no residency check.
  - Production does not refuse an external STT URL.
- **Recommended action:**
  1. Store the retention disclosure on the consent record.
  2. Purge after at most 72 h.
  3. Encrypt with a key outside the database (NFR-25).
  4. Refuse non-private STT hosts unless a DPA flag is set.
  5. Run housekeeping independently of the AI worker.
- **Priority:** P2
- **Tested:** `test_retention_writes_audio_when_enabled_configured_and_consented`, `test_declining_voice_later_deletes_retained_audio`, `test_stale_unconfirmed_transcripts_are_discarded`

#### T-21 Data left behind on a kiosk or shared phone
- **Component:** the patient UI
- **Existing mitigations:**
  - No browser storage (`F/features/intake/intakeApi.ts:3`).
  - `Cache-Control: no-store` (`B/core/middleware.py:23`).
  - `Referrer-Policy: no-referrer`.
  - The kiosk resets on inactivity, submit or decline; the phone session expires after 10 min idle.
  - The code in the URL is single-use.
- **Gaps:** the kiosk has no server-side idle limit (T-08); the code stays in the phone's browser history (it is useless after use).
- **Recommended action:** as for T-08.
- **Priority:** P3
- **Tested:** KioskPage "without using browser storage", `test_phone_session_expires_after_idle_time`

#### T-22 Backup media stolen or copied
- **Component:** backups
- **Existing mitigations:** nightly dumps encrypted with GPG AES-256 before the off-site copy (OPS:68); a separate encrypted backup disk is recommended (DEP:51-57); checksums and a manifest.
- **Gaps:**
  - Base backups and WAL are **not app-encrypted** on the server (OPS:70-73).
  - The passphrase sits in the same `.env.production` as the database passwords.
  - The off-site decrypt test is only yearly.
  - The off-site RPO is about 24 h.
- **Recommended action:**
  1. Encrypt base backups and WAL (pgBackRest with encryption, or encrypt-then-copy).
  2. Hold the passphrase in an escrow separate from the server.
  3. Run a quarterly off-site decrypt test.
- **Priority:** P2
- **Tested:** `test_ops_scripts.py` (script behaviour)

#### T-23 Secrets exposed on the host
- **Component:** the host, `.env.production`
- **Existing mitigations:**
  - `chmod 600` or Administrators-only (DEP:193-203).
  - Production refuses weak or missing `SESSION_SECRET` and `MFA_ENCRYPTION_KEY`: `B/core/config.py:111-141`.
  - `SecretStr` for keys.
  - The rotation scripts.
- **Gaps:**
  - Every secret is in one file, including the backup passphrase, the MFA key and the superuser password.
  - Windows tasks run as SYSTEM.
  - The Caddy CA key is unencrypted in a volume and not backed up.
  - No vault or HSM.
  - Rotating `MFA_ENCRYPTION_KEY` is manual (OPS:236-245).
- **Recommended action:** split the secrets (the backup passphrase and the MFA key in Windows DPAPI or a vault); a host-hardening baseline; secret-scan in CI (NFR-9).
- **Priority:** P2
- **Tested:** `test_production_refuses_unsafe_settings`, `test_secret_encryption_keys`

#### T-24 Interception on the patient Wi-Fi, and patients trained to click through certificate warnings
- **Component:** TLS (TB1)
- **Existing mitigations:**
  - Caddy TLS with HSTS for one year (`D/Caddyfile:62`).
  - `COOKIE_SECURE` is enforced in production.
  - Guest VLAN with client isolation recommended (DEP:90-92).
- **Gaps:**
  - The default internal CA means patient phones see warnings (DEP:156), which conflicts with NFR-5.
  - ACME DNS-01 is untested.
  - No minimum TLS version is stated.
- **Recommended action:** a publicly trusted certificate (ACME DNS-01 or a hospital public certificate) before any phone use; TLS 1.2 or higher.
- **Priority:** P1 (for the phone channel)
- **Tested:** not tested

#### T-25 Over-broad internal access
- **Component:** RBAC
- **Existing mitigations:**
  - Role checks: `B/api/deps.py:141-160`.
  - Registration staff never see drafts.
  - The Technical Admin sees only `auth.*` and `system.*` events.
  - Patient search requires a name of 3 or more characters or an exact identifier, and is audited.
  - Report views are audited (`B/services/report_service.py:272-281`).
- **Gaps:**
  - Every clinician and registration staff member can search every patient in the Facility.
  - **[DEFECT D-10]** An admin can grant themselves Clinician Approver (`B/api/routes/users.py:165-231`).
  - No break-glass reporting.
- **Recommended action:** block self-grants of clinical permissions; produce a monthly access-review report (OPS); consider department scoping for search.
- **Priority:** P2
- **Tested:** `test_registration_staff_never_see_drafts`, `test_technical_admin_sees_only_auth_and_system_events`, `test_search_validation_permissions_and_audit`

#### T-26 Patient data in care-team chat or system messages
- **Component:** messages
- **Existing mitigations:**
  - Staff roles only; Technical Admin is refused.
  - Message bodies are never logged.
  - System messages contain no answers or reasons: `B/services/report_service.py:874-878,914-919`.
- **Gaps:** no retention rule (OQ16); no export or erasure; shown in thread previews.
- **Recommended action:** define the retention rule; include chat in DPDP access and erasure.
- **Priority:** P3
- **Tested:** `test_decisions_post_system_messages_without_patient_text`, `test_post_is_audited_without_the_body`

### Denial of service

#### T-27 CPU and memory exhaustion through login, and unbounded audit growth
- **Component:** `/auth/login`
- **Existing mitigations:** scrypt (about 32 MB each); Caddy body limit of 2 MB; the database is not published.
- **Gaps:** each anonymous login runs scrypt and writes an audit row that can never be deleted. One uvicorn worker with about 40 threads gives roughly 1.3 GB at peak.
- **Recommended action:**
  1. Per-IP rate limit at Caddy for `/api/v1/auth/login`.
  2. Lower the audit volume for unknown usernames (count them instead).
  3. A concurrency cap on password hashing.
- **Priority:** P2
- **Tested:** not tested

#### T-28 Voice or AI flooding
- **Component:** voice, AI
- **Existing mitigations:** 30 recordings per session and 30 per encounter per staff member (`B/services/voice_service.py:71-73,245-255`); one open AI job per encounter (`B/services/ai_jobs.py:73-111`); resource limits on the containers.
- **Gaps:** many sessions at once could saturate STT; no global queue limit.
- **Recommended action:** a global STT concurrency limit; monitor the AI queue length.
- **Priority:** P3
- **Tested:** `test_thirty_recordings_per_session`, `test_enqueue_is_idempotent`

#### T-29 Loss of alerting availability
- **Component:** Alert Station, presence
- **Existing mitigations:** the System Status degraded state; the responder banner (`F/components/AppShell.tsx:118`).
- **Gaps:**
  - **[DEFECT D-1]** Alert Station sessions count as online for 24 h without a heartbeat (`B/services/presence.py:28-30`), which masks loss of alerting.
  - MFA-pending sessions are also counted (`B/services/presence.py:20-33`) **[DEFECT D-15]**.
  - Single server.
- **Recommended action:** a station heartbeat; exclude pending sessions; clinical-safety H-03 actions.
- **Priority:** P1
- **Tested:** `test_no_responder_online_degrades_alert_delivery` (does not cover a stale station)

#### T-30 Disk exhaustion through WAL or logs
- **Component:** the host
- **Existing mitigations:** the health check covers dump age, WAL archiving and disk under 85% (OPS:16-18); Docker log rotation at 10×50 MB.
- **Gaps:** logs can roll over before the daily archive under abuse; no NTP check.
- **Recommended action:** forward logs to syslog or SIEM; add an NTP check.
- **Priority:** P3
- **Tested:** `test_ops_scripts.py`

### Elevation of privilege

#### T-31 Role bypass on the API
- **Component:** all routes
- **Existing mitigations:** server-side `require_roles` or `require_permission` on every router (`B/api/deps.py:141-160`); the MFA gates apply to every staff endpoint (`:98-119`).
- **Gaps:** low. Approval of reports is open to any `clinician` (by design, PRD:589), not only Clinician Approvers.
- **Recommended action:** document this in the role matrix; require MFA for every clinician who approves.
- **Priority:** P3
- **Tested:** `test_approval_refused_for_non_clinicians`, `test_alert_permissions`, `test_technical_admin_is_refused_everywhere`, and others

#### T-32 SQL injection
- **Component:** the database
- **Existing mitigations:** SQLAlchemy 2 with bound parameters throughout; no raw SQL with user input (only `text("SELECT 1")`).
- **Gaps:** none found.
- **Recommended action:** none.
- **Priority:** —
- **Tested:** implicitly

#### T-33 Container or host escape
- **Component:** the host
- **Existing mitigations:** `no-new-privileges`, `cap_drop: ALL`, read-only root filesystem, non-root users (`D/docker-compose.prod.yml:23-28,140`); the database is not published; the backend network is internal.
- **Gaps:**
  - The API sits on the `edge` network, which has **unrestricted internet egress**, so a compromised API can exfiltrate data.
  - Host tasks run as SYSTEM or root.
- **Recommended action:** an egress allow-list (firewall or proxy) for the AI endpoint only; least-privilege scheduled tasks.
- **Priority:** P2
- **Tested:** not tested

#### T-34 Supply-chain compromise
- **Component:** build
- **Existing mitigations:** `uv sync --frozen` from `uv.lock` (`backend/Dockerfile:22-24`); `npm ci` from `package-lock.json` (`frontend/Dockerfile`); the Postgres image is version-pinned.
- **Gaps:**
  - Base images are tag-pinned, not digest-pinned (`python:3.12-slim-trixie`, `node:24-slim`).
  - The STT image is `latest-cpu`.
  - The `xcaddy` DNS plugin is unpinned.
  - No SBOM, vulnerability scan or secret scan (NFR-9 and NFR-10 **[Planned]**).
  - The `anthropic` SDK runs inside the API process.
- **Recommended action:**
  1. Pin images by digest.
  2. Pin the plugin version.
  3. Generate an SBOM (CycloneDX) per release.
  4. Run `pip-audit` / `npm audit` / Trivy in CI.
  5. Use a 14-day patch window (PRD §10).
- **Priority:** P2
- **Tested:** not tested

---

## 6. Privacy (DPDP Act 2023 and Rules 2025) threats

The core DPDP duties start on **13 May 2027** (DOM:25-27). Until then, IT Act s.43A and the SPDI Rules apply. Health data is sensitive personal data under SPDI and needs written consent (DOM:29, 93-95). The hospital is the **Data Fiduciary**. The vendor, the AI provider, the STT provider, the off-site backup host and any hosting provider are **processors** under s.8(1)–(2) (DOM:31-32).

| ID | Threat | Current state | Gap / action | Priority |
| --- | --- | --- | --- | --- |
| P-01 | Processing without a valid notice or consent | Versioned privacy notice, consent per session, decline routes to manual intake (`B/api/routes/intake.py:288-356`); `legal_review_confirmed` flag on the notice | The notice is a sample with no legal review (FR-17 **[Planned]**); no separate "AI" consent line (DOM A2–A4, C5); the regional language is missing | P1 |
| P-02 | Processor without a contract (AI, STT, off-site) | AI needs a recorded DPA reference (`B/api/routes/facility.py:150-155`) | Nothing gates STT or off-site storage on a DPA; the DPA reference is free text and not tied to the provider; the vendor-to-hospital breach notice time is unresolved (2 h vs "immediately") | P1 |
| P-03 | Cross-border transfer | Production refuses the direct `anthropic` provider unless explicitly allowed | No start-up region check (D-5); an external STT URL is allowed; Bedrock retention and DPA unverified (TEC:119, OQ3) | P1 before hosted AI or STT |
| P-04 | Children's data (s.9) | Minors cannot self-start; a guardian is required for Staff-Assisted intake | D-9 birth-year rounding; AI processing of child data is undecided (OQ2); no exclusion from AI-quality or analytics data (DOM A6) | P2 |
| P-05 | Retention and erasure | Nothing is ever deleted (by design for the record); no retention job | No retention policy (FR-80 **[Planned]**), no access, correction or erasure export (FR-83 **[Planned]**), no erasure at processors; kept audio is indefinite (D-7) | P2 |
| P-06 | Purpose creep (voice retention, AI quality) | AI quality suite uses synthetic cases only | D-6 retention without matching consent | P2 |
| P-07 | Breach detection and notification | Audit trail, request IDs, incident section in OPS §6 | No affected-patient export by time window (DOM B4); incident contacts are blank (OPS:208-216); no CERT-In point of contact; who files is open (OQ15); DPDP 72 h to the Board, CERT-In 6 h | P1 (runbook) |
| P-08 | Log retention and location (CERT-In 180 days; DPDP Rule 8: 1 year) | `LOG_RETENTION_DAYS=400`, archive script, on-premise in India | Archive not encrypted; logs are lost if containers are recreated without archiving (OPS:49-54) | P3 |
| P-09 | Data-subject rights (access, correction) | Corrections are supported as new rows | No patient-facing copy within 72 h (IMC 1.3.2 / DOM F6), and no correction request flow | P3 |
| P-10 | Insider browsing | Search, encounter view and report view are audited | No anomaly reporting; monthly access review is manual | P3 |

## 7. Logging and audit integrity

**What is in place (verified):**
- Every sensitive action writes an audit event in the same transaction (`B/services/audit.py:13-40`).
- Forbidden keys are refused (`:10,26-28`).
- The table is append-only through triggers (`0002_core_opd_schema.py:929-948`).
- The runtime database role cannot alter the schema (`D/postgres-init/10-medidesk-app-role.sh`, `D/docker-compose.prod.yml:148-153`).
- CSV export is protected against formula injection (`B/api/routes/audit_events.py:130-135`).
- Technical Admins see only `auth.*` and `system.*` (`:36-40`).
- Request logs record the path only (`B/core/middleware.py:77-85`).
- Caddy redacts codes, cookies and tokens (`D/Caddyfile:87-100`).
- Database errors are terse.
- **Tested:** `test_audit_events_cannot_be_deleted`, `test_csv_cells_cannot_start_formulas`, `test_technical_admin_sees_only_auth_and_system_events`, `test_audit_never_contains_answer_text`.

**Gaps:**
1. **No tamper evidence beyond the trigger.** The owner or superuser can disable it, and a restore can rewrite history. Add a hash chain plus off-host anchoring.
2. **D-8:** raw usernames, possibly passwords, from failed logins are stored for ever.
3. Sign-in failures for unknown users have `clinic_id = NULL`, so no Facility Admin can see them. Surface password-spraying counts in System Status.
4. Audit time depends on the host clock. NTP is configured, but the offset is not checked (FR-49 **[Planned]**).
5. Logs are not shipped off the host in real time. A host compromise could alter logs and the archive. SIEM forwarding is optional (OPS:49-54).
6. Patient-identifying reads (PDF download, verify, report view, encounter view, patient search) are audited. Alert-list views and chat reads are not; that is acceptable but should be documented.

## 8. Secrets and key management

| Secret | Purpose | Storage | Rotation | Concern |
| --- | --- | --- | --- | --- |
| `SESSION_SECRET` | Development MFA key derivation; required in production (≥ 32 characters) | `.env.production` | Yearly; rotating does **not** end sessions; use `scripts.revoke_sessions` (OPS:238, 264) | Low impact (session tokens are random and hashed) |
| `MFA_ENCRYPTION_KEY` (+ `_PREVIOUS`) | Fernet encryption of TOTP secrets (`B/services/mfa.py:137-186`) | `.env.production` | Manual 4-step procedure; `rotate-secret` refuses (OPS:236-245); `scripts/rotate_mfa_key.py` exists | Losing it makes every MFA user get 503, including responders (H-17). Add a health-check decrypt probe. Store it away from the database passwords (NFR-25) |
| Database owner, runtime and superuser passwords | Database access | `.env.production` | Yearly or after staff changes | The owner or superuser can disable the audit trigger |
| `BACKUP_ENCRYPTION_PASSPHRASE` | GPG for dumps | `.env.production` (same file) | Yearly; keep old ones until their copies expire | Anyone who steals the server gets both the backups and the passphrase. Escrow it off the server |
| `AI_API_KEY` / AWS credentials | Hosted AI | `.env.production` | Per provider | Egress is now allow-listed through the egress proxy (2026-11-18); still use a scoped IAM role or key limited to `bedrock:InvokeModel` on the India profile |
| `STT_API_KEY` | External STT | `.env.production` | Per provider | Speaches enforces no key (TEC:83); internal network only |
| `MEDIDESK_ACME_DNS_API_TOKEN` | ACME DNS-01 | `.env.production` | Yearly | Scope it to one zone (DEP) |
| Caddy local CA private key | Internal TLS | `caddy_data` volume, **not backed up** | Before its 10-year expiry | Unencrypted at rest. A manual `cp` backup is "a secret" (DEP:159-161) |
| TOTP secrets, recovery hashes | Staff MFA | Database (Fernet; recovery codes as SHA-256) | On re-enrolment | Recovery codes have about 47 bits of entropy (25^8 without salt); acceptable with lockout |

**Recommendations:**
- Split the secrets into three trust groups: runtime; backup and recovery; PKI.
- Hold the backup passphrase and the MFA key outside the server (hospital password safe or DPAPI-protected file).
- Add a CI secret scan.
- Never put secrets in `.env.example`; verify this in CI.

## 9. Supply chain

**Current state:**
- Backend dependencies are locked (`uv.lock`, `--frozen`).
- Frontend is locked (`package-lock.json`, `npm ci`). Its runtime dependency surface is small: react, react-dom, react-router, qrcode.
- Backend runtime dependencies include fastapi, sqlalchemy, psycopg, alembic, cryptography, anthropic, httpx, reportlab and uharfbuzz.

**Gaps:**
- Images are pinned by tag only.
- The STT image is `latest-cpu`.
- `xcaddy` builds the DNS plugin at the newest version.
- No SBOM. CDSCO expects an SBOM for software devices (DOM:194-202).
- No vulnerability or licence scanning (NFR-10 **[Planned]**).
- No signed images.
- Note the STT model licence: Indic models are share-alike and need approval to host as an API (TEC:50).

**Actions:**
1. Digest-pin every `FROM` and `image:`.
2. Pin the `CADDY_DNS_MODULE@version`.
3. Generate a CycloneDX SBOM per release and archive it with the release.
4. Run `pip-audit`, `npm audit --omit=dev` and Trivy in CI, failing on critical or high findings.
5. Review dependency updates within the 14-day critical patch window.

## 10. Defects found while verifying controls (report only — not fixed)

Ranked by severity. Each was confirmed by reading the code. None is covered by a failing test today; several are encoded as *expected* behaviour by existing tests.

**Severity key:**
- **High:** a plausible path to patient harm or a broad compromise.
- **Medium:** a privacy or regulatory breach, or an important control bypass.
- **Low:** limited impact, or it needs unusual conditions.

### D-1 (High, safety and availability) The Alert Station is counted as "responder online" for 24 h without a heartbeat
- **Where:** `B/services/presence.py:28-30` (`alert_station.is_(True)` with no `last_seen_at` condition), together with the 24 h station session (`B/api/routes/auth.py:161-162`) and no idle expiry (`B/api/deps.py:66-68`).
- **Failure scenario:**
  1. A nurse opens the Alert Station at 08:00.
  2. At 09:10 the station PC is switched off, the browser crashes or the network fails.
  3. Until 08:00 the next day, `responders_online` stays at 1 or more. The red "No Alert Responder is signed in" banner never appears on staff screens (`F/components/AppShell.tsx:118`), and `alerts.delivery` stays `ok` (`B/services/system_status.py:107-112`).
  4. A red-flag alert at 10:00 is shown to nobody. Only the admin-only "unacknowledged > 5 min" signal changes.

### D-2 (High, clinical) Corrections before approval do not refresh or flag the draft, and a stale version can be re-approved
- **Where:**
  - `B/services/drafts.py:243-265` acts only when `report.status == REPORT_APPROVED`. `test_answers_changed_on_a_draft_keeps_it` asserts this behaviour.
  - `B/services/report_service.py:813-818` allows approving `current_version_id` from `needs_rereview` with no content change.
  - No check that statements cite current answers.
- **Failure scenario:**
  1. The patient answers "No known allergies". The Basic or AI draft says "No known allergies" and cites answer A1.
  2. Before review, staff correct A1 to "Allergic to penicillin". A2 supersedes A1.
  3. The draft is unchanged. The clinician ticks "checked" and approves, and the PDF says no allergies.
  4. The same thing happens after approval: the report goes to `needs_rereview`, and the clinician can approve the identical stale version again.

### D-3 (High, security leading to safety) Anonymous per-username lockout lets anyone lock out Alert Responders and approvers
- **Where:**
  - `B/services/mfa.py:302-316` counts failures per username only.
  - `B/api/routes/auth.py:137-138` refuses even the correct password while the count is at 5 or more.
  - Step-up and re-authentication are also refused (`B/services/report_service.py:770-771`, `B/api/routes/auth.py:267-268`).
  - `/api/v1/auth/login` is reachable from the patient Wi-Fi (same host).
- **Failure scenario:** a script on a patient's phone sends 5 bad passwords every 15 minutes for each responder's username. Nobody can open the Alert Station after a shift change, and MFA approvers cannot step up.

### D-4 (Medium-High, security) Alert Station sessions have full privileges and no idle timeout
- **Where:** `B/api/routes/auth.py:161-162` and `B/api/deps.py:57-88`. No path restriction applies to `session.alert_station`.
- **Failure scenario:** the nursing-station screen stays signed in all day. A passer-by leaves the full-screen station view and uses patient search, opens reports and posts chat messages as the responder (who may also be a clinician) for up to 24 h.

### D-5 (Medium, privacy and regulatory) The hosted-AI quality and residency gate is checked only when AI is switched on
- **Where:**
  - `B/api/routes/facility.py:146-183` (the gate).
  - `B/services/ai_service.py:146-154` (the runtime check covers only `ai_enabled` and a non-empty DPA string).
  - `B/providers/ai_anthropic.py:374-375,400-402` (any `AWS_REGION` or `AI_BASE_URL` is accepted).
- **Failure scenario:**
  1. AI is enabled with `anthropic_bedrock` and the India profile, after a passing suite.
  2. Later, IT changes `AI_MODEL` to a `global.` or `us.` profile, or sets `AWS_REGION=us-east-1`, or switches to `AI_PROVIDER=anthropic` with `AI_ALLOW_OUTSIDE_INDIA=true`, and restarts.
  3. Patient data goes to an unvalidated model or region with no new quality run and no audit event.

### D-6 (Medium, privacy) Audio retention is decided at recording time, not at consent
- **Where:**
  - `B/services/voice_service.py:267`: `retain=svc.retention_possible(clinic, settings)`.
  - The ConsentRecord at `:498-511` stores no retention flag.
- **Failure scenario:**
  1. The patient accepts voice while the session view shows `retain_audio: false`.
  2. The Facility Admin turns retention on.
  3. The patient's next recordings are written to `VOICE_AUDIO_DIR` without consent to keeping them.

### D-7 (Medium, privacy) Kept audio is never purged, is stored unencrypted, and the stale purge depends on the AI worker
- **Where:**
  - `B/services/voice_service.py:331-349` writes plaintext files.
  - `discard_stale` (`:630-645`) handles only *unconfirmed* transcripts.
  - It runs only from the AI worker's housekeeping (`B/services/ai_jobs.py:327-337`).
- **Failure scenario:** with retention on, the audio of every confirmed answer stays on disk indefinitely. A deployment with `AI_WORKER_ENABLED=false` never purges abandoned transcripts either.

### D-8 (Medium, privacy) Failed sign-ins store the raw submitted username for unknown users in the append-only audit table
- **Where:** `B/api/routes/auth.py:140-150` (`details={"username": username}` even when `user is None`).
- **Failure scenario:**
  1. A doctor types their password into the username field and submits.
  2. The password is kept for ever in `audit_events`, which cannot be deleted. It lands in backups and off-site copies.
  3. Anonymous clients can also write arbitrary 64-character strings into the audit trail without limit (T-27).

### D-9 (Medium, privacy and safety) The minor check uses the birth year only
- **Where:** `B/services/intake_service.py:59-60` (`today.year - birth_year < 18`).
- **Failure scenario:** on 2026-11-18, a patient born in December 2008 (aged 17) gives birth year 2008. `2026 - 2008 = 18`, so they are not treated as a minor. They self-start on the kiosk or phone without a guardian, which goes against PRD FR-18 and DPDP s.9.

### D-10 (Low-Medium, governance) A Facility Admin can grant themselves clinical roles and the Clinician Approver permission
- **Where:** `B/api/routes/users.py:165-231` (only self-deactivation is blocked).
- **Failure scenario:** an admin adds `clinician` and `clinician_approver` to their own account. They then create and approve their own Safety Rule (`B/api/routes/safety.py:152-237`) or questionnaire, with no independent clinical review.

### D-11 (Low-Medium, regulatory and clinical) The AI banned-term list misses terms that FR-75 says are covered
- **Where:** `B/services/ai_service.py:68-114` has no "red flag", "no red flags", "stable" or "probable" ("probably" does not match "probable").
- **Failure scenario:** an AI summary saying "Stable; no red flags reported" passes validation and reads as a triage judgement (clinical-safety H-07).

### D-12 (Low, clinical) Approval does not lock the report row
- **Where:** `B/services/report_service.py:804` (`get_owned` with no `FOR UPDATE`).
- **Failure scenario:**
  1. A correction transaction runs `on_answers_changed` while an approval is in flight.
  2. The correction reads `status=draft` and does nothing.
  3. The approval commits `approved`.
  4. The report ends up approved without the re-review flag, against the corrected answers.

### D-13 (Low, privacy) The intake channel is declared by the client, and kiosk sessions have no server idle limit
- **Where:** `B/schemas/intake.py:21`, `B/api/routes/intake.py:174`, `B/services/intake_service.py:110-113`.
- **Failure scenario:** a phone that claims `kiosk` keeps a live token for the full 2 h code lifetime with no idle expiry. If the phone is passed to someone else, they see the answers.

### D-14 (Low, security) The `code_in_use` response is an existence oracle and is not rate-limited
- **Where:** `B/api/routes/intake.py:119-136`. Only 400 replies are recorded as failures.
- **Failure scenario:** a guesser who hits an active code gets 409 instead of 400, which confirms a live code, and the attempt is not counted. The practical impact is low because the token is device-bound.

### D-15 (Low, availability signal) Presence counts MFA-pending sessions
- **Where:** `B/services/presence.py:20-33` has no `mfa_pending` filter.
- **Failure scenario:** a responder enters their password but never the code. The UI says one responder is online for up to 30 min, although that person cannot see alerts.

**Out-of-date documents:**
- OPS:275 says "the default packaging uses one owning login". The compose file actually uses separate owner and runtime logins (`D/docker-compose.prod.yml:148-153`).
- PRD FR-46 says clinician views of reports are not audited, but `report.view` is audited (`B/services/report_service.py:272-281`).

---

## 11. Prioritised remediation backlog

| # | Priority | Item | Threat / hazard / defect | Effort |
| --- | --- | --- | --- | --- |
| 1 | P1 | Station heartbeat for presence; exclude pending sessions; "ALERTS STOPPED" screen | D-1, D-15, T-29, H-03 | S |
| 2 | P1 | Rebuild or flag drafts on any answer change; refuse approval when statements cite non-current answers; lock the report row | D-2, D-12, H-13 | M |
| 3 | P1 | Per-(username, IP) throttle with progressive delay; admin unlock; restrict `/api/v1/auth/*` to staff subnets at Caddy | D-3, T-01, T-02, H-17 | S–M |
| 4 | P1 | Limit Alert Station sessions to alert endpoints | D-4, T-05 | S |
| 5 | P1 | Runtime AI gate: quality run for the current provider, model and prompt; India-region check; refuse `AI_BASE_URL` in production; egress allow-list | D-5, T-19, T-33, P-03 | M |
| 6 | P1 | Publicly trusted TLS before the phone channel; TLS 1.2+ policy | T-24 | M (IT) |
| 7 | P1 | Legal notice and consent text with an AI line; DPAs for every processor; incident runbook with contacts and an affected-patient export | P-01, P-02, P-07 | M (legal, IT) |
| 8 | P2 | Voice: retention flag on consent; 72 h purge; encrypted audio; housekeeping independent of the worker; external STT gate | D-6, D-7, T-20 | M |
| 9 | P2 | Failed-login audit: hash or truncate unknown usernames; count instead of a row each | D-8, T-18, T-27 | S |
| 10 | P2 | Minor check `≤ 18` goes to staff; "Answered by" on the draft and PDF | D-9, H-18 | S |
| 11 | P2 | Block self-grant of clinical permissions; four-eyes for approver MFA resets and for rule retirement; user notification | D-10, T-07, T-25, H-20 | M |
| 12 | P2 | MFA required for every approving clinician and Technical Admin; admin-issued enrolment | T-06, T-15, H-12 | S |
| 13 | P2 | Audit hash chain plus off-host anchoring and SIEM forwarding; NTP offset check | T-09, §7 | M |
| 14 | P2 | Encrypt base backups and WAL; escrow the passphrase off the server; quarterly off-site decrypt test | T-22, T-23 | M (IT) |
| 15 | P2 | Split secrets; health-check probe for the MFA key | T-23, H-17 | S |
| 16 | P2 | Supply chain: digest pins, SBOM, pip-audit, npm audit and Trivy, secret scan in CI | T-34 | S–M |
| 17 | P2 | Add FR-75 banned terms (red flag, stable, probable, plus Hindi) | D-11, H-07 | XS |
| 18 | P3 | Channel decided by the server; kiosk idle limit; count 409 replies as limiter failures | D-13, D-14, T-03, T-08 | S |
| 19 | P3 | CSP on API responses; keyed or signed approval hash plus PDF hash | T-13, T-10 | S |
| 20 | P3 | Retention policy and DPDP rights tooling (export, erasure, patient copy); chat retention | P-05, P-09, T-26 | L |

---

## 12. Controls verified by automated tests (summary)

**Verified by tests:**
- Sessions and cookie flags; idle expiry; lockout; CSRF; temporary passwords (`test_auth.py`).
- MFA vectors, replay, pending state, enrolment, Facility requirement, admin reset, encryption keys (`test_mfa.py`).
- Intake-code privacy and guessing limits; minors and guardians; consent; answer immutability; read-back (`test_intake.py`).
- Rule creation validation; reassurance check; lifecycle; Facility scope; escalation (`test_safety.py`).
- Review scoping; stale-version refusal; re-authentication; MFA step-up; alert acknowledgement; fingerprint and verify (`test_reports.py`).
- Append-only audit; CSV safety; Technical Admin scope (`test_audit_events.py`).
- De-identification and output validation (`test_ai_validation.py`).
- Voice consent, transcript binding, retention and discard (`test_voice_intake.py`, `test_voice.py`).
- Production settings refusal (`test_config.py`).
- Error-envelope privacy (`test_errors.py`).
- Degraded status (`test_system_status.py`).
- Frontend: kiosk storage and reset; alert station refresh; approval dialog gating.

**Not verified by any test:**
- Abuse resistance of login.
- Alert Station session scope.
- Presence for a stale station.
- Pre-approval correction effects on drafts.
- Runtime AI region and model gating.
- TLS and certificate behaviour on phones.
- Backup encryption and restore (drill not run).
- Egress restriction.
- Supply-chain scanning.
- Load and DoS behaviour.

## Addendum 2026-11-18: kiosk AI interview and patient sheet

- **T-K1. Prompt injection through patient answers**, which are fed back to the AI every turn. Controls:
  - follow-up output is validated (structure, banned terms);
  - suggestions are limited to catalogue codes, with grounded reasons;
  - de-identified payload with extra Aadhaar/email redaction;
  - quality-suite injection cases.
- **T-K2. Sheet token misuse.** Controls:
  - a random single-use token, stored hashed, valid for 10 minutes and sent in a header, never in a URL;
  - failed claims count towards the per-device limiter (429);
  - staff print or reprint requires a staff session, Facility scope and an audit record.
- **T-K3. The printed sheet carries patient data out of the building.** A sheet may be lost; the owner must decide on the name vs. initials question (SPEC open question).
- **T-K4. The interviewer holds AI calls during intake.** The call runs outside the session row lock; three failures stop follow-ups; abandoned timeout threads are a deferred item.
