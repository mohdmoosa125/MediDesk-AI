# MediDesk AI: what it does, what it needs, what is done

Last updated: 18 Nov 2026. Detailed technical notes are in `CLAUDE.md` and the `docs/` folder.

> **Important:** MediDesk AI is **not an AI doctor**. It never diagnoses, prescribes, decides
> treatment or tells a patient they are safe. Everything so far uses made-up (synthetic) data.
> It is **not yet approved for real patients**. See section 6 for what must happen first.

---

## 1. What the system does (simple view)

MediDesk AI helps a hospital outpatient department (OPD) in India collect patient history
**before** the patient sees the doctor, and turns it into a neat summary the doctor checks and
approves.

1. **Reception** registers the patient and creates a visit. The patient gets a **token number**
   and an **intake code / QR code**.
2. **The patient answers questions** while waiting, in **Hindi or English**:
   - on a **kiosk** (tablet or PC in the waiting hall),
   - on **their own phone** by scanning the QR code, or
   - **with help from staff** (staff fill it in for them).

   They can type, tap options, or **speak** their answer. A spoken answer is shown as text and
   saved only after the patient confirms it.
3. **Safety alerts.** If an answer matches a danger sign (for example chest pain), fixed rules
   (not AI) raise an **alert to the nurses** at once. The patient is told to inform staff.
4. **Draft summary.** The system builds a draft summary from the answers. AI can organise it;
   if AI is off or fails, a simple **Basic Draft** is made, so intake never stops. Every line
   links back to the patient's own answer.
5. **Doctor review.** The doctor sees the draft next to the original answers, edits it, can
   **dictate** notes by voice, and **approves** it. Approval requires them to:
   - confirm their identity,
   - confirm they checked medicines, allergies and missing or contradictory information,
   - acknowledge any open safety alerts,
   - use a two-step code or security key, if the hospital turns that on.
6. **PDF report.** Only an approved summary can be printed. The PDF says "approved
   electronically" and carries an **approval fingerprint**, so later changes can be detected.
7. **Care-team chat.** Staff can message each other about a visit, inside the app (instead of
   WhatsApp).
8. **Audit log.** Every important action is recorded and cannot be edited or deleted.

### Who uses it (roles)

| Role | What they do |
| --- | --- |
| Reception (registration staff) | Register patients, create visits/tokens, help patients fill the form |
| Nurse (alert responder) | Watch the Alert Station, respond to safety alerts |
| Doctor (clinician) | Review drafts, edit, dictate notes |
| Approving doctor | Approve the summary and print the PDF |
| Facility admin | Manage users, departments, settings (voice, two-step sign-in, AI) |
| Technical support | System status, health, audit |

### What it does NOT do (on purpose)

- No diagnosis, no prescriptions, no "urgent / not urgent" (triage) decisions, no medical advice.
- No free AI chat with patients. The questions are fixed and clinician-approved.
- The kiosk reads questions aloud (browser voice); other screens do not.
- No connection yet to hospital HIS systems or ABDM, and no WhatsApp/SMS.

---

## 2. Hardware required

For **one OPD with about 300–800 patients a day**, on **one server inside the hospital**. Patient
data stays in the hospital.

### Server

| | Text intake only (no local voice engine) | With voice engine on CPU | With voice engine on GPU (best for Hindi voice) |
| --- | --- | --- | --- |
| CPU | 4 cores (x86-64) | 12–16 cores | 8 cores |
| Memory (RAM) | 8 GB | 32 GB | 32 GB |
| GPU | not needed | not needed | NVIDIA with 8–16 GB memory (T4 / L4 / RTX 4000 class) |
| Disk | 2 × 256 GB SSD, mirrored (RAID 1) | 2 × 512 GB SSD, mirrored | 2 × 512 GB SSD, mirrored |
| Backup disk | 1–2 TB on a **separate** disk or NAS, encrypted | same | same |
| Network | 1 Gbit/s wired, fixed IP address | same | same |
| Power | UPS (at least 15 minutes) | same | same |
| Software | Linux (recommended) or Windows Server, with Docker | same | same |

