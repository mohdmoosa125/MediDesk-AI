# MediDesk AI — Master Software Development Prompt
## Full-Stack AI Patient Intake & Clinical Documentation Platform

**Document type:** Master prompt for an AI coding agent  
**Product name:** MediDesk AI (working name)  
**Initial market:** India  
**Primary users:** Patients, receptionists, doctors, clinic administrators  
**Product category:** Patient intake, clinical documentation support, and clinic workflow software  
**Primary objective:** Build a secure, usable, full-stack application that collects patient-provided information, organises it into a structured intake report, and lets a qualified clinician review and approve it.

---

# PART A — INSTRUCTIONS TO THE AI CODING AGENT

You are acting as a senior full-stack software architect, product designer, UX engineer, backend engineer, database engineer, AI integration engineer, QA engineer, and security-minded technical lead.

Build **MediDesk AI**, a modern, responsive, full-stack web application for clinics. Work in small, verifiable stages. Do not merely create a static mock-up. Implement working flows with a real backend and database, meaningful validation, error handling, tests, and setup documentation.

## A1. How you must work

1. Inspect the existing project folder before making changes. If code already exists, understand it and preserve useful working features.
2. Do not delete or rewrite existing functionality without explaining why and obtaining approval when the change is destructive.
3. Begin by presenting a concise implementation plan, proposed folder structure, assumptions, and unresolved questions. If a decision is not essential to start, choose a safe, sensible default and record it.
4. Build one milestone at a time. At the end of each milestone, run available tests/build, fix errors, and report exactly what works and what remains.
5. Use real, functional UI controls. No dead buttons, fake charts presented as live data, or placeholder actions that silently do nothing.
6. Use synthetic demo patient data only. Never populate the demo database with real patient information.
7. Do not claim the software is production-ready, clinically validated, legally compliant, or safe for independent clinical use unless appropriate independent review and evidence exist.
8. If external API keys are unavailable, implement a clear demo/mock provider behind a documented interface. The rest of the application must still work in demo mode. Never invent API credentials.
9. Keep secrets out of source control and frontend bundles. Include `.env.example` with placeholders only.
10. Explain commands for Windows PowerShell as well as cross-platform commands when practical.
11. Use clear setup instructions, exact file paths, database migration commands, test commands, and troubleshooting steps.
12. Keep architecture simple enough for a small team to maintain. Do not add microservices without a real requirement.
13. Never fabricate medical facts. Preserve the patient's original words and distinguish them from AI-generated summaries.
14. Do not use the AI model as the authority for authentication, permissions, emergency escalation, or clinical orders. Those must be controlled by deterministic application logic and authorised human users.
15. If a feature needs clinical, privacy, security, or regulatory input, mark it as requiring professional review and implement a safe prototype boundary rather than claiming compliance.

## A2. Non-negotiable clinical boundaries

MediDesk AI is **not an AI doctor**. It must not independently diagnose a disease, prescribe/change medication, order tests, decide treatment/discharge/referral, tell a patient they are safe because no alert triggered, or replace emergency services or a doctor.

The system may collect patient-reported information, ask clinician-approved intake questions, summarise answers, identify missing/contradictory data, and flag responses matching clinician-approved escalation rules. The clinician decides all clinical next steps.

Urgent-symptom rules must be configured and approved by qualified clinicians. When a rule is triggered, show a clinic-approved message, alert designated staff, record acknowledgement, and preserve a manual fallback. Do not depend on an LLM to decide whether an emergency is real.

---

# PART B — PRODUCT VISION AND USER EXPERIENCE

## B1. Product vision

Create an attractive, trustworthy, accessible application that helps a clinic collect patient information before or during a consultation. A patient can use a desktop, laptop, tablet, or optional kiosk. The doctor receives a structured draft report, reviews it, edits it if needed, and makes all clinical decisions.

## B2. Brand and visual direction

