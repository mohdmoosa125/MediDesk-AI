# MediDesk AI: API Audit

Audit date: 2026-11-25. Read-only, verified against the code.

Scope: `backend/app/api/routes/*.py` (18 routers), `api/deps.py` and `main.py`. All paths below sit under `/api/v1`.

**Total: 108 endpoints.** There are no DELETE endpoints.

## 1. Authentication types

| Type | Mechanism |
|---|---|
| Staff session | Server-side cookie session (`deps.py:73-111`) with idle timeout, MFA gates and forced enrolment (`deps.py:135-157`). Alert Station sessions are limited to alert paths (`deps.py:114-125`). |
| `X-Intake-Token` | Device token bound to one intake session |
| `X-Sheet-Token` | Single-use kiosk print token, plus a failure limiter |
| Public | `/auth/login`, `/intake/start`, `/health`, `/health/ready` |
| Demo-only | `/demo/*`: returns 404 unless `demo_mode` and `demo_quick_access` are on and the environment is not production (`demo.py:36-37`) |

Facility scope always comes from the session, enforced by `clinic_id` filters, `get_owned()` (404 for rows of another Facility) or per-route lock helpers.

## 2. Roles, permissions and helpers

- **Roles:** `facility_admin`, `registration_staff`, `clinician`, `technical_admin`.
- **Permissions:** `clinician_approver`, `alert_responder`.
- **Helpers:**
  - `require_roles(*roles, permission=None)`.
  - `require_permission` is defined but unused.
  - `get_owned` and `not_found`.
  - The alert-specific helpers in `safety.py`.

| Alias | Rule | Where |
|---|---|---|
| Admin | facility_admin | facility, users, privacy_notices, questionnaires, safety |
| Registrar | admin or reception | encounters, patients |
| Viewer | admin, reception or clinician | encounters, patients, dashboard |
| Approver | clinician **and** `clinician_approver` | questionnaires, safety rules, test catalogue |
| Clinician | clinician | reports, voice |
| PdfReader | clinician, reception or admin | reports |
| Auditor / QualityAdmin / StatusViewer | admin or technical_admin | audit, ai_quality, health |
| Member | admin, reception or clinician | messages |
| IntakeStaff | reception or clinician (not admin) | intake |
| AlertViewer | admin or clinician, or `alert_responder` | safety |
| AlertResponder | clinician or `alert_responder` | safety |

`technical_admin` can only:
- read the audit log (auth.* and system.* events only);
- view and start AI quality runs;
- view system status.

It has **no patient access**.

## 3. Endpoints by area

### Auth
`POST /auth/login` (public, rate-limited).

Own session only:
- `POST /auth/logout`, `GET /auth/me`, `POST /auth/change-password`, `POST /auth/reauthenticate`;
- `POST /auth/mfa/verify|setup|enable|disable`;
- `POST /auth/webauthn/register/options|verify`;
- `GET /auth/webauthn/credentials`, `POST /auth/webauthn/credentials/{key_id}/remove`;
- `POST /auth/webauthn/authenticate/options|verify`.

### Users (facility_admin)
- `GET /users`, `POST /users`, `PATCH /users/{id}`.
- `POST /users/{id}/reset-password|mfa/reset|unlock`.
- `GET /users/clinicians` (any staff).

### Facility and departments
- `GET /facility` and `GET /departments`: any staff.
- `PATCH /facility`, `POST /facility/ai`, `POST /departments`, `PATCH /departments/{id}`: admin.

### Patients
- `POST /patients/search` and `GET /patients/{id}` (audited `patient.view`): admin, reception, clinician.
- `POST /patients` and `PATCH /patients/{id}`: admin, reception.

### Encounters and dashboard
- `POST /encounters` and `POST /encounters/{id}/intake-code`: admin, reception.
- `GET /encounters`, `GET /encounters/{id}`, `POST /encounters/{id}/status`, `PATCH /encounters/{id}` (assign clinician): admin, reception, clinician.
- The status endpoint can only set `cancelled`, `manual_intake`, `needs_staff_assistance` or `waiting_for_intake`.
- `GET /dashboard/today`: admin, reception, clinician (one-day counts).

### Intake, patient side (X-Intake-Token unless stated)
- `POST /intake/start`: public; code plus birth-year check, IP limiter.
- `POST /intake/staff-start`: reception or clinician.
- `GET /intake/session`.
- `POST /intake/language`, `/intake/consent`.
- `PUT /intake/answers/{question_id}`.
- `GET /intake/interview/next`, `POST /intake/interview/turns/{turn_id}/answer`.
- `POST /intake/help`, `/intake/confirm`, `/intake/submit`, `/intake/end`.
- `POST /intake/sheet`: X-Sheet-Token.

### Intake, staff corrections (reception or clinician)
`POST /encounters/{eid}/answers/{aid}/correct` and `/void`.

### Voice
- Patient (X-Intake-Token): `POST /intake/voice-consent`, `POST /intake/voice/{question_id}`, `POST /intake/voice-transcripts/{id}/discard`.
- Staff: `POST /encounters/{id}/voice` (clinician dictation); `POST /voice-transcripts/{id}/discard` (owner only).

### Messages (admin, reception, clinician)
- `GET` and `POST /encounters/{id}/messages`.
- `POST /encounters/{id}/messages/read`.
- `GET /messages/unread`, `GET /messages/threads`.

### Questionnaires and privacy notices
- `GET /questionnaires` and `GET /questionnaire-versions/{id}`: admin, clinician.
- `POST /questionnaires`, `POST /questionnaires/{id}/versions` and `POST /questionnaire-versions/{id}/publish`: admin.
- `POST /questionnaire-versions/{id}/approve`: Approver, four-eyes.
- `GET /privacy-notices` and `POST /privacy-notices` (`legal_review_confirmed` required): admin.
- `GET /privacy-notices/current`: any staff.

