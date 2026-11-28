# MediDesk AI: Missing Features

Gap analysis of the owner's "Master Project Update Prompt" (2026-11-25), Parts 3 and 4, against the verified code. **The prompt text received was cut off in Part 4, Step 10** ("Reception should see …"). Steps 10 onward and any later parts were not received and are not analysed.

Legend:
- **Built**
- **Partial**
- **Missing**
- **Conflict** (contradicts a current PRD non-goal or clinical-safety rule: needs an owner decision, a PRD revision and a regulatory and CSO review before it is built; see `CLINICAL_SAFETY_AUDIT.md` §5)

## Part 3: Roles

| Requested | Status | Notes |
|---|---|---|
| 3.1 Registration Staff: register, search, verify identity, update demographics, department, assign doctor, create Encounter, token, slip, QR, queue | **Built** | |
| 3.1 Schedule / reschedule / cancel appointments; view appointment status | **Missing** | No appointment model (D1). PRD §12 lists appointment booking as a pilot non-goal. |
| 3.1 Mark arrival / sent to kiosk / waiting for doctor / checked in / departed | **Missing** | No such statuses (D2) |
| 3.1 Must not prescribe, diagnose, approve tests or edit approved records | **Built** (by absence and by role checks) | Reception sees every department (F-04) |
| 3.2 Patient: token or QR, identity check, language, consent, answer (text / touch / voice), review, correct, submit, sheet | **Built** | Voice is mock-only |
| 3.2 Patient: view appointment instructions | **Missing** | Depends on appointments |
| 3.3 Doctor: queue, open visit, read original answers and AI draft, missing / contradictions, edit documentation, approve with audit, print | **Built** | Department scoping missing (R1, F-04) |
| 3.3 Doctor: examination findings | **Missing** | Free-text clinician note only |
| 3.3 Doctor: record diagnosis | **Conflict** | PRD §12 / §7.2 |
| 3.3 Doctor: prescription with dose and duration, sign, print | **Conflict** | PRD §7.1 / §12; "never digitally signed" rule; IT Act signature question |
| 3.3 Doctor: order investigations; approve or reject suggested tests electronically | **Conflict** | PRD §7.1 / §12; C-01 (paper tick boxes already act like orders) |
| 3.3 Doctor: follow-up plan; close the Encounter | **Missing** (plan **Conflict**) | No close status; follow-up plan conflicts with §7.1 unless doctor-authored after a scope change |
| 3.4 HOD role and dashboard (queue, appointments, workload, availability, statistics, audit summaries, exports, department configuration) | **Missing** | No role, no department RBAC (F-04), no analytics. Access to clinical records needs a DPDP purpose policy. |
| 3.4 Versioned amendments instead of silent changes | **Partial** | Report versions plus re-review exist; there is no amend-after-approval flow and no demographic history |
| 3.5 Facility Admin: profile, departments, users, roles, questionnaires, languages, system health | **Built** | |
| 3.5 Facility Admin: configure kiosks, configure printers, manage appointments | **Missing** | No kiosk or printer registry |
| 3.6 Technical Admin: infrastructure, database, AI, backups (through the health-check script), technical audit, no patient access | **Partial** | Status page has no backup, kiosk or printer health; **TA lands on a no-access page (F-1 bug)** |

## Part 4: Workflow steps 1–9 (+10 partial)

| Step | Status | Gaps |
|---|---|---|
| 1 Arrival: search, verify, register, Patient ID; no Aadhaar | **Built** | Weak duplicate matching (D5); Aadhaar is not collected, but patients can type it into free text (D10) |
| 2 Appointment and department: department, doctor, slot / walk-in, visit type, date / time; prevent duplicate Encounters | **Partial** | Department and doctor: built. Slot, visit type, date and time: **missing** (today only). Duplicate-Encounter prevention: **missing** (D6). |
| 3 Token: token number, Encounter ID, intake code, QR, slip without clinical data, atomic | **Built** | Kiosk destination on the slip: missing (no kiosk registry) |
| 4 Kiosk: welcome, EN/HI (+ regional), QR or code, staff help, minimum identity display | **Partial** | No QR scanner on the kiosk (code typed only). The welcome text differs from "Welcome to MediDesk AI". Regional languages fall back to English (F-5). The masked name / "not me" step is planned (FR-5). |
| 5 Consent with manual intake path on decline | **Built** | The notice text needs legal review |
| 6 Interview: one question at a time, plain language, text / touch / voice, read-aloud, transcript confirm, guarded AI follow-ups, fallback | **Built** (mock AI / STT) | |
| 6 Fixed questions 1–13 | **Partial** | Present: main problem, duration, change, associated symptoms, previous episodes, medicines, allergies, conditions and operations (combined), anything else, danger signs. **Missing as fixed questions:** "where is the problem" (AI follow-up only) and **family history** (not asked at all). Adding them needs a new questionnaire version plus clinical approval. |
| 7 Review: show, correct, missing, Don't know, Prefer not to answer, confirm; preserve originals | **Built** | |
| 8 AI Intake Draft with demographics, IDs, token, department, complaint, history, medicines, allergies, conditions, missing / unclear / contradictory, references, alerts | **Built** | The exact label "AI-GENERATED INTAKE DRAFT — NOT A DIAGNOSIS — NOT A PRESCRIPTION — NOT APPROVED BY A DOCTOR" is not used verbatim; current labels differ. |
| 9 Patient Sheet (preserve), zero-suggestion fallback | **Built** | C-01, C-03, C-04 |
| 10 Reception queue update after submit | **Built** as far as received | Status moves to awaiting review; the rest of Step 10 was not received |

## Missing items not tied to a clinical-safety conflict

These could be planned without reversing a PRD rule:
1. Appointment / slot model with arrival tracking (reverses the PRD §12 pilot non-goal, which is low clinical risk).
2. Extended visit lifecycle: arrived, sent to kiosk, waiting for doctor, in consultation, completed / departed, close visit.
3. Duplicate-Encounter guard.
4. Department-scoped RBAC and the HOD role and dashboard (read-only, audited).
5. Kiosk and printer registry with heartbeat and health on the status page.
6. Family-history and location questions in a new questionnaire version.
7. Bug fixes: Technical Admin landing page (F-1); production compose environment variables (Deployment F-01).
8. Security fixes: demo flag defaults (Security F-01); SQL parameters in logs (F-02); DB-level immutability (F-03).
9. Regional-language UI strings.
10. Examination-findings section, clinician-authored and with no AI.

## Conflicts needing an owner decision before any design

Diagnosis entry, signed prescriptions, electronic test orders, follow-up plans, and HOD access to clinical records. `CLINICAL_SAFETY_AUDIT.md` §5 lists the controls and prerequisites for each:
- PRD revision;
- intended-use statement;
- CDSCO opinion;
- electronic-signature decision (wet signature or eSign/DSC);
- separate clinician-record data model;
- licensed drug knowledge base;
- hazard-log entries.
