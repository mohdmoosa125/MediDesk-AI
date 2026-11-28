# MediDesk AI — Complete Project Blueprint
Version 1.0 | Prepared 31 October 2026

## 1. Executive summary
MediDesk AI is an AI-assisted patient intake and clinical documentation platform for clinics. It collects patient-reported information, organizes it into structured encounters, and prepares draft summaries for clinician review. It may also support patient registration, queues, consent tracking, PDF export, and clinic administration.

**Clinical boundary:** MediDesk AI is not an autonomous doctor. It must not independently diagnose, prescribe medicines, order tests, or decide treatment. Clinicians review and approve documentation and retain responsibility for medical decisions. Use synthetic/demo data until clinical, privacy, security, contractual, and legal readiness has been reviewed.

## 2. Problem and value proposition
Potential problems to validate with clinics:
- Patient histories are collected inconsistently or on paper.
- Doctors re-enter patient-reported details into notes.
- Staff repeat intake questions.
- Important details can be omitted.
- Clinics need editable, auditable documentation.

Value hypotheses:
- More consistent intake.
- Less duplicate typing.
- Editable summaries with source provenance.
- Better encounter visibility.
- Human review before a note becomes final.

Do not advertise time savings or accuracy percentages until measured in a real, properly approved pilot.

## 3. Roles and permissions
**Clinic admin:** configure clinic, staff, roles, templates, languages, retention settings, and exports.
**Receptionist/staff:** register patients, search authorized records, create encounters, manage queues, and record consent. Limit access to clinical notes.
**Doctor/clinician:** view assigned encounters, compare original answers to AI drafts, correct/reject content, and approve final documentation. All clinical decisions remain with the clinician.
**Patient:** read privacy notice, give or decline consent, complete intake, and request help.
**Support admin:** access the minimum data required; log elevated access and prefer synthetic reproductions.

Enforce role-based access and clinic-level tenant isolation on every backend endpoint, not just in the frontend.

## 4. MVP features
1. Authentication and role-based access.
2. Clinic setup and staff invitations.
3. Patient registration, search, and duplicate warnings.
4. Patient profile and encounter history.
5. Daily appointment/encounter queue.
6. Configurable patient intake questionnaires.
7. Consent and privacy-notice version tracking.
8. AI-assisted structured extraction from intake answers.
9. Draft summary with source links/provenance.
10. Doctor review, editing, approval, and version history.
11. PDF export of reviewed notes.
12. Audit log for sensitive actions.
13. Clearly labeled synthetic demo mode.
14. English-first UI designed for additional languages.
15. Accessible loading, empty, validation, error, and retry states.

Defer ambient recording, voice transcription, WhatsApp/SMS, ABHA/ABDM, billing, pharmacy, lab, e-prescribing, telemedicine, and complex hospital features until the core workflow is validated.

## 5. Core workflows
### Clinic setup
Admin creates workspace → configures clinic and retention settings → invites staff → assigns roles → configures intake template → tests demo.

### Patient intake
Staff searches for existing patient → registers minimum necessary information → presents approved notice and consent request → patient/staff records answers → validates required fields → AI prepares a draft → draft is labeled “AI DRAFT — NOT CLINICIAN APPROVED.”

### Doctor review
Doctor opens encounter → views original answers alongside AI draft → checks provenance and ambiguity → edits or rejects fields → adds clinical assessment independently → finalizes note → version and audit event are stored → PDF is generated from the approved version.

### Safety escalation
A clinician-approved rule matches a concerning response → clear alert shows which patient-reported answer triggered it → staff/patient is directed to qualified human care or emergency services according to clinic protocol → acknowledgement is recorded. AI must not delay urgent care, diagnose, or offer false reassurance.

## 6. Example intake sections
A licensed clinician must approve the actual questionnaire and branching logic.
- Reason for visit, in the patient's own words.
- Main concern and onset/duration.
- Whether symptoms are improving, worsening, or unchanged.
- Relevant associated symptoms.
- Current medicines as reported.
- Known allergies and reactions as reported.
- Relevant medical/surgical history.
- Other relevant context only where appropriate.
- Existing documents, if uploads are enabled.
- Preferred language and communication needs.
- Anything else the patient wants the doctor to know.

Never infer an allergy, medicine dose, diagnosis, or negative symptom from missing information. Distinguish “patient denies,” “not asked,” “unknown,” and “not recorded.” Preserve original wording when meaning is uncertain.

