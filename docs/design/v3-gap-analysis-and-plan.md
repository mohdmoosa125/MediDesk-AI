# MediDesk AI v3: gap analysis and phased plan

Date: 18 Nov 2026 · Status: **proposal, waiting for approval before major changes**

> **Scope change (18 Nov 2026, owner decision): the Laboratory module (test orders, sample barcodes,
> lab results, OCR of lab reports, lab verification, doctor review of results) is REMOVED from v3.**
> Decisions R3 and R4 and phase G no longer apply. Patients can still upload previous reports as
> documents (phase H1); they are stored and shown to the doctor, without OCR or extracted values.
Input: the "Master development prompt" (v3 brief), `WORKING.md`, `docs/deployment.md`, `CLAUDE.md`.

---

## 1. Summary

About **half of the v3 brief already exists and is tested**:
- reception and registration
- QR / kiosk / staff-assisted intake in Hindi and English
- chat-style text view
- voice answers with transcript confirmation
- deterministic safety alerts with an Alert Station
- AI draft with traceability and a Basic Draft fallback
- doctor review, edit, reject and approve with step-up and a fingerprint
- PDF
- audit log
- MFA and security keys
- backups and on-prem packaging
- load test

The big missing pieces are:
1. **Spoken questions (text-to-speech)** and a **hands-free voice conversation** mode on top of the
   existing engine.
2. **Laboratory module**: doctor test orders, sample barcodes, result entry or upload, OCR, staff
   verification and doctor review.
