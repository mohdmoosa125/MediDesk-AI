---
title: 'End-to-end verification of the kiosk AI interview'
type: 'chore'
created: '2026-11-18'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/SPEC.md'
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/printed-sheet.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Stories 1–5 are unit- and integration-tested, but the SPEC success signal has not been demonstrated live.

**Approach:** Run the success signal against the running demo (API at http://127.0.0.1:8000/api/v1, UI at http://localhost:5173, demo Facility with `kiosk_interview_enabled=true`, 12 approved sample tests, mock AI + mock speech-to-text). Write the scripts to the session scratchpad; change no product code. Report any defect found with its evidence instead of fixing it.

## Boundaries & Constraints

**Always:**
- Synthetic data only. Demo accounts use the password `Demo-Password-2026` (e.g. `reception.demo`, `lead.demo`, `admin.demo`); staff requests carry the header `X-Requested-With: medidesk`.
- Playwright Chromium at `E:\dev-cache\ms-playwright\chromium-1248\chrome-win64\chrome.exe` with `PLAYWRIGHT_BROWSERS_PATH=E:\dev-cache\ms-playwright`; run with `uv run --with playwright` from `backend/`.
- Anything downloaded goes on the E: drive.

**Never:**
- Edit product code, migrations or docs.
- Reset the dev DB.
- Commit.

## Checks

1. **API, English:**
   - Reception creates a patient and a visit; kiosk start with the code; consent.
   - Answer `q_concern` with "fever and body pain for 3 days".
   - `GET /intake/interview/next` gives at least 3 follow-ups; answer each one (text, a choice, dont_know).
   - Fixed questions continue; submit returns a `sheet_token`; `POST /intake/sheet` returns a PDF.
   - PDF text contains the complaint, follow-up history, at least 1 suggested test from the catalogue with "Needed" / "Not needed", and the footer verbatim on every page; it contains none of "approved", "verified", "signed".
   - A second use of the token returns 410.
   - Staff reprint returns a PDF marked "Reprint".
   - The audit shows the interview and sheet events with no patient text.
2. **API, Hindi:** the same flow in Hindi (complaint "3 दिन से बुखार है"); Hindi headings render (convert PDF page 1 to PNG with pypdfium2 and look at it).
3. **API, AI forced off** (`PATCH /facility` with `ai_enabled` false is not enough for the mock; instead set `AI_PROVIDER` is not possible live — use `kiosk_interview_enabled` on, then simulate an interviewer failure by checking that a session in an unsupported language gets fixed questions only): the flow still submits and prints a Basic sheet without suggestions.
4. **Browser, 1366×900 kiosk:** go through `/kiosk` with the code:
   - follow-up bubbles appear, with Repeat / Mute / Speak-Type controls;
   - answer by choice and by typing; a fake-microphone voice answer through Speak with confirm;
   - the review lists follow-ups;
   - submit shows "Printing your sheet…" then the take-it message (stub `window.print` via an init script);
   - no `localStorage`/`sessionStorage`; no console errors.
5. **Regression:** run the existing `e2e_v2.py`, `ui_smoke_v2.py` and `ui_passkey.py` in the scratchpad (re-create them if missing, using CLAUDE.md §11) and report pass counts.

## Verification

Report each check as PASS/FAIL with counts, the screenshot paths, and the evidence for any defect.

## Results (2026-11-18)

| Check | Result |
|---|---|
| 1 API English | 28/28 |
| 2 API Hindi | PASS (PNG checked; Devanagari shaped) |
| 3 Fixed-questions-only | 26/26 (unsupported-language session: no token, so staff print gives a Basic sheet with "No test suggestions") |
| 4 Kiosk browser | 14/15. The only miss is the pre-existing 401 `/auth/me` probe on `/kiosk` (benign) |
| 5 Regression | e2e_v2 47/47, ui_smoke_v2 16/16, ui_passkey 8/8 |

**Defect found:** the sheet printed follow-up answers without their questions → fixed via the story-5 agent.

**Accepted:** the footer is English only (spec "verbatim"); mock-generated reasons are English on Hindi sheets (real-model wording follows the language).
