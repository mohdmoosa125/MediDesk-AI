# MediDesk AI: Database Audit

Audit date: 2026-11-25. Read-only, verified against the code. Nothing was run and nothing was modified.

Scope:
- `backend/app/models/*.py`: 12 files, 33 mapped classes.
- `backend/alembic/versions/0001..0010`.
- `services/encounter_status.py`.

Paths are relative to `backend/`.

## 1. Migration chain

The chain runs 0001 to 0010 with a single head and no branches. Each `down_revision` points to the previous revision.

| Rev | Adds |
|---|---|
| 0001 | `clinics` |
| 0002 | Core OPD schema: users, sessions, departments, counters, patients, encounters, status events, questionnaires, privacy notices, intake sessions, answers, consents, drafts, ai_runs, reports, report_versions, clinical_reviews, safety rules, safety alerts and audit_events. Also adds extra `clinics` columns and append-only triggers on `audit_events` (about lines 927–950). |
| 0003 | `voice_transcripts`, `encounter_messages`, `encounter_message_reads`, `jobs`, `ai_quality_runs` and `heartbeats`. Also adds MFA columns, consent `scope`, answer `input_mode`/`voice_transcript_id` and review `content_sha256`/`alerts_acknowledged`/`mfa_verified`. Adds the two report-version foreign keys that 0002 left out (lines 297–315). |
| 0004 | `clinical_reviews.content_checked`, `consent_records.retain_audio`, `user_sessions.last_poll_at` |
| 0005 | Index `audit_events(action, created_at)` |
| 0006 | `webauthn_credentials` and the WebAuthn challenge columns on `user_sessions` |
| 0007 | 4 performance indexes |
| 0008 | `interview_turns`, `interview_answers`, the clinic interview switch and cap, `intake_sessions.interview_*`, `ai_runs.purpose` |
| 0009 | `test_catalogue_entries`, `printed_sheets`, `clinics.test_suggestion_cap` |
| 0010 | `safety_alerts.trigger_interview_answer_id` |

Irregularities:
- 0002 never created the report-version foreign keys; 0003 repaired this.
- 0002 is one large migration of about 950 lines and cannot be partly reverted.
- `alembic check` was not run in this audit. It passed when 0010 was created on 2026-11-19, according to `CLAUDE.md`.

## 2. Tables (33 mapped)

Legend:
- **A:** append-only or immutable by design.
- **M:** mutable.
- **Clin:** clinically significant.

| Table | Purpose | Key columns, foreign keys and constraints | A/M | Clin |
|---|---|---|---|---|
| `clinics` | Facility (tenant) | name, timezone, languages, AI/voice/MFA switches, `kiosk_interview_enabled`, `interview_followup_cap` (CHECK 1–15), `test_suggestion_cap` (CHECK 0–10) | M | no |
| `users` | Staff | `clinic_id`; `username` **globally unique** (`user.py:28`); `roles`, `permissions` and `department_ids` stored as JSONB lists, with no FK or CHECK; MFA fields | M | no |
| `user_sessions` | Server-side sessions | `token_hash` unique, `alert_station`, `mfa_pending`, WebAuthn challenge | M | no |
| `webauthn_credentials` | Security keys | `credential_id` unique | M | no |
| `departments` | OPD specialty | UNIQUE(clinic_id, name); `code` is the token prefix and is **not unique**; `questionnaire_id`; `is_active` | M | no |
| `counters` | Patient-number and daily-token sequences | `scope` PK | M | no |
| `patients` | Patient master | UNIQUE(clinic_id, patient_number); UNIQUE(clinic_id, uhid); birth_year CHECK; sex CHECK; mobile index **non-unique** | M (no history) | identity |
| `encounters` | One OPD visit | patient, department and clinic FKs; `visit_date`; `token_number`; `status` CHECK (9 values); `assigned_clinician_id`; `row_version`; UNIQUE(department_id, visit_date, token_number) | M | yes |
| `encounter_status_events` | Status change log | from/to, actor | A (by convention) | yes |
| `questionnaires` / `questionnaire_versions` | Questionnaire and its versions | version status draft/approved/published/retired; `definition` JSONB | versions immutable by convention | yes |
| `privacy_notices` | Versioned notice | UNIQUE(clinic_id, version_no) | A by convention | consent |
| `intake_sessions` | One intake attempt per channel | partial UNIQUE: one live session per encounter; `code` unique; `device_token_hash` unique | M | yes |
| `consent_records` | Consent decisions | `scope` intake/voice; accepted/declined/withdrawn | A | yes |
| `intake_answers` | Original Answers | partial UNIQUE: one current answer per (encounter, question); corrections insert a new row and set `superseded_by_id`; `voided_*` columns | A (supersede model) | **yes** |
| `interview_turns` / `interview_answers` | Kiosk AI follow-up question and answer | UNIQUE(session, seq); one current answer per turn | A | yes |
| `voice_transcripts` | Speech-to-text transcripts | text nulled on discard; optional encrypted audio | M | yes (PHI) |
| `intake_drafts` | AI or Basic draft | `kind`, JSONB `content` | A | yes |
| `ai_runs` | AI attempt metadata (no text) | outcome, latency, purpose | A | no |
| `intake_reports` | Report header | UNIQUE(encounter_id); status CHECK; current and approved version pointers | M | **yes** |
| `report_versions` | Immutable content snapshots | UNIQUE(report_id, version_no); content includes `clinician_note` and `clinician_assessment` | A (by convention) | **yes** |
| `clinical_reviews` | Approve/reject/follow-up decisions | `content_sha256`, `identity_confirmed`, `content_checked`, `alerts_acknowledged`, `mfa_verified` | A | **yes** |
| `safety_rules` | Deterministic rules | status placeholder/approved/retired; versioned | versioned | **yes** |
| `safety_alerts` | Alerts | partial UNIQUE: one unresolved alert per (encounter, rule); state machine | M | **yes** |
| `audit_events` | Audit log | **DB triggers refuse UPDATE/DELETE/TRUNCATE** | **A (DB-enforced)** | yes |
| `encounter_messages` / `encounter_message_reads` | Care-team chat | immutable messages; read pointers | A / M | PHI |
| `jobs` | AI draft queue | one open job per (kind, encounter) | M | no |
| `ai_quality_runs` | Quality runs | **no `clinic_id`** | A | no |
| `heartbeats` | Worker health | component PK | M | no |
| `test_catalogue_entries` | Tests the AI may suggest | placeholder/approved/retired; partial UNIQUE active code per clinic | M | yes |
| `printed_sheets` | Printed Patient Sheets and kiosk sheet tokens | `report_version_id`, `content_sha256`, `printed_by_kind` kiosk/staff, `sheet_token_hash` unique | M | yes |

