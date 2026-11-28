---
title: 'Kiosk conversation screen with spoken questions and voice/touch switching'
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

**Problem:** The kiosk shows the questions only as text and knows nothing about AI follow-up turns (SPEC CAP-1, CAP-2).

**Approach:**
- Extend the existing kiosk intake flow so that, when the session view has `interview.enabled`, the screen runs the AI follow-up loop from story 1 after the chief-complaint question, then returns to the fixed questions.
- Every question is shown as a conversation bubble and spoken aloud through a small text-to-speech module (browser `speechSynthesis`, behind an interface).
- The patient answers by touch (choices or typing) or by voice (existing `VoiceInput`, confirm before use), can switch mode at any time, and can replay the question.

## Boundaries & Constraints

**Always:**
- Use the story-1 API exactly:
  - `GET /intake/interview/next` → `{kind:"followup"|"questionnaire"|"done", turn_id?, seq?, question?, choices?, language?, next_question_id?}`
  - `POST /intake/interview/turns/{turn_id}/answer {answer_state, value:{text}|{choice}, voice_transcript_id?}`
  - voice recording target question id `turn:<turn_id>`
  - session view block `interview:{enabled, asked, cap, stopped}`
- On any interview API failure, show the next fixed question (never a dead end).
- Spoken output:
  - Text-to-speech voice language: `hi-IN` / `en-IN`.
  - When no voice is available for the language, show a small "Voice not available — please read" notice and continue silently.
  - Cancel speech on navigation, mute, idle reset and unmount.
  - Never speak the patient's own answer back automatically.
- Controls, all ≥ 48 px with labels in both languages: **Repeat question**, **Mute/Unmute**, **Speak / Type** mode switch (remembered only in component state).
- The AI bubble carries the existing "Automated questions from the hospital — not a doctor" label. Choices render as large buttons, plus a text box with "Something else".
- Accessibility: `lang` on Hindi text, live region for new questions, focus moves to the new question, no browser storage, existing idle warning and reset still work.
- A follow-up answer can be changed from the chat history ("Change") by re-posting the same turn.

**Never:**
- Change behaviour when `interview.enabled` is false or on the phone and staff channels.
- Add new dependencies.
- Edit shared `src/lib` or `src/components` beyond a strictly needed export (report it if needed).
- Store answers or transcripts in browser storage.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Follow-up loop | kiosk, enabled, complaint answered | the next follow-up is fetched, shown, spoken; answer posted; loop until `questionnaire` | — |
| Choice answer | tap a choice | posted as `{choice}`, next question shown | API error → retry message, then the next fixed question |
| Voice answer | Speak mode, recording, confirm | posted with `voice_transcript_id`, `input_mode` voice | no speech / failure → existing VoiceInput messages, the Type option stays |
| Switch mode | Speak → Type → Speak mid-interview | same turn kept, no duplicate post | — |
| Repeat | tap Repeat | the current question is spoken again | no TTS → notice, no crash |
| Mute | tap Mute | speech stops and stays off until Unmute | — |
| AI unavailable | `next` returns `questionnaire` at once, or 5xx | normal fixed flow continues | — |
| Disabled | `interview.enabled` false | identical to today | — |
| Idle reset | inactivity timeout | speech cancelled, screen reset as today | — |

</frozen-after-approval>

## Code Map

- `frontend/src/features/intake/IntakeFlow.tsx` (767 lines) -- the main flow, with chat view (`QuestionView`, `ChatHistory`); hook the follow-up loop in after the chief-complaint question for the kiosk variant. Keep the existing phases.
- `frontend/src/features/intake/KioskPage.tsx`, `QuestionStep.tsx`, `ChatHistory.tsx`, `PatientUi.tsx`, `strings.ts`, `types.ts` -- add the interview types/strings; reuse PatientUi buttons.
- `frontend/src/features/intake/intakeApi.ts` (`intakeApi`) -- add `interviewNext`, `answerTurn`.
- `frontend/src/features/voice/VoiceInput.tsx` -- reuse with `{kind:'intake', token, questionId:'turn:<id>', language}`.
- New `frontend/src/features/interview/` -- `tts.ts` (interface `speak(text, lang)`, `cancel()`, `isAvailable(lang)`; browser implementation; test fake), `FollowUpTurn.tsx` (bubble + controls + answer UI).
- Tests: new `features/interview/*.test.tsx` plus additions to `IntakeFlow`/`KioskPage` tests, using the existing `mockApi` / testing helpers in `features/intake/testing` and `features/voice/testing`.

## Tasks & Acceptance

**Execution:**
- [ ] `features/interview/tts.ts` + test fake -- spoken questions behind an interface.
- [ ] `intakeApi.ts` + `types.ts` -- interview calls and types.
- [ ] `FollowUpTurn.tsx` + strings (EN/HI) -- bubble, Repeat, Mute, Speak/Type, choices, text, voice.
- [ ] `IntakeFlow.tsx` -- follow-up loop for the kiosk variant when enabled, fallback on errors, Change via history, speech cancelled on reset.
- [ ] Tests for every matrix row.

