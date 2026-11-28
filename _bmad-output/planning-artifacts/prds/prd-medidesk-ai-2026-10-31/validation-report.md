# Validation Report — MediDesk AI PRD

- **PRD:** `_bmad-output/planning-artifacts/prds/prd-medidesk-ai-2026-10-31/prd.md` (validated: revision 2; fixes applied as revision 3)
- **Rubric:** `.claude/skills/bmad-prd/assets/prd-validation-checklist.md`
- **Run at:** 2026-11-18T06:30+05:30
- **Grade (revision 2, as reviewed):** Poor — the adversarial safety/security reviewer raised 8 critical findings; the rubric walker alone would grade it Fair (no broken dimension, 6 high findings).

## Overall verdict

Revision 2 is a substantive, honest PRD with a sharp thesis ("pre-consultation intake, on-premise, every line traceable"), sourced regulatory content, mostly testable consequences, real counter-metrics, stop criteria and an owned Open Questions table; its IDs are clean. Three things put the pilot and story creation at risk: it did not say which of its ~59 [Planned] items block the shadow pilot; a few load-bearing requirements contradicted each other or the code (Encounter Status table, Two-Step Sign-In scope for report approvers, a per-Department "leave Demo Mode" gate); and its brownfield build labels had drifted from the verified build in both directions.

The extra reviewers sharpen that picture. The build-state and adversarial reviewers found the PRD was behind the project's own safety file: several FRs still described the vulnerable behaviour the 2026-11-18 fix round removed (per-username lockout, presence = "signed in", correction handling only after approval, MFA only for admins/approvers, hosted-AI gate only at enable time), so a rebuild to the PRD would reintroduce those defects; the go-live gate ignored the hazard log; and several statements over-claimed ("approved route", "not triage", prompt injection "no effect", "Voice — patient confirmed"). The research reviewer found the load-bearing facts mostly right but flagged missing re-check dates, a self-contradicting Bedrock profile rule, uncaveated Sarvam advice and an inconsistent speech acceptance test.

**Revision 3** applies the clear, low-risk fixes (see `.memlog.md` and PRD §17). Status stays **draft**: findings that need clinical, legal or product decisions remain open (Open Questions 19–29), the hazard log has not been accepted by a Clinical Safety Officer, and the polish pass has not been run.

## Dimension verdicts (rubric, revision 2)

- Decision-readiness — adequate
- Substance over theater — strong
- Strategic coherence — adequate
- Done-ness clarity — adequate (low end)
- Scope honesty — adequate
- Downstream usability — adequate
- Shape fit — adequate

## Findings by severity

Counts cover the rubric, adversarial and research reviewers; the build-state reviewer (`review-build-state.md`: 26 stale labels, 27 missing requirements, 18 contradictions) is summarised inline.

Status key: **Fixed** (rev 3 text) · **Partly** (rev 3 text plus an open question) · **Open** (needs a human decision or deliberately not changed).

### Critical (8, all from the adversarial reviewer)