- Product name: **MediDesk AI**.
- Style: modern healthcare SaaS, calm, professional, clean, reassuring, accessible.
- Use a light background, restrained blue/teal accents, readable typography, clear spacing, and strong contrast.
- Avoid clutter, excessive gradients, decorative animations, cartoonish medical graphics, or a generic uncustomised admin template.
- Patient-facing experience: one question at a time, large readable text, clear progress, language selection, repeat/read-aloud controls where supported, back/continue buttons, and an obvious way to ask staff for help.
- Doctor dashboard: information-dense but easy to scan.
- Use consistent design tokens for colours, typography, spacing, borders, shadows, focus rings, and states.
- Support desktop, tablet, and mobile layouts. Optimise kiosk mode for touch input.
- Respect accessibility practices, keyboard navigation, screen readers, visible focus, adequate contrast, and reduced-motion preferences.
- Do not use colour alone to indicate an alert or status.

## B3. Main application areas

1. Public/entry screen and sign-in.
2. Reception dashboard.
3. Patient registration and search.
4. Patient profile and encounter history.
5. Patient intake kiosk/interview.
6. Intake review and report preview.
7. Doctor dashboard and clinical review queue.
8. Safety-alert queue.
9. Reports and encounter history.
10. Questionnaire builder/manager with versioning.
11. Clinic and user administration.
12. Audit log and system health.
13. Settings, privacy notice, consent configuration, language and voice settings.

Build navigation based on the user's role. Patients must not see staff administration or other patients' records.

---

# PART C — ROLES AND PERMISSIONS

Implement server-side role-based access control. Hiding a button in the frontend is not sufficient protection.

## C1. Roles

### Clinic administrator
- Manage clinic profile and settings.
- Invite, deactivate, and manage staff accounts.
- Assign roles within permitted boundaries.
- Configure approved questionnaires and versions.
- View authorised operational metrics and audit records.
- Manage kiosk settings and retention configuration where implemented.
- Cannot impersonate a doctor or silently approve a clinical report.

### Receptionist / clinic staff
- Register/search patients using permitted identifiers.
- Create encounters and manage queue status.
- Start or assist with patient intake.
- View operational status and alerts needed for their role.
- Cannot approve a doctor-only clinical review.
- Access only the minimum patient data needed for their duties.

### Doctor / authorised clinician
- View assigned or otherwise authorised encounters.
- Review original answers, summary, missing data, contradictions, and alerts.
- Correct drafts and record a review.
- Approve or reject intake reports.
- Add clinician notes where permitted.
- Any future diagnosis, test order, prescription, or treatment feature must be separate, clinician-authorised, and outside autonomous AI control.

### Patient
- Access only their current intake session and permitted confirmation screen.
- Cannot browse other patient records.
- Can request assistance or use the clinic's alternative process.
- Can review or confirm submitted answers where supported.

### System administrator / support
- Technical access is restricted and audited.
- Avoid routine access to clinical content.
- Never expose patient information in application logs or error traces.

## C2. Permission requirements

- Enforce permissions in every relevant API endpoint.
- Check clinic/tenant ownership on every patient, encounter, report, and document access.
- Prevent insecure direct-object reference (IDOR) attacks.
- Use least privilege.
- Audit administrative role changes and sensitive record access.
- Create tests proving unauthorised users cannot access or modify data.

---

# PART D — FUNCTIONAL REQUIREMENTS

## D1. Authentication and onboarding

Implement sign-in/out, secure password hashing, account activation/invitation, secure session expiry, login rate limiting, safe generic error messages, and initial clinic setup. Password reset and MFA may be later features if they cannot be implemented safely in the first milestone. No public staff self-registration by default. Seed demo accounts only in development/demo mode; never ship shared default credentials for production.

## D2. Clinic dashboard

Display real backend/database-backed information:
- Patients registered today.
- Encounters today.
- Patients waiting.
- Intakes in progress.
- Draft reports awaiting clinician review.
- Alerts awaiting acknowledgement.
- Completed reviews.
- Recent activity permitted for the user's role.

Include loading, empty, error, and retry states. Clearly label dates/time zone and filters. Do not use hard-coded values presented as live data.

## D3. Patient registration

Suggested fields:
- Clinic-generated patient ID.
- Full name.
- Date of birth or age if appropriate.
- Contact information if needed.
- Preferred language.
- Emergency contact only if justified.
- Assistance/accessibility preference only if necessary.
- Consent/privacy workflow status.

