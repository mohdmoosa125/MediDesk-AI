- source_spec: `_bmad-output/specs/spec-kiosk-ai-interview/stories/2-kiosk-conversation-screen.md`
  summary: Deterministic safety rules do not evaluate free-text answers (complaint or AI follow-ups), so a red flag typed in free text raises no alert.
  evidence: Rules are keyed by questionnaire question ids; danger signs are covered only by the fixed core question. Needs a clinician-approved free-text keyword rule design.
- source_spec: `_bmad-output/specs/spec-kiosk-ai-interview/stories/1-guardrailed-ai-interviewer-backend.md`
  summary: Timed-out provider calls leave their worker thread running (draft and interview paths share `_call_with_timeout`).
  evidence: `shutdown(wait=False)` abandons the future; needs a shared bounded executor or SDK timeouts below the future timeout.
- source_spec: `_bmad-output/specs/spec-kiosk-ai-interview/stories/1-guardrailed-ai-interviewer-backend.md`
  summary: Turning on `kiosk_interview_enabled` gives no feedback when the interviewer cannot run (quality gate / region / provider); show it on the facility card and system status (story 6).
  evidence: PATCH /facility accepts the switch; runtime falls back silently with an audited `quality_gate` reason.
- source_spec: `_bmad-output/specs/spec-kiosk-ai-interview/stories/1-guardrailed-ai-interviewer-backend.md`
  summary: Update CLAUDE.md decisions, docs/clinical-safety.md (new hazard: AI text shown to patients without a clinician), docs/threat-model.md (prompt injection through answers each turn) and consent wording (story 6).
  evidence: The owner's 2026-11-18 decisions reverse "no AI chat"; the paperwork must follow.
- source_spec: `_bmad-output/specs/spec-kiosk-ai-interview/stories/5-printed-patient-sheet.md`
  summary: Unused kiosk sheet-token rows in printed_sheets are never purged.
  evidence: Each kiosk submit inserts a row; expired unused ones remain. Add to housekeeping.
- source_spec: `_bmad-output/specs/spec-kiosk-ai-interview/stories/7-interview-housekeeping.md`
  summary: The sheet-token purge query on `printed_sheets` has no supporting index.
  evidence: It filters on printed_by_kind, token_used_at IS NULL and token_expires_at; consider a partial index (token_expires_at WHERE token_used_at IS NULL) in a later lead migration.
- source_spec: `_bmad-output/specs/spec-kiosk-ai-interview/stories/8-free-text-danger-sign-rules.md`
  summary: A "Yes" (or similar) choice to an AI follow-up such as "Did you faint?" cannot trigger a free-text rule; only the patient's own words or a choice label containing the phrase match.
  evidence: Deliberate: AI-written question text must not drive deterministic alerts. Clinicians should cover such danger signs with structured questionnaire rules (e.g. the core urgent-symptoms question).
- source_spec: `_bmad-output/specs/spec-kiosk-ai-interview/stories/8-free-text-danger-sign-rules.md`
  summary: Alert dedupe is per rule id (not per rule_key across versions) and the open-alert check + insert relies on the existing (encounter_id, rule_id) partial unique index.
  evidence: A new approved version of the same rule_key can open a second alert for the same visit; deduping by rule_key atomically needs a new partial unique index (lead migration).

## From story 9 review (2026-11-25)
- Romanised Hindi banned terms (F4) apply to the kiosk interviewer only; draft and suggestion validators do not use them yet (would need a new draft prompt version + hosted quality run; risk of false positives on patient Hinglish).
- "jaldi" not banned (no जल्दी in the Hindi list); clinical/linguistic review of urgency terms needed.
- Number pairing (F3) checks answer choices only, not question text.