## 7. AI output and guardrails
Example schema:
```json
{
  "summary_status": "draft",
  "chief_concern": {
    "value": "Patient-reported text",
    "source_question_ids": ["q_001"],
    "confidence": "high"
  },
  "current_medications": [],
  "allergies_reported": [],
  "relevant_history_reported": [],
  "missing_or_unclear_information": [],
  "safety_rule_matches": [],
  "limitations": ["AI-generated draft; clinician review required"]
}
```
This is illustrative and must be validated for the actual workflow. Confidence labels are not guarantees of correctness.

AI rules:
- Summarize only information supplied by the patient or explicitly provided in the encounter.
- Do not diagnose, prescribe, recommend treatment, or order tests.
- Never invent missing facts.
- Distinguish patient statements from AI paraphrases.
- Flag contradictions and ambiguity for human review.
- Validate output against a strict server-side schema.
- If AI fails, preserve original answers and offer a safe retry/fallback.
- Do not send identifiable data to third-party AI services until the clinic has approved the service, data flow, contractual terms, and patient notice.

## 8. Recommended technology stack
**Frontend:** React, Vite, TypeScript, React Router, accessible component system, schema-based form validation, and a maintained data-fetching layer.
**Backend:** Python, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL, pytest.
**Supporting:** ReportLab for PDF, Docker Compose for local development, optional object storage for approved uploads, optional task queue for longer jobs, and structured logging with sensitive-data redaction.

Architecture: Browser UI → authenticated API → authorization/service layer → PostgreSQL. AI request → data-minimization layer → replaceable AI adapter → schema validation → draft storage. PDF export uses a specific encounter version. Sensitive actions generate audit events.

## 9. Suggested repository structure
```text
medidesk-ai/
├── frontend/src/{app,components,features,lib,types}/
├── backend/app/{api,core,models,schemas,services,ai,audit}/
├── backend/migrations/
├── backend/tests/
├── docs/{product-requirements,architecture,security-and-privacy,api,testing,pilot-plan}.md
├── infra/docker-compose.yml
├── .env.example
├── .gitignore
├── README.md
└── LICENSE
```
This is a recommended starting structure, not a reason to overwrite an existing repository. Inspect the current code first and preserve working features.

## 10. Database entities
Minimum entities: `clinics`, `users`, `clinic_memberships`, `patients`, `encounters`, `appointments`, `questionnaire_templates`, `questionnaire_versions`, `questionnaire_questions`, `intake_responses`, `consent_records`, `ai_draft_summaries`, `clinical_notes`, `clinical_note_versions`, `generated_documents`, `audit_events`, and `ai_processing_jobs`.

Use foreign keys, indexes, constraints, tenant scoping, retention/deletion procedures, and timestamps. Avoid logging patient answers or full AI prompts by default.

## 11. API outline
```text
POST   /api/v1/auth/login
POST   /api/v1/auth/logout
GET    /api/v1/me
GET    /api/v1/clinics/current
PATCH  /api/v1/clinics/current
GET    /api/v1/clinic-members
POST   /api/v1/clinic-members/invitations
GET    /api/v1/patients
POST   /api/v1/patients
GET    /api/v1/patients/{patient_id}
PATCH  /api/v1/patients/{patient_id}
GET    /api/v1/encounters
POST   /api/v1/encounters
GET    /api/v1/encounters/{encounter_id}
GET    /api/v1/questionnaire-templates
POST   /api/v1/encounters/{encounter_id}/responses
POST   /api/v1/encounters/{encounter_id}/consent
POST   /api/v1/encounters/{encounter_id}/ai-summary
GET    /api/v1/encounters/{encounter_id}/ai-summary
POST   /api/v1/encounters/{encounter_id}/review
POST   /api/v1/encounters/{encounter_id}/finalize
GET    /api/v1/encounters/{encounter_id}/pdf
GET    /api/v1/audit-events
GET    /api/v1/health
```
All routes require input validation, authorization, tenant isolation, and safe error handling.

## 12. UI/UX direction
Create a calm, professional, uncluttered healthcare workspace with readable typography, clear hierarchy, accessible contrast, consistent spacing, visible focus states, keyboard navigation, and responsive layouts.

Screens:
1. Sign-in.
2. Clinic setup.
3. Dashboard and today's queue.
4. Patient list/profile.
5. New patient form.
6. Encounter workspace.
7. Intake form/conversation.
8. Original answers vs AI draft review.
9. Clinical note editor and approval.
10. PDF preview/export.
11. Staff/role management.
12. Questionnaire settings.
13. Consent and retention settings.
14. Audit log.
15. Help/system status.

Every data-driven screen needs loading, empty, success, validation error, permission denied, network error, and retry states. Use explicit `Draft`, `Needs Review`, `Approved`, and `Archived` badges. An unreviewed AI draft must never look like an approved medical record.

