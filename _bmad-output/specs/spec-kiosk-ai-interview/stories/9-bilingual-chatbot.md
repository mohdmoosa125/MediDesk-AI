---
title: 'Bilingual patient chatbot: Hindi + English shown together, language switch mid-chat'
type: 'feature'
created: '2026-11-25'
status: 'done'
baseline_commit: 'NO_VCS'
route: 'dispatch'
context:
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/SPEC.md'
  - '{project-root}/_bmad-output/specs/spec-kiosk-ai-interview/interview-guardrails.md'
  - '{project-root}/CLAUDE.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Owner direction (2026-11-25):** the patient chatbot should show **Hindi and English together** for every question and answer option, and the patient must be able to **switch language mid-chat**. No extra languages for now.

**Approach:**
1. **Bilingual display.** On patient screens (kiosk and phone), every question, every answer option and every piece of UI text is shown in the session (primary) language. When the Facility offers both `en` and `hi`, it is also shown in the other language, smaller and underneath (`lang="hi"` or `lang="en"`). Fixed questionnaire questions already hold both texts, and the UI strings exist in both (`EN`/`HI`).
2. **AI follow-ups in both languages.**
   - The interviewer returns the question and choices in the session language plus a `translation` into the other language, in one call (prompt **`kiosk-interview-v2`**).
   - The guardrail validator applies the same rules to the translation in its own language: banned terms, length, single question, language check, choice count equal to the primary.
   - If only the translation fails, the turn is still used, monolingual, with reason code `translation_dropped` audited. A failure of the primary text behaves as today.
   - The translation is stored on the turn (`interview_turns.translation` JSONB, migration 0012).
3. **Language switch mid-chat.**
   - A visible "हिन्दी / English" switch on every interview and question screen calls the existing `POST /intake/language`. Progress is kept.
   - Later AI follow-ups are generated in the new language.
   - Earlier turns show whichever stored text matches the new primary language.
   - Text-to-speech reads only the primary language.
   - The answer record keeps the language it was given in.

## Boundaries

**Always:**
- Every clinical-safety rule in `CLAUDE.md` §2 still applies.
- The translation is AI output under the same guardrails, and it is never shown if it fails validation.
- A chosen option is stored as the primary-language option text **plus** its index, so the meaning is the same in both languages.
- No patient data in logs or audit; reason codes only.
- Hosted providers need a passing quality run for `kiosk-interview-v2` (the existing gate).

**Never:**
- Machine translation of patient free-text answers.
- Translation of safety-rule patient instructions by AI. They come from the approved rule texts (`en`/`hi`), shown in both languages.
- More languages in this story.

## Acceptance

| Scenario | Expected |
|---|---|
| Hindi session, fixed question | Hindi text large, English text below; options bilingual |
| Hindi session, AI follow-up (mock) | Hindi question + English translation; choices paired by index |
| Translation contains a banned term | Turn shown in the primary language only; `translation_dropped` audited |
| Switch hi → en mid-interview | Same step, nothing lost; next AI turn generated in English; TTS speaks English |
| Facility offers only `en` | Monolingual as today |
| Hosted provider without a `kiosk-interview-v2` quality run | Gate refuses, as today |

</frozen-after-approval>

## Owner change (later on 2026-11-25), which supersedes approach item 1

The owner renegotiated the frozen intent: **patients see only the language they chose** (English → English only, Hindi → Hindi only), with no second-language line.
- **Kept:** the mid-chat language switch, which now changes the whole screen; AI follow-up translations, which provide the switched-to text for earlier and current turns; `choice_index`, so the stored meaning follows the original option; answer language (F2).
- **Still bilingual:** the start screen and the language-choice screen, because no language is chosen yet.
- **Frontend:** `lang2`/`t2` are always null for display. `switchTarget` drives the switch.

## Contract (lead, 2026-11-25)

**Database (lead):** migration 0012 adds `interview_turns.translation JSONB NULL`, shaped `{ "language": "en"|"hi", "question": str, "choices": [str] }`. The 0011 immutability trigger already covers the new column: it is written at insert only.

**Provider output:** `{done, question, choices, translation?: {question, choices}}`. The mock returns a translation for EN/HI.

**API change, additive:** `turn_view` and the follow-up entries in history and review payloads add `"translation": {language, question, choices} | null`. The session view adds `other_language: "en"|"hi"|null`, the second display language (null unless the Facility offers both `en` and `hi`). The turn answer body accepts an optional `choice_index: int`.

**Frontend:** a bilingual text component that shows primary plus secondary. `LanguageSwitch` in the patient header calls `POST /intake/language` and updates the session view. `FollowUpTurn` renders the translation. TTS uses the primary language.

## Implementation Notes

## Review Triage Log (pass 1, 2026-11-25)

| # | Sev | Finding | Decision |
|---|---|---|---|
| F1 | High | A language switch during the AI call mislabels the turn's language (server reads `session.language` after re-locking; client switch not disabled while `loadingNext`) | patch: store the payload language; disable the switch while a follow-up is loading |
| F2 | Medium | The answer language is not recorded (intent says it must be) | patch: lead migration 0013 `interview_answers.language`; readers prefer it |
| F3 | Medium | Translation choice order and meaning are not checked; `choice_index` follows the original | patch: deterministic yes/no/don't-know and number pairing check → `choice_order_mismatch` |
| F4 | Medium | Romanised Hindi bypasses banned lists in "en" text | patch: romanised banned/forbidden terms, whole-word; gate cases |
| F5 | Low | `choice_index` accepts `true` / `1.0` | patch: StrictInt, ge=0 |
| F6 | Low | Re-sending the same choice with an index records a phantom change | patch |
| F7 | Low | Repeat/Mute/Speak/Type always show Hindi on a monolingual Facility | patch |
| F8 | Low | Auto-speak after a switch when TTS availability flips | patch |
| F9 | Low | The sheet prints the original-language follow-up under labels in another language | patch: use the translation when the languages match |
| F10 | Low | No identity / romanised gate cases for translations | patch |

## Implementation Notes (done 2026-11-25)
- **Backend:**
  - Prompt `kiosk-interview-v2` with a guarded `translation`: `_validate_translation`, `choices_paired`, romanised-Hindi terms, `translation_dropped` reason codes.
  - `other_language` in the session view; `choice_index` (StrictInt 0–5, 422 `choice_mismatch`).
  - Turn language = the language the AI was asked for; `InterviewAnswer.language` (migration 0013); the sheet prints the translation that matches its language.
- **Frontend:**
  - Only the chosen language is shown (owner change); `LanguageSwitch` changes the whole screen.
  - The switch is locked while saving, recording or loading a follow-up.
  - No automatic re-speaking; TTS speaks the chosen language.
- **Verified:**
  - Backend 1207 tests, frontend 445; ruff/tsc/lint/build clean.
  - Mock quality suites: interview 39/39, main 65/65.
  - Live API 10/10; browser check of the single-language kiosk 5/5.
  - Dev DB at 0013 (backups `medidesk-before-0012-…`, `medidesk-before-0013-20261125-161113.dump`).
- **Deferred:** see `deferred-work.md` (romanised terms in the draft validators, "jaldi", number pairing in question text).
