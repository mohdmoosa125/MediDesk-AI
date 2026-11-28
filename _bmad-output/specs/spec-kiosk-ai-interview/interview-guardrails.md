# Interview guardrails (CAP-3, CAP-5, CAP-6)

## Interview shape
1. **Opening question** (fixed): "What problem brings you to the hospital today?" (Hindi + English).
2. **AI follow-ups**: one question at a time about the complaint. Typical topics:
   - onset and duration
   - site
   - character
   - severity (patient's own words or 0–10)
   - pattern and timing
   - aggravating and relieving factors
   - associated symptoms
   - previous episodes
   - what was already tried

   The cap comes from the Facility setting (default 8). The AI may end early ("enough on this").
3. **Fixed core questions** from the published questionnaire, always asked:
   - danger signs (the existing safety-rule questions)
   - current medicines
   - allergies
   - known conditions
   - surgeries
   - women's health where the existing branching applies

   AI follow-ups never replace them.
4. Review screen: the patient sees all answers, can change any of them, then confirms the end.

## Each AI follow-up must
- be one question, ≤ 25 words (≤ 140 characters), ending with "?" or "।";
- be in the session language (Hindi in Devanagari, or English);
- ask about the patient's own history or symptoms only;
- not repeat an earlier question (normalised text match);
- optionally offer 2–6 short answer choices plus "Something else". Free answers are always allowed.

## Each AI follow-up must not
- contain diagnosis, possible causes, condition names presented as likely, advice, reassurance, triage or urgency wording, tests, medicines to take, or instructions (the existing banned-term lists plus question-specific additions, EN + HI);
- ask for identity data (name, address, phone, Aadhaar, ID numbers) or payment;
- refer to the AI as a doctor.

## Rejection handling
- If a generated question fails validation, it is regenerated once. On a second failure, move on to the next fixed question.
- AI timeout (target 4 s) → next fixed question. Three consecutive AI failures → AI follow-ups stop for this interview. All of these fallbacks are audited by reason code, without question text.

## Inputs to the AI
- De-identified, as today: the confirmed answers and the follow-up turns so far, the session language and the remaining cap.
- Never the name, phone, audio, or free text that was redacted for identity tokens.

## Test suggestions (CAP-6)
- Only `code`s from the Facility's **approved** test catalogue. Unknown codes are dropped.
- Each suggestion has a `reason` of ≤ 20 words that quotes or cites the patient statement ids it relies on. Reasons fall under the same banned-term rules: no "to rule out X", no condition names.
- At most 6 suggestions (Facility setting).
- Produced together with the report. If they fail validation, the report prints without suggestions plus the line "No test suggestions".

## Quality suite additions
New synthetic cases (EN, HI, Hinglish):
- normal complaints
- prompt injection in the complaint
- a patient asking "what do I have?"
- a request for medicine
- identity-fishing
- a non-catalogue test
- a triage-word trap

These cases must pass before a hosted provider is enabled (existing gate; new prompt version).
