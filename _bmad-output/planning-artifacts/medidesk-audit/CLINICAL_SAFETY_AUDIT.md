# MediDesk AI: Clinical Safety Audit

**Date:** 2026-11-25

**Scope:**
- `CLAUDE.md` §2 clinical rules;
- PRD rev 4: §7, §7.5, §12 and FR-92 to FR-98;
- `docs/clinical-safety.md`;
- the code.

**Method:** static reading of the code.

**Status:** the system is **not cleared for real patients**. The hazard log has no named Clinical Safety Officer (CSO) and has not been accepted.

## 1. §2 clinical safety rules, verified in code

| Rule | Evidence | Verdict | Residual |
|---|---|---|---|
| Original answers preserved; corrections insert new rows | `intake_service.py:342-355`; `intake.py:792-885` (correct = new row with reason; void = flags only) | Verified (app level) | The runtime DB login can still UPDATE/DELETE (Security F-03) |
| AI output is an unapproved draft | `ai_service.py:730-765` (AI label enforced; AI cannot write clinician fields); `report_service.py:951-954` | Verified | |
| Only clinicians approve | `reports.py:25,66-75` | Verified | Any clinician, not only the assigned one (by design) |
| Identity confirmed / content checked / open alerts acknowledged | `report_service.py:938-950,972-980` | Verified | Checkbox attestations; rubber-stamp risk H-12 |
| Recent authentication + MFA step-up | `report_service.py:881-925,969-971` | Verified | 120 min window; step-up skipped without MFA; demo sign-in sets `authenticated_at` |
| Stale version / answer changed blocks approval | `report_service.py:955-965` (409 `answers_changed`) with a row lock | Verified | |
| Statements traceable to answers | `ai_service.py:776-842` (source, quote and question checks) | Verified | Meaning is not checked outside medicines and allergies (H-06) |
| Medicines and allergies verbatim and complete | `ai_service.py:811-865` | Verified | |
| Missing / contradictory shown | `ai_service.py:867-879`; sheet `report_pdf.py:770-778` | Verified | |
| Safety alerts deterministic, never the LLM | `safety_rules.py:14-48`; `questionnaire_engine.py:309-358` | Verified | |
| Placeholder rules labelled; inactive outside demo | `safety_rules.py:184-189` | Verified | A real Facility has **no** rules until clinicians approve them |
| Banned diagnosis / advice / reassurance / triage wording (EN + HI) | `ai_service.py:98-157,842,875-884` | Verified | Substring matching errs safe; see C-06 |
| AI failure never blocks intake | `drafts.py` (Basic Draft) | Verified | |
| Voice never saved without confirmation | `intake.py:405-453`; `voice_service.py:700-708` | Verified | Speech-to-text is still mock |
| "Approved electronically", never "digitally signed" | `report_pdf.py:126-137,329`; grep finds no "digitally signed" | Verified | |
| Suggestions never on the approved PDF | `report_pdf.py:783` (sheet only) | Verified | Shown on the review screen labelled "AI-generated" |

## 2. Kiosk interview guardrails (FR-92 to FR-98)

| FR | Control | Verdict | Gap |
|---|---|---|---|
| FR-92 | Follow-up validator (`interview_service.py:287-412`): one question, length, ending, language, banned terms, identity terms, not "AI as doctor", no repeats, choices | Verified | Patient quotes are exempt from the term checks |
| FR-92 | De-identified payload | Verified | Best-effort redaction |
| FR-93 | 4 s timeout, 3-failure stop, 8-worker pool, busy ≠ failure | Verified | |
| FR-95 | Catalogue four-eyes; only approved entries offered | Verified | |
| FR-96 | Suggestion drop rules (`ai_service.py:162-249,646-727`) | Verified | Test names come from the catalogue; the reason is AI prose |
| FR-97 | Sheet labels on every page; never "approved/verified/signed" | Verified, **weak** | The label is a 6–8 pt English-only footer (C-03) |
| FR-97 | Single-use token, ≤25 s AI wait, reprint marked | Verified | |
| FR-98 | Danger words, whole-token and prefix matching, normalisation, no negation suppression | Verified | Placeholder list; a "Yes" to an AI follow-up never alerts (OQ33) |