## 13. Security and privacy
- TLS in transit and encryption at rest where supported.
- Secure password hashing; never store plaintext passwords.
- Session/token expiry and secure cookie strategy as appropriate.
- MFA for privileged users where feasible.
- Backend-enforced RBAC and tenant isolation.
- Secrets only in environment/secret management, never in Git.
- Minimize data sent to AI; redact sensitive logs.
- Audit access, exports, edits, approvals, role changes, and deletion.
- Backups with a tested restore procedure.
- Defined retention, export, correction, and deletion process.
- Upload restrictions and malware scanning if uploads are enabled.
- Rate limits, dependency scanning, incident response, and breach escalation.
- No real patient data in public demos, screenshots, or test fixtures.
- Obtain qualified Indian privacy, healthcare, and regulatory advice before production. This blueprint is not legal advice.

## 14. Testing and acceptance criteria
Functional tests:
- Roles cannot access unauthorized pages/APIs.
- A clinic cannot retrieve another clinic's data.
- Duplicate patient warnings work without silent merges.
- Original patient answers remain unchanged.
- Missing information is never guessed.
- AI output must pass schema validation.
- Doctor edits create a version/audit event.
- AI cannot finalize a clinical note.
- PDF status and patient/encounter linkage are correct.
- AI failure preserves answers and supports retry.
- Consent notice version is retrievable.

Non-functional tests: accessibility, responsive layouts, load/timeout handling, backup/restore, security scans, and sensitive-log review.

MVP acceptance: staff registers a synthetic patient, records consent, completes intake, generates a draft, and hands it to a doctor. Doctor checks source answers, edits and approves the note, exports a PDF, and important actions are permission-checked and auditable.

## 15. BMAD-style workflow
Use BMAD or an equivalent structured workflow if installed and available. Do not claim it is installed unless verified.

1. **Discovery:** define target clinic, interview stakeholders, document pain points, and set scope.
2. **Product brief/PRD:** create epics and small stories with acceptance criteria and tests.
3. **Architecture:** inspect repository; design auth, tenant isolation, data model, AI adapter, audit, and deployment.
4. **UX:** prototype navigation and critical workflow, including error/empty/loading states.
5. **Implementation:** build one milestone at a time and run tests after each.
6. **Verification:** test tenant boundaries, permissions, synthetic end-to-end flow, and regressions.
7. **Pilot readiness:** train staff, obtain approvals, define human fallback, and measure outcomes.
8. **Release:** deploy with monitoring, backups, secrets management, support ownership, and rollback plan.

## 16. Nine implementation milestones
1. Repository audit, environment, formatting/linting, tests, `.env.example`, health endpoint.
2. Authentication, clinic membership, roles, authorization tests.
3. Patient CRUD, search, duplicate warnings, tenant scoping.
4. Encounters, queue, encounter status.
5. Versioned questionnaires, response validation, consent records.
6. Mock AI adapter, strict schema, provenance, safe failure handling.
7. Doctor review, editing, versioning, approval/finalization.
8. PDF export, audit events, settings.
9. Security/accessibility/end-to-end hardening, Docker, backup/restore, documentation.

Do not generate the entire product in one pass. Finish, test, and review one milestone before continuing.

## 17. Synthetic demo mode
Display `DEMO MODE — SYNTHETIC DATA ONLY`. Use fictional names and non-real contact details. Demo: create fictional patient → record demo consent → complete intake → generate mock draft → compare with source answers → clinician edits/approves → export synthetic PDF → inspect audit events.

## 18. Business model and pricing hypotheses
Potential customers: solo practitioners, small outpatient clinics, multi-doctor clinics, and specialty clinics with repetitive intake forms. Larger organizations should come later, after security, support, and integration maturity.

Pricing ideas to test—not validated market prices:
- Starter: ₹2,499–₹3,999/month per clinic.
- Professional: ₹6,999–₹9,999/month per clinic.
- Advanced: ₹12,000–₹25,000/month for higher usage or multi-doctor workflows.
- Enterprise: custom quote after requirements review.

Calculate AI, hosting, support, onboarding, backup, tax, and sales costs. Avoid unlimited AI promises until costs are known.

Illustrative arithmetic: 50 clinics × ₹8,000/month = ₹4,00,000 monthly gross revenue before expenses and taxes. This is arithmetic, not a profit forecast.