Only `audit_events` is protected from change at the database level. Every other append-only claim (report_versions, intake_answers, consent_records, status events, messages) rests on application code.

## 3. Identity model

```
clinics (Facility)
  ├─ users (clinic_id; roles/permissions/department_ids as JSONB)
  ├─ departments
  ├─ patients ── one row per person per Facility
  └─ encounters (patient_id, department_id) ── one row per visit
        ├─ intake_sessions → intake_answers / interview_turns / consent_records / voice_transcripts
        ├─ intake_reports (1:1) → report_versions → clinical_reviews
        └─ safety_alerts, encounter_messages, printed_sheets, jobs, ai_runs, drafts
```

**One Patient ID across visits and departments: yes, within a Facility.**
- `patient_number` is unique per clinic.
- Each visit is an `Encounter` that points to the patient.
- There is no cross-Facility identity and no merge tool (by design).

**Duplicate prevention is a warning, not a constraint.**
- The API returns 409 `possible_duplicate` on an exact normalised name plus birth year, or on the same mobile number.
- Staff can override it with `confirm_not_duplicate`, which is audited.
- There is no fuzzy or phonetic matching, so Hindi/English spelling variants are missed.
- Mobile is not unique.

**Same-day duplicate visits are not prevented.** Nothing stops two open encounters for one patient in one department on one day. The only unique key is (department, date, token).

**HOD linkage: none.** `users.department_ids` lists only the departments a user works in.

## 4. Entity existence check (requested OPD workflow)

| Entity | Exists? | Evidence |
|---|---|---|
| Appointments / scheduling slots | **NO** | No model. Encounters are walk-in only, created for "today" (`api/routes/encounters.py:77-110`). |
| Doctor diagnosis records (structured) | **NO** | Only free-text `clinician_note` and `clinician_assessment` inside `report_versions.content` (`schemas/draft.py:131-132`). |
| Prescriptions / medication orders | **NO** | No model, route or schema. |
| Test / investigation orders | **NO (suggestions only)** | `test_catalogue_entries` lists tests the AI may suggest on paper. "Suggested tests are not orders." |
| Examination findings | **NO** | Free-text clinician note only. |
| Follow-up plans | **NO** | `request_staff_follow_up` means staff re-contact about incomplete intake, not a clinical follow-up plan. |
| Encounter closure / departure | **NO** | `reviewed` is the end of the path (`encounter_status.py:38`). |
| HOD role / department head | **NO** | `ROLES` has 4 values (`constants.py:8`); the only permissions are `clinician_approver` and `alert_responder`. |
| Kiosk device registry | **NO** | Kiosks are anonymous; there is only a per-session `device_token_hash`. |
| Printer registry | **NO** | `printed_sheets` records prints, not devices. |
| Amendment of signed records | **PARTIAL** | Report content is versioned and an approval pins version and SHA-256. An approved report changes only through the answer-change path (`needs_rereview`). There is no clinician "amend after approval" flow. Patient demographics have no history: PATCH overwrites the row and the audit keeps field names only. |