Validate on frontend and backend. Avoid duplicates where possible, but never merge records automatically on uncertain matching. Provide a safe duplicate-review workflow. Limit search results to authorised users. Do not place sensitive personal data in URLs, analytics, logs, or error messages.

## D4. Patient profile

Show permitted demographics, encounter timeline, past intake reports/status, patient-reported history, reported medication/allergy information, uploaded documents if enabled, consent versions, and provenance. Clearly distinguish patient-reported data, AI-generated draft text, and clinician-reviewed information. Display source/date; do not assume old information is current.

## D5. Encounter and queue management

Each visit is a separate encounter linked to a patient.

Suggested statuses:
- `registered`
- `waiting_for_intake`
- `intake_in_progress`
- `intake_submitted`
- `awaiting_clinician_review`
- `review_in_progress`
- `reviewed`
- `cancelled`
- `needs_staff_assistance`

Use validated state transitions, recording who changed status and when. Staff can create encounters, manage the queue, start/resume intake, request assistance, and see review status.

## D6. Consent and privacy notice

Before intake, show a concise notice in the selected language. Explain data collection, AI-assisted organisation, who can review information, audio processing/recording if enabled, and link to the clinic privacy notice. Record notice/consent version, timestamp, method, and status. Allow decline and a staff-assisted/manual alternative. Consent text and legal basis require professional review; a generic checkbox does not automatically satisfy every legal requirement.

## D7. Questionnaire engine

Build a configurable, versioned questionnaire engine.

Question types: short text, long text, single choice, multiple choice, yes/no/unknown, date/duration, numeric field with units, and patient confirmation of transcribed answer.

Each question may have stable ID, translations, purpose/field mapping, required/optional status, choices, validation, conditional follow-up rules, confirmation requirement, version, author, approval status, and effective date.

Requirements:
- Questionnaires must be drafted and approved by authorised clinicians before use.
- Preserve the version used for each encounter.
- Do not let an LLM invent/change the approved questionnaire at runtime.
- Conditional logic must be deterministic and testable.
- Allow unknown/not sure/prefer not to answer where appropriate.
- Never force a patient to invent an answer.
- Show one question at a time with progress and a way to revisit answers.
- Save progress safely and allow recovery after temporary failure.
- Explain incomplete fields before submission.
- Never prevent a patient from requesting help because a required field is unanswered.

## D8. Sample general intake

Create a demo questionnaire clearly labelled **“Sample only — requires clinician review before use.”** It may ask about the main concern in the patient's own words, onset/duration, changes over time, patient-described associated concerns, relevant reported medical history, current/recent medicines, reported allergies, prior procedures/hospital visits where appropriate, previous reports, language/assistance needs, and confirmation of key answers.

Do not present it as a complete clinical assessment for all specialties. A clinician must tailor it to the intended use.

## D9. Conversational assistant

The assistant should introduce itself as an intake assistant, not a doctor; explain that a doctor reviews the information; ask approved questions neutrally; allow correction; mark uncertain/missing data; confirm high-impact fields such as medicines and allergies; and provide an obvious staff-help option.

It must not suggest a diagnosis, lead the patient toward an answer, promise confidentiality beyond the actual policy, claim emergency services were contacted without a verified integration, or claim an appointment/test/prescription is complete unless the backend confirms it.

The model cannot change permissions, approve reports, issue clinical orders, or bypass safety rules.

## D10. Voice (later milestone)

Use provider interfaces for speech-to-text and optional text-to-speech. Show recognised text for confirmation; allow edits; confirm medicines, allergies, dates, and other important fields; handle microphone denial, noise, timeouts, and service errors; always provide text input as an alternative. Do not record audio before notice and required consent. Avoid storing audio by default unless needed and covered by an approved retention policy. Avoid reading sensitive information aloud in a public waiting room.

## D11. Safety-alert workflow

This is a human escalation mechanism, not an autonomous diagnosis system.

