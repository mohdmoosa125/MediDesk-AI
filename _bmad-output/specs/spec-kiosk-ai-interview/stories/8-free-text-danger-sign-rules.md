---
title: 'Deterministic safety rules on free-text and kiosk follow-up answers'
type: 'feature'
created: '2026-11-19'
status: 'done'
baseline_commit: 'NO_VCS'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/SPEC.md'
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/interview-guardrails.md'
  - '{project-root}/_bmad-output/implementation-artifacts/deferred-work.md'
  - '{project-root}/CLAUDE.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Safety rules only match structured answers to questionnaire questions. A danger sign the patient types or speaks in free text raises no alert, for example:
- "chest pain" in the main complaint;
- "बेहोश हो गया" in reply to an AI follow-up.

**Approach:** Add a deterministic phrase-matching rule operation. It is never the LLM.

1. **New operation `mentions_any`.**
   - The condition is `{"question_id": <id>, "op": "mentions_any", "value": [phrases]}`.
   - `question_id` is either:
     - a questionnaire question id (matched on that question's text answer), or
     - the reserved id `free_text`, which matches every free-text answer: questionnaire `text` questions **and** kiosk follow-up answers (typed, confirmed voice, or the label of a chosen option).
   - Validation:
     - 1–50 phrases;
     - each 2–60 characters after normalisation;
     - no duplicates;
     - the usual reassurance check on instructions.
2. **Matching (pure function, shared by every caller).**
   - Unicode NFC, casefold, punctuation → space, collapse whitespace.
   - A phrase matches when its token sequence appears in the answer on token boundaries. Matching on whole tokens is what makes "pain" not match inside "painting".
   - Devanagari is matched as-is after NFC; nukta variants are normalised (e.g. U+095B → U+091C U+093C via NFC handling or an explicit map).
   - **Conservative: no negation suppression.** "no chest pain" still alerts. A missed danger sign is worse than an extra alert, and staff resolve alerts. Record this as a decision.
3. **Where it runs.**
   - Questionnaire answers: through the existing `evaluate_answer` path (`intake.py` save and staff-entry paths).
   - Kiosk follow-up answers: after `POST /intake/interview/turns/{id}/answer` saves the answer, evaluate all active `mentions_any` rules with `question_id` `free_text` against it.
   - Alerts:
     - set `safety_alerts.trigger_interview_answer_id`, a column the lead added in migration 0010;
     - deduplicated as today (one open alert per rule per encounter);
     - audited `alert.raised` without patient text.
   - The answer response returns the matched rules' patient `instructions` exactly like the questionnaire save. The kiosk follow-up screen shows them with the existing instruction component (EN/HI), and the follow-ups continue.
4. **Display.**
   - The Alert Station alert detail ("trigger") shows the follow-up question and the answer for follow-up triggers.
   - The patient sheet's alert lines include follow-up-triggered alerts, skipping answers that were superseded, the same as for questionnaire triggers.
   - The client-side safety fallback (`features/intake/rules.ts`) supports `mentions_any` with identical normalisation, for questionnaire questions.
5. **Rule editor.**
   - The admin safety-rule form offers "Mentions any of these words (free text)" with one phrase per line, and the question choice includes "Any free-text answer (incl. kiosk follow-ups)".
   - Same four-eyes approval as other rules.
6. **Placeholder samples.**
   - Add one placeholder `free_text` rule to the sample content: "Danger words in free text (placeholder — not clinically validated)".
   - Phrases in English, Hindi and romanised Hindi, e.g. chest pain / सीने में दर्द / seene mein dard, breathless / सांस फूल / saans, fainted / unconscious / बेहोश / behosh, severe bleeding / बहुत खून, fits / दौरा, suicide / आत्महत्या.
   - The neutral patient instruction is "Please tell the reception desk now." / Hindi equivalent; no reassurance.
   - The demo top-up script adds it to an existing demo Facility idempotently, the same pattern as `seed_demo_tests`.

## Boundaries & Constraints

**Always:**
- Deterministic and auditable.
- Never put patient text in logs or audit.
- Facility scope from the session.
- Placeholder rules are active only in demo mode, as today.
- Own test DB `medidesk_test_freetext`.

**Never:**
- Use the LLM for matching.
- Suppress on negation.
- Write migrations or edit `app/models/*`, `alembic/*`, `main.py`, `conftest.py`, `src/lib`, `src/components`, `App.tsx` or `AppShell`.
- Touch `ai_service.py`, `interview_service._call_with_timeout`, `system_status.py`, `api/routes/facility.py` or `features/admin/FacilityPage.tsx` (story 7 owns them).
- Interview service changes, if needed, are limited to returning the saved `InterviewAnswer` to the route. Prefer evaluating in the route.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected | Error handling |
|---|---|---|---|
| Complaint mentions danger | `q_concern` "I have chest pain since morning" + free_text rule | alert opened, instruction returned | — |
| Follow-up mentions danger | follow-up answer "हाँ, बेहोश हो गया था" | alert with `trigger_interview_answer_id`, instruction shown on kiosk | — |
| Negated | "no chest pain" | alert (conservative) | — |
| Substring only | "painting" vs phrase "pain" | no match | — |
| Choice answer | follow-up option label contains phrase | match | — |
| dont_know / skipped | no text | no match | — |
| Same rule again | second matching answer | no duplicate open alert | — |
| Validation | 0 or > 50 phrases, 1-char phrase, duplicates | 422 with message | — |
| Superseded follow-up answer | answer changed | sheet omits that alert line; alert itself stays for staff | — |
| Other Facility | rule of Facility A | never evaluated for Facility B | — |
| Placeholder, non-demo | placeholder rule | inactive | — |

</frozen-after-approval>

## Code Map

- `backend/app/services/safety_rules.py`: `RULE_OPS` :31, `condition_problems` :91, `evaluate_answer` :169, `_create_rule_alert` :194. Add `evaluate_interview_answer`.
- `backend/app/services/questionnaire_engine.py:244` `condition_matches`: add `mentions_any` through a pure `text_mentions_any(text, phrases)` helper.
- `backend/app/api/routes/intake.py`: interview answer route; save paths :456 and :842.
- `backend/app/api/routes/safety.py` :331 and :374 (`_trigger`).
- `backend/app/services/patient_sheet.py` :209 (alert lines).
- `backend/app/services/sample_content.py` (sample rules); demo top-up next to `scripts/seed_demo_tests.py` / `seed_demo.py`.
- Models (read-only): `app/models/safety.py` (`SafetyAlert.trigger_interview_answer_id`), `app/models/interview.py` (`InterviewAnswer`, `InterviewTurn`).
- Frontend:
  - `features/admin/SafetyRuleForm.tsx`, `SafetyRulesPage.tsx`, `validation.ts`;
  - `features/intake/rules.ts` (fallback);
  - `features/interview/FollowUpTurn.tsx` and `turns.ts` (instructions);
  - the Alert Station trigger display under `features/alerts` (or wherever `trigger` is rendered).
- Tests: `backend/tests/test_free_text_rules.py` (new); frontend tests for the form, the fallback and the follow-up instruction.

## Verification

- `cd backend; uv run pytest tests/test_free_text_rules.py` and the affected existing safety / intake / interview / sheet tests; `uv run ruff check .; uv run ruff format --check .`.
- `cd frontend; npx vitest run <changed tests>; npm run typecheck; npm run lint`.

## Implementation Notes

Implemented 2026-11-19 (dispatch agent). Own test DB `medidesk_test_freetext` (dropped afterwards). No migrations, no model edits; story 7's files untouched.

**Backend**
- `questionnaire_engine.py`: pure `normalise_free_text` (NFC → casefold → NFC, Unicode categories P*/S* → space, whitespace collapsed; NFC splits the precomposed nukta letters U+0958–U+095F into letter + U+093C) and `text_mentions_any` (contiguous whole-token match). `condition_matches` handles `mentions_any` on the answer's `text`.
- `safety_rules.py`: op `mentions_any`, reserved id `free_text` (only valid with `mentions_any`), `phrase_problems` (list of strings, 1–50, 2–60 chars after normalisation, no duplicates after normalisation). `evaluate_answer` applies `free_text` rules to questionnaire `long_text`/`short_text` answers. New `evaluate_interview_answer` + `interview_answer_text` (typed / confirmed voice text or chosen option label; nothing for dont_know/skipped). `_create_rule_alert` sets `trigger_answer_id` or `trigger_interview_answer_id`; audit `alert.raised` details gain `"trigger": "answer"|"followup"` (no patient text). Dedup unchanged (one open alert per rule per encounter); an identical re-sent answer raises nothing.
- `interview_service.py`: `answer_turn` split into `save_turn_answer` (returns the saved `InterviewAnswer`, its turn, `changed`) + the unchanged `answer_turn` wrapper. Route `POST /intake/interview/turns/{id}/answer` saves, evaluates, then calls `next_step`; response adds `safety_instructions`.
- `api/routes/safety.py`: alert `trigger` for follow-up alerts = `{question_id: "followup", question_text: <AI follow-up>, answer_display, source: "followup", language}` (questionnaire triggers unchanged); batch prefetch includes interview answers/turns.
- `patient_sheet._alert_lines`: follow-up alerts print "Patient answered: <answer>", skipped when that answer was superseded (alert itself stays).
- Samples: `PLACEHOLDER_FREE_TEXT_RULE` ("Danger words in free text (placeholder — not clinically validated)", key `danger_words_free_text`, EN/HI/romanised phrases) + `PLACEHOLDER_FREE_TEXT_PATIENT_INSTRUCTION` ("Please tell the reception desk now." / "कृपया अभी रिसेप्शन डेस्क पर बताएँ।"). Added by `seed_demo.py` (fresh seed and existing-demo top-up) and `setup_facility.py` (placeholder, inactive outside demo mode).
- Demo top-up: `uv run python -m scripts.seed_demo_free_text_rule` (idempotent: skips when the Facility has any version of the rule key; refuses outside demo mode / production; same skip reasons as `seed_demo_tests`).

**Frontend**
- `features/intake/rules.ts`: `normaliseFreeText` / `textMentionsAny` (same normalisation; JS has no casefold → lower-case + ß/final-sigma folds), `conditionHolds` handles `mentions_any`, `matchSafetyRules(…, questionType)` applies `free_text` rules to text questions; `IntakeFlow` passes the question type to the fallback.
- Kiosk follow-up: `answerFollowup` shows `safety_instructions` with the existing `SafetyInstruction` component (EN/HI) on the follow-up screen; "I understand" continues the follow-ups (or returns to where a changed answer came from).
- Admin form: match "Mentions any of these words (free text)", "Answers to check" = "Any free-text answer (incl. kiosk follow-ups)" (default) or one question id, phrases one per line with the same client checks; rule list describes phrase rules. Approval unchanged (four-eyes).
- Alert Station card: "Trigger (kiosk follow-up, free-text rule): <question> — <answer>" with `lang`.
- Fake intake server evaluates `free_text` rules on turn answers like the server.

**Decisions**
- No negation suppression (spec): "no chest pain" alerts; staff resolve extra alerts.
- Free-text rules on questionnaire questions look only at `text` answers (not choice codes); on follow-ups also at the chosen option label.
- `free_text` with any op other than `mentions_any` is refused (422).
- Sample list includes both सांस/साँस spellings and छाती/सीने variants because matching is as-is after NFC (no anusvara/chandrabindu folding).

**Deviation:** the spec preferred evaluating in the route with service changes "limited to returning the saved InterviewAnswer". `answer_turn` calls `next_step`, which commits and may wait several seconds for the AI, so evaluating after it would delay (or lose, on a crash) the alert. The save part was extracted into `save_turn_answer` (behaviour identical; `answer_turn` kept as a wrapper) so the route evaluates before the AI call.

**Tests:** `backend/tests/test_free_text_rules.py` (47, every matrix row); frontend `rules.test.ts`, `SafetyRulesPage.test.tsx`, `AlertsPage.test.tsx`, `IntakeInterview.test.tsx` (new cases).

## Review Triage Log (pass 1)

Three reviewers; all HIGH/MEDIUM/LOW items patched (2026-11-19):

- **HIGH 1 — sheet and changed answers.** `safety_rules.current_rule_match` re-checks a rule against the visit's current questionnaire answers (questionnaire order) and, for free-text rules, the current follow-up answers (turn order; same text extraction as evaluation). `patient_sheet._alert_lines` prints the first current match when the triggering answer was superseded/voided and drops the line only when nothing current matches. Alert Station `trigger` now carries `superseded` and, when superseded, `current_match` (`source`, question, answer, language); the card shows "(answer changed later)" and "Still matches now…".
- **HIGH 2 — follow-up save failure.** `IntakeFlow.answerFollowup` runs `matchFreeTextRules` on the typed text / chosen label against the session's `free_text` rules, shows the instruction, calls `/intake/help` (best effort), then continues as before.
- **Alert durability.** The follow-up route now commits the answer and alert before `next_step` (then re-locks the session row), so a failing or slow next step can never lose the alert (test monkeypatches `next_step` to raise).
- **MEDIUM 3 — inflections.** Trailing `*` = last token is a prefix (≥3 characters before it; `*` only once, at the end), in Python, TypeScript and both validators; apostrophes (U+0027, U+2019) are deleted. Placeholder list expanded (42 phrases: `chest pain*`, `pain in (my/the) chest`, `cant/cannot/can not breathe`, `breathless*`, `short of breath`, `faint*`, `unconscious*`, `passed out`, `बेहोश*`, `fit`/`fits`/`seizure*`, `दौरा`/`दौरे`, `सांस फूल*`, `छाती में दर्द`, `seene me dard`/`sine mein dard`, `खून बह रहा`, `suicid*`, `खुदकुशी`, …). `दौर*` was not used (it would match "दौरान", "during"). Editor hint explains `*` and that other inflections must be listed.
- **MEDIUM 4 — normalisation.** Both normalisers: NFC → casefold (TS: lower-case + ß/ς folds) → NFC; delete Cf (incl. U+200B–U+200D, U+FEFF), nukta U+093C and apostrophes; U+0901 → U+0902; P/S/Z/Cc → space via one explicit category class; collapse. Shared vectors `backend/tests/data/free_text_vectors.json`, identical copy `frontend/src/features/intake/testing/freeTextVectors.json` (a backend test asserts equality), with `\u` escapes for nukta, chandrabindu, ZWNJ/ZWJ/ZWSP/BOM both directions.
- **MEDIUM 5.** A question-specific `mentions_any` rule on a question that is in a published questionnaire of the Facility and is not short/long text → 422; form hint added.
- **MEDIUM 6.** `free_text` is refused as a questionnaire question id (`validate_definition`); the rule form refuses it in "One question" scope.
- **LOW 7.** "Change" on earlier follow-ups is disabled while an instruction is shown (already true through `navigationLocked`; now covered by a test). **LOW 8.** Sheet follow-up answers truncated to 200 characters with "…". **LOW 9.** The client lists every phrase problem.
- **Verification gaps closed:** staff-assisted save, resolve-then-identical-resend, edit to a matching follow-up (new answer id), two rules on one answer, `next_step` failure, 50 phrases → 201 / 61 characters → 422, `interview_answer_text` parametrised, questionnaire-triggered sheet line, `next.kind == "followup"`, sample rule over all spec phrases (incl. सांस/साँस), IntakeFlow complaint with a `free_text` rule (server and local fallback), choice question never matches, audit `trigger: "answer"`.

**Deferred** (appended to `_bmad-output/implementation-artifacts/deferred-work.md`): (a) a "Yes" choice to an AI question such as "Did you faint?" cannot trigger a free-text rule, which is deliberate because AI text must not drive deterministic alerts, so clinicians should cover such signs with structured rules; (b) dedupe by `rule_key` across rule versions with an atomic insert needs a partial unique index (lead migration).

**Accepted:** exotic case-folding differences between Python `casefold()` and the TypeScript lower-case + ß/ς folds; the server decides, and the client is only a fallback.
