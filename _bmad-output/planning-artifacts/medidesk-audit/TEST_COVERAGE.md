# MediDesk AI: Test Coverage Audit

**Date:** 2026-11-25, branch `master`. Nothing was modified. The dev database was not touched; backend tests use `medidesk_test`.

## 1. Results (run 2026-11-25)

| Check | Result | Duration |
|---|---|---|
| Backend `uv run pytest` | **1139 passed**, 0 failed | 471 s |
| Backend `ruff check` / `ruff format --check` | clean / 159 files formatted | — |
| Frontend `npx vitest run` (idle machine) | **428 / 428 passed**, 41 files | 16.9 s |
| Frontend `typecheck` / `lint` | clean / clean | — |
| Frontend `build` | OK, main bundle 380.73 kB (116.32 kB gzip) | — |

**Flaky under CPU load.** Two runs made while pytest was running failed with 6 and 8 failures. Most were `Test timed out in 5000ms`. The affected files:
- `SafetyRulesPage.test.tsx`;
- `IntakeFlow.test.tsx`;
- `KioskPrint.test.tsx`;
- `ReviewPage.test.tsx`.

The same tests passed 428/428 on an idle machine. Recommendation: raise `testTimeout`, or do not run the frontend tests concurrently with the backend tests.

## 2. Backend inventory (`backend/tests/`)

Counts are of `def test_` (791 in total); parametrisation expands them to 1139 at run time.

| Area | File | Tests |
|---|---|---|
| Auth / sessions | test_auth.py | 22 |
| MFA | test_mfa.py | 29 |
| WebAuthn (software authenticator) | test_webauthn.py | 21 |
| Users | test_users.py | 15 |
| Facility | test_facility.py | 13 |
| Patients | test_patients.py | 14 |
| Encounters / queue | test_encounters.py | 15 |
| Dashboard | test_dashboard.py | 5 |
| Intake | test_intake.py | 49 |
| Voice (staff / patient) | test_voice.py, test_voice_intake.py | 16 + 54 |
| STT benchmark tool | test_stt_benchmark.py | 41 |
| Kiosk interview | test_interview.py | 51 |
| Interview housekeeping | test_interview_housekeeping.py | 19 |
| Free-text danger rules | test_free_text_rules.py | 51 |
| Test catalogue | test_test_catalogue.py | 28 |
| Patient sheet | test_patient_sheet.py | 29 |
| Report from interview | test_report_interview.py | 46 |
| Questionnaire engine / questionnaires | test_questionnaire_engine.py, test_questionnaires.py | 20 + 13 |
| Safety rules / alerts | test_safety.py | 22 |
| Drafts / AI jobs / AI mock / validation / quality / Anthropic adapters | test_drafts, test_ai_jobs, test_ai_mock, test_ai_validation, test_ai_quality, test_ai_anthropic | 15 / 21 / 7 / 21 / 20 / 21 |
| Reports / PDF | test_reports.py, test_report_pdf.py | 33 + 12 |
| Messages | test_messages.py | 16 |
| Audit | test_audit_events.py | 7 |
| Health / status | test_health.py, test_system_status.py | 6 + 16 |
| Demo quick access | test_demo_access.py | 7 |
| Config / errors / migrations / ops scripts / session cleanup / setup | test_config, test_errors, test_migrations, test_ops_scripts, test_session_cleanup, test_setup_facility | 5 / 3 / 1 / 2 / 2 / 3 |
| **Deployment** (compose, Caddyfile, `db-roles.sh`, backup scripts) | — | **0** |

## 3. Frontend inventory (41 files, 428 tests)

| Feature | Files (tests) |
|---|---|
| auth | LoginPage 13, RequireAuth 6, SecurityPage 15, webauthn 7, DemoAccess 2 |
| admin | FacilityPage 13, QuestionnairesPage 6, SafetyRulesPage 8, TestCataloguePage 11, UsersPage 10 |
| alerts / audit / dashboard | AlertsPage 10, AuditPage 5, DashboardPage 3 |
| encounters / patients | EncounterPage 17, QueuePage 5, PatientProfilePage 6, PatientsPage 9 |
| intake | IntakeFlow 17, IntakeInterview 32, IntakeVoiceChat 20, KioskPage 11, KioskPrint 4, PrintSheet 9, PhoneIntakePage 3, StaffIntakePage 3, Accessibility 11, rules 10 |
| interview / voice | FollowUpTurn 7, tts 7, VoiceInput 12, useRecorder 11 |
| messages / review / status | CareTeamChat 10, MessagesPage 4, ReviewPage 28, ReviewKioskInterview 11, ReviewQueuePage 3, StatusPage 7 + 4 |
| cross-cutting | accessibility 5, apiBackground 3, focusOnNavigate 4 |

## 4. Real versus mocked

| Dependency | In tests | Real? |
|---|---|---|
| PostgreSQL, audit trigger, migrations | Real test database | Real |
| AI provider (draft and interview) | `mock`; hosted adapters through an httpx MockTransport | **Never called a real API**; no hosted quality run for `kiosk-interview-v1` or `intake-draft-v3` |
| Speech-to-text | `mock`; fake OpenAI-compatible server | **No real engine** |
| TTS | stubbed `speechSynthesis` in jsdom | No real or Hindi voice |
| Microphone | stubs; the out-of-repo Chromium fake device | — |
| Printing | spy on the hidden iframe's `print` | **No real printer and no `--kiosk-printing`** |
| PDF | Real ReportLab + HarfBuzz | Windows font path only; the Linux FreeSans output was checked visually once |
| WebAuthn | Software FIDO2 authenticator; Chromium virtual authenticator (out of repo, 8/8) | No physical key |
| Browser rendering | jsdom | — |
| Deployment scripts | none | Manual drills on throwaway stacks |

## 5. Live and browser scripts

These are **not in the repo**. They lived in a session scratchpad:
- `e2e_v2.py`, plus the v1 workflow script;
- `ui_smoke_v2.py`;
- passkey and route-focus checks;
- interview live check (11/11);
- demo browser check (5/5);
- go-live rehearsal (33).

There is no CI (`.github/` is absent) and no Playwright suite in the repo.

## 6. Gaps

| # | Gap | Severity |
|---|---|---|
| 1 | No end-to-end or browser tests in the repo and no CI; the live scripts are lost when the scratchpad is cleaned | High |
| 2 | Deployment layer has no automated tests | High |
| 3 | Real hosted AI never called; hosted quality runs outstanding | High (pilot blocker) |
| 4 | Real speech-to-text never run | High (pilot blocker) |
| 5 | Printer, `--kiosk-printing`, Hindi voice and touch kiosk untested | High (pilot blocker for the sheet) |
| 6 | Frontend 5 s timeout makes tests flaky under load | Medium |
| 7 | Thin backend areas: migrations 1, session cleanup 2, ops scripts 2, setup 3, errors 3, dashboard 5, config 5; PDF 12 | Medium |
| 8 | Thin frontend areas: DemoAccess 2, PhoneIntakePage 3, StaffIntakePage 3, ReviewQueuePage 3, DashboardPage 3; no fluent Hindi review | Medium |
| 9 | No screen-reader testing | Medium |
| 10 | Kiosk and operator PowerShell scripts untested | Medium |
| 11 | Load test was run once with mock AI | Low |
| 12 | Real client IPs for rate limiters tested in unit form only | Low |
| 13 | The 33 clinical-safety scenarios are only partly automated | Medium |
