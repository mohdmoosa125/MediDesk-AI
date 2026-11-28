---
title: 'Printed patient sheet and kiosk auto-print'
type: 'feature'
created: '2026-11-18'
status: 'done'
baseline_commit: 'NO_VCS'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/SPEC.md'
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/printed-sheet.md'
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/stories/4-report-with-test-suggestions.md'
  - '{project-root}/CLAUDE.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The patient must leave the kiosk with a printed sheet for the doctor. Today only approved reports can be printed, by staff (SPEC CAP-7).

**Approach:**
- On submit in a kiosk interview session, the server issues a short-lived **sheet token**.
- The kiosk exchanges it for the patient-sheet PDF and prints it silently (Chrome kiosk printing).
- The sheet is built from the report's current version per `printed-sheet.md`. It waits up to `sheet_ai_wait_seconds` (default 25) for the AI draft, then uses whatever version exists (Basic).
- Each print is recorded. Staff can reprint the same version from the visit page.

## Boundaries & Constraints

**Always:**
- Use the lead's model `PrintedSheet` (`printed_sheets`: `id, clinic_id, encounter_id, report_version_id, content_sha256, printed_at, printed_by_kind kiosk|staff, printed_by_user_id, is_reprint, sheet_token_hash, token_expires_at, token_used_at`). **Do not write migrations or edit `app/models/__init__.py`.**
- `POST /intake/submit` response adds `sheet_token` **only** when the session is kiosk and the interview is enabled.
  - The token is random, only its hash is stored, it is valid for 10 minutes and works once.
  - `POST /intake/sheet` with header `X-Sheet-Token` → `application/pdf`.
  - A used, expired or unknown token → 410 `sheet_unavailable`.
- `POST /encounters/{id}/sheet/reprint` (reception, clinician, admin) → the PDF of the **last printed version**, marked "Reprint", audited. With nothing printed yet → 409 `nothing_printed`.
- PDF: new `build_patient_sheet_pdf(...)` in `report_pdf.py`, reusing `resolve_fonts`, `draw_line`, Paragraph shaping and the numbered canvas.
  - Every page carries the footer text from `printed-sheet.md` **verbatim**, plus the sheet id and the 16-hex fingerprint of `content_sha256` of the printed content.
  - Sections in the order of `printed-sheet.md`.
  - Suggested-test rows have two ≥ 10 mm boxes ("Needed" / "Not needed"), followed by "Doctor's notes" and "Doctor's name / signature / date" lines.
  - The words "approved", "verified" and "signed" never appear in system text.
  - Session-language headings (EN/HI).
- Audit `sheet.printed` / `sheet.reprinted` with ids, fingerprint and kind only. `Cache-Control: no-store`.
- Kiosk frontend: on submit with a `sheet_token`, the Done step shows "Printing your report…", fetches the PDF as a blob, prints it from a hidden iframe (`contentWindow.print()`), then shows "Please take your printed sheet to the doctor".
  - If the fetch or print fails: "Please ask the reception desk to print your sheet".
  - The blob URL is revoked and nothing is stored; the existing auto-reset still happens.
- Staff: a **Reprint sheet** button on the visit page intake panel when a sheet was printed.

**Never:**
- Change the approved-report PDF or its route.
- Print without the labels.
- Expose the sheet without a valid token or a staff session.
- Put tokens in URLs.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Kiosk submit | kiosk + interview enabled | response has `sheet_token` | other channels: no token |
| Fetch sheet | valid token | PDF with labels, `printed_sheets` row, audit | second use → 410 |
| AI slow | AI job unfinished | waits ≤ 25 s, then the Basic version | — |
| Suggestions | content has `suggested_tests` | rows with Needed / Not needed boxes | none → "No test suggestions" |
| Hindi | session `hi` | Hindi headings, shaped text | — |
| Reprint | staff, printed before | same version, "Reprint", audit | nothing printed → 409; other Facility → 404 |
| Print fails | iframe error / fetch error | "ask reception" message, reset continues | — |

</frozen-after-approval>

## Code Map