### Reports and PDF
Clinician:
- `GET /reviews` (filtered by the user's `department_ids`);
- `GET /encounters/{id}/review`;
- `POST /reports/{id}/versions`, `POST /reports/{id}/use-draft`;
- `POST /encounters/{id}/drafts/retry`;
- `POST /reports/{id}/approve` (identity confirmed, content check, alert acknowledgement, re-authentication, MFA step-up);
- `POST /reports/{id}/reject`, `POST /reports/{id}/follow-up`.

Clinician, reception or admin:
- `GET /reports/{id}/verify`;
- `POST /encounters/{id}/sheet/reprint`;
- `GET /reports/{id}/pdf` (approved reports only).

### Safety rules and alerts
- `GET /safety-rules`: admin, clinician.
- `POST /safety-rules` and `POST /safety-rules/{id}/retire`: admin.
- `POST /safety-rules/{id}/approve`: Approver, four-eyes.
- `GET /alerts`: AlertViewer.
- `GET /alerts/summary`: any staff (counts only).
- `POST /alerts/{id}/acknowledge|attend|resolve`: AlertResponder.
- `POST /encounters/{id}/alerts` (manual alert): admin, reception, clinician.

### Test catalogue
- `GET /test-catalogue`, `GET /test-catalogue/{id}`, `POST /test-catalogue` and `POST /test-catalogue/{id}/retire`: admin or clinician.
- `POST /test-catalogue/{id}/approve`: Approver.

### Audit, AI quality, health, demo
- `GET /audit-events` and `/export` (CSV, formula-injection safe): admin (all events) or technical_admin (auth and system events only).
- `GET` and `POST /ai-quality/runs`: admin or technical_admin.
- `GET /health` and `/health/ready`: public.
- `GET /health/status`: admin or technical_admin.
- `GET /demo/accounts`, `POST /demo/sign-in` (no password) and `POST /demo/kiosk-visit`: demo-only, unauthenticated.

## 4. Permission and scoping review

Every non-public endpoint has a role or session dependency, and every row is Facility-checked. **No endpoint was found without authentication, and no cross-Facility leak was found.**

| # | Sev | Finding |
|---|---|---|
| R1 | Medium | **Report approval is role-based only.** Any clinician can approve any report in the Facility, whatever the department or assignment. The review queue is filtered by `department_ids`, but opening, editing, approving and rejecting by id are not. `assigned_clinician_id` is never enforced. |
| R2 | Medium | **No department-level scoping.** Reception, admins and clinicians see all patients, encounters, messages and dashboard counts across the Facility. There is no HOD concept. |
| R3 | Medium | Every viewing role can use `POST /encounters/{id}/status` and `PATCH /encounters/{id}`, so a clinician can cancel any visit. |
| R4 | Medium | `/demo/*` is unauthenticated, and `demo_mode` defaults to **True** (`core/config.py:90`). A non-production install holding real data, with a Facility named like the demo clinic, would be exposed. |
| R5 | Low | `/facility`, `/departments`, `/users/clinicians`, `/privacy-notices/current` and `/alerts/summary` are readable by any staff, including technical_admin. `/facility` exposes the AI DPA reference. |
| R6 | Low | `GET /encounters/{id}/review` **changes state** (awaiting_review → review_in_progress, plus an audit event) on a GET, which the CSRF header rule does not cover. |
| R7 | Low | `staff-start`, `correct` and `void` exclude facility_admin. This is by design but not documented. |
| R8 | Low | CORS `allow_headers` omits `X-Sheet-Token` (only matters cross-origin); `allow_methods` lists DELETE although there are no DELETE routes. |
| R9 | Low | Login looks up a globally unique username (see D4). |
| R10 | Low | AI quality runs are server-wide, not Facility-scoped. |
| R11 | Info (positive) | Scope is never taken from the client. Other-Facility rows return 404. State changes lock their rows. Four-eyes approval applies to questionnaires, rules and the catalogue. Approval needs re-authentication, a content check, alert acknowledgement and step-up. Alert Station sessions are path-limited. |

## 5. Requested workflow capabilities with no endpoint

| Capability | Exists? | Closest existing feature |
|---|---|---|
| Appointment create / reschedule / cancel | **NO** | Walk-in `POST /encounters` (today only); cancel through the status endpoint |
| Mark arrival / sent to kiosk / checked in | **NO** | Visit starts at `waiting_for_intake`; kiosk start is `POST /intake/start` |
| Departed / closed | **NO** | — |
| Diagnosis entry | **NO** | Free-text `clinician_assessment` in report versions |
| Prescription create / sign / print | **NO** | — |
| Test order create / approve | **NO** | Test **catalogue** for AI suggestions on paper |
| Examination findings | **NO** | Free-text `clinician_note` |
| Follow-up plan | **NO** | `/reports/{id}/follow-up` means a staff follow-up on intake |
| Encounter close | **NO** | `reviewed` is set by approval only |
| HOD dashboard / department reports | **NO** | `GET /dashboard/today` (one-day counts) |
| Kiosk / printer health | **NO** | `/health/status` covers database, AI, STT, worker and alert delivery |
| Patient delete / merge | **NO** (by design) | — |

## 6. Severity summary

- **High:** none for security or scoping. High for scope fit: about 12 OPD workflow capabilities have no endpoint (section 5).
- **Medium:** R1–R4.
- **Low:** R5–R10.
