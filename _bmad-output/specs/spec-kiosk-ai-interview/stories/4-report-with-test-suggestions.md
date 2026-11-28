---
title: 'Report from the conversation with catalogue-only test suggestions'
type: 'feature'
created: '2026-11-18'
status: 'done'
baseline_commit: 'NO_VCS'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/SPEC.md'
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/interview-guardrails.md'
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/stories/1-guardrailed-ai-interviewer-backend.md'
  - '{project-root}/CLAUDE.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The draft report ignores the AI follow-up conversation and cannot carry test suggestions (SPEC CAP-5, CAP-6).

**Approach:**
- Feed the confirmed follow-up turns (story 1: `interview_turns` and current `interview_answers`) into the existing draft pipeline as extra question/answer items, so every statement keeps provenance.
- Add a validated `suggested_tests[]` to the draft content, chosen by the AI only from the Facility's approved catalogue (story 3: `test_catalogue.approved_tests`).
- The Basic Draft includes the turns but never suggests tests.

## Boundaries & Constraints

**Always:**
- Payload items for turns:
  - `questions` gets `{question_id:"turn:<turn_id>", type:"long_text", text:<generated question>, field:"history_of_present_illness", required:false, critical:false}`;
  - `answers` gets `{answer_id:<interview answer id>, question_id:"turn:<turn_id>", answer_state, value (redacted), language}`.

  Existing provenance and verbatim checks then apply unchanged.
- Add a draft field `history_of_present_illness` (statements) to the backend `DraftFields` schema and the frontend `DraftFields` type, and render it on the review page.
- Payload adds `test_catalogue:[{code,name}]` (approved only, may be empty) and `suggestion_cap` (`clinics.test_suggestion_cap`, default 6).
- Content adds `suggested_tests:[{code, name, reason, source_answer_ids:[...]}]`. Validation **drops** (does not fail the whole draft for) any suggestion that:
  - has an unknown code;
  - is a duplicate;
  - has a reason over 20 words;
  - cites no known answered source;
  - contains a banned term in its reason.

  It truncates to the cap and records `suggestions_dropped` as a count only.
- Bump `PROMPT_VERSION` to `intake-draft-v3`. Update the Anthropic system prompt and JSON schema: suggest only from the given catalogue, as considerations for the doctor; no condition names, no "rule out", no urgency.
- Mock provider: deterministic keyword → catalogue-code mapping (e.g. fever/bukhar/बुखार → cbc, malaria_test, dengue_ns1; sugar/thirst → blood_sugar_random, hba1c; urine burning → urine_routine). Only codes present in the payload catalogue are used.
- Quality suite: add at least 6 cases:
  - suggestion only from the catalogue;
  - a non-catalogue test is dropped;
  - "rule out X" in a reason;
  - a diagnosis word in a reason;
  - Hindi follow-ups kept verbatim;
  - empty catalogue → no suggestions.
- Existing drafts without the new keys keep working (default `[]`).

**Never:**
- Change interview generation (story 1), the catalogue (story 3) or the PDF (story 5).
- Write migrations. The lead adds `clinics.test_suggestion_cap`; if it is missing, report it.
- Show suggestions to the patient on screen.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Turns in draft | 3 answered turns | the HPI field has statements citing the turn answer ids | — |
| Changed turn answer | superseded answer | only the current answer is in the payload | — |
| Suggestions | fever complaint, catalogue has cbc/malaria_test | `suggested_tests` contains only those codes, with reasons and sources | — |
| Bad suggestion | unknown code / banned reason / over cap | dropped, the rest kept | draft still valid |
| No catalogue | no approved entries | `suggested_tests: []` | — |
| Basic draft | AI off or failed | HPI from turns, no suggestions | — |
| Old content | version without the new keys | review page and PDF unaffected | — |

</frozen-after-approval>

## Code Map

- `backend/app/services/ai_service.py` -- `build_payload` :284, `payload_from_answers` :314 (add turns, catalogue, cap), `validate_output` :424 (add the suggestion filter; turn question ids must pass provenance).
- `backend/app/schemas/draft.py` -- `DraftFields` :49, `DraftContent` :87 (+`history_of_present_illness`, `suggested_tests`, `SuggestedTest`).
- `backend/app/providers/ai_base.py` -- `PROMPT_VERSION` :26, `TASK_INSTRUCTIONS` :32, `organise` :258 / `_statements_for` (map turns → HPI).
- `backend/app/providers/ai_mock.py`, `ai_anthropic.py` (`SYSTEM_PROMPT` :65, `draft_json_schema` :152).
- `backend/app/services/drafts.py` `build_basic_content` :59.
- `backend/app/services/ai_quality_cases.py` (`QualityCase` :23; add optional `expect_tests` / `forbid_tests` / `catalogue`), `ai_quality.py` `evaluate_case`.
- Frontend: `frontend/src/features/review/types.ts` (`DraftFields` :22, `DraftContent` :24), `ReportView.tsx` :148-199 -- render HPI and a read-only "Suggested tests (AI, for the doctor)" list.
- Tests: extend `tests/test_ai_*.py`, `test_drafts*.py`, plus a new `tests/test_report_interview.py`. Use your own test DB `medidesk_test_report` (create and drop it as in CLAUDE.md §2).

