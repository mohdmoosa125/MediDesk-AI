# MediDesk AI: Frontend Audit

Audit date: 2026-11-25. Read-only, verified against `frontend/src`.

Role keys:
- **FA** facility_admin, **RS** registration_staff, **CL** clinician, **TA** technical_admin;
- **CA** clinician_approver, **AR** alert_responder (permissions).

## 1. Routes (`app/App.tsx`)

`RequireAuth` is a UX guard only ("the API enforces every permission"). The server checks are in `API_AUDIT.md`.

| Path | Component | Allowed roles (UI guard) | Lazy |
|---|---|---|---|
| `/kiosk` | intake/KioskPage | public | no |
| `/i/:code` | intake/PhoneIntakePage | public | no |
| `/login`, `/change-password` | auth | public / signed-in | no |
| `/` | dashboard/DashboardPage | FA, RS, CL | yes |
| `/patients`, `/patients/:id` | patients | FA, RS, CL (edit FA/RS) | yes |
| `/queue`, `/encounters/:id` | encounters | FA, RS, CL | yes |
| `/encounters/:id/assist` | intake/StaffIntakePage | RS, CL | yes |
| `/review`, `/review/:id` | review | CL | yes |
| `/alerts` | alerts | FA, RS, CL. In-page: view requires FA, CL or AR; act requires CL or AR | yes |
| `/messages` | messages | FA, RS, CL | yes |
| `/account/security` | auth/SecurityPage | any signed-in user | yes |
| `/admin/users`, `/admin/facility` | admin | FA | yes |
| `/admin/questionnaires`, `/admin/safety-rules`, `/admin/test-catalogue` | admin | FA, CL (approve requires CA) | yes |
| `/audit`, `/status` | audit, status | FA, TA | yes |

The guard checks, in this order:
1. A pending MFA step sends the user to `/login`.
2. A forced password change sends the user to `/change-password`.
3. Required MFA enrolment sends the user to `/account/security`.
4. An Alert Station session is held on `/alerts`.
5. A wrong role sees an inline "no access" message.

## 2. Navigation per role (`components/AppShell.tsx`)

| Item | FA | RS | CL | TA |
|---|---|---|---|---|
| Dashboard, Patients, OPD Queue, Messages, Alerts | Y | Y | Y | N |
| Review | N | N | Y | N |
| Users, Facility | Y | N | N | N |
| Questionnaires, Safety rules, Test catalogue | Y | N | Y | N |
| Audit log, System status | Y | N | N | Y |
| My security | Y | Y | Y | Y |

## 3. Patient screens

**Kiosk (`/kiosk`)**
1. Start: code and year of birth. The name is shown only after the server confirms. "Ask staff for help" appears on every screen. Demo mode adds "Try a demo visit".
2. Language choice.
3. Consent. Declining ends the session.
4. Optional voice consent.
5. Questions:
   - One question per screen.
   - After the main complaint, AI follow-ups appear (when the interview is switched on) in chat bubbles, read aloud by browser TTS (`hi-IN`/`en-IN`).
   - Repeat, Mute and Speak/Type controls.
   - The kiosk waits at most 10 s for the next question; after 2 save failures it falls back to the fixed questions.
6. Safety instruction screens appear when a rule fires.
7. Review, with "Change" on each answer and confirmation of critical answers.
8. Submit, which returns a sheet token.
9. Done: the sheet prints silently through a hidden iframe (needs Chrome `--kiosk-printing`). The 15 s reset waits until printing settles.

Other kiosk behaviour:
- **Idle timeout:** 90 s by default, with a 20 s warning.
- **Voice:** tap-to-talk, 30 s clips, confirm before saving; the mic is hidden after 3 failures.

**Phone (`/i/:code`)**
- Chat view by default.
- No AI interview and no sheet.
- 10-minute idle limit, with a warning 2 minutes before and an "I am still here" button.

**Staff-assisted (`/encounters/:id/assist`)**
- Staff choose who is answering: patient or guardian.
- A read-back confirmation is required before submit.
- No AI interview.

**Browser storage:** none. A grep found no `localStorage`, `sessionStorage` or IndexedDB use. Tokens and answers live in React state only.

**Languages:**
- Patient UI strings exist only in English and Hindi (`strings.ts`).
- Facility settings allow choosing mr, bn, ta, te, gu and kn, but patients then see English UI, and TTS falls back to `en-IN`.

## 4. Reception screens

| Need | Exists | Where / endpoint |
|---|---|---|
| Patient search | yes | `/patients`, `POST /patients/search`. The search term is sent in the body, never the URL. |
| Registration with duplicate warning | yes | `RegisterPatientForm`, `POST /patients` (409 `possible_duplicate`) |
| Edit patient | yes | `EditPatientForm`, `PATCH /patients/{id}` |
| Create visit (department, optional clinician, optional manual token) | yes | `NewVisitForm`, `POST /encounters` |
| OPD queue with filters (date, department, status) and 15 s refresh | yes | `QueuePage` |
| Intake code, QR, printed token slip (no patient name) | yes | `IntakePanel`, `IntakeSlip` (`window.print`) |
| New intake code | yes | `POST /encounters/{id}/intake-code` |
| Print / reprint patient sheet | yes | `POST /encounters/{id}/sheet/reprint` |
| Visit actions | yes, 3 only | manual intake, return to waiting, cancel (reason required) |
| Manual safety alert | yes | `RaiseAlertForm` |