**Acceptance Criteria:**
- Given the kiosk with interview enabled and a mocked API, when the patient answers the complaint, then follow-up bubbles appear and are spoken (TTS fake called with `hi-IN` for Hindi) before the fixed questions continue.
- Given all existing frontend tests, when the suite runs, then they still pass.

## Verification

**Commands:**
- `cd frontend; npm test` -- expected: all pass.
- `npm run typecheck; npm run lint; npm run build` -- expected: clean.

## Implementation Notes

- Built by the implementation agent: `features/interview/{tts.ts,FollowUpTurn.tsx,testing/fakeTts.ts}` plus changes to `IntakeFlow.tsx`, `intakeApi.ts`, `types.ts`, `strings.ts`, `ChatHistory.tsx` (`renderAfter`) and `testing/fakeIntakeServer.ts`. 318 frontend tests pass; typecheck, lint and build are clean. It has only run against the mocked API (story 1 was not merged yet).

## Spec Change Log

- Review pass 1 (blind finding "follow-up answers never reach review/confirm"). Amended the Tasks: the Review step must also list the AI follow-up questions and the patient's answers, each with "Change" (`interview-guardrails.md` step 4). Known-bad state avoided: the patient submits AI-turn answers without seeing them again. KEEP: the whole existing implementation (tts interface, FollowUpTurn, follow-up loop, fallbacks, fake server, tests); this is additive.

## Review Triage Log

| # | Finding (source) | Verdict | Evidence / route |
|---|---|---|---|
| 1 | The first question is silent when voices load late (edge, verification) | high | The speak effect deps lack availability; Chrome's `getVoices()` is empty at first load. patch |
| 2 | The kiosk speaks while the patient is recording (edge) | medium | The effect and Repeat do not check `voiceBusy`; the mic records the TTS. patch |
| 3 | A late answer or next response after Back or idle reset moves the screen (blind, edge) | medium | `answerFollowup` lacks the `interviewRequest` guard used by `runFollowups`. patch |
| 4 | Back can leave the screen empty (blind) | medium | `goBack` followup branch returns without a position when `resume` and `complaintId` are null. patch |
| 5 | Interview state is lost on reload; the backend sends `interview.turns`/`done` but the type and hydration ignore them (blind, verification) | medium | Backend `interview_service.py` session block has `turns`/`done`. patch |
| 6 | Unconfirmed transcript not discarded on FollowUpTurn unmount (blind, edge) | medium | Discard happens only on choice, don't know or Type. patch |
| 7 | Follow-up answers missing from the Review step (blind) | medium | Guardrails step 4 requires review of all answers; the spec Tasks omitted it. bad_spec → amended Tasks (additive), implemented by the same agent |
| 8 | Choices are not spoken (blind) | low | Low-literacy patients cannot hear the options; trivial to append them to the spoken text. patch |
| 9 | The voice-availability notice and VoiceInput `lang` use the session language, not the turn language (blind, edge) | low | Wrong notice or STT language when they differ; one-line fixes. patch |
| 10 | `interview.stopped` is ignored → extra round trip (blind, edge) | low | One-line condition. patch |
| 11 | Duplicate or empty AI choices → duplicate React keys (blind, edge) | low | key by index, filter empty. patch |
| 12 | `seq` fallback reads a stale closure (edge) | low | Compute inside the updater. patch |
| 13 | `speak()` may throw from the engine (edge) | low | Wrap in try/catch. patch |
| 14 | Dead `safety_instructions` field on the turn answer (blind, verification) | low | The backend never returns it; deterministic rules do not parse free text (danger signs are asked as fixed core questions). patch: remove the field. The free-text red-flag gap is deferred as a pre-existing design limit |
| 15 | Missing tests: safety on the complaint then follow-ups; Back cases; `voiceschanged` hook; done → review (verification, blind) | medium | No test reaches these branches. patch |
| 16 | Timeout does not abort the GET → orphan turn (blind, edge) | low | The server returns the open turn on the next call (story 1 matrix), so it is not lost; the fix adds plumbing. rejected |
| 17 | Every save failure treated as temporary (blind) | low | Rare, and the fix adds branches. rejected |
| 18 | Repeat disabled while muted (blind) | false | The spec defines Mute as "stays off until Unmute"; behaviour matches |
| 19 | Question announced twice (blind) | false | The spec requires both a live region and focus; kept per spec |
| 20 | Validator absent in the diff (blind) | false | Validation lives in the story-1 backend `interview_service.validate_followup` |
| 21 | `FollowUpHistory` duplicates `ChatHistory` markup (blind) | low | No named harm beyond style drift. rejected |
| 22 | Bilingual labels and `ttsLanguage` are EN/HI only (blind, edge) | low | Regional language is not chosen yet. rejected |
| 23 | View init when the interview block arrives later (edge) | false | The session view always includes the block at start |
| 24 | Stale `turns` closure loses an answer if an answered turn is re-served (edge) | false | The server only re-serves open (unanswered) turns |
| 25 | Speak/Type disabled while recording (edge claim) | low | Intentional, to avoid a half-finished recording. rejected |
