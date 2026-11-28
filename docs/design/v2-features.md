# MediDesk AI v2 — voice, chat, stronger approval, background AI (design contract)

Status: binding contract for the v2 work packages (2026-11-18). Builds on the v1 system in
`CLAUDE.md`; all v1 rules (clinical safety, security, Facility isolation, audit, no patient data
in logs/URLs/browser storage) still apply. Research inputs: `_bmad-output/planning-artifacts/research/*/report.md`.

Foundation already in place (lead): migration `0003` (tables `voice_transcripts`,
`encounter_messages`, `encounter_message_reads`, `jobs`, `ai_quality_runs`, `heartbeats`; new
columns listed below), models in `app/models/{voice,message,job}.py`, constants in
`app/models/constants.py`, settings in `app/core/config.py`, stub routers `routes/voice.py`,
`routes/messages.py`, `routes/ai_quality.py` (registered in `main.py`), `services/ai_jobs.py`
stub + app lifespan hook, `services/messages.post_system_message`, schema fields
`UserOut.mfa_enabled`, `FacilityOut.{voice_enabled, voice_retain_audio, stt_provider,
voice_audio_dir_configured, mfa_required}`, `FacilityUpdate.{voice_enabled, voice_retain_audio,
mfa_required}`; frontend `api.upload(path, blob, opts)` (raw binary POST), routes `/messages`
and `/account/security` (stub pages), nav items "Messages" (unread badge from
`GET /messages/unread`) and "My security".

New columns: `clinics.voice_enabled|voice_retain_audio|mfa_required`;
`users.mfa_secret_encrypted|mfa_enabled_at|mfa_recovery_hashes|mfa_last_used_step`;
`user_sessions.mfa_pending|mfa_verified_at`; `consent_records.scope ('intake'|'voice')`;
`intake_answers.input_mode ('typed'|'voice')|voice_transcript_id`;
`clinical_reviews.content_sha256|alerts_acknowledged|mfa_verified`.

Errors use the v1 envelope `{"error": {"code", "message", "request_id", "details"?}}` via
`app.core.errors.api_error(status, message, code, details)`.

---

## 1. Voice input (speech-to-text)

Principles: voice is an *input method*, never an answer by itself. The speaker always sees the
transcript, can edit it, and confirms; only the confirmed text is saved (as a normal Original
Answer with `input_mode="voice"`, linked to the transcript). Audio is **deleted after
transcription** unless the Facility enables retention (needs `VOICE_AUDIO_DIR` and the patient's
voice consent). Transcripts and audio never go to logs or audit details. Empty / whitespace
transcripts are refused (`no_speech`) — protects against ASR hallucination on silence.