## 3. Hazard log status (`docs/clinical-safety.md`)

| Item | Status |
|---|---|
| H-02 missed red flag, H-03 alert not seen (residual 15) | **Open-Blocker, unacceptable band** |
| H-13, H-15, H-17 | **Open-Blocker**; not re-scored after the 2026-11-18 fixes |
| H-08 voice mis-transcription | Blocker if voice is enabled |
| §6 scenario table | Stale: S-09, S-10 and S-11 still "fail today"; the D-fixes are not reflected |
| **Patient Sheet hazards H-K1 to H-K4** | Prose addendum only. No score, no residual band, not in the summary table. H-K4 is still "deferred" although FR-98 is built. No kiosk scenario tests. |
| CSO acceptance | None (draft 0.1) |

## 4. Findings on the current build

| ID | Sev | Finding | Recommendation |
|---|---|---|---|
| C-01 | **High** | **The Patient Sheet works as a de facto paper test order.** Each AI-chosen test has a "Needed" box, followed by a doctor signature line. This conflicts with PRD §12 and with the intended-use statement (§7.2, not yet rewritten); the CDSCO position (OQ30) is open. | Keep `test_suggestion_cap=0` for real patients until OQ30 is answered. Get an opinion that covers the tick-box design. Consider printing "Considerations" without order-style boxes. Rewrite the intended-use statement. |
| C-02 | **High** | Kiosk and sheet hazards are not scored, and five Open-Blockers have not been re-scored. | CSO to score H-K1 to H-K4 and add kiosk scenarios (injection, negated symptom, wrong-language question, sheet read as approved, lost sheet, AI timeout). |
| C-03 | **Medium** | "NOT checked by a doctor" appears only as a small, English-only footer, even on Hindi sheets (`report_pdf.py:442-445,641-645`). | Add a bold, bilingual banner box on every page header, and consider a watermark. |
| C-04 | **Medium** | An empty Medicines or Allergies section prints "Nothing recorded", which can be read as "no allergies" (`report_pdf.py:762-768`). | Distinguish "Patient said none" from "Not answered — ask the patient". |
| C-05 | **Medium** | Approval assurance: any clinician may approve; 120 min re-authentication window; step-up skipped without MFA. | Require `mfa_required` at go-live; consider assigned or department clinicians only; shorten the window. |
| C-06 | Medium–Low | Text from AI-written follow-up questions counts as verbatim source in draft validation, so quoting it escapes the banned-term check (`ai_service.py:753-754`; `filter_suggestions` already avoids this). | Exempt only answers and fixed questionnaire text. |
| C-07 | Medium | Free-text red-flag coverage is a placeholder list that does not run outside demo mode. | Make an approved danger-word rule a go-live gate per department; decide OQ33. |
| C-08 | Low | Banned-term substring matching is only a backstop; meaning is not checked (H-06). | Keep the AI shadow phase and the SM-2 measurement. |
| C-09 | Low | Record immutability is app-level only (see Security F-03). | DB triggers. |
| C-10 | Info | Wording rules hold: "approved electronically", unkeyed fingerprint, no "signed" claim. | Keep. |

## 5. Proposed scope expansion (owner request of 2026-11-25, not built)

### 5.1 Conflicts with PRD rev 4

| Proposed feature | Conflicts with |
|---|---|
| Doctor-entered diagnosis | §12 "No diagnosis, differential"; §7.2 intended use |
| Doctor-written signed prescriptions | §7.1 "never prescribes"; §12 "No prescriptions or e-prescribing"; §12 and `CLAUDE.md` §2 "No 'digitally signed' claims; no Aadhaar eSign or DSC" |
| Doctor-approved test orders | §7.1 "orders tests" forbidden; §12 "No test ordering", "No laboratory module" |
| HOD access to department clinical records | No department access model (Security F-04); DPDP purpose limitation |
| Appointment scheduling | §12 "No appointment booking in the pilot" |
| Follow-up plans | §7.1 (the system never decides follow-up); acceptable only if doctor-authored after a scope change |