- `backend/app/services/report_pdf.py` -- `build_report_pdf` :213 (pattern), `draw_line` :142, `resolve_fonts`, `_canvas_class`, `FOOTER_TEXT` :34. Add `build_patient_sheet_pdf`; do not change the existing function.
- `backend/app/services/report_service.py` -- `content_sha256` :86, `fingerprint` :115.
- `backend/app/api/routes/intake.py` -- `submit` :548 (add `sheet_token`), new `POST /intake/sheet`. `backend/app/api/routes/reports.py` `report_pdf` :98 (pattern for the response, permissions `PdfReader` :26) -- add the reprint route here or in `encounters.py`.
- New `backend/app/services/patient_sheet.py` -- token issue/verify, AI wait (poll the report's current version / AI job state), record and audit.
- Frontend: `frontend/src/features/intake/DoneStep.tsx` (`children` slot), `KioskPage.tsx:69`, `intakeApi.ts` (blob fetch via `api` raw response), new `features/intake/PrintSheet.tsx`; `features/encounters/IntakePanel.tsx:139` (existing slip print) -- add the Reprint button.
- Tests: `backend/tests/test_patient_sheet.py` (PDF text via the existing `_page_text` approach in `tests/test_report_pdf.py`), frontend tests for `PrintSheet` and the Reprint button. Own test DB `medidesk_test_sheet`.

## Tasks & Acceptance

**Execution:**
- [ ] Sheet token + endpoints + audit + wait logic.
- [ ] `build_patient_sheet_pdf` per `printed-sheet.md`.
- [ ] Kiosk print UI + staff Reprint button.
- [ ] Tests for every matrix row; PDF text contains the footer verbatim and no forbidden words.

**Acceptance Criteria:**
- Given a kiosk interview submission, when the sheet is fetched, then the PDF contains the patient's complaint, the suggested tests with both box labels, and the footer on every page.

## Verification

**Commands:**
- `cd backend; uv run pytest` (own DB); `uv run ruff check .; uv run ruff format --check .`.
- `cd frontend; npm test; npm run typecheck; npm run lint`.

## Review Triage Log (pass 1)

| # | Finding (source) | Verdict | Route |
|---|---|---|---|
| 1 | Kiosk resets (15 s) before a slow sheet (≤25 s) arrives; fetch not aborted; print can fire after reset (all three) | high | patch: hold reset while printing, abort on unmount |
| 2 | Kiosk failure → "ask reception", but reception cannot print (409 nothing_printed, button hidden) (blind, edge) | high | patch: staff first print of the current version |
| 3 | `wait_for_ai` sleeps in a sync handler holding a DB transaction; no concurrency bound (blind, edge) | medium | patch |
| 4 | `printPdfBlob` resolves before printing; fixed 10 s cleanup; "report" wording (blind, edge) | medium | patch (afterprint, longer cleanup, "sheet" wording) |
| 5 | Sheet lists dismissed alerts and alerts from corrected answers (blind, edge) | medium | patch |
| 6 | Sheet language from the wrong session; Hindi `no_tests` in English; "Token: None" (edge, blind, verification) | low | patch |
| 7 | `/intake/sheet` unthrottled (blind, edge) | low | patch (reuse the device limiter for failed claims) |
| 8 | Missing tests: finished job no wait, job finishing mid-wait, PDF failure keeps token, Hindi labels actually used (verification, blind) | medium | patch |
| 9 | Grounding: trivial 3-character quotes, ungrounded extra spans, first-match negation check, clause-spanning negation (blind, edge) | medium | story-4 code → patch via story-4 agent |
| 10 | Clinician save refused when the base version cites a since-superseded follow-up answer (edge) | medium | story-4 code → patch via story-4 agent |
| 11 | Reprint error mapping (edge) | low | patch (`nothing_printed` distinct) |
| 12 | Footer English only on Hindi sheets (blind) | false | The spec requires the footer verbatim |
| 13 | No PROMPT_VERSION bump for prompt edits (blind) | false | v3 was introduced in story 4, unreleased; no hosted run exists |
| 14 | Model/migration not in diff (blind) | false | Lead migration 0009 |
| 15 | Reprint after approval prints the old draft (blind) | false | Spec: reprint = same printed version |
| 16 | Duplicate tokens on re-submit (edge) | false | A submitted session clears its token; submit cannot repeat |
| 17 | printed_at = generated, not physically printed (edge) | low | rejected; noted for docs (story 6) |
| 18 | Spurious staleness on pre-change reports (edge) | low | rejected (no such reports outside dev) |
| 19 | Unused token rows never purged (blind) | low | defer |
| 20 | Medicines "none" vs unanswered on the sheet (edge) | low | rejected (the missing section lists unanswered) |