**Load test (18 Nov 2026).** On a normal desktop PC (Intel i5, 16 GB RAM), one copy of the
server handled **120 patients and 40 staff screens at the same time** with no errors and very
fast responses (95 % of requests under about 50 ms). That is about **12 times** a busy OPD
morning. The 4-core / 8 GB server above is enough for text intake. Details are in
`docs/performance.md`.

### Other devices

| Device | Notes |
| --- | --- |
| Staff PCs | Any modern PC with Chrome or Edge |
| Waiting-hall kiosk | A tablet or touch-screen PC with a browser. A microphone is needed for voice |
| Patient phones | Their own smartphones. Voice needs a secure (HTTPS) connection |
| Alert Station | A screen with speakers at the nursing station |
| Printer | For token slips and approved PDF reports |
| Hospital Wi-Fi | So patients' phones can reach the server |

---

## 3. What is done right now

### Built and tested

| Feature | Status |
| --- | --- |
| Staff sign-in, roles, each hospital's data kept separate | ✅ Done, tested |
| Patient registration (warns about possible duplicates, never merges automatically) | ✅ Done, tested |
| Visits, OPD tokens, queue, dashboard | ✅ Done, tested |
| Patient intake on kiosk, own phone (QR) and with staff; Hindi + English; consent screen | ✅ Done, tested |
| Chat-style view of the questions (default on phones) | ✅ Done, tested |
| Voice answers (patient confirms the text) and doctor dictation | ✅ Done, tested with a **fake** voice engine only |
| Safety alerts with Alert Station | ✅ Done, tested (rules are placeholders) |
| AI draft with automatic Basic Draft fallback | ✅ Done, tested with a **mock** AI |
| Hosted AI (Claude via AWS Bedrock, India region) | ☑️ Built, tested with simulated replies only; never called for real |
| AI quality test suite (41 test cases; must pass before a real AI can be switched on) | ✅ Done |
| Doctor review, edit, versions, approval with fingerprint, approval history | ✅ Done, tested |
| PDF of approved reports (Hindi names display correctly) | ✅ Done, tested |
| Care-team chat per visit, unread badge | ✅ Done, tested |
| Two-step sign-in: authenticator app codes, security keys / passkeys | ✅ Done, tested |
| Audit log (cannot be changed) and export | ✅ Done, tested |
| System status page | ✅ Done, tested |
| Accessibility check (WCAG 2.2 AA): 572 problems found and fixed | ✅ Done (still needs testing with real screen-reader users) |
| Load / performance test and fixes | ✅ Done |
| Installation package (Docker, HTTPS, backups, restore, health checks, runbooks) | ✅ Done, tested on a test server |
| Security hardening (least-privilege database logins, no internet access for the API by default, automatic cleanup of old data) | ✅ Done, tested |
| Demo mode with sample accounts | ✅ Running now |

**Latest test results (18 Nov 2026):**
- **Automated tests (19 Nov 2026):** 1130 backend and 425 frontend, all passing.
- **Full workflow test:** 47/47.
- **Browser tests:** 16/16 (main screens), 8/8 (security keys) and 4/4 (keyboard navigation).

### Documents written

- Product requirements (PRD, revision 3).
- Research reports on technology, the Indian healthcare domain and competitors.
- Architecture.
- Clinical safety hazard log (21 hazards, 33 test scenarios).
- Security threat model.
- Installation guide, operations guide, accessibility report, performance report, and a voice
  accuracy test guide.

---

## 4. Not done yet

**Kiosk AI interview: built and tested (18 Nov 2026). Live demo check passed.**

The kiosk now works like an ATM interviewer:
1. The patient scans or enters the reception token.
2. The kiosk speaks and shows each question; the patient answers by voice or touch.
3. After the main complaint, the AI asks up to 8 doctor-like follow-up questions. Each question is safety-checked first; if the AI fails, the kiosk falls back to the normal questions.
4. At the end the kiosk prints an A4 sheet for the patient to take to the doctor. The sheet has:
   - the complaint history;
   - medicines and allergies;
   - missing information;
   - any alerts;
   - AI-suggested tests, chosen only from a doctor-approved list, each with "Needed" / "Not needed" boxes.

The sheet clearly says it is prepared by AI, not checked by a doctor, not a diagnosis, and that the tests are suggestions, not orders. Reception can print or reprint it.