## 19. Competitor landscape and differentiation
Verify current details and pricing directly; products change.
- **Eka Care / EkaScribe:** Indian health platform, clinic/EMR workflows, AI documentation, multilingual positioning, and ABDM-related offerings. https://www.eka.care/
- **Clinicea:** clinic management/EMR, specialty workflows, intake paperwork, patient engagement, integrations. https://clinicea.com/
- **Practo:** clinic and practice management ecosystem. https://www.practo.com/
- **HealthPlix:** doctor-facing EMR and clinical workflow platform. https://healthplix.com/
- **Heidi Health:** AI medical scribe and clinical documentation. https://www.heidihealth.com/
- **Nabla:** AI clinical documentation and workflow support. https://www.nabla.com/
- **Abridge:** enterprise-oriented clinical documentation. https://www.abridge.com/

Differentiation hypothesis: patient-first pre-consultation intake; source provenance and easy clinician correction; simple onboarding for small Indian clinics; multilingual patient experience; transparent export/deletion; integrations later. This is a hypothesis, not proof of a market gap. Interview clinics before committing to positioning.

## 20. Pilot and success metrics
Start with simulated workflows and synthetic data. Use real data only after appropriate approvals, agreements, consent, and security readiness.

Measure:
- Median intake completion time.
- Median clinician review/correction time.
- Percentage of draft fields edited/rejected.
- Missing/ambiguous field rate.
- AI failure rate and latency.
- Staff completion rate and training time.
- User-reported usability and patient drop-off.
- Privacy/security incidents.
- Support requests per clinic per week.

Accuracy, clarity, safety, and clinician trust matter more than speed alone.

## 21. Launch checklists
### Before pilot
- [ ] Requirements and clinical boundaries approved.
- [ ] Workflow reviewed by a licensed clinician.
- [ ] Privacy notice and consent reviewed.
- [ ] RBAC and tenant isolation tested.
- [ ] AI provider/data flow reviewed.
- [ ] Sensitive logs redacted.
- [ ] Backup/restore tested.
- [ ] Training/support and human fallback ready.
- [ ] Synthetic demo available.

### Before commercial launch
- [ ] Legal/regulatory review completed.
- [ ] Contracts/data-processing terms reviewed.
- [ ] Incident and breach procedures documented.
- [ ] Monitoring/support ownership defined.
- [ ] Pricing tested with customers.
- [ ] Data export, correction, retention, and deletion verified.
- [ ] Security review completed and critical findings resolved.

## 22. Master prompt for the coding agent
Copy into your coding agent after opening the intended repository:

> You are the senior full-stack engineer and technical lead for MediDesk AI. First inspect the repository and report its actual stack, structure, working features, tests, and risks. Do not overwrite or remove working code. If empty, propose the minimum foundation.
>
> Build a secure, accessible, multi-tenant clinic workflow tool for patient-reported intake and clinician-reviewed documentation. Recommended stack: React + Vite + TypeScript; Python + FastAPI + Pydantic + SQLAlchemy + Alembic + PostgreSQL; pytest; ReportLab; Docker.
>
> MediDesk AI may collect, organize, and summarize patient-reported information. It must not autonomously diagnose, prescribe medicines, order tests, or decide treatment. Every AI summary is a draft requiring clinician review. Preserve original answers, represent unknowns explicitly, show provenance, validate output against a strict schema, and provide safe fallback if AI fails.
>
> Implement one milestone at a time. Start with repository audit and project foundation: environment example, quality tools, health endpoint, and a minimal test. Run the tests and report results; never claim tests passed unless they were run. Provide exact Windows PowerShell commands and list every file created/changed.
>
> Use synthetic data only. Never hard-code keys or commit secrets. Enforce RBAC and tenant isolation server-side. Do not log sensitive patient content by default. Add audit events for sensitive actions. Design consent, retention, export, correction, and deletion workflows.
>
> Before real patient data, live AI processing, voice recording, WhatsApp, ABHA/ABDM, or production hosting, stop and document the additional privacy, security, clinical, integration, and legal review required.
>
> At each milestone report: changes, file list, commands run, test results, limitations, manual verification steps, and next milestone. Do not silently proceed to the next milestone.

## 23. Recommended next steps
1. Save this blueprint and the separate master software prompt.
2. Open or create `medidesk-ai` in VS Code.
3. Ask the coding agent to inspect the repository first.
4. Confirm Python, Node.js, and Docker availability.
5. Implement Milestone 1 only, run tests, and review the files.
6. Interview clinic staff in parallel to validate workflow and pricing.
7. Keep demo data synthetic until readiness checks are complete.

## Research references
Official vendor pages used for the competitor overview:
- Eka Care: https://www.eka.care/
- Clinicea: https://clinicea.com/
- Practo: https://www.practo.com/
- HealthPlix: https://healthplix.com/
- Heidi Health: https://www.heidihealth.com/
- Nabla: https://www.nabla.com/
- Abridge: https://www.abridge.com/