## 5. Encounter status

There are 9 values, enforced by a CHECK constraint:

`waiting_for_intake`, `intake_in_progress`, `needs_staff_assistance`, `manual_intake`, `intake_submitted`, `awaiting_review`, `review_in_progress`, `reviewed`, `cancelled`.

Allowed transitions (`services/encounter_status.py:21-40`); any other change raises 409:

| From | To |
|---|---|
| (none) | waiting_for_intake |
| waiting_for_intake | intake_in_progress, needs_staff_assistance, manual_intake, cancelled |
| intake_in_progress | intake_submitted, needs_staff_assistance, manual_intake, waiting_for_intake, cancelled |
| needs_staff_assistance | intake_in_progress, manual_intake, waiting_for_intake, cancelled |
| manual_intake | waiting_for_intake, cancelled |
| intake_submitted | awaiting_review, cancelled |
| awaiting_review | review_in_progress, needs_staff_assistance, cancelled |
| review_in_progress | reviewed, awaiting_review, needs_staff_assistance, cancelled |
| reviewed | awaiting_review (re-review only) |
| cancelled | — (terminal) |

- Staff may set only `cancelled`, `manual_intake`, `needs_staff_assistance` and `waiting_for_intake` directly. Only approval sets `reviewed`.
- Each change writes a status event and an audit event, and uses an optimistic `row_version`.
- **Gap:** a `manual_intake` (paper) visit has no path to review.
- **Gap:** there are no states for arrival, waiting for doctor, in consultation, completed or departed.

## 6. Retention, PII, Aadhaar

- **Plaintext PII:**
  - `patients.full_name`, `birth_year`, `sex`, `mobile`, `uhid`.
  - Free-text PHI in answers, interview turns, transcripts, messages and report content.
  - There is no column encryption.
  - Search results show only the last 4 digits of the mobile number; `GET /patients/{id}` returns it in full.
- **Aadhaar is not stored** in any column. It is redacted only from AI payloads (`ai_service.py:375`, `interview_service.py:431`). If a patient types it into a free-text answer, it is stored unredacted.
- **Retention:** clinical data is never purged. Cleanup covers only:
  - ended sessions after 30 days;
  - unclaimed sheet tokens;
  - stale voice transcripts;
  - retained audio after 72 h.

  There is no per-Facility retention setting and no DPDP erasure workflow. A consent withdrawal is recorded but nothing is purged.

## 7. Findings

| # | Sev | Finding |
|---|---|---|
| D1 | High (scope fit) | There is no model for appointments, diagnosis, prescription, investigation orders, examination, follow-up plan, visit closure, HOD or kiosk/printer registries. The schema supports intake and review, not a full OPD workflow. |
| D2 | High (scope fit) | The visit lifecycle ends at `reviewed`, with no arrival, consultation, completed or departed states. |
| D3 | Medium | Immutability of clinical tables other than `audit_events` is enforced by application code only. The runtime login still holds UPDATE/DELETE on them. |
| D4 | Medium | `users.username` is unique across all Facilities, which is a tenant-isolation and username-enumeration issue. |
| D5 | Medium | Identity matching is weak: mobile is not unique, the warning can be overridden, names must match exactly, and there is no merge tool. |
| D6 | Medium | Several open encounters for the same patient, department and day are possible. |
| D7 | Medium | Patient demographics have no change history. |
| D8 | Medium | PII and PHI are stored in plaintext columns; protection relies on disk and host controls. |
| D9 | Medium | No retention or erasure implementation exists. |
| D10 | Low | Free-text answers can contain unredacted ID numbers. |
| D11 | Low | Roles, permissions and department_ids are unconstrained JSONB lists. |
| D12 | Low | `departments.code` is not unique per Facility. |
| D13 | Low | `ai_quality_runs` has no `clinic_id`. |
| D14 | Low | 0002 left the report-version foreign keys absent until 0003. |
| D15 | Info (positive) | `audit_events` is append-only at database level. Partial unique indexes protect one live session, one current answer, one open alert and one open job. Every clinical table carries `clinic_id`. |