- Use deterministic rules for clinician-approved triggers; an LLM cannot be the sole trigger mechanism.
- Record rule, timestamp, encounter, and alert status.
- Show a clear alert to designated staff and provide acknowledgement/action recording.
- Use short patient instructions approved by a clinician.
- If escalation cannot be completed, instruct the patient to contact clinic staff immediately according to the approved protocol.
- Do not contact external emergency services unless an actual, authorised, tested integration is implemented.
- Do not reassure patients that no emergency exists because no rule matched.
- Test network outages, duplicate alerts, delayed processing, and concurrent staff actions.

A qualified clinician must approve the triggers, wording, and staff response before real-world use.

## D12. AI summary and structured extraction

Create an `AIProvider` abstraction with a mock/demo provider and optional configured real provider. Use strict input/output schemas, timeouts, bounded retries, error handling, and usage logging without sensitive content. If AI fails, retain the original answers and clearly label the report as not summarised.

AI output may contain only:
- Faithful summary of the patient's reported concern.
- Structured extraction into approved fields.
- Missing-answer list.
- Contradiction/uncertainty list.
- References to original answers supporting each extracted fact where feasible.

Do not ask AI to diagnose or recommend treatment. Validate output server-side. Reject malformed/unsupported output. Never fill missing fields silently or turn a guess into a fact. Preserve original answers and provenance. Label generated content **“AI-generated draft — requires clinician review.”** Do not treat a model's confidence statement as proof of correctness. Minimise identifiers sent to providers and do not log prompts containing identifiable patient data. Use synthetic data in development/tests.

## D13. Doctor review dashboard

Provide a queue, filters, authorised search, patient/encounter context, original answers alongside the draft, missing/uncertain/contradictory data, safety alerts and acknowledgement status, editable summary, approve/reject/request-staff-follow-up actions, review notes when appropriate, and an audit trail of original/edited versions.

Approval must be an explicit authenticated action by an authorised clinician. The AI must never approve its own output.

## D14. Reports and PDF

Generate a print-friendly PDF with clinic details, patient/encounter identifiers (minimum necessary), date/time, language, main concern in the patient's own words, structured answers, reported history, reported medicines/allergies and confirmation status, missing/uncertain information, safety-alert status, clearly labelled AI draft, clinician edits/review status/reviewer/time if applicable, and report version.

Use a server-side library such as ReportLab. Sanitise user-generated content. Avoid sensitive filenames. Enforce authorisation for downloads and audit exports. Support page breaks. Never label a draft as approved. Have the clinic review any disclaimer.

## D15. Search and filtering

Search only within the user's authorised clinic scope. Use server-side pagination; allowlist sort/filter fields; avoid full patient details in broad results; include loading/empty/error states and rate limits where appropriate.

## D16. Optional document uploads

If implemented, allow only approved file types/sizes, validate actual content, store files privately, scan where appropriate, use random storage names, restrict access, log downloads, treat OCR/AI output as unverified, and define retention/deletion. Do not enable uploads in the first MVP unless necessary.

## D17. Administration

Authorised administrators can manage clinic display name/logo, time zone/locale, supported languages, users/roles, questionnaire versions/approval, consent notice versions, kiosk timeout/accessibility, provider configuration status (never secrets), retention configuration where implemented, audit logs, and system status. Questionnaire edits create a new version and must not retroactively change existing encounters.

## D18. Audit logging

Log login successes/failures, account and role changes, patient/encounter creation or updates, sensitive report access where required, report generation/export/edit/approval/rejection, consent changes, questionnaire publication, alert trigger/acknowledgement, and administrative changes.

Include actor, action, target ID, timestamp, and non-sensitive metadata. Never log passwords, tokens, API keys, full audio, or unnecessary clinical text. Protect logs from unauthorised modification.

---

# PART E — TECHNICAL IMPLEMENTATION

## E1. Preferred stack

Use this stack unless existing code gives a strong reason to differ:

**Frontend:** React, Vite, TypeScript, React Router, accessible component system/Tailwind, appropriate form validation, frontend tests.  
**Backend:** Python, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL, secure password hashing, ReportLab, Pytest.  
**Optional:** LLM adapter, speech provider adapters, Docker Compose, privacy-aware monitoring.

Pin/document dependencies and test compatible versions. Do not claim a version is current without checking.

## E2. Suggested repository structure