## 5. Clinician screens

- **Review queue:** `/review`.
- **Review page**, original answers beside the report:
  - voice badge and "Kiosk follow-up" labels;
  - corrections shown struck through;
  - provenance quotes;
  - missing and contradictory lists;
  - AI "Suggested tests (AI, for the doctor)" as **read-only** text.
- **Editing:** a new version with Clinician note and Clinician assessment (both free text, with dictation).
- **Approve dialog:**
  - focus-trapped;
  - shows medicines and allergies;
  - three required ticks;
  - MFA step-up by code, key or re-authentication.

  Reject and request staff follow-up are also offered.
- **Approved PDF:** "Open PDF" and "Download PDF" links only.
- **Care-team chat:** polls for new messages.

## 6. Admin screens

| Page | Features |
|---|---|
| Facility | Profile and languages, hosted AI plus DPA, AI quality run, voice, kiosk interview (switch plus can-run warning), MFA requirement, departments |
| Users | Create, roles and permissions, reset password, reset MFA, unlock |
| Questionnaires | Versions, approve (CA), publish |
| Safety rules | Create, approve (CA), retire |
| Test catalogue | Add, approve (CA), retire |
| Audit | Filter, page, CSV export (FA) |
| System status | AI, STT, alert delivery, kiosk interview |
| My security | TOTP, recovery codes, passkeys |

## 7. Requested workflow features

| Feature | Result | Evidence |
|---|---|---|
| Appointment booking / calendar / reschedule | **NOT FOUND** | The queue only filters by visit date. |
| Arrival / sent-to-kiosk / checked-in / departed controls | **NOT FOUND** | The 9 statuses (`encounters/api.ts:6-16`) include none of these. |
| Examination findings | **NOT FOUND** | Free-text Clinician note only. |
| Diagnosis entry | **NOT FOUND** (by design) | Free-text Clinician assessment only. |
| Prescription writing / printing | **NOT FOUND** | — |
| Doctor approving suggested tests electronically | **NOT FOUND** | Suggestions are read-only (`ReportView.tsx:323-332`); the boxes exist on paper only. |
| Follow-up plan | **NOT FOUND** | "Request staff follow-up" means re-contacting about the intake. |
| Close visit | **NOT FOUND** | `reviewed` is set by approval. |
| HOD / department dashboard | **NOT FOUND** | `DashboardPage` shows Facility-wide counts for today. |
| Kiosk / printer health screen | **NOT FOUND** | The status page has no kiosk or printer card. |
| Regional languages | **PARTIAL** | Selectable in settings, but there are no UI strings for them. |

## 8. Findings

| ID | Sev | Finding | Evidence |
|---|---|---|---|
| F-1 | **High** (bug) | A Technical Admin lands on a "no access" page after sign-in. `landingPath` returns `/`, which allows only FA, RS and CL; the brand link goes there too. | `LoginPage.tsx:13-18`, `App.tsx` |
| F-2 | **High** (scope) | No UI covers anything after approval: test decisions, examination, diagnosis, prescription and closing the visit. | §7 |
| F-3 | Note (not a defect) | The audit agent flagged that every clinician sees "Approve". This matches the design: any Clinician may approve an Intake Report, and Clinician Approver is for questionnaires, rules and tests (PRD glossary, `reports.py:66`). | `ReviewActions.tsx:304` |
| F-4 | Medium | No kiosk or printer health screen. A failed silent print is visible only on the kiosk. | `PrintSheet.tsx`, `StatusPage.tsx` |
| F-5 | Medium | Regional languages can be enabled, but the patient UI falls back to English and TTS to `en-IN`. | `strings.ts:398`, `tts.ts` |
| F-6 | Medium | The visit model is walk-in only, with no arrival or departure steps. | `StatusActions.tsx` |
| F-7 | Medium | Silent printing relies on Chrome `--kiosk-printing`. Elsewhere a print dialog opens on an unattended kiosk; the code has a 15 s fallback. | `printPdf.ts` |
| F-8 | Medium | All UI gating is client-side; it is safe only if the API enforces every rule, which `API_AUDIT.md` confirms. Wrong-role tests against the server should exist for every guarded page. | `RequireAuth.tsx` |
| F-9 | Low | The queue has no free-text search or clinician filter in the UI. | `QueueFilters.tsx` |
| F-10 | Low | The dashboard has no department, performance or waiting-time view. | `DashboardPage.tsx` |
| F-11 | Low | Alerts and chat use polling (10–15 s), not push. | `AppShell.tsx`, `CareTeamChat.tsx:123` |
| F-12 | Low | The 90 s kiosk idle timeout may be short for elderly patients. | `IntakeFlow.tsx:249` |
| F-13 | Low | Registration Staff without AR see an "Alerts" nav item that they cannot view. | `AppShell.tsx`, `AlertsPage.tsx:39` |
| F-14 | Low | No in-app viewer or print button for the approved PDF. | `ReviewPage.tsx:482-485` |
| F-15 | Info (positive) | No patient data is kept in browser storage. Accessibility basics are present: skip link, focus on `h1`, `lang="hi"`, focus-trapped dialog, large tap targets. | — |