**[Adversarial]** Go-live gate ignores the hazard log (§11.1, §11.2, FR-88, §7.1). — **Fixed:** §11.2 item 14, phase 2 entry, §7.1 path corrected to `docs/clinical-safety.md`.
**[Adversarial]** FR-88 is a status display defined against a non-existent per-Department Demo Mode. — **Fixed:** per-Department live switch, 409 `department_not_live` [Planned — pilot blocker].
**[Adversarial]** FR-1 specified the per-username lockout (D-3); admin unlock tagged Planned. — **Fixed:** per-device model and unlock written as built; patient-VLAN route restriction added to §10 as [Planned].
**[Adversarial]** MFA scope excluded report approvers (FR-67, NFR-8, §11.2 #9). — **Fixed:** all Clinicians; FR-69 states the consequence.
**[Adversarial]** Corrections before approval left a stale approvable draft (FR-38, FR-81). — **Fixed:** rebuild + 409 `answers_changed` + row lock (FR-37, FR-38, FR-81).
**[Adversarial]** Responder presence = "signed in"; Alert Station lifetime undefined. — **Fixed:** 2-minute request window excluding MFA-pending sessions; 24 h station limit. (2 min vs S-08's 1 min: CSO to align.)
**[Adversarial]** H-03 blocker controls tagged Planned with no gate. — **Fixed:** tagged [Planned — pilot blocker]; phase 2 entry requires them.
**[Adversarial, HUMAN DECISION]** Shadow-phase AI evidence can be bypassed (Basic Drafts make SM-2 trivially 0). — **Partly:** NOTE FOR PM in §11.1; Open Question 21.

### High (23; rubric 6, adversarial 13, research 4 — build-state items listed separately)

**[Rubric]** No pilot-blocking classification for [Planned] work (§13.1, §0.2, §11.1). — **Fixed:** new tag and phase 2 entry rule.
**[Rubric]** Core value (SM-12) never gates the pilot. — **Partly:** SM-12 in phase 2 exit; target is Open Question 25.
**[Rubric]** Encounter Status table contradicts FRs and code. — **Fixed:** regenerated from `encounter_status.ALLOWED`.
**[Rubric]** Two-Step Sign-In skips report approvers. — **Fixed** (see critical).
**[Rubric]** FR-88 cannot be built as written. — **Fixed** (see critical).
**[Rubric]** Build labels drifted from `CLAUDE.md`. — **Fixed:** §0.2 and headings re-derived.
**[Build-state]** FR-1 lockout and unlock; Alert Station scope; idle timer and polling; presence; MFA scope; §0.2 verified line; deployment labels; answer-change handling; FR-74 per-run gate; FR-50 refusals; FR-57 retention (7 stale-label + 9 missing-requirement highs). — **Fixed.**
**[Build-state]** Least-privilege DB logins and egress allow-list had no requirement. — **Fixed:** FR-89, FR-90.
**[Adversarial]** No residual-risk statement. — **Fixed:** §7.5.
**[Adversarial, HUMAN DECISION]** Alarm optional and single-beep; escalation over-claimed. — **Partly:** Planned — pilot blocker alarm; escalation described as display-only; out-of-band escalation is Open Question 24.
**[Adversarial]** Facility Admin can retire a rule alone; no author/approver separation in PRD. — **Fixed:** four-eyes written as built; retirement approval [Planned — pilot blocker].
**[Adversarial]** FR-39 claimed Don't Know / Needs Help conditions not built; free-text blind spot hidden. — **Fixed:** labelled Planned — pilot blocker; FR-35 label; §7.5.
**[Adversarial, HUMAN DECISION]** One admin can take over an approver's identity (T-07). — **Open:** Open Question 26; reset notification [Planned].
**[Adversarial, HUMAN DECISION]** Identity confirmation at approval unworkable after the visit. — **Open:** Open Question 22.
**[Adversarial]** Patient identity edits do not invalidate approved reports. — **Fixed:** FR-13 [Planned].
**[Adversarial]** FR-45 overstated identity on every page; Devanagari header broken. — **Fixed:** labelled Planned; §7.5.
**[Adversarial]** Prompt-injection over-claim; no support check outside medicines. — **Fixed:** FR-32 narrowed; FR-30 numeric support check [Planned — before hosted AI].
**[Adversarial]** "Approved" hosted route; enable-time-only gate; no egress requirement. — **Fixed.**
**[Adversarial, HUMAN DECISION]** "Voice — patient confirmed" over-claims for low-literacy users. — **Partly:** noted in FR-54/UJ-8; Open Question 20.
**[Adversarial, HUMAN DECISION]** "Not triage" is a legal conclusion. — **Fixed wording;** decision remains Open Question 4.
**[Adversarial, HUMAN DECISION]** Translation controls not in the gate (H-15). — **Partly:** FR-21 translation records [Planned — pilot blocker]; Open Question 27.
**[Research]** No re-check dates. — **Fixed:** §0.1 register.
**[Research]** FR-74 banned the profile type it recommends. — **Fixed.**
**[Research]** Sarvam recommended without caveats. — **Fixed** (§6, OQ13, addendum).
**[Research]** Speech acceptance test inconsistent/incomplete. — **Fixed** (FR-60, SM-13, §11.2 #11).

### Medium (52)

Most medium findings were fixed in revision 3: certificate lifetimes and TLS warning (§10, FR-49); FR-70 HPR ID and PDF hash; CDSCO qualifiers (§9.4); citation tags; FR-56 citation; phishing-resistant factor named (FR-91, OQ19); SPDI written consent (§9.1, §11.2 #1); DPDP compression and SDF duties (§9.1, OQ2); FR-79 affected-patient export; lawful guardian and child-data limits (§9.1, NFR-11); Hinglish voice path (FR-53, conditional); FR-74 processor terms recorded; voice engine recorded per answer (FR-54); report states and glossary drift (§3, §4.9); quality-gate definition (FR-33); FR-86/FR-87/FR-88 consequences; missed-alert definition and stop criteria (§11.1); negative acceptance scenarios (§13.3); NFR-1 peak sizing note; content_checked server-side (FR-68); empty contradictions label (FR-35); conservative minor rule (FR-18); server idle limits (FR-24); audio retention per consent and key separation (FR-57); hosted STT gate (FR-60, Planned); background polling (FR-1); fingerprint limits (FR-71, OQ23); NFR-16 site-loss RPO; audit-trail limits and FR-89 (FR-46); host administrator access (§10, §7.5); stale paper copies (FR-38, Planned); UJ planned steps labelled; Care-Team Messages bet stated.
**Open (not changed):** shared Alert Station attribution and "patient located" on resolve (B-2, B-5 → OQ28); FR-24 behaviour after a mid-session help request (behaviour not verified in code); FR-83 consequences; two-step enrolment token (added as [Planned] only); recovery-code hashing (kept per prior decision; flagged for architecture); phone channel disabled until a trusted certificate (added as [Planned], depends on OQ5).

### Low (32)

Mostly fixed: file references (`review-*-rev1.md`, `docs/clinical-safety.md`); test counts; Assumptions Index roundtrip and sourced figures moved to research-derived defaults; FR-11 page size; FR-55 silence phrases; FR-64/§13.1 docs status; WER range; clip-limit note; read-aloud trade-off; retention anchor; §9.5 "no AI" planned; logs-in-India dispute; voice cost note; ABDM HFR/HPR and sandbox rule; addendum GPU figure and stale §A; chat-view "nobody is reading" line; urgent-message shortcut; split metrics by view.
**Open:** NFR numeric order within sections and SM-12 position (cosmetic); "Realizes" lines for §4.13–§4.23; role lists in FR text vs §8.1 (FR-3 makes §8.1 authoritative); NOTE FOR PM density.

## Mechanical notes

- FR-1…FR-91 contiguous and unique (FR-89–FR-91 added in §4.23 to keep document order monotonic); NFR-1…NFR-31 unchanged; Open Questions 1–29.
- NFRs remain out of numeric order inside §5 sections; SM-12 still listed between SM-3 and SM-4 (cosmetic, left).
- Assumptions Index re-synced; three sourced figures moved to "research-derived defaults".
- Source-document inconsistencies found by the build-state reviewer (CLAUDE.md migration state, "50 global cap" wording, stale MFA scope in CLAUDE.md §4, clinical-safety S-08 1-minute expectation vs 2-minute presence window, threat-model §11/§12 staleness) were **not** edited — outside the PRD folder.

## Reviewer files

- `review-rubric.md`
- `review-build-state.md`
- `review-adversarial-safety.md`
- `review-research-alignment.md`
- Earlier (revision 1): `review-rubric-rev1.md`, `review-adversarial-safety-rev1.md`, `reconcile-blueprint.md`, `reconcile-master-prompt.md`