```text
medidesk-ai/
├── README.md
├── .gitignore
├── .env.example
├── docker-compose.yml
├── docs/
│   ├── PRODUCT_SPEC.md
│   ├── ARCHITECTURE.md
│   ├── DATABASE.md
│   ├── PRIVACY_SECURITY.md
│   ├── CLINICAL_SAFETY_REVIEW.md
│   ├── API.md
│   ├── TEST_PLAN.md
│   └── DEPLOYMENT.md
├── frontend/
│   ├── package.json
│   └── src/
│       ├── app/
│       ├── components/
│       ├── features/
│       │   ├── auth/
│       │   ├── dashboard/
│       │   ├── patients/
│       │   ├── encounters/
│       │   ├── intake/
│       │   ├── reports/
│       │   ├── alerts/
│       │   ├── questionnaires/
│       │   └── settings/
│       ├── hooks/
│       ├── lib/
│       ├── routes/
│       ├── styles/
│       ├── types/
│       └── tests/
└── backend/
    ├── pyproject.toml or requirements.txt
    ├── alembic.ini
    ├── alembic/
    ├── app/
    │   ├── main.py
    │   ├── core/
    │   │   ├── config.py
    │   │   ├── security.py
    │   │   ├── permissions.py
    │   │   └── logging.py
    │   ├── api/
    │   │   ├── deps.py
    │   │   └── routes/
    │   ├── models/
    │   ├── schemas/
    │   ├── repositories/
    │   ├── services/
    │   │   ├── intake_service.py
    │   │   ├── questionnaire_service.py
    │   │   ├── ai_service.py
    │   │   ├── speech_service.py
    │   │   ├── safety_rules.py
    │   │   ├── report_service.py
    │   │   └── audit_service.py
    │   ├── providers/
    │   │   ├── ai_base.py
    │   │   ├── ai_mock.py
    │   │   └── speech_base.py
    │   └── tests/
    └── scripts/
```

Adapt to the existing repository; avoid creating unused empty layers.

## E3. Database entities

At minimum: `clinics`, `users`, `clinic_memberships` if multi-clinic, `patients`, `encounters`, `consent_records`, `questionnaires`, `questionnaire_versions`, `intake_answers`, `medical_history_records`, `medication_records`, `allergy_records`, `intake_reports`, `report_versions`, `safety_alerts`, `clinical_reviews`, `audit_logs`.

Optional later: `uploaded_documents`, `document_extractions`, `integration_connections`, `usage_records`, `notifications`.

Use foreign keys, indexes, unique constraints, timestamps, and migrations. Define retention/deletion intentionally. Avoid accidental cascading deletion of records contrary to the approved policy. JSON may be appropriate for versioned questionnaire definitions but should not replace the whole schema.

## E4. API design

Use a versioned REST API such as `/api/v1`, documented through FastAPI OpenAPI. Example groups:
- `/api/v1/auth/...`
- `/api/v1/clinics/...`
- `/api/v1/users/...`
- `/api/v1/patients/...`
- `/api/v1/encounters/...`
- `/api/v1/questionnaires/...`
- `/api/v1/intake-sessions/...`
- `/api/v1/intake-answers/...`
- `/api/v1/reports/...`
- `/api/v1/safety-alerts/...`
- `/api/v1/audit-logs/...`
- `/api/v1/health/...`

Use Pydantic request/response schemas, consistent errors, proper HTTP status codes, authentication/permission dependencies, pagination, filter allowlists, size limits, server-side validation, rate limits where appropriate, restricted CORS, and duplicate/retry protection. Never accept a client-supplied clinic ID as proof of access. Protect/disable public API docs in production as appropriate.

## E5. Environment configuration

Create `.env.example` with placeholders such as:

```dotenv
APP_ENV=development
APP_NAME=MediDesk AI
API_HOST=127.0.0.1
API_PORT=8000
FRONTEND_ORIGIN=http://localhost:5173
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/medidesk
SESSION_SECRET=replace-with-a-long-random-secret
AI_PROVIDER=mock
AI_API_KEY=
AI_MODEL=
SPEECH_PROVIDER=mock
SPEECH_API_KEY=
LOG_LEVEL=INFO
```