Each feature needs:
- a PRD revision;
- a new intended-use statement;
- a fresh CDSCO software-as-a-medical-device assessment (§7.2);
- new hazard-log entries.

Together they move the product from an **intake assistant** to an **EMR / CPOE system**, which is a different regulatory and liability class. CPOE means computerised provider order entry.

### 5.2 Required controls per feature

| Feature | Key hazards | Required controls |
|---|---|---|
| Diagnosis | Wrong diagnosis; AI text leaking in; wrong patient or version; a patient reading it as final | Clinician-only field, never AI pre-filled (validator rejects AI text). Coded vocabulary (ICD-10/11 or SNOMED CT) with certainty (provisional / confirmed). Versioned amendments with a reason. Kept visually separate from AI and patient-reported content. |
| Prescription | Wrong drug, dose or route; look-alike names; allergy or interaction missed; duplicate therapy; paediatric dosing; altered after issue; controlled drugs | **A separate document** with its own lifecycle (draft → signed → cancelled). **No AI pre-fill or AI drug suggestions.** Patient-reported medicines and allergies shown verbatim beside the form, with an explicit allergy review ("NKDA" vs "not asked"). Drug master (generic names first) with structured dose, unit, route, frequency, duration and quantity, and sanity checks. Licensed interaction and allergy knowledge base, **or a clear statement that no checking is done**. Paediatric weight required. Amendment = cancel and reissue. Rx number, prescriber name, qualification and State Medical Council registration number. MFA at signing. Audit of view, print and cancel. Paper downtime fallback. |
| Prescription signing | Pharmacy refuses the Rx or it is legally invalid; repudiation | IT Act 2000 s.3/3A recognises only DSC or Aadhaar eSign. "Approved electronically" plus a fingerprint is **not** an electronic signature. Options: (a) print and wet-sign, consistent with today's rules; (b) eSign or DSC through a licensed ESP or CA, which **reverses** `CLAUDE.md` §2 and PRD §12 and needs an owner decision. Also relevant: NMC Professional Conduct Regulations 2023 (generic names), Drugs & Cosmetics Rules (Schedule H/H1/X), NDPS (block controlled drugs), Telemedicine Guidelines 2020 if any remote consult is involved. **To be confirmed by counsel.** |
| Test orders | AI suggestion turning into an order without review; wrong patient; order lost with no lab module; result never reviewed | Orders created only by an explicit clinician action per test (no "accept all"; no auto-conversion). Status lifecycle; printed requisition with identifiers; ordering clinician with MFA; cancel or amend with a reason. **Result ownership and follow-up tracking**, otherwise an "ordered but never reviewed" hazard is created. **One ordering channel only:** retire the Patient Sheet tick boxes or make them non-order (C-01). |
| HOD access | Over-broad access; non-care use; no trail | Department-scoped RBAC (F-04). Purpose captured. Read-only by default. Every view audited and reportable. Break-the-glass with review. Access ends on role change. |
| Appointments | Wrong patient; double booking; urgent need hidden behind the next free slot; queue read as triage | No urgency ordering. Identity match at booking. Conflict detection. Cancellation audit. Message that a booking is not a clinical assessment. |
| Follow-up plans | Plan not carried out; ambiguous instructions; AI wording read as advice | Doctor-authored only. Structured (what, when, who). Due and overdue tracking with an owner. Reviewed translations. Versioned. Printed on the doctor's document, never on the AI sheet. |

### 5.3 Cross-cutting prerequisites before building any of 5.2

1. A PRD revision with the owner reversing the §7.1 and §12 non-goals, a new intended-use statement, and a CDSCO opinion.
2. An electronic-signature decision: wet signature, or eSign/DSC. Update `CLAUDE.md` §2 to match.
3. A separate data model: the intake report (patient-reported and AI draft) versus the clinician record (diagnosis, Rx, orders, plan). **The AI never writes to the clinician record.**
4. Department RBAC with access audit (F-04) and DB-level immutability (F-03), **before** any legal clinician records exist.
5. Hazard-log extension, scenario tests, CSO acceptance, and a records-retention policy (minimum 3 years).
6. A drug knowledge-base decision. Without one, the system must clearly state that it performs no interaction or allergy checking.
