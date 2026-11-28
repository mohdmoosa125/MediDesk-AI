---
id: SPEC-kiosk-ai-interview
companions:
  - interview-guardrails.md
  - printed-sheet.md
  - brownfield.md
  - ../../../CLAUDE.md
sources: []
---

> **Canonical contract.** This SPEC and the files in `companions:` are the complete, preservation-validated contract for what to build, test, and validate. Source documents listed in frontmatter are for traceability — consult them only if you need narrative rationale or prose color this contract intentionally omits.

# Kiosk AI interview with printed report

## Why

A vision plus a pain. OPD doctors in India re-ask every patient's history and lose consultation time. The owner wants an ATM-like touchscreen kiosk whose **only** job is this:
1. Talk with the patient in Hindi or English.
2. Cross-question them like a doctor would.
3. Print a report sheet that the patient hands to the doctor.

The sheet also lists AI-suggested tests, each with a large tick box, so the doctor can confirm or reject them by pen. MediDesk AI v2 already has tokens, kiosk intake, voice capture, deterministic safety alerts and drafts. This change turns the kiosk into a guided conversation that ends in paper.

## Capabilities

- **CAP-1**
  - **intent:** A patient holding a reception token starts the interview at the kiosk, chooses Hindi or English, and accepts a consent that covers the AI conversation and printing.
  - **success:** Entering or scanning a valid token opens the interview. An invalid or expired token is refused. The consent text names AI questioning and printing, and declining voice still allows a touch-only interview.
- **CAP-2**
  - **intent:** The patient converses by voice or touch. Each question is shown and spoken. Each answer is spoken or typed, then confirmed. The patient can switch mode or hear a question again at any time without losing progress.
  - **success:** In one interview, a patient answers by voice, then by touch, then by voice again, with no lost or duplicated answers. A "Repeat" control replays the question. No voice transcript is used until the patient confirms it.
- **CAP-3**
  - **intent:** After the opening complaint, the system asks AI-written follow-up questions one at a time, like a doctor's history-taking, within the guardrails in `interview-guardrails.md`. The fixed core questions are always asked.
  - **success:** A synthetic complaint (e.g. "pet mein dard 3 din se") yields at least 3 relevant follow-ups. No follow-up fails the guardrail validator. Core questions (danger signs, medicines, allergies, conditions) are always reached. When the AI is down or slow, the interview continues with the fixed questionnaire.
- **CAP-4**
  - **intent:** Danger-sign answers raise staff alerts and the on-screen "tell staff now" instruction, exactly as today, and never through the AI.
  - **success:** The existing alert tests pass. A danger-sign answer given during an AI-led interview creates the alert within one request.
- **CAP-5**
  - **intent:** After the interview, a structured report is produced:
    - chief complaint
    - history of present illness from the conversation
    - relevant history, medicines, allergies
    - missing and contradictory information
    - safety alerts

    Every statement traces to a confirmed patient answer.
  - **success:** Every report statement links to one or more confirmed answers or follow-up turns. A forced AI failure prints a Basic Draft instead.
- **CAP-6**
  - **intent:** The AI suggests tests for the doctor's consideration, chosen only from the Facility's doctor-approved test catalogue, each with a short reason citing what the patient said.
  - **success:** A suggestion outside the catalogue, or with banned wording, is dropped by validation. Suggestions are capped (default 6). With no approved catalogue, the sheet prints "No test suggestions (no approved test list)".
- **CAP-7**
  - **intent:** When the patient finishes, the kiosk prints the report sheet (layout in `printed-sheet.md`) for the patient to take to the doctor. Staff can reprint it.
  - **success:** The sheet prints within 60 s of the patient's last confirmation (AI or Basic). Staff reprint produces the same content and is audited. Nothing about the patient remains on the kiosk screen afterwards.
- **CAP-8**
  - **intent:** A Facility admin can switch kiosk interview mode on or off, set the follow-up cap, and maintain the test catalogue. Catalogue changes need a second person's approval.
  - **success:** With the mode off, the kiosk behaves as v2. A catalogue change by one admin is not live until another approves it (409 `same_person_not_allowed` for self-approval).
- **CAP-9**
  - **intent:** Every interview turn, report version and printed copy is stored and audited without patient text in logs or audit details. The existing staff screens keep working and the doctor screen stays optional.
  - **success:** The audit lists interview start, each AI turn (ids only), report, print and reprint. Logs and audit contain no answers or transcripts. All existing test suites still pass.

## Constraints

- Not an AI doctor. No diagnosis, cause, advice, reassurance or triage/urgency wording in AI questions, report text or test reasons. This is validator-enforced in English and Hindi (rules in `interview-guardrails.md`).
- Safety alerts are deterministic rules only. The AI never decides or suppresses an alert.
- The printed sheet must state:
  - prepared by AI from the patient's own words
  - **not checked by a doctor**
  - not a diagnosis
  - tests are **suggestions, not orders**

  It must never say "approved", "verified" or "signed".
- Only patient-confirmed answers feed the AI and the report. Unconfirmed voice transcripts are never saved.
- A failure in the AI, speech-to-text, text-to-speech or printer never blocks completing the interview. The fallbacks are:
  - fixed questions
  - Basic Draft
  - text-only mode
  - staff reprint
- Hosted AI only under the existing gates: India region, DPA recorded, quality suite passed for that provider + model + prompt version. The payload is de-identified and the conversation goes only to that provider.
- The patient enters only with a reception token. There is no self-registration and no patient data entry of identity at the kiosk.
- Brownfield rules from `CLAUDE.md` §2 apply:
  - schema changes only via new migrations
  - no removal of working features
  - synthetic data only
  - tests before "done"

## Non-goals

- Laboratory work of any kind: test orders, sample barcodes, results, OCR. The tick boxes on paper are the only test step.
- Diagnosis, prescriptions, treatment advice, triage or urgency rating.
- Free chat on non-health topics. Answering patient questions about their illness.
- Self-registration at the kiosk.
- A mandatory electronic doctor approval before printing. The existing approval flow stays available but is not required.
- Camera, video, face analysis. Payments.
- FHIR/ABDM export, retention settings, vitals and documents in this change.

## Success signal

On the demo:
1. Reception creates a visit.
2. A patient with that token completes a Hindi or English kiosk interview, mixing voice and touch, with at least 3 AI follow-ups.
3. A sheet prints within 60 s showing the complaint history, medicines, allergies, missing info, any alert, and catalogue-only suggested tests with tick boxes.
4. With AI forced off, the same flow prints a Basic sheet.

The extended AI quality suite (interviewer and test-suggestion cases) passes, and so do all existing suites.

## Assumptions

- A4 laser printer, printed silently by the kiosk browser (Chrome `--kiosk-printing`). Thermal receipt printers come later.
- Browser speech synthesis is the default text-to-speech, with a server-side text-to-speech adapter interface for later engines.
- Defaults: follow-up cap 8, test-suggestion cap 6, next-question target 4 s (otherwise the next fixed question is asked).
- Development uses a deterministic mock interviewer and the mock speech engine. Hosted Claude is only exercised through mocked HTTP until the DPA exists.

## Open Questions

- Which tests go in the catalogue? A placeholder list ("Placeholder — not clinically validated") is used until hospital doctors approve one.
- CDSCO position for AI test suggestions printed for patients. The owner accepted this for development; it is required before real patients.
- Should the printed sheet carry the patient's full name (privacy if lost) or only the token and initials? Assumed: name, token and visit date.