3. **Document uploads** (patient's previous reports) and a **consolidated patient record**.
4. **Vitals and medical-device data** (manual entry first, device adapters later).
5. **FHIR R4 export** (ABDM readiness only, no certification claims).
6. **Hardware packages and BOM** with current Indian prices (needs supplier quotes).
7. Smaller items:
   - explicit pause and resume
   - alert severity levels
   - configurable retention
   - questionnaire sections for lifestyle, diet and women's health
   - lab and nurse roles

Two requirements in the brief **conflict with the project's binding safety rules** if read
literally. Section 2 shows how I propose to meet them without relaxing those rules.

---

## 2. Requirements that need an interpretation (please confirm)

| # | Brief says | Risk if taken literally | Proposal |
| --- | --- | --- | --- |
| R1 | "Understands the patient's response… **generates an appropriate next question**" | An LLM choosing or wording questions is uncontrolled; it can drift into advice or triage, and every patient gets different questions. That conflicts with "controlled, clinically reviewed questionnaire" in the same brief and with CLAUDE.md §2. | The **next question is always chosen by the clinician-approved questionnaire engine** (existing branching `show_if`, extended with follow-up rules). The conversation *feels* natural: questions are spoken, answers are listened to, read back and confirmed, then the next question follows. The LLM is used only **after** submission (draft report), as now. Optional later: the LLM may *extract* structured fields (e.g. duration "3 din") from a free answer, shown to the patient for confirmation, never as a new question. |
| R2 | "Real-time voice conversation… natural back-and-forth" | Hindi STT error rates are 18–72 % in OPD conditions (research). Unconfirmed speech would put wrong medicines and allergies into records. | **Hands-free mode with confirmation.** The question is spoken (TTS) → the microphone opens automatically → end of speech is detected → the transcript is read back ("You said …. Is that right?") → the patient confirms by voice ("haan / yes") or by button → the next question. Every answer is still shown on screen and confirmed. Medicines and allergies always need an on-screen confirmation. |
| R3 | "Doctor orders / authorises tests", "prescriptions if entered by clinician" | Moves the product from documentation towards clinical ordering (CDSCO SaMD scope, e-prescription rules). | **Test orders: yes**, as a clinician-entered record (who, what, when), with no AI suggestions. **Prescriptions: not in v3.** Only an "external prescription document" upload is supported; e-prescribing needs separate legal review. |
| R4 | "OCR extracts lab values… abnormal flag" | Auto-interpretation of results. | OCR output is a **draft that lab staff must verify field by field** against the document image. The abnormal flag is **copied from the lab report**. A computed "outside the printed reference range" marker is shown separately and labelled as computed. No interpretation text anywhere. |
| R5 | Kiosk webcam | Camera use is a privacy risk. | No camera in the patient flow. The webcam is optional hardware, with a shutter, for QR scanning only. No video, no face analysis (as the brief says). |

---

## 3. Gap analysis by module

Legend: ✅ exists and is tested · ◐ partial · ❌ missing.

### A. Reception and registration
| Requirement | Status | Gap / work |
| --- | --- | --- |
| Register, search, duplicate warning | ✅ | — |
| Patient ID, visit, token, department | ✅ | Show the visit number explicitly on the slip |
| Assign doctor | ◐ | `assigned_clinician_id` exists; add "assign doctor" on visit creation and a "my patients" filter |
| Secure short-lived QR (random code, no medical data) | ✅ | — |
| Barcode/QR scanner input at reception | ❌ | Scanner = keyboard wedge: patient-number search field accepts scans; print a barcode on the slip |

### B. Assessment station
| Requirement | Status | Gap / work |
| --- | --- | --- |
| Phone (QR), kiosk, staff-assisted | ✅ | — |
| Simple UI, progress, instructions | ✅ | WCAG audit done |
| Start / **pause / resume** | ◐ | Answers survive expiry and staff can reissue a code. Add an explicit "Pause" (session kept, code still valid within its TTL) and "Resume" on the same QR |

### C. Voice and text conversation
| Requirement | Status | Gap / work |
| --- | --- | --- |
| Text conversation, one question at a time, edit and review previous answers | ✅ | Chat view with "Change" |
| Resume incomplete assessment | ◐ | See B |
| Speech-to-text, transcript shown, edit before confirm | ✅ | Mock engine only; a real engine must be chosen and benchmarked (tool exists) |
| **Text-to-speech (questions spoken)**, replay, mute | ❌ | New TTS adapter (see §5) plus a player with replay / mute / stop |
| Hands-free turn-taking: end-of-speech detection, read-back, voice confirm | ❌ | New "voice conversation mode" (R2) |
| Switch voice ↔ text without losing state | ◐ | Answers already share one session; add a mode toggle that keeps the position |
| Repeat question, correct answer, pause | ◐ | Correct ✅; repeat and pause are new |
| Live microphone / listening status | ✅ | Extend with level meter and "listening / thinking / speaking" states |
| Hindi + English | ✅ text, ◐ voice | Hindi TTS voice quality on kiosks needs testing |
| Separate answer origins (patient / AI / missing / unverified / clinician) | ✅ | Already in the draft model |

### D. Safety alerts
| Requirement | Status | Gap / work |
| --- | --- | --- |
| Deterministic configurable rules, alert dashboard, timestamps, audit, escalation | ✅ | — |
| **Severity levels** | ◐ | Add a `severity` field (e.g. critical / high / routine) to rules and alerts, with clinician-approved wording |

### E. AI documentation
| Requirement | Status | Gap / work |
| --- | --- | --- |
| Structured draft, source references, verbatim wording, no invention, editable, draft until approved | ✅ | — |
| Sections: family, lifestyle, diet, women's health, documents provided, observations | ◐ | Questionnaire sections and draft fields to add (sample wording, needs clinical approval); "documents provided" after module H |

### F. Doctor workstation
| Requirement | Status | Gap / work |
| --- | --- | --- |
| Queue, search, report, original answers, voice transcripts, alerts, edit, reject / clarify, approve with authenticated record, print, audit | ✅ | — |
| Previous visits | ◐ | Patient profile lists visits; add links to earlier approved reports from the review page |
| Uploaded documents, lab results in the review | ❌ | Modules G/H |

### G. Laboratory (all new)
- Test catalogue (per Facility)
- Doctor test order (clinician only)
- Sample ID with printable barcode
- Lab worklist
- Result entry (manual or structured)
- Document upload, OCR draft, field-by-field verification
- Doctor "reviewed" acknowledgement
- Results linked to the patient record

### H. Consolidated record (new)
A patient timeline combining:
- visits
- intake answers
- conversation transcripts (per retention policy)
- approved reports
- test orders and results
- uploaded documents
- vitals
- approval history

Access by role and department, and every view is audited.

### Hardware / devices
| Item | Status | Work |
| --- | --- | --- |
| Server sizing | ✅ load-tested (text) | Re-run with TTS / STT on candidate hardware |
| Kiosk mode setup | ❌ | Kiosk browser lockdown guide (Windows Assigned Access / Chrome kiosk), auto-reset, mic / speaker test page |
| Barcode / QR scanners | ❌ | Keyboard-wedge support (no driver) |
| Label / barcode printer | ❌ | Print a sample label (PDF sized for common label printers) |
| Document scanner | ❌ | Upload of scanned PDFs / images (module G/H); no TWAIN driver integration |
| Vitals devices (BP, SpO₂, thermometer, weight, height, ECG) | ❌ | Phase 1: manual vitals entry with device / unit / timestamp / source fields. Phase 2: adapters only for models with documented interfaces (e.g. Bluetooth GATT health profiles), chosen with the hospital |
| Commercial BOM with Indian prices | ❌ | Research current market price ranges (labelled estimates) plus a template for supplier quotes |

### Security / regulatory / interoperability
| Item | Status | Work |
| --- | --- | --- |
| RBAC, MFA, sessions, CSRF, rate limits, audit, TLS, least-privilege DB, egress control, backups, incident runbooks | ✅ | — |
| Department-level access restrictions | ◐ | Review queue already respects departments; extend to records / lab |
| Configurable retention | ❌ | Facility retention settings with a legal floor (≥ 3 years for medical records; transcripts / audio shorter) |
| Encryption at rest | ◐ | Voice audio encrypted; documents must be encrypted too (Fernet, like audio); disk encryption in the deployment guide |
| File upload security | ❌ | Type whitelist, size limits, magic-byte check, PDF / image re-rendering for preview, no executable content, optional ClamAV |
| FHIR R4 export | ❌ | Read-only export of Patient, Encounter, Observation, AllergyIntolerance, DiagnosticReport, ServiceRequest, DocumentReference, Practitioner, Organization; validated against the FHIR R4 schema. **No ABDM claims** |
| Regulatory notes (DPDP, CERT-In, CDSCO, ABDM) | ✅ research | Update for the lab / ordering scope (R3, R4) |

### Test scenarios 1–40 from the brief
Covered today, by automated and live tests:
- 1–7, 10, 11, 12, 13, 15, 17–25, 32, 33
- 34 and 35 (drills)
- 36 (load test)
- 40

New tests are needed for:
- 8 and 9 (mode switching with TTS)
- 14 (noise: benchmark with noisy clips)
- 16 (pause / resume)
- 26 (physical printing: manual)
- 27–31 (lab, upload, OCR, verification, record)
- 37 (voice provider down: partly covered)
- 38 (no internet: on-prem mode, partly covered)
- 39 (server restart during an assessment)

---

## 4. Phased plan (order by value and risk)

Each phase ends with:
- backend and frontend tests
- live workflow and browser checks
- updated docs (`WORKING.md`, `docs/deployment.md`, `CLAUDE.md`)

Schema changes go through new migrations, with a DB backup first.

| Phase | Content | Size | Needs approval? |
| --- | --- | --- | --- |
| **P3a Voice conversation** | TTS adapter (`browser` default, `openai_compatible` / self-hosted, `mock`); pre-rendered audio per approved question version (cached, so speech is instant and reviewable); player (replay / mute / stop); hands-free mode with end-of-speech detection, read-back and voice confirm "haan / yes / नहीं"; voice ↔ text toggle keeping position; pause / resume; text fallback after failures | L | Confirm R1 + R2 |
| **P3b Questionnaire content** | Sample sections: family history, lifestyle, diet (previous-day food), women's health (shown by sex / age rules), previous reports; draft fields for them. All labelled "sample — needs clinical approval" | M | No (samples only) |
| **P2 Reception extras** | Assign doctor at visit creation, "my patients", barcode on slip, scanner-friendly search, visit number on slip | S | No |
| **D Alert severity** | Severity on rules and alerts; sorting and colours on the Alert Station; escalation timing per severity | S | No |
| **H1 Documents** | Upload (patient phone / kiosk / staff scan): previous reports, prescriptions as documents; encrypted storage; viewer; listed in the review and the draft ("documents provided") | M | No |
| **V Vitals** | Nurse vitals entry (BP, pulse, SpO₂, temperature, weight, height) with unit / device / source / time; shown in review and PDF; device-adapter interface without a real device yet | M | No |
| **H2 Consolidated record** | Patient timeline, role / department-scoped, audited views | M | No |
| **FHIR** | Read-only FHIR R4 export per visit / patient, validated; documented as "ABDM-ready, not certified" | M | No |
| **R Retention** | Facility retention settings and purge jobs (audited, never below the legal floor, dry-run first) | M | Yes (legal floor values) |
| **HW Hardware** | Kiosk setup guide and test page; scanner / printer guide; three packages (Starter / Professional / Enterprise) with BOM: min / recommended spec, quantity, purpose, **estimated** Indian price range, mandatory / optional, warranty / AMC notes | M | No (prices are labelled estimates) |
| **T Tests and readiness** | Scenarios 8, 9, 14, 16, 27–31, 37–39; load test with TTS / STT; updated runbooks and admin guide | M | — |

Proposed order: **P3a → P3b → P2 + D → H1 → V → H2 → FHIR → HW → R → T** (laboratory removed).

### Main database changes (new migrations)
- `tts_audio` (question-version audio cache)
- `intake_sessions.paused_at`
- `safety_rules.severity`, `safety_alerts.severity`
- `documents` (encrypted file reference, type, source, uploaded_by, encounter / patient, OCR status)
- `test_catalogue`, `test_orders`, `lab_samples`, `lab_results` (value, unit, reference range, lab flag, computed flag, verified_by / at, source_document_id)
- `vitals`
- `clinics.retention_*`
- `users` roles: `lab_staff`, `nurse` (if separated from the alert responder)

### Main API additions
- `GET /intake/questions/{id}/audio`, `POST /intake/pause`, `POST /intake/resume`
- `/documents` (upload, view, list)
- `/test-catalogue`, `/encounters/{id}/test-orders`, `/lab/worklist`, `/lab/samples/{id}`,
  `/lab/results` (+ `/verify`, `/review`)
- `/encounters/{id}/vitals`
- `/patients/{id}/record`
- `/fhir/Patient/{id}`, `/fhir/Encounter/{id}/$everything` (read-only)

---

## 5. Voice technology approach

- **STT:** keep the existing adapter. Candidates to benchmark with the existing tool (`scripts.stt_benchmark`) on ~200 Hindi / English clips with drug names and OPD noise:
  - self-hosted Indic models behind an OpenAI-compatible server (GPU)
  - Sarvam (hosted, only with zero-retention + DPA)
  - Whisper large-v3 as a baseline
- **TTS:** new adapter with the same pattern.
  1. `browser` (Web Speech API): free and offline, but Hindi voice quality depends on the device. Kiosks run Windows / Chrome with Hindi voices installed.
  2. Self-hosted Indic TTS behind an HTTP sidecar (GPU optional).
  3. Hosted (only with a DPA).

  Because questions are fixed, audio can be **pre-rendered once per approved questionnaire version**. Clinicians can listen to it during approval, and patients hear it instantly. Read-back of the patient's own answer uses the live engine (browser by default, so patient text never leaves the device).
- **End-of-speech:** browser-side voice-activity detection (energy + silence timer) plus the existing 30 s cap. Streaming STT can be added later behind the adapter.
- **Measurements to document:** time to first audio, end-of-speech → transcript latency, WER / keyword error with noise, confirmation rate, fallback-to-text rate.

---

## 6. Risks

| Risk | Mitigation |
| --- | --- |
| Wrong transcription stored as fact | Confirmation for every answer; medicines / allergies on-screen confirm; benchmark gate before voice goes live |
| TTS mispronounces Hindi medical words, or browser Hindi voices are missing | Pre-rendered audio reviewed by a clinician; a "Hindi voice not available — showing text" fallback |
| Kiosk audio privacy (others hear questions / answers) | Headphones in the kiosk package; volume limit; privacy notice; phone recommended for sensitive sections |
| Lab OCR errors | Verification mandatory; side-by-side image; no auto-flags without a label |
| Scope creep into SaMD | No AI in ordering, results or triage; the intended-use statement is updated with the lab scope (R3, R4) for CDSCO review |
| Uploaded files (malware, huge files) | Whitelist, size cap, re-render previews, encryption, optional ClamAV |
| Retention deletes records still needed | Legal floor, dry-run report, admin approval, audit |
| Hardware prices change | BOM states "estimate on date X — get quotations" |

---

## 7. Decisions needed from you

1. **R1 + R2:** the voice conversation follows the approved questionnaire (spoken questions, listening, read-back, confirm), and the LLM does not invent questions. *Recommended.*
2. ~~R3~~ and ~~R4~~: no longer needed (laboratory removed). E-prescriptions stay out of v3.
3. **Start with P3a (voice conversation)**, then the order above. *Recommended.*

Everything else follows the project rules: no rebuild, migrations only, synthetic data, tests before "done".