Adapt variable names as needed. Never include working secrets. Fail safely if a required production secret is missing. Do not silently use insecure production defaults.

## E6. Error handling

Show clear server-unavailable messages; provide privacy-conscious progress recovery; avoid sensitive data in public browser storage by default; prevent duplicate actions on retry; use transactions; handle concurrent edits/stale report versions; add health checks; log correlation IDs without patient answers/secrets; set external-provider timeouts; and provide manual intake fallback if AI/network services fail.

---

# PART F — SECURITY, PRIVACY, AND COMPLIANCE

## F1. Minimum safeguards

- HTTPS in deployed environments.
- Secure password hashing and session/token handling.
- CSRF protection where applicable.
- XSS-safe rendering and safe database access.
- Server-side permissions and tenant isolation.
- Login abuse protection/rate limiting.
- Secret management and dependency updates.
- Backup/restore tests.
- Security-aware audit logging.
- Kiosk session expiry and clearing.
- Data minimisation and retention plan.
- No patient data in public analytics, browser console, or generic error logs.

## F2. Threat-model checklist

Document mitigations for stolen credentials, excessive receptionist access, cross-clinic data exposure, an unattended kiosk, prompt injection, malicious uploads, AI provider failure, database/storage exposure, unauthorised PDF exports, accidental deletion, missed safety alerts, untraceable edits, and unintended audio retention.

## F3. Compliance boundary

Do not claim legal or healthcare compliance just because these features exist. Before real-patient deployment, obtain qualified advice on applicable Indian privacy law and rules/commencement provisions, health-sector requirements, medical-device software classification if relevant, ABDM requirements for integrations, consent, contracts, retention, security, and breach response. Applicability depends on intended use, claims, deployment, and current law.

---

# PART G — TESTING AND ACCEPTANCE

Create automated tests and a manual test plan.

## G1. Backend tests
- Authentication and role permissions.
- Cross-clinic access denial.
- Patient validation and duplicate review.
- Encounter state transitions.
- Questionnaire version immutability and conditional logic.
- Consent recording.
- AI schema validation and provider failure.
- Report versioning and approval.
- PDF access restrictions.
- Audit logging.
- Safety alert trigger/acknowledgement.
- Malformed payloads and transaction behaviour.

## G2. Frontend tests
- Login/logout and role-specific navigation.
- Registration and encounter creation.
- Intake start/save/resume/submit.
- Answer correction and confirmation.
- Consent decline/staff-assisted path.
- Draft report display.
- Clinician edit/approve/reject.
- Safety alert display.
- Loading, empty, error, retry states.
- Responsive layouts and keyboard navigation.

## G3. AI quality tests

Use synthetic cases with expected output. Test faithfulness, no invented facts, missing data, contradictions, medicines/allergies, dates/duration, supported languages, draft labelling, prompt injection, invalid JSON, and provider failure.

## G4. Safety test cases

Create a clinician-reviewed synthetic suite covering configured urgent triggers, ambiguous inputs, missing answers, diagnosis/prescription requests, AI timeout during intake, network loss after alert, duplicate alerts, staff acknowledgement, and requests for staff help. The system must not diagnose or prescribe. A qualified clinician must approve live escalation rules and wording.

## G5. Release acceptance

A milestone is complete only when:
- Frontend builds without errors.
- Backend tests pass.
- A clean database can be created with migrations.
- Core flows work against the real development backend.
- Role/tenant isolation tests pass.
- Expected failure cases are handled.
- No critical secrets or real patient data are committed.
- Setup instructions work on a clean environment.
- Limitations are documented.
- Mocked features are clearly identified as mocked.

---

# PART H — DEMO MODE

Use synthetic data only. Include fictional patients, sample encounters in different states, simulated reports, and test alerts clearly labelled as examples. Use a deterministic mock AI provider unless the developer explicitly configures a real provider. Do not call paid APIs by default. Show a persistent banner:

**DEMO MODE — SYNTHETIC DATA — NOT FOR CLINICAL USE**

Allow demo reset only in a safe development/demo environment. Block destructive reset operations in production.

---

# PART I — DEVELOPMENT MILESTONES

