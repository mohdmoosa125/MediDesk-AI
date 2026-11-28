---
title: 'Facility test catalogue with four-eyes approval'
type: 'feature'
created: '2026-11-18'
status: 'done'
baseline_commit: 'NO_VCS'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/SPEC.md'
  - '{project-root}/CLAUDE.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The AI may only suggest tests from a list the hospital's doctors approved (SPEC CAP-6, CAP-8). No such list exists.

**Approach:**
- A per-Facility test catalogue built on the safety-rule pattern: anyone allowed adds an entry as **placeholder**, a **Clinician Approver who is not the creator** approves it, and approved entries can be retired.
- Only approved entries are offered to the AI (story 4).
- An admin page lists, adds, approves and retires entries.
- The demo gets a sample list marked "Sample — not clinically validated".

## Boundaries & Constraints

**Always:**
- Use the model `TestCatalogueEntry` and the migration created by the lead (table `test_catalogue_entries`):
  - columns: `id, clinic_id, code, name_en, name_hi, status (placeholder|approved|retired), is_sample, created_by_id, approved_by_id, approved_at, retired_at, created_at`;
  - one active (placeholder or approved) entry per `(clinic_id, code)`.

  **Do not write migrations or edit `app/models/__init__.py`.** If the model needs a change, report it.
- Permissions: create, approve and retire need a Facility Admin or a Clinician. **Approve** needs the `clinician_approver` permission and a person other than the creator (409 `same_person_not_allowed`). Not a placeholder → 409 `invalid_status`. Rows of another Facility → 404.
- `code` is lower-case `[a-z0-9_]{2,40}`. `name_en` is 2–80 characters, `name_hi` optional (≤ 80). Validation errors → 422.
- Audit `test_catalogue.create|approve|retire` with ids and code only.
- Service helper `approved_tests(db, clinic_id) -> list[{code, name_en, name_hi}]`, ordered by name, for story 4.
- Demo seed: 12 sample entries (`cbc`, `blood_sugar_random`, `hba1c`, `urine_routine`, `lft`, `kft`, `lipid_profile`, `tsh`, `ecg`, `chest_xray`, `malaria_test`, `dengue_ns1`), created by `admin.demo`, approved by `lead.demo`, `is_sample=true`, with Hindi names. Also add an idempotent step that inserts them into an existing demo Facility when missing.
- UI labels: "Placeholder — not clinically validated" for placeholders, "Sample — not clinically validated" when `is_sample`.

**Never:**
- Hard-delete entries.
- Let the AI or patients see placeholder or retired entries.
- Touch interview, report or PDF code.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Create | admin POST `/test-catalogue {code,name_en,name_hi?}` | 201, placeholder | duplicate active code → 409 `duplicate_code` |
| Approve | another clinician approver POSTs `/test-catalogue/{id}/approve` | approved | same person → 409; not a placeholder → 409; reception → 403 |
| Retire | POST `/test-catalogue/{id}/retire` | retired, hidden from `approved_tests` | already retired → 409 |
| List | GET `/test-catalogue?status=` | Facility's own entries | other Facility's id → 404 |
| Demo | seed / existing demo | 12 approved sample entries | re-run adds no duplicates |

</frozen-after-approval>

## Code Map

- `backend/app/api/routes/safety.py` (`create_rule` :152, `approve_rule` :205-245, `_owned_rule` :124, `retire_rule` :247) -- copy this pattern into the new `backend/app/api/routes/test_catalogue.py`. You may add its router include in `backend/app/main.py` (you are the only story editing it in this wave).
- `backend/app/api/deps.py:195` `require_roles` -- `Approver = require_roles(CLINICIAN, permission=CLINICIAN_APPROVER)`.
- New `backend/app/services/test_catalogue.py` -- validation + `approved_tests`.
- `backend/app/services/sample_content.py` (`PLACEHOLDER_SAFETY_RULES` :253) -- add `SAMPLE_TEST_CATALOGUE`; `backend/scripts/seed_demo.py` `main()` :169-182 -- seed it. Add an idempotent `scripts/seed_demo_tests.py` (or a function) for the existing demo DB.
- Frontend: `frontend/src/features/admin/api.ts` (`safetyRulesApi` :270) -- add `testCatalogueApi`; new `TestCataloguePage.tsx` modelled on `SafetyRulesPage.tsx`, with tests. You may add the route in `frontend/src/app/App.tsx` and an admin nav entry in `frontend/src/components/AppShell.tsx` (you are the only story editing them in this wave).
- Tests: new `backend/tests/test_test_catalogue.py`. Use your own test DB `medidesk_test_catalogue` via `TEST_DATABASE_URL`. Create it with `docker exec medidesk-db-1 psql -U medidesk -d medidesk -c "CREATE DATABASE medidesk_test_catalogue"` and drop it at the end.