Provider protocol (`app/providers/stt_base.py`):
```python
@dataclass
class STTResult: text: str; duration_ms: int | None; language: str | None
class STTError(Exception): code: str   # "timeout", "provider_error", "no_speech", "audio_too_short"
class STTProvider(Protocol):
    name: str; model: str | None
    def transcribe(self, audio: bytes, content_type: str, language: str) -> STTResult: ...
```
Providers: `mock` (deterministic, offline: en → "This is a mock transcript of the recorded
answer.", hi → "यह रिकॉर्ड किए गए उत्तर का नमूना पाठ है।"; audio < 1000 bytes → `audio_too_short`),
`disabled`, `openai_compatible` (`POST {STT_BASE_URL}/v1/audio/transcriptions`, multipart `file`,
`model`, `language`, `response_format=json`, `temperature=0`; bearer `STT_API_KEY` if set;
works with self-hosted faster-whisper servers). Unknown → disabled + logged.

Accepted audio: `audio/webm`, `audio/ogg`, `audio/mp4`, `audio/aac`, `audio/mpeg`, `audio/wav`,
`audio/x-wav` (parameters such as `;codecs=opus` allowed). Max `VOICE_MAX_BYTES` (4 MB) and
`VOICE_MAX_SECONDS` (30; minimum clip 1 s). Voice is allowed for question types `short_text` and `long_text` only.

### Patient endpoints (header `X-Intake-Token`)
- `GET /intake/session` → existing view **plus** `voice: {enabled, consented: true|false|null,
  retain_audio, max_seconds}` (`enabled` = Facility `voice_enabled` and provider not disabled).
- `POST /intake/voice-consent` `{decision: "accepted"|"declined"}` → ConsentRecord
  `scope="voice"` (privacy notice id = current one), returns the session view. Audited
  `intake.voice_consent`.
- `POST /intake/voice/{question_id}?language=hi` — raw audio body, `Content-Type: audio/...` →
  `200 {transcript_id, text, duration_ms, status: "completed"}`.
  Errors: 403 `voice_disabled`; 409 `voice_consent_required`; 413 `audio_too_large`;
  415 `unsupported_audio`; 422 `voice_not_allowed` (question type) / `no_speech` /
  `audio_too_short`; 429 `rate_limited` (30 recordings per session); 502 `stt_failed`
  (message: "We could not turn the recording into text. Please try again or type your answer.").
- `POST /intake/voice-transcripts/{id}/discard` → `{status: "discarded"}`.
- `PUT /intake/answers/{question_id}` body accepts optional `voice_transcript_id`; the server
  checks it belongs to this session + question and is `completed`, saves the answer with
  `input_mode="voice"`, marks the transcript `used` (`used_at`). The answer value is the text the
  patient confirmed (may differ from the transcript).
- Staff-assisted intake uses the same endpoints (token from `/intake/staff-start`); the
  transcript records `user_id = session.staff_user_id`.

### Staff endpoint (clinician dictation)
- `POST /encounters/{encounter_id}/voice?purpose=clinician_note&language=en` — raw audio →
  `{transcript_id, text, duration_ms, status}`. Role clinician; Facility `voice_enabled`; no
  patient consent needed (clinician's own voice). Same size/type/error rules.
- `POST /voice-transcripts/{id}/discard` (staff, own transcripts).
- Audit (no text): `voice.transcribed` `{purpose, question_id, provider, duration_ms,
  audio_bytes, outcome}`, `voice.discarded`.

## 2. Chat-style patient intake (frontend only)

Same scripted questionnaire and API; a second presentation: a conversation (question bubbles,
answer bubbles, current question's controls at the bottom). Patient can switch between
"Chat view" and "One question per screen" at any time (React state only). Tapping an earlier
answer goes back to edit it (corrections follow v1 rules). No free-text chat with an AI.

## 3. Care-team messages (staff only)

Thread per Encounter. Messages are immutable (no edit/delete; a correction is a new message).
Roles: facility_admin, registration_staff, clinician (not technical_admin). Other-Facility
encounter → 404. Bodies never logged; audit `message.post` `{urgent, length}`.

- `GET /encounters/{id}/messages?after=<ISO time>` → `{items: [Message], last_read_at}` oldest
  first, max 200. `Message = {id, encounter_id, kind: "message"|"system", body, urgent,
  author: {id, full_name, roles} | null, created_at}`.
- `POST /encounters/{id}/messages` `{body: 1..2000 chars (trimmed), urgent: false}` → 201
  Message.
- `POST /encounters/{id}/messages/read` → `{last_read_at}` (marks everything up to now read).
- `GET /messages/unread` → `{total}` (messages by others after the user's read mark, visits from
  the last 7 days).
- `GET /messages/threads` → `{items: [{encounter_id, token_number, patient_name,
  department_code, status, visit_date, unread, last_message: {preview (≤80 chars), author_name |
  null, kind, urgent, created_at}}]}` newest first, last 7 days.
- `services.messages.post_system_message(db, encounter, text)` — used by other features (report
  approved/rejected/follow-up requested). Never include patient answers in system messages.

## 4. System status (FR-44, FR-49)

- `GET /health/status` (facility_admin, technical_admin) →
```json
{"checked_at": "...", "database": "ok|unavailable",
 "ai": {"provider": "mock", "enabled_for_facility": false,
        "last_run": {"outcome": "...", "at": "..."} | null, "last_failure_at": null,
        "worker": {"enabled": true, "last_seen_at": "...", "healthy": true,
                   "queued": 0, "failed_24h": 0}},
 "stt": {"provider": "mock", "voice_enabled": false, "last_failure_at": null},
 "alerts": {"responders_online": 1, "open": 0, "unacknowledged_over_5min": 0,
            "delivery": "ok|degraded"},
 "overall": "ok|degraded"}
```
  Worker healthy = heartbeat `ai_worker` seen within 30 s (or worker disabled). Alert delivery
  `degraded` when no responder is online or any open alert is unacknowledged for > 5 min.
  Staff screens show the manual procedure text when degraded:
  "If MediDesk is unavailable, follow the hospital's standard OPD escalation."

## 5. Two-step sign-in (TOTP) and stronger approval

TOTP: RFC 6238, SHA-1, 6 digits, 30 s step, ±1 step window, replay blocked via
`users.mfa_last_used_step`. Secret: 20 random bytes, base32; stored encrypted with Fernet
(`MFA_ENCRYPTION_KEY`, or in development a key derived from `SESSION_SECRET`). 8 recovery codes
`XXXX-XXXX`, stored as SHA-256 hashes, single use, shown once.

- `GET /auth/me` adds `mfa: {enabled, pending, enrollment_required}`.
  `enrollment_required` = Facility `mfa_required` and user is facility_admin or has
  clinician_approver and MFA not enabled. Such users can only call `/auth/me`, `/auth/logout`,
  `/auth/change-password`, `/auth/mfa/*` — everything else 403 `mfa_enrollment_required`.
- `POST /auth/login`: if the user has MFA enabled the session is created with
  `mfa_pending=true` and the response includes `mfa: {pending: true, ...}`. Pending sessions can
  only call `/auth/me`, `/auth/logout`, `/auth/mfa/verify`; everything else 401 `mfa_pending`.
- `POST /auth/mfa/verify` `{code}` (TOTP or recovery code) → clears pending, sets
  `mfa_verified_at`; failures audited `auth.mfa_failed` and count towards the login lockout
  (5 per 15 min).
- `POST /auth/mfa/setup` `{password}` → `{secret, otpauth_uri}` (pending secret stored
  encrypted, `mfa_enabled_at` still null). `POST /auth/mfa/enable` `{code}` →
  `{recovery_codes: [...]}`. `POST /auth/mfa/disable` `{password, code}` → 409
  `mfa_required_by_facility` when the Facility requires it for this user.
- `POST /auth/reauthenticate` `{password, code?}` — code required when MFA enabled; sets
  `authenticated_at` and `mfa_verified_at`.
- `POST /users/{id}/mfa/reset` (facility_admin, not self) → clears MFA, revokes sessions,
  audited `user.mfa_reset`.

Approval `POST /reports/{id}/approve` body adds `alerts_acknowledged: bool = false`,
`mfa_code: str | null`:
- If the Encounter has unresolved Safety Alerts → `alerts_acknowledged` must be true, else 422
  `alerts_not_acknowledged` (details list the alerts).
- If the approver has MFA enabled → needs `mfa_verified_at` within `APPROVAL_MFA_MINUTES` (10)
  or a valid `mfa_code` in the body, else 403 `mfa_step_up_required`.
- `ClinicalReview` stores `content_sha256` = SHA-256 of
  `json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)` of the
  approved version, plus `alerts_acknowledged`, `mfa_verified`.
- Posts a system message to the visit thread: "Report version N approved by <name>." (reject /
  follow-up likewise, without the reason text if it might contain patient detail — use "Reason
  recorded in the review.").
- PDF footer adds "Approval fingerprint: <first 16 hex of content_sha256>".
- `GET /reports/{id}/verify?fingerprint=<hex>` (staff) → `{match, version_no, approved_at,
  approver_name}`.
- `GET /encounters/{id}/review` adds `approval_history: [{decision, clinician_name, at, reason,
  version_no, content_sha256, mfa_verified, alerts_acknowledged}]`, `unresolved_alerts_count`,
  and each original answer carries `input_mode`.

## 6. Background AI, hosted provider, quality suite

- `services/ai_jobs.py`: `enqueue_ai_draft(db, encounter)` (one open job per encounter),
  worker thread (claims with `FOR UPDATE SKIP LOCKED`, retries with backoff up to
  `max_attempts`, re-queues stale `running` jobs after 10 min, writes heartbeat `ai_worker`
  every poll), `run_pending(session_factory, settings, limit)` for tests/CLI.
  `drafts.on_intake_submitted` keeps creating the Basic Draft + report v1 synchronously; then,
  when `AI_WORKER_ENABLED` it **enqueues** the AI job, otherwise runs AI inline (v1 behaviour,
  used by tests). Retry endpoint enqueues likewise.
- Hosted provider `anthropic` (`providers/ai_anthropic.py`, official SDK, `AI_API_KEY`,
  `AI_MODEL`, optional `AI_BASE_URL`), only when `clinics.ai_enabled`. Same de-identified payload
  and strict validation as v1. Structured JSON output.
- AI quality suite (FR-33): ≥30 synthetic cases (English + Hindi) with expected checks (no facts
  absent from answers, medicines/allergies verbatim, missing stays missing, contradictions
  surfaced, invalid JSON rejected, prompt injection ignored). Runner stores `AIQualityRun`.
  `GET /ai-quality/runs`, `POST /ai-quality/runs` (facility_admin, technical_admin; runs against
  the configured provider), CLI `uv run python -m scripts.ai_quality_suite`.
  `POST /facility/ai` enabling a **hosted** provider requires the latest run for that
  provider+model to have passed → else 409 `quality_suite_required`.
- `PATCH /facility` handles `voice_enabled`, `voice_retain_audio` (422 `retention_unavailable`
  when `VOICE_AUDIO_DIR` is empty), `mfa_required`; `FacilityOut` fills the new fields.

## 7. Deployment (on-premise)

Containers for API and web (static build behind Caddy with TLS — phones need HTTPS for the
microphone), PostgreSQL with scheduled `pg_dump` backups + restore script + restore drill doc,
optional self-hosted speech-to-text server, health checks. See `docs/deployment.md`.

## 8. Security keys and passkeys (WebAuthn) — second factor (added 2026-11-18)

Phishing-resistant second factor next to TOTP (research: NIST SP 800-63B-4). Library: `webauthn`
(py_webauthn 3.x). Foundation in place: table `webauthn_credentials` (user_id, credential_id
base64url unique, public_key, sign_count, transports, aaguid, name, created_at, last_used_at),
session columns `webauthn_challenge|webauthn_purpose|webauthn_expires_at` (migration 0006),
settings `WEBAUTHN_RP_ID`, `WEBAUTHN_ORIGINS`, `WEBAUTHN_RP_NAME` (empty → derived from
`PUBLIC_BASE_URL`, else `localhost` / `http://localhost:5173`).

Rules: a user "has two-step sign-in" when TOTP is enabled **or** at least one key is registered
(`mfa.is_enabled`); either method satisfies pending sign-in, step-up before approval
(`mfa_verified_at`) and the Facility requirement. Challenges are random 32 bytes, single use,
expire after 5 minutes, bound to the session and purpose. User verification "preferred";
attestation "none"; resident keys "preferred" (passkeys allowed). Sign-count regressions are
refused (cloned key) except when both counts are 0. Failures count towards the existing
lockout (per device) like wrong codes; audit `auth.webauthn_registered|removed|verified|failed`
with credential name/id only. Admin "Reset two-step sign-in" also removes all keys.

Endpoints (`/api/v1`, cookie session, CSRF header):
- `POST /auth/webauthn/register/options {password}` (signed-in, not pending) →
  `PublicKeyCredentialCreationOptions` JSON (as `webauthn.options_to_json`), excludeCredentials =
  user's keys.
- `POST /auth/webauthn/register/verify {credential, name}` → `{id, name, created_at}`; max 5 keys
  per user (409 `too_many_keys`).
- `GET /auth/webauthn/credentials` → `{items: [{id, name, created_at, last_used_at}]}`.
- `POST /auth/webauthn/credentials/{id}/remove {password}` → 204; refused (409
  `mfa_required_by_facility`) if it would leave a user who is required to have two-step sign-in
  with no method left.
- `POST /auth/webauthn/authenticate/options` (pending session, or signed-in for step-up) →
  `PublicKeyCredentialRequestOptions` JSON with allowCredentials = user's keys (404
  `no_keys` if none).
- `POST /auth/webauthn/authenticate/verify {credential}` → me payload; clears `mfa_pending`,
  sets `mfa_verified_at` (+ `authenticated_at` for step-up as `/auth/reauthenticate` does).
- `/auth/me` `mfa` adds `methods: ["totp"?, "webauthn"?]`.
- Allowed for pending sessions: `/auth/webauthn/authenticate/*`; for enrolment-required users:
  `/auth/webauthn/*`.

As built (2026-11-18): error codes `webauthn_challenge_expired` (400; missing/used/expired/wrong-purpose challenge), `webauthn_invalid` (400; any refused credential incl. sign-count regression), `wrong_password` (400), `too_many_keys` (409), `key_already_registered` (409), `no_keys` (404), `webauthn_not_configured` (503), `mfa_required_by_facility` (409); `register/verify` also returns `me`; adding a key or an authenticator app when two-step sign-in is already on needs a second-step check within `APPROVAL_MFA_MINUTES` (403 `mfa_step_up_required`); `/auth/reauthenticate` asks for a code only when TOTP is on.

Frontend: login second step offers "Use security key or passkey" when `methods` contains
`webauthn` (calls `navigator.credentials.get` with options decoded from base64url); My security
page lists keys, adds one (password → `navigator.credentials.create` → name), removes one;
approval step-up offers the key as an alternative to the 6-digit code. Never store
challenges/credentials in browser storage. WebAuthn needs a secure context (HTTPS or localhost).