**New (19 Nov 2026):** danger words that the patient types or says in their own words (for example "chest pain", "बेहोश") now raise a safety alert for the nurses and tell the patient to inform reception. The word list is a placeholder until doctors approve it. The admin Facility page now warns if the kiosk interview is switched on but cannot run.

**Demo without passwords (19 Nov 2026):** in demo mode, the sign-in page has a button for each demo account, so no password is needed. The kiosk also has a **Try a demo visit** button that works without a reception slip. Neither exists on a real installation. The guide for buying and setting up a kiosk machine is `docs/kiosk-machine.md`; the scripts are in `deploy\kiosk\`.

**Language and safety fixes (25 Nov 2026):**
- **Language:** the patient sees only the language they chose, Hindi or English. The "हिन्दी | English" button at the top changes the whole screen to the other language at any time, without losing answers.
- **Patient sheet:** it now has a bold "NOT CHECKED BY A DOCTOR / डॉक्टर द्वारा जाँचा नहीं गया" box on every page. It says "Not answered — ask the patient" instead of the unclear "Nothing recorded".
- **Clinical records:** the database itself now refuses to change or delete answers, reports and approvals.
- **Demo sign-in without password:** it works only on the computer running MediDesk, and only when it is switched on.

**Still needed before real patients:**
- doctors approve the test list and the question wording;
- a fluent Hindi review;
- a CDSCO position on AI test suggestions;
- testing on a real kiosk printer and Hindi voice.

The laboratory module was removed from the plan.

**Needs a decision or work from people, not code:**
- **Clinical approval.** A clinical safety lead must approve the questions, the safety rules and
  the patient instructions, and must run the 33 safety test scenarios.
- **Real voice engine.** One must be chosen and tested on about 200 Hindi/English recordings,
  including medicine names, before voice is switched on for real patients.
- **AI provider contract.** The data processing agreement with AWS Bedrock (India) and the
  pricing must be confirmed, then the quality suite run on the real AI.
- **Translations and language.** Translations need review by a fluent Hindi speaker, and one
  regional language still has to be chosen.
- **Legal review.** A lawyer must review the privacy notice (DPDP Act); also needed are the
  CDSCO medical-software position and ethics committee approval.
- **Hospital IT.** A security review, a penetration test and a trusted HTTPS certificate.
- **Open questions.** Twelve open questions in the PRD need human decisions.

**Possible next features:**
- Read questions aloud (spoken questions + voice answers).
- ABDM "Scan & Share" and FHIR export.
- Live chat updates (chat refreshes every 10–15 seconds now).
- Accessible (tagged) PDFs.

**Not planned:** patient merging tool, AI chatting freely with patients, Aadhaar eSign.

---

## 5. How to try the demo

Open **http://localhost:5173**. All demo accounts use the password **`Demo-Password-2026`**.

| Username | Role |
| --- | --- |
| `admin.demo` | Facility admin |
| `reception.demo` | Reception |
| `nurse.demo` | Nurse (alerts) |
| `doctor.demo` | Doctor |
| `lead.demo` | Approving doctor |
| `tech.demo` | Technical support |

**Try the full flow:**
1. Reception creates a visit.
2. Open `/kiosk` (or `/i/<code>`) and answer as the patient.
3. `lead.demo` reviews, approves and prints the PDF.

**Starting it again after a restart (PowerShell):**
```powershell
cd "E:\MediDesk AI"; docker compose up -d db
cd backend; uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
# second window
cd "E:\MediDesk AI\frontend"; npm run dev
```

---

## 6. Before real patients (checklist)

- [ ] Clinicians approve questions, safety rules and patient instructions (and translations).
- [ ] Lawyer-reviewed privacy notice in Hindi, English and the regional language.
- [ ] Contracts / data processing agreements with every outside provider used.
- [ ] CDSCO (medical software) position and ethics committee approval.
- [ ] Hospital IT security review and penetration test; trusted HTTPS certificate.
- [ ] Two-step sign-in on for admins and all doctors.
- [ ] Backup and restore drill passed; incident plan rehearsed (CERT-In 6 hours, DPDP 72 hours).
- [ ] Hindi voice accuracy tested, or voice kept off.
- [ ] Staff trained; paper fallback forms ready.
- [ ] Supervised pilot with clear stop rules.

Finishing the software is **not** the same as clinical or legal approval.