## Tasks & Acceptance

**Execution:**
- [ ] Service + routes + audit.
- [ ] Sample list + seed + idempotent demo top-up.
- [ ] Admin page + api wrapper + tests.
- [ ] Backend tests for every matrix row.

**Acceptance Criteria:**
- Given an approved and a placeholder entry, when `approved_tests` is called, then only the approved entry is returned.

## Verification

**Commands:**
- `cd backend; $env:TEST_DATABASE_URL=<own db>; uv run pytest tests/test_test_catalogue.py` -- expected: pass.
- `uv run ruff check .; uv run ruff format --check .` -- expected: clean.
- `cd frontend; npx vitest run src/features/admin; npm run typecheck; npm run lint` -- expected: clean.

## Implementation Notes

- Built by the story-3 agent:
  - `services/test_catalogue.py`, `routes/test_catalogue.py` (registered in `main.py`);
  - `SAMPLE_TEST_CATALOGUE`, `scripts/seed_demo_tests.py` + the `seed_demo` top-up;
  - `TestCataloguePage.tsx` (+ route `/admin/test-catalogue`, nav entry);
  - 29 backend + 9 frontend tests; frontend full suite 338 passed.
- The lead ran the top-up on the dev demo: 12 entries added.

## Review Triage Log

| # | Finding (source) | Verdict | Evidence / route |
|---|---|---|---|
| 1 | `top_up_demo` None hidden as "added 0"; closed demo not checked; no test (verification, blind, edge) | medium | `seed_demo.py` `or 0`; lookup by name only. patch |
| 2 | `created_by_id` NULL skips the four-eyes check (edge) | medium | The comparison `None == current.id` is false. patch: refuse approval when the creator is unknown |
| 3 | NUL / control characters → DataError 500 (edge) | low | Trivial validation. patch |
| 4 | Empty `?status=` returns everything (edge) | low | Trivial. patch |
| 5 | Every IntegrityError becomes `duplicate_code`; race path untested (verification, blind) | low | patch: map only `uq_test_catalogue_active_code`; add the monkeypatch race test |
| 6 | Stale buttons after 409/404 (edge) | low | Trivial refresh. patch |
| 7 | Model and migration not in diff (blind) | false | Lead-created migration 0009 + `models/kiosk_sheet.py`, tested up/down/check |
| 8 | AI not tied to the catalogue (blind) | false | Story 4 scope |
| 9 | Docs and safety records not updated (blind) | medium | defer to story 6 (already logged) |
| 10 | Retire without reason / one person (blind) | low | Same as the existing safety-rule retire. rejected (parity) |
| 11 | Approval without re-auth or MFA (blind) | low | Same as safety-rule and questionnaire approval. rejected (parity) |
| 12 | No paging (blind, edge) | low | The catalogue is small; safety-rule lists are the same. rejected |
| 13 | Seed approvals without audit (blind) | low | Same as the existing `seed_demo` content (synthetic demo only). rejected |
| 14 | No edit/supersede flow (blind) | low | Retire + re-add works. rejected |
| 15 | Hindi name checks; sample Hindi needs fluent review label (blind) | low | Covered by the global note that all Hindi needs fluent review. rejected |
| 16 | Frontend test names, role duplication, duplicated labels, BMP length (blind, edge) | low | No named user harm. rejected |
