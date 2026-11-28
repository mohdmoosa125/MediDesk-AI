---
title: 'Kiosk interview housekeeping: bounded AI threads, run-ability feedback, sheet-token purge'
type: 'chore'
created: '2026-11-19'
status: 'done'
baseline_commit: 'NO_VCS'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/SPEC.md'
  - '{project-root}/_bmad-output/implementation-artifacts/deferred-work.md'
  - '{project-root}/CLAUDE.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Three items deferred from stories 1 and 5 (`deferred-work.md`):
- Timed-out provider calls abandon a running thread on every timeout, one new executor per call.
- An admin can switch `kiosk_interview_enabled` on while the interviewer cannot run. The kiosk then silently uses the fixed questions.
- Unused kiosk sheet-token rows in `printed_sheets` are never purged.

**Approach:**
1. **Bounded AI threads.**
   - Replace the per-call executors in `ai_service._call_with_timeout` and `interview_service._call_with_timeout` with one shared, bounded, module-level executor. Suggested size: 8 workers.
   - The executor is created lazily and is thread-safe.
   - When it is saturated (all workers busy with abandoned calls), the call fails fast like a timeout, so the existing fallbacks (Basic Draft / fixed questions) apply. It never queues without bound.
   - Pass the timeout through to the SDK where the provider supports it, so abandoned calls end soon.
2. **Run-ability feedback.**
   - Add a server function that says whether the kiosk interviewer can run for a Facility and, if not, why. Possible reasons: provider disabled, no passing quality run for `kiosk-interview-v1`, region not allowed, AI not enabled for the Facility. Reuse the same checks the interview runtime uses; do not duplicate the logic.
   - Expose it:
     - on `GET /facility` as `kiosk_interview_status: {enabled, can_run, reason_code, message}`;
     - as a check in `GET /health/status`.
   - The facility settings card shows a warning when the switch is on and `can_run` is false, e.g. "The kiosk will use the fixed questions only: …".
   - Mock provider in demo mode → `can_run` true.
3. **Sheet-token purge.**
   - Existing housekeeping (worker loop / `scripts.voice_cleanup`) deletes `printed_sheets` rows that are kiosk-issued, never claimed (`token_used_at IS NULL`), and expired for more than 24 h.
   - Claimed/printed rows are records and are never deleted.
   - Log the count only.

## Boundaries & Constraints

**Always:**
- Keep API compatibility (new fields only).
- Server-side permission on `GET /facility` as today.
- No patient data in logs or audit.
- Own test DB `medidesk_test_house`.

**Never:**
- Write migrations or edit `app/models/*`, `alembic/*`, `main.py`, `conftest.py`, `src/lib`, `src/components`, `App.tsx` or `AppShell`.
- Touch `app/services/safety_rules.py`, `questionnaire_engine.py`, `api/routes/intake.py`, `api/routes/safety.py`, `patient_sheet.py` or `features/intake/*` (story 8 owns them).
- Change `interview_service.py` outside `_call_with_timeout` and its executor.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected | Error handling |
|---|---|---|---|
| Provider hangs | call exceeds timeout | fallback as today; worker count stays bounded | pool saturated → immediate timeout path |
| Many timeouts | > pool size abandoned | new calls fail fast, no new threads | — |
| Switch on, gate missing | hosted provider, no passing run | `can_run=false`, `reason_code=quality_gate`, card warning, status check degraded-info | — |
| Switch off | — | `enabled=false`, no warning | — |
| Demo mock | `AI_PROVIDER=mock` | `can_run=true` | — |
| Purge | unclaimed token expired 25 h ago | row deleted | claimed rows kept; unexpired kept |

</frozen-after-approval>

## Code Map

- `backend/app/services/ai_service.py:901` `_call_with_timeout`; `backend/app/services/interview_service.py:555` `_call_with_timeout` and its eligibility / quality-gate checks.
- `backend/app/api/routes/facility.py` (`GET /facility`), `backend/app/services/system_status.py`, schemas for the facility response.
- Housekeeping: `services/session_cleanup.py`, `voice_service.expire_idle_sessions`, the worker loop in `services/ai_jobs.py`, `scripts/voice_cleanup.py`.
- Frontend: `frontend/src/features/admin/FacilityPage.tsx` and its kiosk-interview card or setting; `features/admin/api.ts`; system status page under `features/`.
- Tests: `backend/tests/test_interview_housekeeping.py` (new), plus frontend tests for the warning.

## Verification

- `cd backend; uv run pytest tests/test_interview_housekeeping.py` and the affected existing test files (ai_service, interview, system status, facility, cleanup); `uv run ruff check .; uv run ruff format --check .`.
- `cd frontend; npx vitest run <changed tests>; npm run typecheck; npm run lint`.

## Implementation Notes

- Bounded threads: `ai_service.run_bounded` runs both `ai_service._call_with_timeout` and `interview_service._call_with_timeout` on one lazily created 8-worker pool, guarded by a non-blocking semaphore (released when a call really ends). Saturated pool -> `AIProviderTimeout` immediately (fallbacks apply). The SDK timeout was already passed through (`ai_anthropic` request `timeout`), so abandoned calls end by themselves.
- Run-ability: new `services/interview_status.py` (`kiosk_interview_status`) reuses `interview_service.resolve_provider`. Exposed as `kiosk_interview_status` on `GET /facility` (also PATCH responses) and as `kiosk_interview` (with `check: ok|attention`, informational, never degrades `overall`) in `GET /health/status`. New `KioskInterviewCard` on the facility page (the switch had no UI before, so the card carries it plus the warning); a "Kiosk interview" section on the status page.
- Purge: `session_cleanup.purge_unused_sheet_tokens` (kiosk-issued, `token_used_at` NULL, no printed_at/report version, expired > 24 h), called from `voice_service.run_housekeeping` (worker loop and `scripts.voice_cleanup`, count in `HousekeepingResult.sheet_tokens_purged`); logs the count only.
- Deviation: `test_system_status.py` exact-key assertion extended with `kiosk_interview`; `api/routes/health.py` response model extended (additive).

## Review Triage Log (pass 1)

| # | Finding | Decision | Resolution |
|---|---|---|---|
| 1 | Semaphore looked up globally at release time | patch | `run_bounded` binds the semaphore locally and releases that object |
| 2 | Change in interview_service / intake outside this story | false | Story 8's permitted change, not this story's |
| 3 | quality_gate message misleading | patch | Neutral wording (drafting and/or interview prompt, provider and model) |
| 4 | Status checks log the gate warning on every request | patch | `quiet` option on `get_provider` / `resolve_provider`, used only by `kiosk_interview_status` |
| 5 | `_unavailable` check always ok | patch | `attention` when the switch is on |
| 6 | Weak pool tests | patch | Thread-name counting, pool really used, lazy pool under concurrency, both paths on shared pool, hosted status test |
| 7 | Purge query has no index | defer | Added to deferred-work.md |
| 8 | Saturated pool counted as interview failure | patch | Brief wait for a slot, then `AIProviderBusy`; fallback without incrementing the failure counter; drafting unchanged |
| 9 | Purge keep-row tests incomplete | patch | Claimed-but-unprinted and null-expiry rows kept |
| 10 | Hosted status without quality run untested | patch | Test added (reason quality_gate, check attention, no warning logged) |
| 11 | Release/acquire safety untested | patch | Test swaps the global semaphore mid-call |
| 12 | Rejected | rejected | Already worked before |