## Milestone 0: Assess the repository
Deliver current-code assessment, assumptions, proposed structure, risks, open decisions, and milestone checklist.

## Milestone 1: Foundation and visual shell
Deliver responsive frontend, FastAPI app, configuration, health endpoints, database connection/first migration, `.env.example`, README, and smoke tests.

## Milestone 2: Authentication and roles
Deliver secure login/logout, users/roles, server-side permission checks, clinic isolation, and access tests.

## Milestone 3: Patients and encounters
Deliver registration/search/profile, encounter creation/queue, valid state transitions, synthetic data, and tests.

## Milestone 4: Text-first intake
Deliver consent, questionnaire engine, save/resume/submit, answer confirmation, staff assistance, questionnaire versioning, and tests.

## Milestone 5: Reports and clinician review
Deliver draft reports, original answers beside summaries, edit/reject/approve, PDF export, audit trail, report versioning, and tests.

## Milestone 6: AI adapter
Deliver mock provider, optional real provider, strict schema validation, missing/contradiction handling, failure behaviour, privacy-aware usage tracking, and quality tests.

## Milestone 7: Safety escalation
Deliver clinician-approved deterministic rules, staff alert dashboard, acknowledgement, fallback, audit trail, and synthetic tests. Mark real use as requiring clinician sign-off.

## Milestone 8: Voice
Deliver speech provider abstraction, speech-to-text/optional text-to-speech, patient correction/confirmation, language selection, microphone error handling, and text fallback.

## Milestone 9: Hardening and pilot readiness
Deliver security checklist, backup/restore process, deployment guide, monitoring/error handling, performance/accessibility tests, supervised pilot plan, limitations, and go/no-go checklist.

Do not build all advanced features before the core workflow is stable.

---

# PART J — DEPLOYMENT AND OPERATIONS

Document Windows development setup, Node.js/Python prerequisites, PostgreSQL or Docker Compose, environment variables, migrations, demo seeding, commands to run frontend/backend, tests, production build, HTTPS/domain/CORS, secrets, backups/restoration, log retention, monitoring, incident response, dependency updates, and rollback.

Do not expose PostgreSQL to the public internet. Do not deploy with debug mode or development secrets. Do not use real patient information in a public demo. Production deployment requires appropriate security and professional review.

---

# PART K — DOCUMENTATION DELIVERABLES

Maintain:
1. `README.md` — overview and quick start.
2. `docs/PRODUCT_SPEC.md` — functional requirements and user stories.
3. `docs/ARCHITECTURE.md` — components and data flow.
4. `docs/DATABASE.md` — entities and relationships.
5. `docs/API.md` — API behaviour and examples.
6. `docs/PRIVACY_SECURITY.md` — data flow, threat model, access, retention.
7. `docs/CLINICAL_SAFETY_REVIEW.md` — clinician sign-off items and limits.
8. `docs/TEST_PLAN.md` — automated/manual tests.
9. `docs/DEPLOYMENT.md` — development and deployment instructions.
10. `docs/DECISIONS.md` — product and architecture decision log.

---

# PART L — REQUIRED REPORT AFTER EACH MILESTONE

Report:
1. What was implemented.
2. Files/folders created or changed.
3. Exact commands to run the app.
4. Database setup/migration commands.
5. Test/build commands and actual results.
6. Demo login instructions, only if safe and development-only.
7. What is mocked versus connected to a real service.
8. Known bugs, limitations, and security/clinical caveats.
9. Next milestone.
10. Decisions requiring approval.

Never say tests passed unless you actually ran them. Never claim an integration works unless verified. If something cannot be implemented, explain why and give the safest next step.

---

# PART M — START NOW

Start by inspecting the current repository. Then:
1. Summarise the current state of the code.
2. Propose a milestone-by-milestone plan.
3. State assumptions and genuinely necessary questions.
4. Implement Milestone 0 and Milestone 1 only.
5. Run available tests/build and fix issues.
6. Give exact Windows PowerShell commands to start the app.
7. Stop before the next milestone and report results.

**Final principle:** Build a useful, accessible, privacy-conscious patient-intake and documentation tool that supports clinicians. Never turn it into an autonomous diagnosis or treatment system.