## Tasks & Acceptance

**Execution:**
- [x] Payload + schema + validator + prompt version.
- [x] Mock + Anthropic prompt/schema + Basic draft.
- [x] Quality cases.
- [x] Review page rendering + types + tests.
- [x] Tests for every matrix row.

**Acceptance Criteria:**
- Given the mock suite, when `scripts.ai_quality_suite --provider mock` runs, then all cases pass (old + new).

## Verification

**Commands:**
- `cd backend; uv run pytest` (own DB) -- expected: all pass.
- `uv run ruff check .; uv run ruff format --check .`.
- `cd frontend; npx vitest run src/features/review; npm run typecheck; npm run lint`.

## Implementation Notes

- `clinics.test_suggestion_cap` already existed (migration 0009); no migration written.
- Payload: `ai_service.interview_turn_items` + `payload_from_answers(turns=, catalogue=, suggestion_cap=)`; a chosen follow-up option is sent as `{"text": <option>}` so it is quoted verbatim like typed text. Only turns with a current answer are included (open/skipped turns left out).
- Validation: `ai_service.filter_suggestions` drops (never fails) suggestions: not an object / wrong shape, unknown code, duplicate, reason > 20 words, empty source list or **any** cited id that is not an answered payload answer, banned term (draft list + `SUGGESTION_BANNED_TERMS`: rule-out/confirm/possible/condition names, EN + HI); then truncates to the cap. Stored name is always the catalogue name. `suggestions_dropped` (count) is stored in the content; an AI-supplied value is ignored.
- Agent decisions: `report_service.create_version` accepts interview answer ids as statement sources (otherwise clinician edits of HPI would be 422); clinician edits keep `suggested_tests`/`suggestions_dropped` from the base version (read-only); the review payload lists follow-up answers (`question_id "turn:<id>"`, `follow_up: true`); HPI hidden on the review page when empty; quality suite: 7 provider cases + 10 suggestion-gate cases (64 total).
- Not touched: PDF (`report_pdf` does not print HPI or suggestions — story 5), CLAUDE.md (story 6).

## Review Triage Log (pass 1)

| # | Finding (source) | Verdict | Route |
|---|---|---|---|
| 1 | Suggestion made from a negated symptom ("no fever") (blind, edge) | high | patch |
| 2 | Reason not grounded in the cited answer (blind) | medium | patch: the reason must contain a fragment of a cited answer |
| 3 | Banned-term gaps (ruling out, viral, flu, Hinglish/Hindi variants) (blind, edge) | medium | patch |
| 4 | Question text included in the quote exemption → banned-term bypass (edge) | medium | patch |
| 5 | Approved PDF omits HPI; suggested tests on the approved PDF undecided (verification, blind, edge) | medium | patch: add the HPI section; decision: suggested tests are not printed on the approved report (kiosk sheet only, story 5) |
| 6 | `latest_answer_change` / `changed_question_ids` ignore InterviewAnswer (verification, edge) | medium | patch |
| 7 | Edit known-set includes superseded interview answers (edge) | medium | patch |
| 8 | Basic/old reports show the AI-labelled suggestions panel; HPI editor on non-kiosk reports (blind, edge) | low | patch |
| 9 | `suggestions_dropped` > 1000 fails the draft; unbounded catalogue (edge) | low | patch (clamp / cap) |
| 10 | Quality checks: `_hpi_check` keyed by quote; gate drop count not asserted; vacuous injection case (edge, blind) | low | patch |
| 11 | Missing tests: Facility isolation of the catalogue, cap 0, Hindi reason accepted, ReviewPage empty-HPI validation (blind, verification) | low | patch |
| 12 | `labels.ts` formatting slip (all) | low | patch |
| 13 | Answered turn with no text/choice lost (edge) | false | Story-1 validation only accepts `{text}` / `{choice}` |
| 14 | Old-session turns feed the payload (blind) | low | They are real patient answers. rejected |
| 15 | Drop reasons not observable (blind) | low | rejected |
| 16 | Clinician dismiss action for suggestions (blind) | low | Owner chose a paper-only doctor workflow. rejected |
| 17 | Test helper self-reference, local import, duplicated TURN_PREFIX (blind) | low | rejected |
| 18 | Docs and safety records (blind) | medium | defer to story 6 (logged) |
