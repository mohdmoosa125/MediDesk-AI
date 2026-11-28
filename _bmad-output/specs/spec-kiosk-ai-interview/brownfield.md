# Brownfield notes: what exists and where this change plugs in

Reuse; do not rebuild. See `CLAUDE.md` for the full system.

| Need | Existing piece | Change |
| --- | --- | --- |
| Token, kiosk start, consent, language, idle reset | `/kiosk`, `intake_service`, `consent_records` (scope intake/voice), server idle expiry 10 min | Consent text gains AI-conversation + printing lines; a Facility switch `kiosk_interview_enabled` |
| Fixed questions, branching, answer states | `questionnaire_engine`, `intake_answers` | Core questions stay. AI follow-up turns are stored separately (new table, e.g. `interview_turns`: session, seq, generated question text, language, choices, answer link, status, reason codes), not as fake questionnaire ids |
| Voice capture + confirm | `voice_service`, STT adapters, `VoiceInput` | Reused for follow-up answers (voice transcript linked to the turn) |
| Spoken questions | none | TTS: browser `speechSynthesis` first; adapter interface for a server engine later |
| Chat-style UI | Chat view in `IntakeFlow` | Kiosk conversation screen builds on it |
| AI provider adapters, gate, residency, de-identification | `ai_base`, `ai_anthropic`, `ai_service` (payload, `validate_output`, banned terms), `ai_quality` | New interviewer call (`next_question`) and a test-suggestion field. New prompt version → the quality gate needs a new run |
| Safety alerts | `safety_rules`, Alert Station | Unchanged; also evaluated on core answers in AI mode |
| Report draft | `drafts`, `report_service`, content shape `{fields, missing, contradictions, summary,…}` with Statement provenance | Payload includes follow-up turns; content adds `suggested_tests[]` |
| PDF | `report_pdf` (shaped header/footer, fingerprint) | New "patient sheet" PDF variant (unapproved draft, wording in `printed-sheet.md`) |
| Test catalogue | none | New Facility table with draft → approved (four-eyes, as questionnaires/rules), placeholder list seeded in demo |
| Background AI | `ai_jobs` worker | The report for printing is produced inline with a time limit (≤ 30 s), then Basic. The worker may still refine the staff-screen version later; printed content is fixed per printed version |

## Prior decisions this change overrides (owner, 2026-11-18)
- "PDFs only after clinician approval": the patient sheet is printable unapproved, with the mandatory labels. The approved-report PDF is unchanged.
- "AI does not suggest tests": allowed only via the approved catalogue, as suggestions on paper.
- "Scripted intake, no AI chat": AI-written follow-up questions are allowed under `interview-guardrails.md`.
