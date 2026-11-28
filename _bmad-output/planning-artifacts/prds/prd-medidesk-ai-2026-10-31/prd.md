---
title: MediDesk AI — Product Requirements Document
status: draft
revision: 4
created: 2026-10-31
updated: 2026-11-25
---

# PRD: MediDesk AI
*Working title — confirm.*

## 0. Document Purpose

This PRD defines what MediDesk AI must do for a **supervised pilot in a hospital outpatient department (OPD) in India**. It is written for the product owner, the pilot hospital's stakeholders (medical superintendent, clinical safety lead, IT, data-protection contact), and the downstream BMAD workflows (UX, architecture, epics and stories).

It builds on, and does not repeat, the inputs in `docs/source/` (master software prompt, project blueprint), the v2 design contract `docs/design/v2-features.md`, and three research reports dated 2026-11-18. Technology choices and mechanism detail live in `addendum.md`. The verified build state lives in the repository's `CLAUDE.md`; this PRD marks each requirement against it (§0.2).

**Revision 2 (2026-11-18)** applied the review fixes logged on 2026-11-02 (`review-rubric-rev1.md`, `review-adversarial-safety-rev1.md`, `reconcile-*.md`), added the v2 requirements (FR-51 to FR-80) and the review-gap requirements (FR-81 to FR-88), and replaced the earlier regulatory hypotheses with the research findings.

**Revision 3 (2026-11-18)** is a validation pass (`review-rubric.md`, `review-build-state.md`, `review-adversarial-safety.md`, `review-research-alignment.md`, consolidated in `validation-report.md`). It re-syncs build labels with `CLAUDE.md` after the 2026-11-18 safety/security fix round and deployment hardening, writes the fixed controls into the FRs so a rebuild cannot lose them, adds FR-89 to FR-91, adds the pilot-blocker tag, a residual-risk section (§7.5) and a re-check register (§0.1), and removes over-claims. See §17.

**Revision 4 (2026-11-25)** adds the owner's kiosk direction of 2026-11-18: an ATM-like kiosk that interviews the patient with AI-written follow-up questions and prints an A4 **Patient Sheet** with **Suggested Tests** from a doctor-approved Test Catalogue. It also adds free-text danger-word rules, one-click demo access and the kiosk machine kit. New requirements are FR-92 to FR-101 (§4.24) and UJ-9. The build contract is `_bmad-output/specs/spec-kiosk-ai-interview/` (SPEC.md, stories 1–8). Labels were re-derived from `CLAUDE.md` (2026-11-19). **The owner's decisions override two earlier boundaries for the Patient Sheet only:** the AI writes follow-up questions, and the sheet prints unapproved with Suggested Tests. Both are scoped and labelled in §7.1, §7.2 and §12, and both depend on Open Question 30 (CDSCO).

Structure: vocabulary is fixed in §3 Glossary and used verbatim everywhere. Features (§4) nest globally numbered functional requirements (FR-1…). FR IDs are stable: existing IDs keep their meaning; new IDs are appended. Cross-cutting requirements follow in §5–§10. Inferred decisions carry an inline `[ASSUMPTION: …]` tag and are indexed in §16.

**Nothing in this PRD is clinically validated or legally approved.** The research reports are not legal advice; several primary government sources could not be read and rest on secondary summaries ([D] Method). Every regulatory statement in §9 needs confirmation by qualified Indian counsel before the pilot.

### 0.1 Citation keys

- **[T §n / Rn]** — Technical research report: `_bmad-output/planning-artifacts/research/technical-medidesk-ai-india-clinic-intake-2026-10-31/report.md` (section n, recommendation Rn).
- **[D §n / Xn]** — Domain (regulatory) research report: `…/research/domain-medidesk-ai-india-clinic-intake-2026-10-31/report.md` (section n, requirement ID such as A4, D5, G2).
- **[C §n / Xn]** — Competitive and user-voice research report: `…/research/competitive-medidesk-ai-india-clinic-intake-2026-10-31/report.md` (section n, recommendation ID such as V3, A4).
- **[v2 §n]** — `docs/design/v2-features.md`.

**Re-check register.** The reports carry staleness maps, and several facts this PRD relies on were already marked due or stale when the reports were written. No research-derived statement may be used for a contract, legal opinion or go-live decision after its re-check date until it has been re-verified against a primary source.

| Fact relied on (PRD location) | Source | Re-check by |
| --- | --- | --- |
| CERT-In Directions 2022: 6 h, 180-day logs, NTP (§9.2, FR-79) | [T Staleness; D Staleness] | Overdue — before the legal review |
| DPDP phases and the possible 12-month compression; s.16 cross-border; SDF designations (§9.1) | [D Staleness; T Staleness; C §13] | Overdue — immediately if gazetted; latest 2027-01-12 |
| Hindi speech-recognition accuracy figures (§4.15, FR-60) | [D Staleness] | Overdue |
| Let's Encrypt and CA/Browser Forum certificate lifetimes (§10, FR-76) | [T Staleness] | Overdue |
| FastAPI native SSE (FR-64 push); Azure South India model list (§6) | [T Staleness] | Overdue |
| Bedrock `in.` India profile, Bedrock India pricing; Anthropic direct API regions (FR-74, §7.4, Open Question 3) | [T Staleness] | 2026-12-01 |
| Sarvam retention and pricing; Indic-Transcribe-Flex WER and licence (§6, Open Question 13) | [T Staleness] | 2026-12-01 |
| CDSCO software guidance: exclusion and alert/triage scope (§9.4) | [D Staleness; C §13] | 2027-02-14 |
| Competitor overlap (EkaCare, TatvaPractice pre-visit intake) (§1) | [C §13] | 2027-02 |
| NMC 2023 regulations in abeyance (§9.3) | [D Staleness] | 2027-04-23 |

### 0.2 Build status

Status labels used on every FR heading from FR-51 and in the table below:

- **[Built]** — implemented with automated tests and a live check (per `CLAUDE.md`, 2026-11-18).
- **[Built — mock only]** — implemented and tested against the mock/stand-in provider only; no real provider has been called or measured.
- **[Partly built]** — some consequences built; the unbuilt ones are tagged **[Planned]** inline.
- **[Planned]** — specified, not built.
- **[Planned — pilot blocker]** — not built, and must be built and tested before phase 2 (§11.1). Used where the item is a further action for a hazard that `docs/clinical-safety.md` rates Open-Blocker (H-02, H-03, H-13, H-15, H-17) or a stop criterion depends on it. Every other **[Planned]** item may follow the pilot unless §11.2 says otherwise.
- **[Planned — in progress]** — being built now; not yet integrated or applied.

A **[Built]** heading means the FR's core behaviour is built; consequences tagged **[Planned]** inside it are review fixes or research rules that `CLAUDE.md` does not list as built. Headings before FR-51 carry no label; the table below gives their status. Labels were re-derived from `CLAUDE.md` after the 2026-11-18 safety/security fix round (revision 3); build changes should update these labels in the same session.

| Area | FRs | Status (2026-11-18, after the fix round) |
| --- | --- | --- |
| Accounts, Roles, Facility isolation | FR-1–FR-6 | Built, incl. per-device lockout and admin unlock (FR-1 "ALERTS STOPPED" notice, FR-5 masked name / "not me", FR-6 support grant: Planned) |
| Facility and Departments | FR-7–FR-9 | Built |
| Patients | FR-10–FR-13, FR-82 | Built (FR-12 extended matching: Planned) |
| Encounters and OPD Queue | FR-14–FR-16 | Built |
| Privacy Notice and consent | FR-17, FR-18 | Built (withdrawal after submit, AI-only opt-out: Planned) |
| Questionnaires | FR-19–FR-22 | Built, incl. four-eyes approval (red-flag publish gate, translation records, withdraw version: Planned) |
| Patient intake | FR-23–FR-29 | Built, incl. server idle expiry per channel and the conservative minor rule (kiosk pause after a Safety Rule: Planned — pilot blocker; regional language: Planned) |
| Intake Draft (AI + Basic) | FR-30–FR-33 | Built — mock only for AI; AI quality suite built (41 cases); prompt `intake-draft-v2` has no passing hosted run |
| Clinician review | FR-34–FR-38, FR-81, FR-85 | Built, incl. rebuild on answer change and 409 `answers_changed` (several review-screen labels: Planned) |
| Safety Alerts | FR-39–FR-44 | Built with placeholder rules; presence by recent poll (Don't Know / Needs Help conditions, repeating alarm, re-escalation, scenario suite, go-live gate: Planned — pilot blocker) |
| PDF | FR-45 | Built (age/sex and Report Version on every page, header/footer Devanagari shaping: Planned) |
| Audit | FR-46, FR-47 | Built (Technical Admin support-grant audit: Planned) |
| Dashboard and System Status | FR-48, FR-49 | Built (backup/TLS/patch monitoring on the page: Planned; the deploy health-check reports them today) |
| Demo Mode | FR-50 | Built, incl. the extended production refusals |
| Voice answers and dictation | FR-51–FR-60 | Built — mock only (FR-57 Partly built; FR-60 Partly built — benchmark tool built, no engine run, thresholds not set) |
| Chat View | FR-61 | Built |
| Care-team messages | FR-62–FR-64 | Built (push delivery: Planned; polling now) |
| Two-Step Sign-In | FR-65–FR-67 | Built; the Facility requirement covers admins, all Clinicians and Clinician Approvers (Technical Admins: Planned; security keys/passkeys: FR-91, in progress) |
| Approval hardening | FR-68–FR-72 | Built, incl. server-stored content check |
| Background AI and hosted route | FR-73–FR-75 | FR-73, FR-75 Built; FR-74 Built — mock only (never called a real API); per-run quality and region gate built |
| On-premise deployment and operations | FR-76–FR-80 | FR-76, FR-77, FR-79 Partly built (verified on a throwaway stack only); FR-78 Built; FR-80 Planned |
| Review-gap requirements | FR-81–FR-88 | Mixed; see each FR |
| Platform hardening | FR-89–FR-91 | FR-89, FR-90 Built (verified on a throwaway stack); FR-91 Built (migration 0006 applied; virtual-authenticator browser check 8/8) |
| Kiosk AI interview and Patient Sheet (revision 4) | FR-92–FR-102 | FR-92, FR-93, FR-96 Built — mock only; FR-94, FR-97 Built (real Hindi voice and real printer untested); FR-95, FR-99 Built; FR-98 Built with a placeholder word list; FR-100 Built; FR-101 Partly built (scripts not run on kiosk hardware); FR-102 Built — mock AI only (2026-11-25) |

Verified 2026-11-18 after the safety/security fix round (from `CLAUDE.md` §3): backend 682 tests passed (incl. 49 speech-benchmark tests), frontend 232 passed (29 files), lint/type checks and production build clean; live v2 workflow 47/47 and headless browser smoke 16/16 with migration 0004 applied; earlier v1 live workflow 54/54 and a non-demo go-live rehearsal 33/33. Backup/restore and point-in-time-recovery drills were run on throwaway production stacks, not at a hospital. **Not tested:** a real speech engine, a real hosted AI provider, real phones over hospital Wi-Fi/HTTPS, printers, load, screen readers, ACME DNS certificates, the optional speech-to-text service, Windows Server hosting. The 15 defects fixed on 2026-11-18 close code paths only; the clinical-safety hazard log has not been re-scored by a Clinical Safety Officer, and H-02, H-03, H-13, H-15 and H-17 remain Open-Blocker there.

Verified 2026-11-19 after the kiosk work (from `CLAUDE.md`): backend 1130 tests passed, frontend 425 passed (428 after the demo quick access), lint/type checks and build clean. Development database at migration 0010. Live checks on Demo Mode with mock providers:
- kiosk interview: English 28/28, Hindi pass, fixed-question fallback 26/26;
- free-text danger words: 11/11;
- browser sweep of 6 demo users across 42 pages: no errors;
- demo quick access: browser check 5/5.

**Not tested** (added in revision 4): a hosted interviewer or drafting model (prompts `kiosk-interview-v1` and `intake-draft-v3` have no hosted quality run), a real A4 printer with silent kiosk printing, a Hindi text-to-speech voice on kiosk hardware, and the kiosk scripts on a real machine.

## 1. Vision

In a busy Indian hospital OPD, a doctor often has a few minutes per patient, while patients wait one to four hours or more [C §4]. Much of the consultation goes on asking the same questions: what brought you here, since when, what medicines do you take, any allergies. Answers arrive verbally, in Hindi, English or the state language, and get written quickly on a case paper or typed into the HIS. Details get missed, and the patient's own words are lost.

MediDesk AI uses the waiting time. OPD patients tell their story **before** they reach the doctor: on a waiting-area kiosk, on their own phone after scanning a QR code at registration, or with a staff member's help. A clinician-approved questionnaire asks one question at a time in the patient's language. Patients can type, tap or, if they agree, **speak** an answer; a spoken answer is always shown back as text and saved only after the speaker confirms it. The system then prepares an **Intake Draft** that organises the answers, lists what is missing, unclear or contradictory, and links every statement to the answer it came from. The clinician reviews it next to the original answers, corrects it, and approves it electronically. Only then does it become an **Approved Report** that can be printed or attached to the hospital record. Staff coordinate on each visit in a staff-only care-team thread.

Positioning: **pre-consultation intake, on-premise, every line traceable to the patient's own answer.** It complements doctor-side AI scribes rather than competing with them; no Indian product found combines patient-side scripted multilingual intake, provenance-linked drafts, deterministic safety alerts and on-premise deployment [C §1, §8].

MediDesk AI is an intake and documentation assistant, **not an AI doctor**. It never diagnoses, prescribes, orders tests, assigns urgency or decides treatment, and it never tells a patient they are safe. Clinician-approved, deterministic **Safety Rules** alert staff when an answer matches a configured pattern; the absence of an alert means nothing about safety. Every clinical decision stays with a qualified clinician.

**Kiosk interview (revision 4, owner direction 2026-11-18).** The waiting-hall kiosk becomes an ATM-like interviewer. It reads each question aloud, accepts touch or voice, and after the main complaint asks a few AI-written follow-up questions, as a doctor taking a history would (onset, site, pattern, what makes it better or worse). Each question is checked against guardrails before the patient sees it. The core questions on danger signs, medicines and allergies are always asked. At the end the kiosk prints an A4 **Patient Sheet** that the patient carries to the doctor. The sheet holds the history in the patient's words with sources, missing information, any safety alert, and up to six **Suggested Tests** taken only from the Facility's doctor-approved list. Each test has "Needed" and "Not needed" boxes for the doctor to tick by pen. The sheet states on every page that it was prepared by AI from the patient's answers, is **not checked by a doctor**, is not a diagnosis, and that suggested tests are not orders. The doctor side can be paper only; the electronic review and approval (§4.9) remains available.

## 2. Target User

### 2.1 Jobs To Be Done

- **Clinician (OPD doctor):** "When I call the next patient, help me start from an accurate picture of what they told us, so I spend the consultation on examination and decisions, not on re-asking basics." Must trust it: every line traceable to the patient's answer; nothing invented; medicines and allergies exactly as given.
- **Patient:** "While I wait, let me explain my problem properly in my own language, at my own pace, by typing or speaking, without feeling judged, and let someone help me if I can't read or use the screen."
- **Registration Staff:** "Register patients and start intake quickly, without creating duplicate records or getting stuck when a patient needs help."
- **Alert Responder (OPD nurse):** "Know immediately and unmistakably when a patient's answer needs a human now, and where that patient is."
- **Facility Admin / medical superintendent:** "Run the pilot safely: approved questionnaires only, visible audit trail, no data leaving the hospital without approval, and a clear manual fallback when anything fails."
- **Hospital IT:** "Install, back up and operate it on our servers with predictable effort, and know exactly what data goes where."

### 2.2 Non-Users

- Patients using MediDesk at home before a visit (no remote/pre-visit links).
- Inpatient wards, emergency departments and triage desks. MediDesk is **not** an emergency triage tool.
- Independent clinicians outside the pilot hospital, and multi-hospital chains (the data model stays multi-tenant, but only one Facility is onboarded).
- Patients in conversation with clinicians through MediDesk. Patient-to-clinician messaging would be telemedicine under the Telemedicine Practice Guidelines 2020 [D §4 / E1]; MediDesk has no patient chat.
- Relatives acting without the patient present. A relative or guardian helping a present patient is recorded as the Respondent of the Intake Session (FR-23), not as a separate user type.

### 2.3 Key User Journeys

All names are fictional.

- **UJ-1. Ramesh answers on the waiting-hall kiosk in Hindi.**
  - **Persona + context:** Ramesh, 62, retired bus conductor, here for the General Medicine OPD with a cough. Reads Hindi; unfamiliar with apps.
  - **Entry state:** has a Token Number from registration; the Registration Staff told him to use kiosk 2. The kiosk shows the welcome screen; no login.
  - **Path:** enters the 6-character Intake Code from his token slip and his year of birth → picks हिन्दी → reads the short Privacy Notice and taps "मैं सहमत हूँ" → the kiosk shows his masked name and age; he confirms it is him (masked name and "not me": Planned, FR-5) → answers one question per screen: urgent-symptom screening first, then main problem in his own words, since when, getting better or worse, current medicines, allergies → for "any allergies?" taps "पता नहीं" (don't know) → reviews his key answers and confirms his medicines.
  - **Climax:** "धन्यवाद। आपके उत्तर डॉक्टर के पास भेज दिए गए हैं। कृपया डॉक्टर को अपनी दवाइयाँ, एलर्जी और मुख्य समस्या फिर भी बताएँ।" (Thank you. Your answers have been sent to the doctor. Please still tell the doctor about your medicines, allergies and main problem.) The screen tells him to wait for his token to be called.
  - **Resolution:** the kiosk clears his session and returns to the welcome screen; his Encounter shows "Intake submitted" in the OPD Queue.
  - **Edge case:** he walks away midway. After the kiosk inactivity timeout (90 seconds `[ASSUMPTION]`) the kiosk warns, then clears the screen; his saved answers stay on the Encounter and staff can resume with him. If a Safety Rule fired, the kiosk should stay on the instruction instead of clearing (Planned — pilot blocker, FR-28).

- **UJ-2. Sunita completes intake on her own phone.**
  - **Persona + context:** Sunita, 34, schoolteacher, at the gynaecology OPD. Comfortable with smartphones; prefers English.
  - **Entry state:** her token slip has a QR code. She scans it with her phone on the hospital Wi-Fi (mobile data only if hospital IT publishes the intake address; Open Question 5).
  - **Path:** the browser opens the intake for her Encounter only → privacy notice → identity check (year of birth) → the questionnaire opens in Chat View by default; she answers question bubbles one at a time → she pauses when her token nears, and reopens the QR later on the same phone to continue.
  - **Climax:** submit; a confirmation screen tells her she can close the page.
  - **Resolution:** the link stops working once submitted or when the Intake Session expires; nothing is stored on her phone.
  - **Edge case:** her phone loses connection. Answers already saved stay saved; the page tells her plainly that the last answer did not save and lets her retry. After 10 minutes idle the page ends the session; re-entry needs the identity check again.

- **UJ-3. Farhan registers a walk-in and runs a staff-assisted intake.**
  - **Persona + context:** Farhan, registration counter, morning rush.
  - **Entry state:** signed in as Registration Staff on the counter PC.
  - **Path:** searches the patient by UHID → no MediDesk record, so creates one (name, year of birth, sex, preferred language, UHID) → MediDesk shows a **Duplicate Warning** (same name and year of birth, different UHID) → Farhan checks with the patient, decides it is a different person and continues; the warning and his decision are recorded → creates an Encounter for General Medicine OPD → the patient, Kamla, 70, cannot read, so Farhan starts a **Staff-Assisted** session, records Kamla as the Respondent, reads the Privacy Notice aloud in Hindi, and reads each question aloud, typing her answers.
  - **Climax:** Farhan reads her medicines and allergies back to her, ticks the read-back confirmation, and submits; the Encounter moves to "Intake submitted"; Kamla's token is unchanged.
  - **Resolution:** Farhan returns to the queue.
  - **Edge case:** Kamla declines the privacy notice. Farhan selects "Declined — use manual process"; no questions are asked, the Encounter shows "Manual intake", and the doctor sees no draft.

- **UJ-4. Dr. Meera reviews and approves between patients.**
  - **Persona + context:** Dr. Meera, General Medicine OPD, 40+ patients this morning.
  - **Entry state:** signed in as Clinician with Two-Step Sign-In; her Review Queue shows her Department's Encounters, filtered to those assigned to her, with status badges.
  - **Path:** opens the next Encounter → a banner shows the patient's name, age, sex, UHID and Token Number → split view: Original Answers on the left (each marked typed, voice or staff-entered), Intake Draft on the right, each draft line linked to its source answer → a label reads "AI-generated draft — requires clinician review" → the draft lists "Allergies: patient answered 'don't know'" and one contradiction ("no current medicines" vs "takes BP tablet daily") → she confirms the patient's identity in the room, asks about the tablet, corrects the medicines line, and dictates a short clinician note, which she checks and edits as text.
  - **Climax:** she clicks **Approve**; the dialog lists medicines and allergies and asks her to confirm she checked them, the missing items and the contradiction; because she signed in with her two-step code 5 minutes ago, no new code is needed. The badge changes to "Approved electronically by Dr. Meera, 10:42".
  - **Resolution:** she prints the PDF for the case file; it carries the approval fingerprint. A system message "Report version 2 approved by Dr. Meera" appears in the visit's care-team thread.
  - **Edge case:** the draft is unusable (the patient answered for someone else). She clicks **Reject** with a reason; the Encounter returns to "Needs staff assistance". If she only needs a staff member to re-check something with the patient, she uses **Request staff follow-up** instead.

- **UJ-5. A Safety Alert reaches Nurse Anil.**
  - **Persona + context:** Anil, OPD staff nurse, Alert Responder for the hall.
  - **Entry state:** the nursing-station PC runs the **Alert Station**, signed in with Anil's account; it is exempt from idle sign-out and shows only alerts.
  - **Path:** a patient answers the urgent-symptom screening question with "yes" to a pattern in a clinician-approved Safety Rule → the patient's screen immediately shows the approved instruction ("Please go to the nursing station now, or tell any staff member now") → the Alert Station shows a prominent alert with Department, Token Number, age and sex, Intake Channel (kiosk location: Planned, FR-41), the triggering answer and the approved staff instruction, with sound (today the sound is off until switched on and beeps once; a default-on repeating alarm is Planned — pilot blocker, FR-41).
  - **Climax:** Anil clicks **Acknowledge**, finds the patient, marks **Attended**, and follows the hospital's protocol (outside MediDesk).
  - **Resolution:** Anil records the action taken ("escalated to casualty") and resolves the alert; the timeline shows who did what, when.
  - **Edge case:** no one acknowledges within 2 minutes `[ASSUMPTION]`. The escalation level shown on every responder's screen rises, every 2 minutes, and the alert stays labelled until acknowledged; escalation is display-only and calls no one who is not looking at a screen (§7.5). If no Alert Responder is online (FR-41: no fully signed-in responder session has made a request in the last 2 minutes), every staff screen shows "No alert responder online", and the System Status page reports alert delivery as degraded. If the patient's device cannot reach the server, the patient screen still shows the standing line "If you feel very unwell, tell staff now", and staff use the documented manual escalation.

- **UJ-6. A new questionnaire version goes live.**
  - **Persona + context:** Dr. Prakash, OPD clinical safety lead with Clinician Approver permission, and Neha, Facility Admin.
  - **Entry state:** version 2 of the General Medicine Questionnaire is published.
  - **Path:** Neha drafts version 3 (adds a follow-up about fever duration) with its Hindi and regional-language text, each translation attested by a named fluent reviewer (Planned, FR-21) → Dr. Prakash, who did not draft it (four-eyes, FR-21), previews every language, checks branching and that every active Safety Rule still references existing Questions, and approves → Neha publishes it with an effective date.
  - **Climax:** new Encounters created on or after the effective date use version 3.
  - **Resolution:** Encounters already created keep version 2; old Intake Reports still show version 2's questions.
  - **Edge case:** a Safety Rule references a Question version 3 removed. Publishing is blocked with the rule named (Planned, FR-21).

- **UJ-7. The AI service is down.**
  - **Persona + context:** Dr. Meera and Neha, Facility Admin.
  - **Entry state:** the hosted AI Provider is unreachable.
  - **Path:** a patient submits intake → MediDesk immediately creates a **Basic Draft** (answers laid out as structured fields, missing answers listed, no AI) → the background AI Job retries and finally fails → the draft stays labelled "AI summary unavailable — answers shown as given".
  - **Climax:** Dr. Meera reviews and approves the Basic Draft as usual; nothing is lost.
  - **Resolution:** Neha sees the AI failure and the AI Job queue on the System Status page; once AI recovers, Dr. Meera may press Retry AI on an Encounter she has not yet approved.

- **UJ-8. Gita answers by voice in Hindi.**
  - **Persona + context:** Gita, 55, vegetable seller at the orthopaedics OPD; reads slowly; comfortable speaking Hindi.
  - **Entry state:** the Facility has voice enabled; the kiosk runs over HTTPS.
  - **Path:** after the Privacy Notice, the kiosk asks separately whether she wants to answer by speaking; it explains that her voice is turned into text, the recording is deleted after that, and typing always remains available → she agrees → at "What is your main problem?" she taps the microphone, speaks for 20 seconds (a countdown appears at 25 seconds), and taps stop → the transcript appears as editable text with "Correct — use this", "Say again" and "Type instead" → at the medicines question the transcript shows "Ecosprin 75" and the screen says "Please check the medicine names" → she asks a volunteer to check and confirms.
  - **Climax:** her answers are saved as voice answers she confirmed; the clinician sees "Voice — patient confirmed" next to each. (Because a volunteer helped her check, this label overstates what she verified herself; the label wording is Open Question 20.)
  - **Resolution:** no audio is kept.
  - **Edge case:** in a noisy hall the system hears nothing usable three times; the microphone is hidden for that question, and the screen offers typing or "Ask staff for help". A silent recording never produces an answer.

- **UJ-9. Imran is interviewed by the kiosk and carries the sheet to the doctor** (revision 4).
  - **Persona + context:** Imran, 41, auto-rickshaw driver at the General Medicine OPD with stomach pain. Speaks Hindi; types slowly.
  - **Entry state:** reception gave him a token slip with an Intake Code. The Facility has the kiosk interview switched on and an approved Test Catalogue.
  - **Path:**
    1. He enters the code and his year of birth, picks हिन्दी and accepts the Privacy Notice.
    2. The kiosk reads each question aloud; he can tap Repeat, Mute, or switch between speaking and typing.
    3. At "What problem brings you to the hospital today?" he says "पेट में दर्द 3 दिन से".
    4. The kiosk asks AI-written follow-ups one at a time ("दर्द पेट के किस हिस्से में है?", "क्या खाने के बाद दर्द बढ़ता है?"), each with a few answer choices plus "Something else".
    5. The fixed questions on danger signs, medicines and allergies follow.
    6. He reviews his answers, changes one, and confirms.
  - **Climax:** within about 30 seconds, an A4 sheet prints silently. It holds his complaint and history with each line's source, his medicines and allergies, what is missing, and three Suggested Tests with "Needed / Not needed" boxes. The footer reads "Prepared by AI from the patient's own answers · NOT checked by a doctor · Not a diagnosis · Suggested tests are not orders".
  - **Resolution:** the kiosk clears itself once printing settles. Dr. Meera reads the sheet, ticks "Needed" for one test and "Not needed" for two, and writes her notes by pen.
  - **Edge cases:**
    - **AI slow or down:** the kiosk moves to the next fixed question after 4 seconds and the sheet prints as a Basic version.
    - **Printer jams:** reception taps "Reprint sheet" on the visit page; the reprint is marked and audited.
    - **Danger words in his own words:** if he had said "सीने में दर्द" (chest pain), the deterministic danger-word rule would have told him to inform reception at once and alerted the nurses. The AI plays no part in that.

## 3. Glossary

Every FR, UJ and SM uses these terms exactly.

- **Facility** — A hospital (or clinic) using MediDesk; the tenant boundary. All data belongs to exactly one Facility. (Implemented as the `clinics` table.)
- **Department** — An OPD specialty within a Facility (for example, General Medicine OPD). A Facility has many Departments.
- **OPD Day** — A Facility's calendar day in its time zone; queues, Token Numbers and dashboards reset per OPD Day.
- **Staff User** — A signed-in hospital employee with one or more Roles in one Facility. Accounts are individual; shared logins are not allowed.
- **Role** — A named set of permissions: **Facility Admin**, **Registration Staff**, **Clinician**, **Technical Admin**. Permissions **Clinician Approver** and **Alert Responder** can be added to a Role assignment.
- **Clinician Approver** — The permission to approve Questionnaire Versions and Safety Rule versions drafted by someone else. It is **not** needed to approve an Intake Report: any Clinician can do that (FR-37).
- **Two-Step Sign-In** — Sign-in with password plus a time-based one-time code (TOTP) from an authenticator app, or a single-use recovery code. A security key or passkey (FR-91) is an alternative second factor.
- **Step-Up** — A two-step check required within a configured window before a sensitive action (approval: 10 minutes, FR-69), plus a password sign-in or re-authentication within 2 hours (FR-37).
- **Patient** — A person whose record is held by the Facility in MediDesk. Patients do not have accounts.
- **UHID** — The hospital's own patient identifier, entered by staff. Optional, unique per Facility when present.
- **Patient Number** — The MediDesk-generated identifier for a Patient, unique per Facility.
- **Duplicate Warning** — A notice that a new or edited Patient may match an existing one. Never merges records.
- **Encounter** — One OPD visit by one Patient to one Department. A Patient has many Encounters.
- **Encounter Status** — The Encounter's workflow state (§4.4). Every change is recorded with actor and time.
- **OPD Queue** — The list of a Department's Encounters for an OPD Day, with Token Numbers and Encounter Statuses.
- **Token Number** — The Encounter's queue number, with a Department prefix (for example, `GM-001`), generated per Department per OPD Day.
- **Review Queue** — A Clinician's list of Encounters awaiting or under review in their Departments.
- **Intake Session** — One attempt to collect answers for an Encounter through one Intake Channel. An Encounter has at most one live Intake Session.
- **Intake Channel** — How answers are entered: **Kiosk** (shared hospital device), **Patient Phone** (QR link), or **Staff-Assisted** (staff enter the answers).
- **Respondent** — Who gave the answers in an Intake Session: **Patient**, **Guardian**, **Companion** (with relationship) or **Staff**.
- **Intake Code** — A short, single-use code (and matching QR link) that opens one Encounter's Intake Session. Expires.
- **Input Mode** — How an Original Answer was entered: **typed** (including taps) or **voice** (from a confirmed Voice Transcript).
- **Chat View** — A conversation-style presentation of the same scripted Questionnaire; the alternative is **One Question Per Screen**.
- **Questionnaire** — A named intake form for a Department. Has many Questionnaire Versions.
- **Questionnaire Version** — An immutable, clinician-approved set of Questions, translations and branching rules, published with an **effective date**. Each Encounter is bound to exactly one: the latest published version effective at or before Encounter creation.
- **Red-Flag Screen** — The clinician-approved urgent-symptom screening Question(s) that open every Questionnaire Version.
- **Question** — One item in a Questionnaire Version, with a stable ID, type, translations and optional follow-up rules.
- **Original Answer** — Exactly what was entered and confirmed for a Question, with Answer State, language, Input Mode, Intake Channel, Respondent, who entered it, and when. Never edited by the system; corrections create a new Original Answer that supersedes the old one, keeping both.
- **Answer State** — One of: **Answered**, **Don't Know**, **Not Applicable**, **Prefer Not To Answer**, **Needs Help**, **Not Asked** (skipped by branching), **Not Reached** (session ended first).
- **Critical Answer** — An Original Answer that must be confirmed on the review screen: current medicines, allergies, and any Question the Questionnaire Version marks as critical.
- **Confirmation Status** — The review-screen status of a Critical Answer: **Confirmed**, **Not Sure** or **Changed**. Separate from Answer State.
- **Voice Consent** — A Patient's separate, optional agreement to answer by voice, recorded per Intake Session. Declining never blocks intake.
- **Voice Transcript** — The text a Speech-to-Text Provider produced from one recording. A draft until the speaker confirms it; only confirmed text becomes an Original Answer.
- **Speech-to-Text Provider** — The replaceable service that turns a recording into text. The **Mock Speech-to-Text Provider** is a deterministic stand-in.
- **Clinician Dictation** — A Clinician's own recording transcribed into the clinician note or clinician assessment, checked and edited by the Clinician.
- **Privacy Notice** — The versioned, language-specific text shown before intake.
- **Consent Record** — A response to a Privacy Notice version, with scope **intake** or **voice**: Accepted or Declined, with method, Intake Channel, Respondent, time, and Staff User if assisted.
- **Intake Draft** — The structured, unapproved summary of an Encounter's Original Answers. Either an **AI Draft** (produced by the AI Provider and validated) or a **Basic Draft** (produced without AI).
- **Provenance Link** — The reference from a statement in an Intake Draft or Intake Report to the Original Answer(s) it came from.
- **AI Provider** — The replaceable service that turns pseudonymised answers into an AI Draft. The **Mock AI Provider** is a deterministic stand-in; a **Hosted AI Provider** is an external service (FR-74).
- **AI Job** — A queued background task that requests an AI Draft for one Encounter.
- **AI Quality Run** — A recorded execution of the AI quality suite (FR-33) against one provider, model and prompt version, with pass/fail.
- **Intake Report** — The clinician-facing document for an Encounter, built from an Intake Draft and clinician edits. Has many Report Versions.
- **Report Version** — An immutable snapshot of an Intake Report. Each statement records whether it came from the patient, the AI, or a clinician.
- **Clinician Review** — A Clinician's decision on a Report Version: **Approved**, **Rejected** (with reason) or **Staff Follow-Up Requested**.
- **Approved Report** — A Report Version with an Approved Clinician Review. The only state that may be labelled approved.
- **Approval Fingerprint** — The SHA-256 hash of the approved Report Version's content, stored with the Clinician Review and printed (first 16 hex characters) on the PDF. It detects a mismatch between paper and system; it is unkeyed and stored in the same database, so it is not tamper evidence against someone who can write to the database (FR-71).
- **Report State** — The Intake Report's state: **Draft** (no approved version; its badge reads "Needs review"), **Approved**, **Rejected**, **Needs Re-review**, **Archived**. Archived is reserved for the retention job (FR-80); nothing sets it yet.
- **Needs Re-review** — The state of an Approved Report whose Original Answers changed after approval.
- **Safety Rule** — A deterministic condition on Original Answers, with patient instruction and staff instruction texts. Has versions; each needs Clinician Approver sign-off before it is active outside Demo Mode. Unapproved rules are labelled **Placeholder — not clinically validated**.
- **Safety Alert** — A record that a Safety Rule version matched an Original Answer in an Encounter, or a manual alert raised by staff. Statuses: **Open**, **Acknowledged**, **Attended**, **Resolved**.
- **Alert Station** — A staff session mode for a nursing-station device that shows alerts only, is restricted to Alert Responders, can call only the alert endpoints, is exempt from idle sign-out, and ends 24 hours after sign-in (FR-1).
- **Responder online** — An Alert Responder counts as online only while one of their fully signed-in sessions (not awaiting a two-step code) has made a request, including a background poll, within the last 2 minutes (FR-41).
- **Live Department** — A Department that has passed the go-live gate (FR-88) on a non-demo installation and may take Encounters.
- **Safety case / hazard log** — `docs/clinical-safety.md`: the hazards, controls, residual risks and scenario tests (S-01…S-33) that a named **Clinical Safety Officer** (the pilot hospital's clinical safety lead) must accept before live use.
- **Staff Help Request** — A patient's or kiosk's request for staff assistance during an Intake Session.
- **Care-Team Message** — An immutable, staff-only message in an Encounter's thread. A **system message** is posted by MediDesk. Never a Safety Alert.
- **System Status page** — The Facility Admin / Technical Admin page showing component health (FR-49).
- **Audit Event** — An append-only record of a security- or clinically relevant action: actor, action, target, time, non-sensitive metadata.
- **Demo Mode** — An environment setting that permits only synthetic data and shows the banner "DEMO MODE — SYNTHETIC DATA — NOT FOR CLINICAL USE".
- **Kiosk Interview** — The kiosk mode in which, after the opening complaint, the system asks AI-written Follow-up Questions before the fixed core questions (FR-92). A Facility switch turns it on.
- **Follow-up Question** — One AI-written question about the patient's own complaint. It passes the guardrail validator before it is shown. Its answer is stored as an append-only **Interview Answer**, separate from the questionnaire's Original Answers.
- **Test Catalogue** — The Facility's list of tests the AI may suggest. Each entry is live only after a Clinician Approver other than its author approves it (FR-95).
- **Suggested Test** — A Test Catalogue entry that the AI proposes for the doctor's consideration, with a short reason grounded in the patient's words. A suggestion is never an order.
- **Patient Sheet** — The A4 sheet the kiosk prints for the patient to hand to the doctor. It is unapproved and labelled "NOT checked by a doctor" (FR-97). It is different from the Approved Report PDF (FR-45).
- **Sheet Token** — A single-use, 10-minute credential that lets the kiosk fetch its Patient Sheet once.
- **Danger-word Rule** — A deterministic Safety Rule that matches phrases in the patient's free-text answers, including Interview Answers (FR-98).
- **Demo Quick Access** — Demo-only, one-click sign-in as a demo account and a "Try a demo visit" kiosk button (FR-100).

## 4. Features

### 4.1 Staff Accounts, Roles and Facility Isolation

**Description:** Staff Users sign in with an individual username and password issued by the Facility Admin; there is no self-registration and no shared login. Every API action is authorised on the server by Role and by Facility, so a user can never reach another Facility's data or an action their Role lacks, whatever URL or ID they try. Patients never sign in; they reach only their own Intake Session through an Intake Code. Two-Step Sign-In is in §4.18. Realizes UJ-3, UJ-4, UJ-5, UJ-6.

#### FR-1: Staff sign-in and sign-out
A Staff User can sign in with username and password, and sign out.

**Consequences (testable):**
- Passwords are stored only as a memory-hard salted hash (scrypt or equivalent); plain text never reaches storage or logs.
- A failed sign-in shows one generic message for both "unknown user" and "wrong password".
- Failed sign-ins and failed two-step codes (FR-65) are counted per username **per device**: after 5 failures in 15 minutes `[ASSUMPTION]` for a username from one device, that username is refused from that device until the window ends; after 50 failures for one username across all devices it is refused everywhere; a device with 30 failures in 15 minutes, for any usernames, is refused (HTTP 429). Each failure writes an Audit Event that stores a keyed fingerprint of the device address (never the address) and, for an unknown username, only a fingerprint of the typed text. Repeated wrong passwords for a nurse's username from a patient-Wi-Fi device do not stop that nurse signing in from the nursing station (tested). The per-device counter is held in memory per server process (§10).
- A Facility Admin can end another user's sign-in lockout: failures before the unlock no longer count for that username, the action is audited as `user.unlocked` with a username fingerprint, per-device limits are not reset, and an admin cannot unlock their own account (409 `self_unlock_not_allowed`).
- Staff sessions expire after 30 minutes of inactivity and 8 hours absolute `[ASSUMPTION]`. Only user-initiated requests count as activity: automatic refreshes (badges, chat, status, queue and alert polling) are marked as background requests and never reset the idle timer (tested).
- Alert Station sessions are exempt from the idle limit and expire 24 hours after sign-in `[ASSUMPTION]`. They can call only the Safety Alert endpoints and the read-only endpoints the station screen needs; any other request returns HTTP 403 `alert_station_only` and needs a normal sign-in. **[Planned — pilot blocker]** When the Alert Station session ends or the station loses the server, the screen shows a full-screen "ALERTS STOPPED — sign in" notice.
- Sign-in, sign-out and failed sign-in each write an Audit Event.

#### FR-2: Staff account lifecycle
A Facility Admin can create, deactivate and reactivate Staff Users, reset their password, and assign Roles, permissions and Departments within their Facility.

**Consequences (testable):**
- A new account or reset password is temporary and must be changed at first sign-in.
- A deactivated account cannot sign in, and its open sessions end within 1 minute `[ASSUMPTION]`.
- A Facility Admin cannot grant Technical Admin, cannot change their own Roles or permissions (409 `self_role_change_not_allowed`; tested), cannot reset or unlock their own account through the admin screen, and cannot deactivate themselves. The last Facility Admin cannot be removed.
- **[Planned]** Any password or Two-Step Sign-In reset is shown to the affected user at their next sign-in [T R6].
- Every Role or permission change writes an Audit Event with the before and after values.
- Production has no default or shared accounts; demo accounts exist only in Demo Mode. The first Facility Admin is created by a one-time install command (FR-78).

**Out of Scope:** single sign-on with the hospital directory (§6).

#### FR-3: Server-side role permissions
The system enforces the permission matrix in §8.1 on every endpoint. §8.1 is the single source of permissions; FR text that grants an action refers to it.

**Consequences (testable):**
- For every endpoint, an automated test shows that each Role without permission gets HTTP 403 and that anonymous requests get HTTP 401.
- Hiding a button in the UI is never the only control.
- State-changing requests from the browser carry a CSRF header check.

#### FR-4: Facility isolation
Every read and write is scoped to the signed-in Staff User's Facility, derived from the session, never from a client-supplied Facility ID.

**Consequences (testable):**
- Requesting any Patient, Encounter, Intake Report, Safety Alert, Care-Team Message, Voice Transcript or Audit Event of another Facility returns HTTP 404 (not 403, to avoid confirming existence).
- References to another Facility's IDs inside request bodies are refused with HTTP 422.
- Automated tests cover cross-Facility access for every resource type.

#### FR-5: Patient access by Intake Code only
A Patient can reach only the Intake Session that their Intake Code opens.

**Consequences (testable):**
- An Intake Code is single-Encounter, 6 characters from an unambiguous alphabet, and expires 2 hours after issue `[ASSUMPTION]`, on submission, or when the Encounter leaves intake, whichever comes first.
- The code binds to the first device that passes the identity check. Opening it on another device needs a staff reissue, which invalidates the old code and is audited.
- The identity check (year of birth) comes before the Patient's name is shown; the name is then shown masked with a "No, this is not me" choice that raises a Staff Help Request **[Planned — pilot blocker: masked display and "not me" button]**. The check is mistake prevention, not authentication `[ASSUMPTION]`.
- A code is locked after 5 failed identity checks. More than 20 failed starts per client address in 10 minutes are rate-limited (HTTP 429); a start that hits a code already in use (409 `code_in_use`) counts as a failure, so a "code in use" reply cannot be used to probe for live codes (tested).
- Patient-facing endpoints cannot list Patients, Encounters or any other Patient's data.
- The printed slip shows Token Number, code and QR only, with "Do not share or photograph" text; no clinical data.

#### FR-6: Technical Admin access boundary
A Technical Admin can view system status, configuration status and Audit Events about system operation (`auth.*`, `system.*`), but not Patient names, Original Answers, Voice Transcripts, Care-Team Messages or Intake Reports.

**Consequences (testable):**
- Clinical endpoints return 403 for Technical Admin.
- **[Planned]** Any Technical Admin access to an Encounter (for support) requires a time-limited grant by a Facility Admin and writes Audit Events.

### 4.2 Facility and Department Setup

**Description:** A Facility Admin configures the hospital profile and its OPD Departments. Realizes UJ-6.

#### FR-7: Facility profile
A Facility Admin can set the Facility name, address and contact line for reports, time zone (default Asia/Kolkata), supported patient languages, kiosk inactivity timeout, public base URL for QR links, report footer text, and the Facility switches for AI (FR-84), voice (FR-51) and required Two-Step Sign-In (FR-67).

**Consequences (testable):**
- All timestamps are stored in UTC and displayed in the Facility time zone with the zone shown.
- Every setting change writes an Audit Event with before and after values.
- If QR links would point to `localhost`, the visit page warns staff.

#### FR-8: Departments
A Facility Admin can create, rename and deactivate Departments, and link each to one Questionnaire.

**Consequences (testable):**
- An Encounter can only be created for an active Department that has a published Questionnaire Version.
- Deactivating a Department does not alter its existing Encounters.

#### FR-9: Clinician assignment
A Facility Admin can assign Clinicians to Departments; Registration Staff can set an optional assigned Clinician on an Encounter. `[ASSUMPTION: Review Queues are per Department, filterable by assigned Clinician; room-level queues are not needed for the pilot.]`

### 4.3 Patient Registration and Identity

**Description:** Registration Staff find or create the Patient before starting an Encounter, collecting only what intake needs. Realizes UJ-3.

#### FR-10: Register a Patient
Registration Staff can create a Patient with: full name, year of birth or age, sex `[ASSUMPTION: required for clinical context; options include "other" and "prefer not to say"]`, preferred language, and optional UHID and mobile number.

**Consequences (testable):**
- The system assigns a Patient Number.
- Aadhaar, ABHA number and other national identifiers are not collected; the form has no field for them. (Optional ABHA fields are a later, separate decision; §6.)
- Validation errors appear next to the field and are announced to screen readers; the server repeats every check.
- UHID is unique per Facility; a clash blocks save and shows the existing Patient Number (not the name).

#### FR-11: Find a Patient
Registration Staff and Clinicians can search Patients by UHID, Patient Number, mobile number, or name (at least 3 characters `[ASSUMPTION]`) with optional year of birth.

**Consequences (testable):**
- Results are paginated (25 per page by default, at most 100 `[ASSUMPTION]`) and show only name, year of birth, Patient Number, UHID and last Encounter date.
- Search terms never appear in URLs, logs or analytics; searches use request bodies.
- Every search writes an Audit Event (`patient.search`) with the kinds of criteria used and the result count, never the search terms.

#### FR-12: Duplicate Warning
When a Patient is created or edited, the system shows a Duplicate Warning if an existing Patient has the same UHID, the same mobile number, or the same normalised name and year of birth.

**Consequences (testable):**
- The warning lists candidate Patient Numbers with minimal details; staff choose "Use existing" or "Create new — different person".
- The system never merges Patients. Merge is out of scope; staff report suspected duplicates to the Facility Admin.
- The decision is recorded as an Audit Event.
- **[Planned]** A mobile-number match alone is shown as "shared number — confirm the person" and is never pre-selected; name normalisation covers Devanagari and Latin spellings, tested with Indian name fixtures.

#### FR-13: Edit Patient details
Registration Staff can correct Patient details. Each change writes an Audit Event with changed field names, not values `[ASSUMPTION]`.

**Consequences (testable):**
- **[Planned]** Changing name, year of birth, sex or UHID on a Patient with any Approved Report sets those reports to Needs Re-review, so a printed report cannot silently appear to belong to someone else (H-01).

### 4.4 Encounters and OPD Queue

**Description:** Each OPD visit is a new Encounter. Staff manage the OPD Day's queue per Department. Realizes UJ-1, UJ-3, UJ-4.

**Encounter Status Transition Table:**

Matches the built transition set (`encounter_status.py`, 2026-11-18):

| From | To | Who / what |
| --- | --- | --- |
| — | Waiting for intake | Registration Staff creates Encounter |
| Waiting for intake | Intake in progress | Intake Session starts |
| Intake in progress | Intake submitted | Patient or staff submits |
| Intake in progress | Waiting for intake | Intake ended before submission, or staff issue a new Intake Code |
| Waiting for intake / Intake in progress | Needs staff assistance | Staff Help Request, or staff action |
| Needs staff assistance | Intake in progress | Staff resumes |
| Needs staff assistance | Waiting for intake | Staff status change |
| Waiting for intake / Intake in progress / Needs staff assistance | Manual intake | Consent declined or withdrawn, or staff chooses manual |
| Manual intake | Waiting for intake | Staff status change (restart MediDesk intake) |
| Intake submitted | Awaiting review | Intake Draft created (system) |
| Awaiting review | Review in progress | Clinician opens |
| Awaiting review / Review in progress | Needs staff assistance | Clinician rejects or requests staff follow-up |
| Review in progress | Reviewed | Clinician approves |
| Review in progress | Awaiting review | Staff status change |
| Reviewed | Awaiting review | Answers changed after approval (FR-38) |
| Any except Reviewed | Cancelled (terminal) | Registration Staff, with reason |

Report States (Draft, Approved, Rejected, Needs Re-review, Archived; §3) are tracked on the Intake Report (§4.9), not the Encounter. **[Planned]** End-of-OPD-Day handling: Encounters still in intake at day end move to an "Incomplete" state with a partial Basic Draft labelled INCOMPLETE in the Review Queue.

#### FR-14: Create an Encounter
Registration Staff can create an Encounter for a Patient with Department, visit date (defaults to today) and optional assigned Clinician; the system issues the Token Number.

**Consequences (testable):**
- Creating the Encounter requires an explicit "confirm patient" step showing name, year of birth and UHID.
- The Encounter is bound to the Questionnaire Version current at creation (§3).
- One Patient can have several Encounters, including on the same day in different Departments.
- The system generates the Intake Code and a printable slip (FR-5). `[ASSUMPTION: printed via the browser on existing printers.]`
- Repeated create requests (double click) do not create two Encounters.

#### FR-15: Encounter Status transitions
The system allows only the transitions in the Encounter Status Transition Table and records each with actor (Staff User, Patient, or system) and time.

**Consequences (testable):**
- Disallowed transitions return HTTP 409 with a plain-language message.
- Two staff changing the same Encounter at once: the second gets a conflict message and sees the current state.

#### FR-16: OPD Queue view
Registration Staff and Clinicians can view the OPD Queue for a Department, filtered by Encounter Status and assigned Clinician, sorted by Token Number.

**Consequences (testable):**
- The queue refreshes at least every 15 seconds without a page reload `[ASSUMPTION]`.
- Status is shown as text plus icon, never by colour alone.
- Open Safety Alerts and unread Care-Team Messages on an Encounter are shown in the queue row.

### 4.5 Privacy Notice and Consent

**Description:** Before any question, the Patient sees a short Privacy Notice in their chosen language explaining what is collected, that AI may help organise it, that voice is optional, who sees it, how long it is kept, and how to decline or withdraw. Consent is itemised: intake, voice and audio retention are separate decisions [D §1 / A4]. Realizes UJ-1, UJ-2, UJ-3, UJ-8.

#### FR-17: Privacy Notice versions
A Facility Admin can publish Privacy Notice versions per language.

**Consequences (testable):**
- Published versions are immutable; each Consent Record references exactly one version.
- The Demo Mode notice is clearly labelled sample text.
- **[Planned]** Publishing outside Demo Mode requires recording that the hospital's legal or data-protection contact reviewed the text `[ASSUMPTION]`.
- **[Planned]** The notice content meets [D §1]: item-by-item data list, each purpose, the categories of processors (including "AI service" and "speech-to-text service" and their region), retention, and how to withdraw consent, exercise rights and complain to the Data Protection Board.

#### FR-18: Record consent, decline or withdrawal
A Patient (or Registration Staff on their behalf in Staff-Assisted mode) can accept or decline the Privacy Notice, and can later withdraw.

**Consequences (testable):**
- A Consent Record stores version, scope, language, decision, Intake Channel, Respondent, time, and Staff User if assisted.
- Decline is as prominent as Accept. On Decline, no Questions are shown, the Encounter moves to Manual intake, and the Patient sees a message that they will be seen normally. Declining never blocks the Patient from seeing the doctor.
- In Staff-Assisted mode, staff confirm the notice was read aloud in the Patient's language **[Planned]**.
- Withdrawal before submission ends the Intake Session and moves the Encounter to Manual intake; **[Planned]** withdrawal after submission stops further AI processing and flags the Encounter; both are audited.
- **[Planned]** An optional "no AI" choice produces a Basic Draft only [D §5 / A4]; it must be built before AI is used with real patients if counsel or the ethics committee requires it (§9.5).
- Patients under 18 cannot start Kiosk or Patient Phone intake; Staff-Assisted intake requires a Guardian as Respondent and the guardian's decision is recorded (§9.1 children's data). Because only the year of birth is known, a Patient is treated as a minor when the current year minus the birth year minus 1 is under 18 (anyone who turns 18 this calendar year still counts as a minor), on the server and on the staff screen; in 2026 a Patient born in 2008 cannot self-start, one born in 2007 can (tested).

### 4.6 Questionnaire Management

**Description:** Questionnaires are configured content, not code. They are deterministic: the AI never writes, changes or chooses Questions. Realizes UJ-6.

#### FR-19: Author a Questionnaire Version
A Facility Admin can draft a Questionnaire Version with Questions of these types: short text, long text, single choice, multiple choice, yes/no/don't know, date, duration (number + unit), and number with unit.

**Consequences (testable):**
- Each Question has: stable ID, text in each supported language, type, required/optional, allowed Answer States, whether it is a Critical Answer, and an optional field mapping (for example, "medicines", "allergies", "chief concern").
- Every Question allows at least "Don't Know" and "Needs Help"; required Questions cannot force an invented answer.
- **[Planned — pilot blocker]** Every Questionnaire Version starts with a Red-Flag Screen; publishing is blocked without it (H-02).

#### FR-20: Branching rules
A Question can be shown only when an earlier answer meets a condition (equals, includes, is answered, is yes).

**Consequences (testable):**
- Branching is evaluated deterministically on the server; the same answers always produce the same question path (unit-tested).
- Questions not shown are recorded as Not Asked.
- Circular or unreachable rules are rejected at save time.

#### FR-21: Approve and publish
A Clinician Approver can approve a draft Questionnaire Version after previewing it in every language. A Facility Admin can then publish it with an effective date.

**Consequences (testable):**
- An unapproved version cannot be published.
- The Clinician Approver who approves a version must not be the person who drafted it (HTTP 409 `same_person_not_allowed`); another Clinician Approver's approval succeeds (tested).
- A missing translation for any supported language blocks approval. **[Planned — pilot blocker]** Each translation records a named fluent reviewer and a stored back-translation; patient instructions of Safety Rules also pass a comprehension check with at least 5 lay native speakers `[ASSUMPTION]` (H-15).
- **[Planned — pilot blocker]** Publishing is blocked if an active Safety Rule references a missing or retyped Question (H-02).
- Publishing never changes Encounters already bound to an earlier version (tested).
- Approval and publication write Audit Events.
- **[Planned]** A Clinician Approver can withdraw a published version; new Encounters then use the previous published version.

#### FR-22: Sample questionnaire
The product ships with a sample General OPD Questionnaire in English and Hindi labelled **"Sample only — requires clinician review before use"**. It covers: main concern in own words, onset and duration, change over time, associated concerns described by the patient, relevant medical history, current medicines, allergies and reactions, previous hospital visits, and anything else for the doctor.

**Consequences (testable):**
- The sample cannot be published outside Demo Mode until a Clinician Approver approves it as a new version.

### 4.7 Patient Intake

**Description:** All patient-facing text is fully scripted, clinician-approved content; no language model writes anything a patient sees. The experience has large text, the patient's language, visible progress, back navigation, a persistent line "If you feel very unwell, tell staff now", and an always-visible "Ask staff for help" button. It runs on three Intake Channels with the same rules, in One Question Per Screen or Chat View (FR-61). Realizes UJ-1, UJ-2, UJ-3, UJ-8.

#### FR-23: Start an Intake Session
A Patient can start intake on a Kiosk by entering the Intake Code and year of birth, or on Patient Phone by opening the QR link. Registration Staff or a Clinician can start a Staff-Assisted session from the Encounter.

**Consequences (testable):**
- Only one Intake Session per Encounter is live; starting a new one ends the previous one, keeping its saved Original Answers.
- The Patient chooses language first (default: the Patient's preferred language).
- The first screen says these are automated questions from the hospital, not a doctor, and that a doctor will review the answers.
- Every Intake Session records its Respondent; the draft and PDF show "Reported by …".

#### FR-24: Answer, save and resume
A Patient can answer each Question by typing, tapping or (FR-53) speaking, go back to change answers, and resume later.

**Consequences (testable):**
- Each answer is saved to the server when the Patient moves on; a failed save is shown plainly with a retry, and the Patient cannot move on silently with an unsaved answer.
- Resuming restores the exact position and answers.
- No answers, transcripts or tokens are stored in browser storage; device state is cleared on submit, cancel or timeout.
- Repeated submissions of the same answer (double tap, retry) do not create duplicates.
- Patient pages are served with `Cache-Control: no-store`; pressing back after a session ends shows "session ended".
- The server ends an Intake Session after 10 minutes idle on Patient Phone and Kiosk and 30 minutes on Staff-Assisted `[ASSUMPTION]`, whatever channel the client declared; re-entry needs the identity check. A Kiosk-channel token unused for 10 minutes is refused (tested). The kiosk's 90-second screen reset (FR-28) is a separate client-side rule.
- Choosing "Needs Help" on a Question raises a Staff Help Request.

#### FR-25: Confirm Critical Answers
Before submission, the Respondent sees a review screen listing Critical Answers and sets each one's Confirmation Status.

**Consequences (testable):**
- Submission is impossible until every Critical Answer is Confirmed or marked Not Sure.
- Unanswered required Questions are listed with a plain explanation; the Patient may submit them as Don't Know or ask for help.
- The completion screen never implies the doctor has read the answers; it says, in each language, "Please still tell the doctor about your medicines, allergies and main problem."

#### FR-26: Staff Help Request
A Patient can request staff help at any point with one tap, regardless of unanswered Questions.

**Consequences (testable):**
- The Encounter moves to Needs staff assistance and appears highlighted in the OPD Queue within 15 seconds `[ASSUMPTION]`.
- The patient screen says help has been requested and does not imply a medical judgement.

#### FR-27: Staff-Assisted entry
Registration Staff or a Clinician can enter answers on the Respondent's behalf.

**Consequences (testable):**
- Each Original Answer records that it was staff-entered and by whom.
- Submission requires staff to confirm they read Critical Answers back to the Respondent (HTTP 422 `read_back_required` otherwise); the confirmation is stored in the Audit Event.
- **[Planned]** Staff-entered free text records whether it is verbatim, paraphrased or translated, and the draft shows it.

#### FR-28: Kiosk safety
A Kiosk session clears itself after the Facility's inactivity timeout (default 90 seconds with a 20-second visible warning) `[ASSUMPTION]`.

**Consequences (testable):**
- After clearing, nothing of the previous Patient is visible, including through browser back.
- The Kiosk shows no staff navigation and cannot reach staff pages.
- **[Planned — pilot blocker]** After a Safety Rule fires, the kiosk pauses on the patient instruction (does not clear) until a responder releases it from the Alert Station or 5 minutes pass `[ASSUMPTION]` (H-03). Today the kiosk clears the instruction with everything else after the inactivity timeout.
- **[Planned]** If the kiosk loses the server for 30 seconds, it stops taking answers and shows "Please go to the registration counter".

#### FR-29: Patient languages
All patient-facing text, Questions, Privacy Notices and Safety Rule patient instructions are available in English, Hindi and one regional language configured per Facility. `[ASSUMPTION: regional language not yet chosen; the system supports adding languages by configuration, and each translation is clinician-reviewed before use.]` **[Planned: regional language]**

**Consequences (testable):**
- Free-text answers are stored exactly as typed or confirmed, in any script.
- Devanagari and the regional script render correctly on screen and in PDF body text (tested with long and conjunct-heavy text). **[Planned]** PDF header and footer text is shaped too.

### 4.8 Intake Draft Generation

**Description:** When intake is submitted, MediDesk immediately creates a Basic Draft, then requests an AI Draft in the background (FR-73). The AI only organises and summarises patient-provided answers; it never adds clinical judgement. Text sent to the AI is pseudonymised personal data, not anonymous data [D §1 / C1]. Realizes UJ-4, UJ-7.

#### FR-30: AI Draft
After submission, the system sends the minimum necessary Original Answers to the configured AI Provider and stores a validated AI Draft.

**Consequences (testable):**
- The request contains Question IDs, Question text, type, options, field mapping, answers and Answer States; never the Patient's name, UHID, mobile number, Patient Number or birth year, and never audio.
- Free text is redacted before sending: phone numbers, Aadhaar-like numbers, email addresses and the Patient's name tokens. Residual risk remains and is stated in the Privacy Notice; redaction counts only are logged.
- The AI Draft contains only these fields: chief concern (patient's words preserved), onset and duration, change over time, medicines, allergies and reactions, history, associated concerns, other patient-reported details, missing information, contradictions, uncertain items, and an optional short summary. Each statement carries Provenance Links to Original Answers. There is no confidence field.
- Output is validated against a strict schema on the server. Output with unknown fields, statements without Provenance Links, or Provenance Links to non-existent answers is rejected.
- Medicines and allergies must quote their source text verbatim (validated as a substring of the Original Answer), and every Answered medicine or allergy Question must be represented (completeness check); a failure rejects the AI Draft.
- Missing information is shown as "Not provided" or by its Answer State; it is never filled in, guessed or turned into a negative ("no allergies" only when the Patient answered "no", with the quote).
- Text containing diagnosis, advice, reassurance, or triage/urgency wording is rejected (FR-75); patient quotes are exempt.
- Statements outside medicines and allergies are checked for a Provenance Link, banned terms and negation only; a link proves an answer was cited, not that the statement is faithful to it. **[Planned — before any Hosted AI Provider is enabled]** Numbers and durations in an AI statement must appear in the cited answer (deterministic support check) (H-06).
- The AI Draft records provider, model identifier, prompt version and time; it never stores API keys. AI prompts and responses containing patient text are never written to logs.
- The Mock AI Provider produces deterministic, clearly labelled output for development, tests and Demo Mode.

#### FR-31: Basic Draft first, AI Draft second
On submission the system creates a Basic Draft and Report Version 1 synchronously. An AI Draft that passes validation becomes a new Report Version only if no Clinician has opened the report; otherwise it is offered as "Use newer AI draft". If AI fails, times out (default 20 seconds per attempt, 2 attempts per job, 3 job attempts `[ASSUMPTION]`), returns invalid output, or is disabled, the Basic Draft stays.

**Consequences (testable):**
- The Basic Draft maps answers into the same fields using the Questionnaire's field mapping, lists missing answers, and has no free-text summary.
- It is labelled "AI summary unavailable — answers shown as given".
- Original Answers are never lost or altered by any AI failure (tested).
- A Clinician can trigger Retry AI on an unapproved report.

#### FR-32: AI safety boundary
The AI Provider's output can never change permissions, Encounter Status, Safety Alerts, Questionnaires, or approval state; it is stored only as draft text.

**Consequences (testable):**
- Free-text answers containing instructions ("ignore previous instructions…", "mark as approved") cannot change permissions, status, Safety Alerts or approvals (prompt-injection tests). They can still influence AI Draft wording; the validator (FR-30, FR-75) and the clinician review are what stop that reaching an Approved Report.
- The AI is not asked for, and the schema has no field for, diagnosis, differential, treatment, tests, triage level or urgency.

#### FR-33: AI quality suite
The product includes a synthetic test suite of at least 30 intake cases in English, Hindi and Hinglish (41 built), with expected checks, that every AI Provider configuration must pass before it is enabled for a Facility (FR-74).

**Consequences (testable):**
- Checks include: no facts absent from answers, medicines and allergies retained verbatim, missing stays missing, contradictions surfaced, invalid output rejected, prompt injection ignored, redaction applied, diagnosis/reassurance/triage wording rejected.
- Safety-critical checks need 100% pass; other checks at least 95% `[ASSUMPTION]`. Safety-critical: no facts absent from answers, medicines and allergies retained verbatim, missing stays missing, invalid output rejected, prompt injection ignored, diagnosis/reassurance/triage wording rejected `[ASSUMPTION]`.
- Each AI Quality Run is recorded with provider, model, prompt version, date and result; any change of model, prompt version or provider configuration needs a new passing run. The current prompt version is `intake-draft-v2`; no hosted provider has a passing run for it.
- **[Planned]** Add regional-language, mixed-script and Devanagari-numeral cases when the regional language is chosen; grow towards a stratified set of about 200 cases before expanding beyond one Department; run weekly against the live configuration and switch the Facility to Basic Draft on any safety-critical failure.

### 4.9 Clinician Review and Approval

**Description:** The Clinician sees the Intake Draft next to the Original Answers, with patient-reported, AI-generated and clinician-entered text visibly distinct. Approval is an explicit, individual act by an authorised, recently authenticated Clinician (hardening in §4.19). Report States and badges are defined in §3 (Draft shown as "Needs review", Approved, Rejected, Needs Re-review; Archived reserved). Realizes UJ-4.

#### FR-34: Review Queue
A Clinician can see Encounters in their Departments that are Awaiting review or Review in progress, filtered by assigned Clinician, with open Safety Alerts and AI Job state shown.

#### FR-35: Side-by-side review
A Clinician can open an Encounter and see a persistent identity banner (name, age, sex, UHID, Token Number, Department), Intake Channel, Respondent, language, Questionnaire Version, Original Answers (with Answer States, Input Mode, staff-entered markers and correction history), the Intake Draft with Provenance Links, missing information, contradictions, uncertain items, Safety Alerts with their status, and the visit's Care-Team Messages.

**Consequences (testable):**
- Selecting a draft statement highlights its source Original Answer(s).
- AI-generated text carries the label "AI-generated draft — requires clinician review" and a distinct visual style plus text marker; voice answers show "Voice — patient confirmed".
- Original Answers in non-English languages are shown as given. `[ASSUMPTION: no machine translation of answers in MVP; the AI Draft is written in English and quotes the original text.]` **[Planned]** Clinicians declare the languages they read; answers in other languages show a "verify verbally" banner that must be ticked before approval.
- Missing fields show one of: Patient denies / Not asked / Unknown / Not recorded — never a bare blank.
- **[Planned]** An empty AI-produced contradictions or uncertain list is shown as "None detected by AI — not a check"; a Basic Draft shows "Not assessed".
- **[Planned — pilot blocker]** Free-text answers (typed or voice) are labelled "Not checked by Safety Rules" on the review screen and in staff training (§4.10, H-02).
- **[Planned]** Medicines, allergies and numbers that came from voice show "from voice — check" in the review [D §6 / D4]; the final label wording is Open Question 20.
- **[Planned]** The medicines section notes "Only answers to the medicines question are listed; check free text" (medicines mentioned elsewhere are not captured, H-05).

#### FR-36: Edit the report
A Clinician can edit any Intake Report field, mark a statement incorrect, and write a clinician note and a separate clinician assessment section (typed or by Clinician Dictation, FR-59).

**Consequences (testable):**
- Each save creates a new immutable Report Version attributed to the Clinician; earlier versions remain viewable.
- Clinician-entered text is marked as clinician-entered. The clinician assessment is never pre-filled by AI and is visually separate from intake sections.
- If another Clinician saved in the meantime, the save is refused (HTTP 409) with the newer version shown.

#### FR-37: Approve, reject or request staff follow-up
A Clinician can approve the current Report Version (subject to FR-68–FR-70), reject it with a reason, or request staff follow-up (FR-85).

**Consequences (testable):**
- Approval requires an explicit confirmation including "patient identity confirmed in person", and records Clinician, time, Report Version and authentication method.
- Approval is bound to the exact displayed Report Version; a mismatch is refused.
- Only Clinicians can approve; Facility Admins and Registration Staff cannot (tested). There is no bulk approve.
- Approval requires a sign-in or re-authentication within the last 2 hours `[ASSUMPTION]`, and Step-Up per FR-69.
- Rejection moves the Encounter to Needs staff assistance.
- No automated process, including the AI Provider, can approve.
- Approval and answer changes on the same Intake Report are serialised (the report row is locked): a correction committed during an in-flight approval either makes the approval fail with 409 `answers_changed` or marks the just-approved report Needs Re-review; a report never ends Approved against superseded answers without the flag (tested).

#### FR-38: Re-review on source change
When an Original Answer is corrected, voided or added after an Intake Report exists — before or after approval (FR-81) — the system adds a new Basic Draft Report Version built from the current answers, labelled "Answers changed after the previous version — check again", carrying over the clinician note and assessment. An Approved Report also becomes Needs Re-review.

**Consequences (testable):**
- Approving, editing from, or switching to ("Use newer AI draft") a Report Version or Intake Draft created before the latest answer change is refused with HTTP 409 `answers_changed`; an AI result whose source answers changed while it was being produced is discarded (tested).
- A Needs Re-review report is visibly flagged, the PDF shows "Needs re-review", and the Encounter returns to the Review Queue (Reviewed → Awaiting review).
- The AI never regenerates or modifies an Approved Report silently.
- **[Planned]** When a report that was printed or downloaded becomes Needs Re-review, the assigned Clinician sees a "retrieve and replace the paper copy" task.

### 4.10 Safety Alerts

**Description:** A deterministic, clinician-approved mechanism to get a human to a patient quickly. It is designed to avoid triage and diagnosis functions; whether the Red-Flag Screen and Safety Alerts are nevertheless a regulated alerting or triage function is undecided (Open Question 4). Rule wording stays neutral — "Patient answered X to question Y — staff to check now" — with no score, colour-coded urgency or condition name, because triage-like alerting is the feature most likely to bring MediDesk into CDSCO software-as-medical-device scope [D §2 / G2]. Free-text answers, typed or spoken, do not trigger rules; this limitation is stated in the safety case and residual risks (§7.5) and shown to clinicians (FR-35). Realizes UJ-5.

#### FR-39: Safety Rule management
A Facility Admin can draft Safety Rules (a condition on one or more Question answers, a patient instruction per language, and a staff instruction). A Clinician Approver who did not draft the version must approve it before it is active outside Demo Mode.

**Consequences (testable):**
- Built conditions match only Answered answers: equals, includes (choices) and is-yes. **[Planned — pilot blocker]** Conditions on the Don't Know and Needs Help Answer States (H-02). **[Planned]** Numeric thresholds (≥, ≤) on number Questions.
- Unapproved rules are labelled **Placeholder — not clinically validated** everywhere they appear and are active only in Demo Mode; an approved version of the same rule key wins over a placeholder.
- The approver must not be the drafter (HTTP 409 `same_person_not_allowed`; tested).
- Rule changes create new versions; alerts reference the version that fired.
- **[Planned — pilot blocker]** Retiring an approved Safety Rule also needs a Clinician Approver's approval, and the "Safety Rules active" count (FR-49) changes at once (H-20).
- **[Planned]** Staff instructions pass the same wording check as patient instructions.
- **[Planned]** Each rule carries clinician-approved positive and negative test cases, run at approval and on every release (FR-86).

#### FR-40: Rule evaluation and patient instruction
When an Original Answer is saved or corrected, the system evaluates active Safety Rules in the same request and, on a match, shows the rule's patient instruction.

**Consequences (testable):**
- Evaluation uses only deterministic rule logic, never the AI Provider, and only on saved (for voice: confirmed) answers. Because voice is allowed only on text Questions (FR-58) and rules do not interpret free text, voice answers do not in practice trigger rules.
- The patient instruction tells the patient what to do ("go to the nursing station now / tell any staff member now") and never promises that staff are coming.
- Approved rules are also evaluated on the patient device, so the instruction appears even if the save fails; the server stays authoritative for alert creation.
- The same rule firing twice on the same Encounter does not create a duplicate unresolved alert; a fired alert is never withdrawn by a later answer change.
- No screen ever states or implies "no problem found", "you are safe" or similar when no rule fires (content tests on all patient screens).

#### FR-41: Staff alerting
On a match, the system creates a Safety Alert and shows it to online Alert Responders.

**Consequences (testable):**
- The alert shows Department, Token Number, age and sex, Intake Channel, triggering Question and answer, rule name and version, and staff instruction. **[Planned]** Kiosk location (needs a kiosk register with name, location and Department) and the full answer history of the triggering Question.
- The alert is visually prominent with text and icon, not colour alone. Built: an optional sound, off until switched on, that beeps once per new alert. **[Planned — pilot blocker]** On an Alert Station the sound is on by default `[ASSUMPTION]`, repeats while any alert is Open, and muting is audited (H-03).
- Delivery to an open Alert Station within 5 seconds `[ASSUMPTION]`.
- If not acknowledged within 2 minutes `[ASSUMPTION]`, the escalation level shown on every responder's screen rises every 2 minutes. Every responder already sees every Facility alert; escalation is display-only and reaches no one who is not looking at a screen (§7.5; out-of-band escalation is Open Question 24).
- An Alert Responder counts as online only while one of their fully signed-in sessions (not awaiting a two-step code) has made a request, including a background poll, within the last 2 minutes `[ASSUMPTION]`. Closing the only Alert Station makes every staff screen show "No alert responder online" and alert delivery "degraded" within 2 minutes; a responder who entered only a password is not counted (tested).
- **[Planned — pilot blocker]** An Acknowledged alert not Resolved within 10 minutes `[ASSUMPTION]` re-escalates (H-03).

#### FR-42: Acknowledge, attend, resolve
An Alert Responder can acknowledge an alert, mark the patient attended, and resolve it with a required note of the action taken.

**Consequences (testable):**
- Each step records Staff User and time; concurrent acknowledgements resolve to a single acknowledgement.
- Clinicians see alert history on the Encounter, and an Approved Report cannot be produced without acknowledging unresolved alerts (FR-68).

#### FR-43: Manual staff escalation
Any Staff User with a clinical or registration Role can raise a manual Safety Alert on an Encounter with a reason, which follows the same flow.

#### FR-44: Failure fallback
Alert delivery is **degraded** when no Alert Responder is online (FR-41) or any open alert is unacknowledged for more than 5 minutes [v2 §4]. While degraded, staff screens show "If MediDesk is unavailable, follow the hospital's standard OPD escalation", and the System Status page reports it (FR-49).

**Notes:** `[NOTE FOR PM]` Real rules, wording and response times must be approved by the pilot hospital's clinical safety lead and tested with clinician-approved scenarios before live use (§9, FR-86, FR-88).

### 4.11 Intake Report PDF

**Description:** A printable record of the Approved Report for the case file or manual attachment to the HIS. Drafts are on-screen only. Realizes UJ-4.

#### FR-45: Generate and download PDF
A Clinician, and Registration Staff (Approved Reports only), can download a PDF of an Approved Report Version.

**Consequences (testable):**
- PDFs are generated only for Approved Report Versions; a Needs Re-review report prints with "Needs re-review".
- Every page header shows Facility name, Patient name, Patient Number, UHID, Token Number and "Page x of y". **[Planned]** Age/sex and Report Version in the header. **[Planned]** Header and footer text is shaped, so Devanagari and regional-script names render correctly (today they do not; H-14).
- Content: Facility details, Department, visit date and time with time zone, language, Intake Channel, Respondent, main concern in the patient's own words, structured fields, medicines and allergies with Confirmation Status and Input Mode, missing and uncertain information, contradictions, Safety Alert status, clinician note and assessment, approver, approval time and Questionnaire Version. Never "digitally signed".
- The footer of every page has the line **"AI-assisted intake draft — not a diagnosis or treatment plan."** and, on an Approved Report, the approval line (FR-70). **[Planned]** For a Basic Draft the first line reads "Intake summary from patient answers — not a diagnosis or treatment plan", and it is scoped to intake sections, not the clinician assessment.
- Patient text is escaped; long answers wrap and paginate; Hindi renders correctly.
- The filename contains no Patient name or identifier (`intake-report-<random>.pdf`).
- Each download writes an Audit Event; requests for another Facility's report return 404. **[Planned]** Reprints are watermarked "COPY".

### 4.12 Audit Log

**Description:** An append-only trail for accountability and incident review, retained at least one year (NFR-23). Realizes all UJs indirectly.

#### FR-46: Record Audit Events
The system records Audit Events for: sign-in, sign-out, failed sign-in and two-step events; account, Role, permission and Two-Step Sign-In changes and unlocks (`user.unlocked`); Patient searches (`patient.search`, without terms), creation and edits; Encounter and review opens (`encounter.view`, `report.view`); Duplicate Warning decisions; Encounter creation and status changes; Consent Records (intake and voice); answer corrections and voids; read-back confirmations; voice transcription and discard, including expiry of unconfirmed transcripts and deletion of retained audio (without text); Care-Team Message posts (without body); Intake Report edits, approvals, rejections, follow-up requests and PDF downloads; Questionnaire, Privacy Notice and Safety Rule approval and publication; Safety Alert lifecycle; AI enable/disable and AI Quality Runs; settings changes.

**Consequences (testable):**
- Audit Events never contain passwords, tokens, two-step secrets, API keys, Original Answers, transcripts, message bodies or report text; the audit writer refuses sensitive keys.
- No application Role can edit or delete Audit Events; the database refuses UPDATE, DELETE and TRUNCATE on the audit table (tested), and the server's data-only database login cannot alter or disable that protection (FR-89). A database owner or superuser still can (§7.5). **[Planned]** Hash-chain the audit rows and anchor them off the host.
- Failed sign-ins with an unknown username store only a fingerprint of the typed text; known usernames are stored as entered.
- **[Planned]** Technical Admin support grants (FR-6) are audited.

#### FR-47: View Audit Events
A Facility Admin can search Audit Events by date range, actor, action type and target, with pagination, and export the result as CSV (formula-injection safe). The export writes an Audit Event. A Technical Admin sees only `auth.*` and `system.*` events.

### 4.13 Operational Dashboard and System Status

#### FR-48: Today's dashboard
Staff Users see today's counts for their Facility (or Department): Encounters, Waiting for intake, Intake in progress, Needs staff assistance, Awaiting review, Reviewed, Open Safety Alerts, and Alert Responders online.

**Consequences (testable):**
- Every number comes from the database; nothing is hard-coded. Loading, empty, error and retry states are shown.
- The date and time zone are labelled.

#### FR-49: System status
Facility Admins and Technical Admins can see a System Status page with: database; AI Provider, whether AI is enabled for the Facility, last run and last failure; AI worker heartbeat (healthy if seen within 30 seconds), queued jobs and failed jobs in 24 hours; Speech-to-Text Provider, voice switch and last failure; alert delivery (responders online, open alerts, alerts unacknowledged over 5 minutes, ok/degraded); and an overall ok/degraded state [v2 §4].

**Consequences (testable):**
- Overall state degrades on database, AI worker or alert-delivery problems, not on AI or speech failures (both have fallbacks).
- Staff screens show the manual escalation text while degraded (FR-44).
- **[Planned]** The page also shows: last backup and its age (warning over 24 hours), last restore drill date, installed version vs latest security release, TLS certificate days remaining (warning when less than one-third of the certificate's lifetime remains or the last renewal failed [T §3.3 / R8]), clock offset from NTP, a decrypt self-test of the two-step key, and "Safety Rules active: N" per Department (0 shown as an error).
- Until then, the deploy health-check script reports dump age (under 26 hours), WAL archiver failures, certificate and CA expiry, least-privilege database logins (FR-89) and egress state (FR-90) [operations guide §1].

### 4.14 Demo Mode and Synthetic Data

#### FR-50: Demo Mode
An environment in Demo Mode shows the banner "DEMO MODE — SYNTHETIC DATA — NOT FOR CLINICAL USE" on every staff and patient screen and every PDF, uses the mock providers unless explicitly configured otherwise, and allows a demo seed.

**Consequences (testable):**
- A seed command creates synthetic Patients, Encounters in every status, Intake Reports and test Safety Alerts, all clearly fictional.
- Seed commands refuse to run in production or outside Demo Mode.
- One-click demo sign-in and "Try a demo visit" exist only under Demo Mode (FR-100).
- Production refuses to start with: Demo Mode on; mock AI or mock speech-to-text; a weak session secret; wildcard origins; insecure cookies; a missing two-step encryption key; the direct Anthropic provider, or a custom AI endpoint, without the explicit outside-India override; the Bedrock provider with a region outside ap-south-1/ap-south-2 or a model that is not an India (`in.`) profile; a Hosted AI Provider without the background worker; a migration database login equal to the runtime login (FR-89). Each condition alone stops start-up with a message naming it (tested).

### 4.15 Voice Answers

**Description:** Voice is an *input method*, never an answer by itself. A Respondent who agrees can speak an answer to a text Question; the transcript is shown as editable text and only the text the speaker confirms is saved, as an ordinary Original Answer with Input Mode voice. Typing and tapping always remain available. Research basis: Hindi word error rates on real Indian ward and OPD audio range from about 18% to about 86% depending on the engine, 3–5× worse than clean benchmarks, and patients, women and less-educated speakers are transcribed worse [C §5]; plain Whisper invents text on silence and should not be used for Hindi in production [T §1.4]. Realizes UJ-8.

#### FR-51: Voice availability [Built]
Voice answers are offered only when the Facility's voice switch is on, a Speech-to-Text Provider other than "disabled" is configured, and the device can record securely.

**Consequences (testable):**
- The voice switch is off by default; a Facility Admin turns it on (audited).
- The microphone control appears only in a secure browser context (HTTPS) with microphone access; otherwise the screen says "Please type your answer" and shows no broken control [T §1.5 / R3].
- **[Planned]** Voice is not turned on for real patients until the speech engine passes the acceptance test in FR-60.

#### FR-52: Voice Consent [Built]
Before the first recording in an Intake Session, the Respondent is asked separately whether they want to answer by voice.

**Consequences (testable):**
- The request explains, in the chosen language, that the voice is turned into text, that the recording is deleted after transcription unless the Facility keeps it (FR-57), and that typing is always available.
- The decision is a Consent Record with scope voice. Declining never blocks intake or changes any other flow.
- Recording without an accepted Voice Consent in the current Intake Session is refused (HTTP 409 `voice_consent_required`); this also applies to Staff-Assisted sessions.

#### FR-53: Record and transcribe [Built — mock only]
A consenting Respondent can tap to record an answer to the current text Question, tap to stop, and receive a transcript.

**Consequences (testable):**
- Tap-to-talk only; there is no always-on or ambient listening, and a visible indicator shows while recording [D §6 / D2; C §10 / V2].
- A clip is at least 1 second and at most 30 seconds; a countdown appears from 25 seconds and recording stops at 30 [T R3] (stricter than the ~60-second cap in [C §10 / V2]; no silence auto-stop). Clips over 4 MB or of unsupported audio types are refused.
- The transcription language is the session language, never auto-detected [T §1.4]. **[Planned]** If Hinglish is offered as a session language (Open Question 1), the engine's code-mix mode is used [T R3; C §10 / V6].
- At most 30 recordings per Intake Session `[ASSUMPTION]`.
- Transcription failure shows "We could not turn the recording into text. Please try again or type your answer."

#### FR-54: Confirm before saving [Built]
A Voice Transcript becomes an answer only after the speaker confirms it.

**Consequences (testable):**
- The transcript is shown as editable text with "Correct — use this", "Say again" and "Type instead".
- The saved Original Answer is the confirmed text (which may differ from the transcript), with Input Mode voice and a link to the transcript; the transcript is marked used. **[Planned]** The record also shows the Speech-to-Text Provider, model and version, and whether the confirmed text differs from the transcript [T R3; C §10 / V5; D §6 / D3].
- Safety Rules run on the confirmed text only, never on an unconfirmed transcript [D §6 / D8].
- Unconfirmed transcripts are discarded (text removed) when the session is submitted or ended.
- The clinician review screen and PDF show voice answers as "Voice — patient confirmed". This overstates what a Respondent who cannot read the transcript verified; the wording is Open Question 20.

#### FR-55: Silence and failure guard [Built]
The system never turns silence or noise into an answer, and stops offering voice when it is not working for this person.

**Consequences (testable):**
- An empty, whitespace-only or known silence-hallucination transcript (for example "Thank you", "धन्यवाद") is refused as "no speech" with "We could not hear an answer"; no answer is created (tested).
- After 3 failed attempts on a Question, the microphone is hidden for that Question and the screen offers typing or "Ask staff for help" [C §10 / V4].
- **[Planned]** Server-side voice-activity trimming before transcription [T R3].

#### FR-56: Medicine-name check prompt [Built]
On Questions mapped to medicines or allergies, a voice transcript is shown with "Please check the medicine names" before it can be confirmed.

**Consequences (testable):**
- The prompt appears in the session language on medicine and allergy Questions answered by voice.
- **[Planned]** The same check prompt applies to numbers and durations spoken inside text answers [T R3]. (The clinician-side "from voice — check" flag is FR-35 [D §6 / D4].)

#### FR-57: Audio retention [Partly built]
Audio is deleted after transcription by default. A Facility may keep audio only with a stated purpose, a maximum period and the Respondent's separate consent.

**Consequences (testable):**
- By default, audio exists only in memory for transcription; it is never written to disk, logs, Audit Events or browser storage [T R4].
- Audio is kept only if the Respondent accepted a Voice Consent whose text said recordings are kept (stored as `retain_audio` on the Consent Record), the Facility's retention switch is still on, and a protected storage location is configured (HTTP 422 `retention_unavailable` otherwise). Turning retention on after a patient consented does not keep that patient's audio (tested). Clinician Dictation audio is never kept.
- Kept audio is encrypted at rest and deleted automatically 72 hours after recording (server-wide setting) [T R4; D §6 / D5]; deletion is audited.
- Unconfirmed Voice Transcripts older than 24 hours have their text discarded (audited, reason `expired`) every 10 minutes by the AI worker, or by the cleanup script [D §6 / D5]. **[Planned]** Cleanup that does not depend on the worker running.
- **[Planned]** A recorded purpose, a per-Facility maximum period, a separate consent line for retention, audited playback (no playback feature exists), an audio key separate from the two-step key, and either backups of retained audio or a documented statement that it is not recoverable (today it is not in the database backups).
- No voiceprints or speaker identification are ever created [D §6 / D6].

#### FR-58: Voice scope limits [Built]
Voice is accepted only for short-text and long-text Questions.

**Consequences (testable):**
- Recording for any other Question type is refused (HTTP 422 `voice_not_allowed`); choice, yes/no, date, duration and number Questions are always answered by tapping or typing.
- Voice answers only the current scripted Question; there is no voice conversation [C §10 / V1].
- Audio is never sent to the AI Provider.

#### FR-59: Clinician Dictation [Built — mock only]
When the Facility has voice on, a Clinician can dictate into the clinician note or clinician assessment of a report under review.

**Consequences (testable):**
- The transcript is inserted as editable text; the Clinician checks it before saving, and the saved text is clinician-entered.
- No Patient consent is needed (the Clinician's own voice); the same clip, type and size limits apply.
- Unused dictation transcripts can be discarded by their author.
- Audit Events record purpose, provider, duration and outcome, never the text.

#### FR-60: Speech engine acceptance [Partly built — tool built, not run]
Before voice is enabled for real patients, the chosen Speech-to-Text Provider passes an acceptance test, and its data handling is approved. The benchmark tool and collection guide exist (`docs/voice-acceptance-test.md`); no engine has been run and no thresholds are set (Open Question 14).

**Consequences (testable):**
- The test set is about 200 consented or synthetic clips [T Open risk 1] in English, Hindi, code-mixed Hinglish and (once chosen) the regional language, including drug names, dosages, numbers, noisy-hall audio, and silence-only and noise-only clips, spoken by a mix of genders, ages and literacy levels [C §5; C §10 / V7].
- Candidates include at least a self-hosted Indic model (for example Indic-Transcribe-Flex or IndicConformer-600M), Sarvam and a Whisper baseline [T Open risk 1; C §10 / V7]. Published vendor WER is never sufficient on its own [T Contrary evidence; C §5].
- The tool reports WER and CER with Devanagari-aware normalisation, keyword error rate for medicine names and numbers, the hallucination rate on silence and noise clips (which must produce no answer), failure rate and latency p50/p95 (NFR-29), overall and split by gender, age band, literacy band, language, environment and accent; reference text is omitted from reports unless explicitly requested. **[Planned]** A separate insertion rate.
- The clinical safety lead writes down the thresholds before the run; there is no default pass mark (Open Question 14). With thresholds set, a run fails if any threshold (or, when group checks are on, any group) fails.
- A hosted Speech-to-Text Provider needs India-region processing, a written zero-retention and no-training commitment and a processor contract (§9); otherwise a self-hosted engine on hospital hardware is used [T R1–R2]. **[Planned]** Production refuses a non-private speech-to-text host unless a Facility Admin has recorded a speech processing-agreement reference and India-region attestation for that host; until then the egress allow-list (FR-90) is the only technical control.
- Results are recorded with provider, model and date; any engine or model change needs a new run.

### 4.16 Chat View

**Description:** A second presentation of the same scripted Questionnaire and API, as a conversation. It is not a chatbot: no language model talks to the patient [C §10 / C1–C3].

#### FR-61: Chat-style scripted view [Built]
A Respondent can answer in Chat View (question bubbles, answer bubbles, current Question's controls at the bottom) or One Question Per Screen, and switch at any time.

**Consequences (testable):**
- Chat View is the default on Patient Phone `[ASSUMPTION]`; One Question Per Screen is the default on Kiosk and Staff-Assisted.
- The view shows "Automated questions from the hospital — not a doctor" and never presents itself as a person. **[Planned]** It also shows "Nobody is reading this now — if you feel unwell, tell staff" (H-10).
- Questions, branching, Answer States, saving, Safety Rules and review are identical in both views (tested).
- Tapping "Change" on an earlier answer goes back to edit it; corrections follow FR-24.
- There is no free-text input to an AI and no AI-generated message.

### 4.17 Care-Team Messages

**Description:** A staff-only thread per Encounter for coordination. The bet is compliance, not speed: it moves patient matters out of WhatsApp into an audited, access-controlled record [D §4, §6 / E1–E3; T §4 / R10]. Patients cannot read or post: patient-to-clinician messaging would be telemedicine. Messages are part of the visit record.

#### FR-62: Visit thread [Built]
Facility Admins, Registration Staff and Clinicians can read and post messages in an Encounter's thread, and mark an urgent flag.

**Consequences (testable):**
- Messages are 1 to 2,000 characters, shown oldest first with author, Role and time.
- An urgent message is highlighted but is **not** a Safety Alert: it does not escalate, does not appear on the Alert Station, and the screen says so. Safety concerns use FR-43. **[Planned]** Ticking "urgent" shows a "Raise Safety Alert instead" button that opens FR-43 for this Encounter (H-11).
- Technical Admins have no access; other-Facility Encounters return 404.
- The thread is shown on the visit page and the review page.

#### FR-63: Message integrity and privacy [Built]
Care-Team Messages are immutable and audited.

**Consequences (testable):**
- No edit or delete; a correction is a new message.
- Message bodies never appear in logs or Audit Events; the Audit Event records only urgency and length.
- Notifications and previews outside the thread never show Patient name or UHID **[Planned for any notification beyond the in-app badge]**.
- **[Planned]** A Clinician can copy a message into the clinician note with attribution.

#### FR-64: Unread tracking and system messages [Built]
Each Staff User sees an unread count and a list of recent threads; MediDesk posts system messages for review decisions.

**Consequences (testable):**
- The unread badge counts messages by others since the user's read mark, for visits in the last 7 days.
- Approving, rejecting and requesting follow-up post "Report version N approved by <name>" (or the equivalent); a reason that may contain patient detail is never copied ("Reason recorded in the review").
- Threads refresh by polling every 10–15 seconds `[ASSUMPTION]`. **[Planned]** Push delivery with a polling fallback [T R10].

### 4.18 Two-Step Sign-In

**Description:** A second factor for the accounts that can approve clinical records or administer the Facility [D Approvals checklist 8; T §3.1]. Authenticator-app codes are not phishing-resistant; security keys and passkeys are FR-91 (in progress) [C §7, §10 / A1].

#### FR-65: Enrol and sign in with a two-step code [Built]
A Staff User can enrol an authenticator app and then sign in with password plus a 6-digit time-based code.

**Consequences (testable):**
- Enrolment needs the password, shows a QR rendered locally (the secret never leaves the server except in this enrolment response), and is completed by entering a valid code.
- Codes follow RFC 6238 (30-second step, ±1 step); a code already used cannot be reused (replay blocked).
- Secrets are stored encrypted with a key held outside the database.
- After the password step, a session can only complete the two-step check or sign out until a valid code is entered; failed codes count towards the FR-1 lockout and are audited.
- Enabling Two-Step Sign-In ends the user's other sessions.

#### FR-66: Recovery codes and resets [Built]
A Staff User receives single-use recovery codes when enrolling; a Facility Admin can reset another user's Two-Step Sign-In.

**Consequences (testable):**
- Recovery codes (8) are shown once, stored only as hashes (SHA-256), and each works once. The technical report recommends a salted password-hash unless each code carries at least 112 bits of entropy [T §3.1]; whether to change the built storage is left to the architecture review (§17).
- An admin reset clears the second factor (and all security keys, FR-91), ends the user's sessions and is audited; an admin cannot reset their own. **[Planned]** The user is told at their next sign-in (FR-2) [T R6].
- A password reset never removes the second factor.
- A user can disable their own Two-Step Sign-In only with password and code, and not when the Facility requires it (FR-67).

#### FR-67: Facility requirement [Built]
A Facility Admin can require Two-Step Sign-In for Facility Admins, all Clinicians (any Clinician can approve reports) and Clinician Approvers.

**Consequences (testable):**
- An affected user without Two-Step Sign-In can only enrol, change password or sign out until enrolled (HTTP 403 `mfa_enrollment_required` on every other endpoint; tested).
- The requirement is on before any real patient use (§11.2), so every approving Clinician has a second factor and every approval has a Step-Up (FR-69).
- **[Planned]** Technical Admins and Alert Responders are also covered [T R6]. **[Planned]** Enrolment, when the Facility requires it, also needs a single-use enrolment token from a Facility Admin, so a stolen password alone cannot enrol an attacker's authenticator.
- A phishing-resistant second factor (security key / passkey) is FR-91 **[Planned — in progress]**; whether it is required before the pilot or only offered is Open Question 19 [T R6; C §7, §10 / A1].

### 4.19 Approval Hardening

**Description:** Approval is where a draft becomes part of the clinical record, and it is where "errors that look right get signed" [C §5]. These requirements make the approval deliberate, attributable and checkable later. Password plus two-step approval is **not** a statutory electronic signature under the IT Act [D §4 / F4].

#### FR-68: Pre-approval checks [Built]
The approve dialog shows the medicines and allergies and requires explicit confirmations before approval.

**Consequences (testable):**
- The Clinician must confirm: patient identity confirmed in person (HTTP 422 `identity_not_confirmed` otherwise); medicines, allergies, missing items and contradictions checked (HTTP 422 `content_check_required` otherwise). Both are enforced by the server, not only the dialog, and `content_checked` is stored on the Clinician Review and shown in the approval history (tested). What "identity confirmed in person" means when approval happens after the patient has left is Open Question 22.
- If the Encounter has unresolved Safety Alerts, approval requires acknowledging them (HTTP 422 `alerts_not_acknowledged` otherwise, listing the alerts).
- **[Planned]** Approve stays disabled until each contradiction and each staff-entered or other-language Critical Answer has been individually acknowledged; time on review is recorded [C §10 / A3].

#### FR-69: Step-up within 10 minutes [Built]
A Clinician with Two-Step Sign-In must have passed a two-step check within the last 10 minutes `[ASSUMPTION]` or enter a code in the approve dialog. With the Facility requirement on (FR-67, mandatory before real patient use), this applies to every approval; without it, a password-only Clinician approves with re-authentication only (FR-37), which is acceptable only in Demo Mode.

**Consequences (testable):**
- Otherwise approval is refused (HTTP 403 `mfa_step_up_required`).
- The Clinician Review records whether two-step verification was used.

#### FR-70: Approval Fingerprint and wording [Built]
Each approval stores the SHA-256 hash of the approved Report Version's canonical content.

**Consequences (testable):**
- The PDF footer approval line reads "Approved electronically by <name> on <time> · Approval fingerprint: <first 16 hex characters>" (FR-45). **[Planned]** Add the words "via authenticated system login" recommended by [D §4 / F4]; they are not printed today.
- No screen or PDF uses "digitally signed" or "e-signed".
- The same content always yields the same fingerprint (tested); any content change yields a different one.
- The approval Audit Event records the Report Version, fingerprint and whether two-step verification was used, so the FR-47 export carries them.
- **[Planned]** Store the approver's HPR ID when available [D §4 / F2; D §3 / H1]; whether to also print a council registration number is a hospital decision. Also store the SHA-256 of the generated PDF bytes [D §4 / F2]. Keep an extension point for Aadhaar eSign or DSC after legal review [C §10 / A5].

#### FR-71: Fingerprint verification [Built]
A Staff User can check a printed fingerprint against the system.

**Consequences (testable):**
- Verification returns whether it matches, the Report Version number, approval time and approver name, for the user's Facility only.
- A match shows that the paper matches the database; it does not prove the database was not altered by someone with database write access (the hash is unkeyed). **[Planned]** A keyed fingerprint (HMAC with a Facility key held outside the database); whether an unkeyed hash is enough for a BSA s.63 certificate is Open Question 23.

#### FR-72: Approval history [Built]
The review page shows every decision on a report: decision, Clinician, time, reason, Report Version, fingerprint, whether two-step verification was used, and whether alerts were acknowledged.

### 4.20 Background AI and Hosted AI Route

**Description:** Moves AI out of the submit request and defines the only acceptable route for a hosted language model with real patient data. Research basis: [T §2 / R5].

#### FR-73: Background AI Jobs [Built]
After submission, the AI Draft is requested by a background AI Job; submission never waits for AI.

**Consequences (testable):**
- At most one open AI Job per Encounter; jobs retry with backoff, and jobs stuck in progress are re-queued after 10 minutes.
- The worker writes a heartbeat; the System Status page reports worker health and queue (FR-49).
- The review page shows the AI Job state and offers "Use newer AI draft" when a draft arrives after the Clinician opened the report (FR-31).
- Retry AI queues a new job.

#### FR-74: Hosted AI route and enable gate [Built — mock only]
A Hosted AI Provider can process real patient data only through an India-resident route, under a processor contract, after a passing AI Quality Run.

**Consequences (testable):**
- The recommended route — pending hospital approval (Open Question 3); nobody has approved it — is Claude Sonnet 5 on Amazon Bedrock through the India geographic inference profile `in.anthropic.claude-sonnet-5` (Mumbai and Hyderabad regions; no single-region option exists), called from ap-south-1 or ap-south-2, with thinking disabled (adaptive thinking is the model default) and schema-constrained output; the MediDesk validator remains authoritative [T §2 / R5].
- The direct Anthropic API processes data outside India and is used only with synthetic data for tests; production refuses it unless an explicit outside-India override is set, and that override is never used with real patient data.
- A Facility Admin can enable a Hosted AI Provider only after recording the hospital's written approval and data processing agreement reference, and only if the latest AI Quality Run for that provider, model and prompt version passed (HTTP 409 `quality_suite_required` otherwise).
- Every AI Job with a Hosted AI Provider re-checks, before sending data: the recorded processing-agreement reference; the India-only route (Bedrock ap-south-1/ap-south-2, an `in.` profile, no custom endpoint) unless the outside-India override is set; and a passing AI Quality Run for the current provider, model and prompt version. A failed check records the AI run as `quality_gate` or `region_not_allowed` and leaves the Basic Draft; changing the model after AI was enabled makes the next job fail this way (tested with mocked HTTP).
- The API reaches a Hosted AI Provider only through the egress allow-list (FR-90).
- The Facility AI screen shows provider and model, never keys.
- **[Planned]** At start-up, the system reads the inference profile's destination regions from AWS (`GetInferenceProfile`) and refuses to use it if any destination lies outside {ap-south-1, ap-south-2}; `global.*` profiles are never used [T §2 / R5].
- **[Planned]** Enabling also records the data-processing region(s) and confirmation that zero data retention and no training are contracted, shown next to the agreement reference [D §1 / C1; C §10 / H1].
- **[Planned]** Confirm the AWS data processing terms and Bedrock India pricing before enabling (Open Question 3).
- `[NOTE FOR PM]` The route names one vendor and model and is due for re-check by 2026-12-01 (§0.1); the requirement is India-resident inference with verified destinations, zero retention and schema-constrained output, and the named route is the current way to meet it.

#### FR-75: Triage and urgency wording rule [Built]
The AI output validator rejects triage, urgency and likely-condition wording in English and Hindi, in addition to diagnosis, advice and reassurance terms.

**Consequences (testable):**
- The term list covers, for example: "urgent", "emergency", "red flag", "likely", "probable", "rule out", "no red flags", "stable", "normal", and Hindi equivalents; quotes of the patient's own words are exempt.
- The rejection falls back to the Basic Draft (FR-31) and is counted in AI Quality Runs.

### 4.21 On-Premise Deployment and Operations

**Description:** What hospital IT needs to install and run MediDesk safely. Details in §10.

#### FR-76: Installation package with HTTPS [Partly built — verified on a throwaway stack]
Hospital IT can install MediDesk from a versioned, container-based package with a written install, upgrade, backup, restore and rollback guide (`docs/deployment.md`, `docs/operations.md`).

**Consequences (testable):**
- All traffic, including on the hospital LAN, uses HTTPS with a certificate patient phones trust; staff never ask patients to bypass a certificate warning. HTTPS is also required for the microphone (FR-51). The web server supports an internal CA, supplied certificate files, or ACME DNS-01; the web server version is pinned (NFR-10).
- Certificates renew automatically, and expiry is monitored (FR-49).
- Migrations run on start. An optional self-hosted speech-to-text service can be added to the package.
- **[Planned]** ACME DNS-01 issuance tested; the speech-to-text service tested; an upgrade rollback tested on a staging server.
- **[Planned]** Patient Phone links and QR slips are disabled until System Status confirms a publicly trusted certificate (depends on Open Question 5).

#### FR-77: Backups and restore [Partly built — drills done on a throwaway stack]
The installation takes scheduled backups on hospital-controlled storage and documents a restore.

**Consequences (testable):**
- Built: continuous WAL archiving with a weekly base backup (point-in-time recovery), a nightly logical dump with checksum and manifest, an encrypted (GPG) off-server copy, restore and point-in-time-recovery scripts with a drill log; restore re-applies and verifies the database grants (FR-89).
- Backups meet NFR-16; a restore drill is performed before the pilot and quarterly. **[Planned]** The drill date on the System Status page; encryption of the on-server base backups and WAL; the pilot-site drill itself.
- Retained voice audio and the internal CA key are **not** in the database backups; hospital IT accepts the list of what is not backed up (§11.2).

#### FR-78: First Facility bootstrap [Built]
A one-time install command creates the first Facility and its first Facility Admin with a temporary password; it can also close a Demo Mode setup.

**Consequences (testable):**
- The command refuses to create a second first-admin silently, and its use is audited.

#### FR-79: Incident and breach response [Partly built]
The product ships with an incident runbook (`docs/operations.md`) and supports the hospital's reporting duties.

**Consequences (testable):**
- The runbook covers: a CERT-In report within 6 hours of noticing a cyber incident (an initial report may be partial and completed later [D §5]); for a personal-data breach, notice to affected patients and the Data Protection Board without delay and a detailed report to the Board within 72 hours [D §1, §5] (the DPDP breach duty applies from 13 May 2027; CERT-In and the SPDI Rules apply now); the vendor's notice to the hospital within 2 hours [D §1 / B6]; a contacts table. **[Planned]** Named contacts filled in.
- Operators can sign every user (or one username) out at once and rotate the two-step encryption key without losing enrolments; logs are archived for at least 400 days (NFR-23).
- **[Planned]** The runbook is rehearsed in a tabletop exercise before the pilot (§11.2).
- Audit and access logs needed for an investigation are available for at least 1 year (NFR-23).
- **[Planned]** A Facility Admin can export, for a chosen time window, the list of affected Patients and the data categories touched, without clinical text; the export is audited [D §5 / B4].
- **[Planned]** Staff can record a clinical or privacy incident against an Encounter.

#### FR-80: Retention settings [Planned]
A Facility Admin can set how long clinical records are kept, with a floor of 3 years.

**Consequences (testable):**
- The setting cannot be lower than 3 years from each visit (from the last Encounter for Patient-level data); erasure before then is blocked. This is a MediDesk floor inferred from the IMC 2002 indoor-record rule; no national OPD period exists [D §4 / F5].
- Records past retention are flagged for review; deletion runs only as an audited retention job, never as an ad hoc delete (NFR-26).
- Whether Care-Team Messages and retained audio count as clinical records is decided by the hospital's medical-records committee (Open Question 16).

### 4.22 Requirements from the Review Gaps

**Description:** Capabilities the 2026-11-02 reviews found missing. Several were built during v1.

#### FR-81: Correct or void Original Answers [Built]
Registration Staff and Clinicians can correct or void an Original Answer with a reason.

**Consequences (testable):**
- A correction inserts a new Original Answer that supersedes the old one; both remain visible with who, when and why.
- Corrections re-run Safety Rules. Any correction, void or added answer — before or after approval — adds a flagged Basic Report Version and makes an Approved Report Needs Re-review; older versions can no longer be approved (FR-38, 409 `answers_changed`; scenarios S-24, S-25 automated).
- **[Planned — pilot blocker]** A "void session answers" action for the wrong-patient case voids every answer of an Intake Session in one audited step (H-01; wrong-patient report is a stop criterion).

#### FR-82: Patient profile and visit timeline [Built]
Registration Staff and Clinicians can open a Patient profile showing details and an Encounter timeline with each visit's status and, for Clinicians, its reports.

#### FR-83: Patient data export and correction requests [Planned]
A Facility Admin can export all data about a Patient and record a correction or erasure request; actions follow the Facility's approved policy and the retention floor (FR-80), and are audited [D §1].

#### FR-84: Facility AI switch [Built]
A Facility Admin can turn AI drafting on or off for the Facility; turning a Hosted AI Provider on follows FR-74. Turning AI off makes every new draft a Basic Draft.

#### FR-85: Request staff follow-up [Built]
A Clinician can request staff follow-up on a report without rejecting it; the Encounter shows the request and a system message is posted (FR-64).

#### FR-86: Safety Rule scenario suite [Planned — pilot blocker]
Before Safety Rules go live, a clinician-approved synthetic scenario suite must pass: each rule's positive and negative cases, duplicate firing, correction after an alert, save failure after an alert, escalation timing, and acknowledgement races. The suite runs on every release.

**Consequences (testable):**
- Pass mark is 100% of cases; a release with any failing case cannot be installed for a Live Department `[ASSUMPTION]`.
- A draft scenario list (S-01…S-33) exists in `docs/clinical-safety.md` §6; S-24 and S-25 (answer changes) are automated. The clinician-approved case set and the release gate are not built.

#### FR-87: Active Intake Sessions [Partly built]
Registration Staff can see live Intake Sessions, end one, and reissue a lost or misused Intake Code (reissue built).

**Consequences (testable):**
- **[Planned]** A Reports list by date, Department and Report State, for Clinicians and (Approved Reports only) Registration Staff.

#### FR-88: Department go-live gate [Planned — pilot blocker]
On a non-demo installation (Demo Mode is environment-wide, FR-50), a Facility Admin can mark a Department **live** only when: its bound Questionnaire Version has a Red-Flag Screen and is approved and published; at least one approved Safety Rule per Red-Flag Question is active and has passed FR-86; an Alert Responder roster for each OPD session is recorded; and a named Clinical Safety Officer's acceptance of the safety case (§11.2 item 14) is recorded for that Department.

**Consequences (testable):**
- Outside Demo Mode, creating an Encounter for a Department that is not live is refused (HTTP 409 `department_not_live`). Today nothing stops a non-demo Department taking Encounters with zero active rules (placeholder rules are inactive outside Demo Mode).
- Marking a Department live, and any later change that breaks a condition (rule retired, version withdrawn), writes an Audit Event; a broken condition shows on System Status and every staff screen in that Department.
- Every staff screen in a Live Department shows "Safety Rules active: N"; 0 is an error.
- The roster and the safety-case acceptance are recorded as Facility settings with the recorder, time and document reference.

### 4.23 Platform Hardening (added in revision 3)

**Description:** Controls built in the 2026-11-18 fix round and deployment hardening that had no requirement, so a rebuild could lose them. Realizes the Hospital IT and Facility Admin jobs (§2.1).

#### FR-89: Least-privilege database logins [Built — verified on a throwaway stack]
The server process connects with a data-only runtime login; schema changes run with a separate schema-owner login that the server process does not keep.

**Consequences (testable):**
- The runtime login cannot ALTER, DROP, TRUNCATE or CREATE, disable triggers or change replication settings, so it cannot switch off the append-only audit protection (FR-46); verified by the role check script and the health check.
- Restore and point-in-time recovery re-apply and verify the grants (FR-77). Production refuses a migration login equal to the runtime login (FR-50).
- **[Planned]** A one-shot migration service so the API container no longer holds the owner password in its configuration; remove the runtime login's write access to the migration-version table.

#### FR-90: Outbound network allow-list [Built — verified on a throwaway stack]
The API container has no internet route by default; a Hosted AI Provider or remote speech-to-text engine is reachable only through an opt-in egress proxy with a host-name allow-list (default: the Bedrock runtime endpoint in ap-south-1).

**Consequences (testable):**
- Loopback, link-local and IP-literal destinations and non-listed hosts are refused.
- The health check proves there is no direct route and, when egress is on, that a non-listed host is refused and an allowed host is reached; it flags mismatches between the AI provider, region and speech-to-text host settings and the allow-list.

#### FR-91: Security keys and passkeys [Built]
A Staff User can register up to 5 security keys or passkeys (WebAuthn) as a second factor beside the authenticator app; either method satisfies the pending sign-in, approval Step-Up (FR-69) and the Facility requirement (FR-67) [v2 §8; C §7, §10 / A1].

**Consequences (testable):**
- Challenges are 32 random bytes, single use, expire after 5 minutes and are bound to the session and purpose; sign-count regressions are refused; failures count towards the FR-1 lockout.
- Registration, removal, verification and failure are audited with the key's name and id only; removing the last second-factor method of a user the Facility requires is refused; an admin Two-Step Sign-In reset removes all keys (FR-66).
- Requires HTTPS (or localhost in development); nothing about challenges or credentials is kept in browser storage.
- **[Planned]** User verification (PIN or biometric on the key) is required for approval Step-Up; the contract currently says "preferred", which would let an unlocked key without a PIN approve a clinical record.
- Status (revision 4): built. Migration 0006 is applied. The sign-in, "My security" and approval Step-Up screens support keys. A real browser with Chromium's virtual authenticator passed 8/8 (register → sign out → sign in with the key). Production needs a real HTTPS domain (`WEBAUTHN_RP_ID` / `WEBAUTHN_ORIGINS`).

### 4.24 Kiosk AI Interview and Patient Sheet (added in revision 4)

**Description:** This section adds the owner's direction of 2026-11-18: the kiosk interviews the patient with guarded AI follow-ups and prints a Patient Sheet with Suggested Tests for a paper-only doctor side. The detailed contract is `_bmad-output/specs/spec-kiosk-ai-interview/`:
- `SPEC.md`, CAP-1 to CAP-9;
- `interview-guardrails.md`;
- `printed-sheet.md`.

Every §2 clinical-safety rule in `CLAUDE.md` still applies, except the two owner overrides named in §7.1 for the Patient Sheet. This section realizes UJ-9.

#### FR-92: Kiosk Interview with AI Follow-up Questions [Built — mock only]
With the Facility switch on, the kiosk asks the fixed opening question ("What problem brings you to the hospital today?"), then up to N Follow-up Questions, one at a time. N is the Facility follow-up cap, default 8, range 1–15. After them it asks the fixed core questions of the published Questionnaire, which are always asked.

**Consequences (testable):**
- Every Follow-up Question passes the guardrail validator before display:
  - one question, at most 140 characters, ending in "?" or "।", in the session language (Hindi in Devanagari, or English), not repeating an earlier question;
  - no diagnosis, cause, condition presented as likely, advice, reassurance, triage or urgency wording, tests, medicines or instructions;
  - no identity or payment data request;
  - does not call the AI a doctor.

  Banned terms are checked in English and Hindi, with stem matching.
- A question that fails is regenerated once. A second failure moves the interview to the next fixed question.
- A question may offer 2–6 answer choices plus "Something else"; a free answer is always allowed.
- The AI receives only de-identified, confirmed answers and earlier turns: no name, phone, audio, Aadhaar or email. It never receives an unconfirmed voice transcript.
- Interview Answers are append-only. A changed answer marks the report `answers_changed` (FR-38), and approval of an older version is refused.
- The audit records interview start, each turn and each fallback by id and reason code only, never question or answer text.
- Hosted providers are allowed only under the FR-74 gates, with a passing quality run for prompt `kiosk-interview-v1` (28-case interview suite). Status: mock interviewer only; no hosted run.

#### FR-93: Interview fallback and bounded AI calls [Built]
An AI failure never blocks the interview.

**Consequences (testable):**
- A call that takes longer than `INTERVIEW_AI_TIMEOUT_SECONDS` (4 s) moves the interview to the next fixed question.
- Three consecutive failures stop follow-ups for that interview. A busy worker pool (`AIProviderBusy`) is not counted as a failure.
- All AI provider calls share one bounded pool of 8 workers. When the pool is full, a call fails fast and the fallback applies, so no thread queue grows without limit.
- The AI call runs outside the session row lock.

#### FR-94: Spoken kiosk questions [Built — Hindi voice untested on kiosk hardware]
The kiosk reads each question aloud with the browser's speech synthesis (`hi-IN` / `en-IN`).

**Consequences (testable):**
- Repeat and Mute controls are available, and the patient can switch between Speak and Type at any time without losing progress.
- Nothing is spoken while the microphone is recording.
- Voice answers follow FR-51 to FR-58: confirmed before saving, linked to the turn.
- Without a voice for the session language, the kiosk shows "Voice not available — please read" and continues silently.
- Questions are spoken aloud in a public hall, so the kiosk set-up guide calls for a handset or directional speaker (FR-101).

#### FR-95: Test Catalogue [Built]
A Facility Admin maintains the list of tests the AI may suggest.

**Consequences (testable):**
- An entry is created as a draft with English and optional Hindi names.
- A Clinician Approver approves it. Approval by the entry's author is refused with 409 `same_person_not_allowed`.
- Only approved entries can be suggested. A retired entry stops being suggested at once.
- Sample entries are labelled "Placeholder — not clinically validated". The demo seeds 12 sample tests.
- All changes are audited.
- The Facility suggestion cap (`test_suggestion_cap`) defaults to 6, range 0–10.

#### FR-96: Suggested Tests in the Intake Draft [Built — mock only]
The AI Draft (prompt `intake-draft-v3`) adds a history of the present illness built from the Interview Answers, and up to the cap of Suggested Tests.

**Consequences (testable):**
Each suggestion is dropped individually, without failing the draft, if:
- its code is not an approved catalogue entry;
- its reason is not grounded: every quoted span must appear in a cited answer, with a content word of at least 4 letters;
- the symptom it relies on was denied;
- it contains banned wording (condition names, "rule out", urgency);
- it exceeds the cap.

When every suggestion is dropped, or the catalogue is empty, the sheet prints "No test suggestions".

Suggested Tests are printed only on the Patient Sheet, never on the Approved Report PDF (FR-45). The Approved Report prints the history.

Status: the mock quality suite passes 65/65. Hosted providers need a new quality run for `intake-draft-v3`.

#### FR-97: Patient Sheet [Built — real printer untested]
When the patient confirms the end of the interview, the kiosk prints the Patient Sheet: A4, 1–2 pages, black and white, with Hindi and English text shaped.

**Consequences (testable):**
- **Every page** carries:
  - a header: Facility name, patient name, Token Number, visit date, page x of y;
  - the footer "Prepared by AI from the patient's own answers · NOT checked by a doctor · Not a diagnosis · Suggested tests are not orders";
  - a sheet id and a 16-character content fingerprint.

  The sheet never says "approved", "verified" or "signed".
- **Body, in this order:**
  1. a boxed safety-alert list (neutral rule wording), only when alerts exist;
  2. chief complaint in the patient's words;
  3. history of the complaint, with each follow-up question printed next to its answer and its source;
  4. medicines and allergies (verbatim), conditions, surgeries;
  5. missing or unclear items;
  6. Suggested Tests, each with a ≥ 10 mm "Needed" box, a "Not needed" box, the name and the reason;
  7. blank "Doctor's notes" and "Doctor's name / signature / date" lines.
- **Issuing the sheet:** submit returns a single-use 10-minute Sheet Token. `POST /intake/sheet` waits up to `SHEET_AI_WAIT_SECONDS` (25 s) for the AI Draft, at most 8 waits at once, then prints the Basic version.
- **Kiosk behaviour:** the kiosk prints silently and clears itself only once printing has settled. Nothing about the patient remains on screen.
- **Reprint:** staff can print or reprint from the visit page. A reprint is marked "Reprint" and prints the same version.
- **Record:** each printed copy is stored as `{version id, content SHA-256, printed_at, printed_by}` and audited as `sheet.printed` or `sheet.reprinted`.
- **Housekeeping:** unclaimed Sheet Tokens are purged more than 24 hours after they expire.
- **Not tested:** a real printer with `--kiosk-printing`.

#### FR-98: Danger-word Rules on free text [Built — placeholder word list]
A Safety Rule can match phrases in free-text answers (operator `mentions_any`). The rule targets one text Question, or the reserved id `free_text`, which covers every text answer and every Interview Answer.

**Consequences (testable):**
- **Matching:** a trailing `*` makes the last word a prefix (at least 3 characters before it). Matching uses the same normalisation in the server and the browser: NFC, casefold, removal of format characters, nukta and apostrophes, chandrabindu folded to anusvara, punctuation folded to spaces. Shared test vectors keep the two in step.
- **No negation suppression:** "no chest pain" still matches, so a clinician sees the alert and decides (decision 2026-11-19).
- **Alert and instruction:** a match opens the alert and returns the patient instruction in the same response as the answer save. A matching Interview Answer is committed together with its alert before the next AI call.
- **Superseded answers:** the Alert Station and the Patient Sheet re-check a superseded trigger against the current answers.
- **Rule validation:** `mentions_any` on a non-text Question is refused with 422.
- **Placeholder list:** the rule `danger_words_free_text` (42 English, Hindi and romanised phrases) is labelled "Placeholder — not clinically validated".
- **Not covered:** a "Yes" choice on an AI-written Follow-up Question cannot trigger a rule, because such a question has no fixed meaning (Open Question 33).

#### FR-99: Kiosk Interview run-ability status [Built]
`GET /facility` and `GET /health/status` report `kiosk_interview_status {enabled, can_run, reason_code, message}`, using the same checks as the interview runtime.

**Consequences (testable):**
- `reason_code` covers: provider disabled, no passing quality run, region not allowed, AI not enabled for the Facility.
- When the switch is on and `can_run` is false, the Facility page warns "The kiosk will use the fixed questions only: …".
- The status check is informational: it never degrades the overall status and logs nothing on each poll.

#### FR-100: Demo Quick Access [Built]
For demonstrations, the sign-in page lists the demo accounts and opens any of them with one click and no password. The kiosk offers "Try a demo visit", which creates a synthetic patient, visit and Intake Code and starts the interview.

**Consequences (testable):**
- `GET /demo/accounts`, `POST /demo/sign-in` and `POST /demo/kiosk-visit` answer 404 unless all of these hold:
  - Demo Mode is on;
  - `DEMO_QUICK_ACCESS` is on;
  - the environment is not production;
  - the target is the Facility named by `DEMO_CLINIC_NAME`.

  Production already refuses Demo Mode (FR-50).
- Users of other Facilities, inactive users and users with Two-Step Sign-In are excluded (409 for the last).
- Each use is audited with `demo_quick_access: true`. The UI shows nothing when the endpoints answer 404.

#### FR-101: Kiosk machine kit [Partly built — scripts not run on kiosk hardware]
The product ships a kiosk purchasing and set-up guide (`docs/kiosk-machine.md`) and three Windows scripts in `deploy/kiosk/`:
- `start-demo.ps1` starts a one-machine demo: database, API and web app, then the kiosk;
- `start-kiosk.ps1` runs Chrome (Edge as fallback) with `--kiosk --kiosk-printing`, waits for the server, and reopens the browser if it is closed;
- `install-kiosk-autostart.ps1` registers a start-at-logon task.

**Consequences (testable):**
- The guide separates a one-machine demo box from the hospital set-up (server plus kiosks over HTTPS, Demo Mode off).
- The guide lists minimum hardware: 16 GB touch PC, A4 laser printer (thermal receipt printers are not supported), handset or directional audio, and a UPS.
- **[Planned]** Run the scripts on the purchased machine with its printer, Hindi voice, microphone and autostart, and record the result. To date they are only syntax-checked.

#### FR-102: Patient language: chosen language only, switch mid-chat [Built — mock AI only]
Patient screens (kiosk and phone) show **only the language the patient chose**, English or Hindi, with no second-language line. The start screen and the language-choice screen are bilingual because no language has been chosen yet. A "हिन्दी | English" switch on the question, follow-up and review steps changes the whole screen to the other language without losing answers (owner decisions, 2026-11-25).

**Consequences (testable):**
- **Translations:**
  - With prompt `kiosk-interview-v2`, every AI Follow-up Question carries a translation into the other language. The translation passes the same guardrails in its own language: banned and identity terms (including romanised Hindi), length, a single question, language, choice count.
  - Choice order must match: yes/no/don't-know positions and numbers must be at the same index.
  - A failed translation is dropped (reason code `translation_dropped`). The turn then shows only in its original language.
  - Patient free text and safety instructions are never machine-translated; safety instructions come from the approved rule texts.
- **Answer storage:** a tapped option is stored as the original-language option plus its index (`choice_index`), so its meaning does not depend on the language shown. Each Interview Answer records the language it was given in, and each turn records the language the AI was asked for.
- **Switch behaviour:** the switch is disabled while an answer is saving, while recording, and while a follow-up is being generated. After a switch, nothing is spoken automatically; Repeat speaks the new language.
- **Hosted AI:** hosted providers need a passing quality run for `kiosk-interview-v2`.

## 5. Cross-Cutting Non-Functional Requirements

### 5.1 Performance and capacity
- **NFR-1:** Supports one Facility with up to 1,500 OPD Encounters per day, 20 concurrent Kiosk or Patient Phone sessions, and 30 concurrent Staff Users `[ASSUMPTION — confirm with pilot hospital's daily OPD volume]`. 20 concurrent sessions is roughly the daily average; the load test must be sized for the morning peak (for example 3× average) once Open Question 7 gives real volume. **[Planned: load test]**
- **NFR-2:** Saving an answer and moving to the next Question completes within 1 second at the 95th percentile on the hospital LAN `[ASSUMPTION]`.
- **NFR-3:** Submission returns within 2 seconds with a Basic Draft available immediately; an AI Draft, when AI is on, is available within 60 seconds at the 95th percentile `[ASSUMPTION]`.
- **NFR-4:** Patient Phone pages work on a mid-range Android phone over a slow 3G-equivalent connection: first screen interactive within 5 seconds `[ASSUMPTION]`.
- **NFR-29:** A 30-second voice clip is transcribed within 10 seconds at the 95th percentile on the chosen engine `[ASSUMPTION]`; measured in FR-60.

### 5.2 Security
- **NFR-5:** HTTPS for all traffic, including on the hospital LAN, with a publicly trusted certificate for Patient Phone access (FR-76).
- **NFR-6:** OWASP ASVS Level 2 controls for authentication, session management, access control, input validation and error handling `[ASSUMPTION: chosen as the verification standard]`.
- **NFR-7:** CSRF protection for cookie-based sessions; Secure, HttpOnly, SameSite=Strict cookies.
- **NFR-8:** Two-Step Sign-In (FR-65–FR-67) required for Facility Admins, all Clinicians and Clinician Approvers before any real patient use; Technical Admins and Alert Responders too **[Planned]**; a phishing-resistant option (FR-91) **[Planned — in progress]**.
- **NFR-9:** Secrets only in server-side configuration; never in the frontend bundle, Git, logs or Audit Events (scanned in CI **[Planned]**). The server process runs with a data-only database login (FR-89).
- **NFR-10:** Third-party runtime versions are pinned (for example the web server at Caddy 2.11.9 with CVE fixes) and checked monthly against upstream advisories. Dependency vulnerability scanning on every build; critical findings block release **[Planned]**. A software bill of materials is produced per release **[Planned]** [D §2].
- **NFR-24:** Server clocks synchronise to NIC/NPL or another traceable NTP source; escalation timers use monotonic time [D §5].
- **NFR-25:** Database, backups and any retained audio are encrypted at rest, with keys held by hospital IT separately from database credentials. **[Partly built]** Retained audio is encrypted and off-site dumps are GPG-encrypted. **[Planned]** Encryption of on-server base backups and WAL; the database itself relies on host disk encryption (BitLocker/LUKS, hospital IT); the backup passphrase and two-step key are held off the server.
- **NFR-27:** A security review and a web application security assessment by a CERT-In-empanelled auditor, with no open critical or high findings, before go-live [D §5 / B7].

### 5.3 Privacy and data handling
- **NFR-11:** Data minimisation: only the fields in FR-10 are collected about the Patient; the AI Provider receives pseudonymised question-and-answer data only (FR-30); audio never leaves the speech-to-text path. **[Planned]** Data of Patients under 18 is excluded from analytics, AI quality datasets and any non-care use [D §1 / A6].
- **NFR-12:** No patient data — answers, transcripts, messages, names — in browser storage, URLs, analytics, application logs, Audit Event details or error messages.
- **NFR-13:** Retention is configurable per Facility with a floor of 3 years from the last Encounter for clinical records (FR-80) [D §4]; the actual period is set by the hospital's medical-records policy. Audit Events and access logs are kept at least 1 year (NFR-23). Voice audio is not kept by default (FR-57). Transient Intake Session device state is cleared immediately.
- **NFR-14:** Data-principal requests are handled through FR-83. `[NOTE FOR PM: DPDP rights provisions apply from 13 May 2027; legal review needed.]`
- **NFR-26:** Clinical records (Original Answers, Report Versions, Clinician Reviews, Care-Team Messages, Safety Alerts) are never hard-deleted except by the audited retention job (FR-80).
- **NFR-30:** Every processor in the data path — hosting, AI Provider, Speech-to-Text Provider — operates under a written contract with the hospital (§9.1), and the API reaches external processors only through the egress allow-list (FR-90).

### 5.4 Reliability and recovery
- **NFR-15:** Available during OPD hours (default 08:00–20:00 local, Monday–Saturday) with a target of 99.5% `[ASSUMPTION]`.
- **NFR-16:** Recovery Point Objective ≤ 15 minutes for a server failure and ≤ 24 hours for loss of the site (only the nightly dumps leave the server); Recovery Time Objective ≤ 2 hours `[ASSUMPTION — hospital to accept]`. Restore is tested before the pilot and quarterly (FR-77).
- **NFR-17:** Every failure has a manual path:

| Failure | Manual path |
| --- | --- |
| Server or network down | Paper intake form at the counter; verbal escalation per hospital protocol |
| AI Provider down | Basic Draft (automatic) |
| Speech-to-text down | Typing (automatic message) |
| Alert delivery degraded | Banner with the hospital's standard OPD escalation; nurse rounds of the waiting hall |
| Printer down | On-screen review; print later |

- **NFR-28:** Repeated requests are idempotent for saving answers, creating Encounters, approving, acknowledging alerts and exporting PDFs.

### 5.5 Accessibility, usability and experience principles
- **NFR-18:** WCAG 2.2 AA for staff and patient screens. **[Planned: manual screen-reader test]**
- **NFR-19:** Patient screens: minimum 18 px body text (24 px on Kiosk) `[ASSUMPTION]`, touch targets ≥ 48 px, one Question at a time, no time pressure other than the kiosk inactivity timeout and voice clip limit.
- **NFR-20:** Status, alerts and draft/approved state are always conveyed by text and icon, never colour alone.
- **NFR-21:** Respects reduced-motion preferences; no decorative animation.
- **NFR-31 (experience principles):** calm, information-dense staff screens; every data view has loading, empty, error and retry states; no dead buttons or fake data; staff layouts work on the counter PC, nursing-station PC and tablet; patient screens are plain, warm and never judgemental. UX detail belongs to the UX specification.

### 5.6 Observability
- **NFR-22:** Structured logs with request IDs and paths only; no request bodies or patient data. Health, readiness and status endpoints (FR-49). Metrics for AI latency and failure rate, AI Job queue, speech failures, alert delivery time and error rates are visible to the Technical Admin.
- **NFR-23:** Audit Events and security logs are retained at least 1 year, append-only, exportable and stored in India; this also covers CERT-In's 180-day log rule [D §1, §5 / B1; T R7]. Storing logs in India is MediDesk's policy; whether CERT-In requires it is disputed [D §5 / B3]. **[Built]** Access logs are archived for at least 400 days (verified on a throwaway stack).

## 6. Integration and Dependencies

- **Hospital HIS:** none in the pilot (standalone). Staff enter UHID manually; Approved Report PDFs are printed or uploaded to the HIS manually. `[NON-GOAL for pilot]` live HIS integration.
- **Hospital directory / SSO:** not in the pilot; local accounts with Two-Step Sign-In. `[NOTE FOR PM: hospital IT may require directory sign-in; Open Question 6.]`
- **Printers:** browser printing to existing printers for token slips and PDFs.
- **AI Provider:** Mock AI Provider (default) or Basic Draft only, until the hospital approves a Hosted AI Provider in writing. The recommended route (not yet approved by anyone; Open Question 3) is Claude on Amazon Bedrock, India geographic inference profile (FR-74) [T §2]. Fallback routes researched but not built: Gemini in asia-south1, Azure OpenAI South India, Sarvam — each with residency or retention caveats [T R5]. A local open-weight model on hospital hardware is not in pilot scope.
- **Speech-to-Text Provider:** Mock (default), disabled, or any OpenAI-compatible transcription server (built). Research recommendation: a self-hosted Indic speech model behind a compatible sidecar where the hospital has a GPU; otherwise Sarvam, after written zero-retention, no-training and contract terms; never plain Whisper for Hindi in production [T §1 / R1–R2]. Sarvam caveats: workspace data is kept indefinitely by default until an Owner sets a period, and whether zero retention covers speech-to-text is unconfirmed; training terms are disputed; no processing agreement was found; it needs a native adapter (not OpenAI-compatible) [T §1.2, §2, R1]; on real Indian clinical audio it measured 39% Hindi WER, with about 39% of errors being inserted words [C §5]. Every candidate must pass FR-60. Choice pending FR-60 and Open Question 13.
- **ABDM / ABHA:** not in the pilot. ABDM is not mandatory for most private hospitals but is for NMC medical colleges and attached hospitals [D §3]. Later options: optional ABHA fields, Facility HFR ID and user HPR ID, accepting ABDM Scan & Share tokens at intake start, FHIR R4 OPConsultRecord export [D §3 / H1–H3; C §10]. MediDesk does not act as a health information provider or user itself until it has passed ABDM sandbox exit [D §3 / H4]. Open Question 17.

## 7. Constraints and Guardrails

### 7.1 Clinical safety
- MediDesk never diagnoses, prescribes, changes medicines, orders tests, assigns triage levels or urgency scores, orders the queue by urgency, or decides treatment, referral or discharge.
- **Owner overrides (2026-11-18), Patient Sheet only:**
  1. The AI writes Follow-up Questions, under the FR-92 guardrails.
  2. The unapproved Patient Sheet prints Suggested Tests from the approved Test Catalogue, under the FR-96 drop rules and the FR-97 labels.

  A Suggested Test is a prompt for the doctor, never an order. Nothing is sent to a laboratory, and the doctor decides by pen. Everywhere else the rules above stand: suggestions never appear on the Approved Report, and the AI never raises, suppresses or ranks an alert.
- No screen implies safety from the absence of an alert.
- Patient-reported facts, AI-generated text and clinician-entered text are always distinguishable on screen and in PDFs; voice answers are marked as voice and confirmed (label wording: Open Question 20).
- A voice transcript is never saved, evaluated by Safety Rules, or shown to a Clinician as an answer without the speaker's confirmation.
- Questionnaires, Safety Rules, patient instructions and translations require Clinician Approver approval before live use.
- Live use requires a named Clinical Safety Officer (the pilot hospital's clinical safety lead) to accept the safety case and hazard log in `docs/clinical-safety.md` (draft 0.1, not approved; 21 hazards, 33 scenario tests) — §11.2 item 14.

### 7.2 Intended use (regulatory boundary)
- Written intended-use statement: *MediDesk AI collects patient-reported information with a scripted questionnaire, organises it for clinician review with every statement linked to the patient's answer, and alerts staff when a clinician-defined answer pattern occurs. It does not diagnose, triage, prioritise or recommend treatment.* Marketing, UI and training material must match it; disclaimers do not override actual function [D §2 / G1].
- Any new feature that interprets clinical meaning (urgency, possible conditions, prioritisation) needs a new CDSCO assessment before build [D §2 / G4].
- **Revision 4 risk:** AI-chosen Suggested Tests (FR-96) and AI-written Follow-up Questions (FR-92) go beyond "collects and organises". They may bring MediDesk within CDSCO software-as-a-medical-device scope even though the tests come from a clinician-approved list and the doctor decides. The owner accepted this for development only. A written regulatory position is required before any real patient sees a Suggested Test (Open Question 30, §11.2). If the position is unfavourable, set the Facility cap to 0 (FR-95). The sheet then prints "No test suggestions" and the rest of the interview is unaffected.
- The intended-use statement above does not yet describe the Kiosk Interview or Suggested Tests. **[Planned]** Counsel rewrites it once Open Question 30 is answered.

### 7.3 Privacy
- Synthetic data only until the approvals in §11.2 are complete.
- No real patient data is ever sent to an AI or speech service the hospital has not approved in writing under a processor contract.

### 7.4 Cost
- AI cost per Encounter is measured during the pilot and stays within a budget agreed with the hospital. Research estimate for the Bedrock route: about USD 0.012–0.018 per intake; India pricing unverified [T §2]. `[ASSUMPTION: target under ₹2 per Encounter]`
- Hosted speech-to-text estimate: about ₹2.5 per fully voiced intake on Sarvam (arithmetic from list price; re-check) [T §1.2]. The ₹2 target above is read as AI only `[ASSUMPTION]`; SM-11 reports AI, speech and hosting separately.
- The product remains fully usable with AI and voice disabled, so cost or outage never blocks care.

### 7.5 Residual risks for the pilot

Known risks that remain with the controls as built on 2026-11-18. Sources: `docs/clinical-safety.md` §3–§4 (H-nn) and `docs/threat-model.md` §11 (T-nn). The Clinical Safety Officer and hospital IT accept, mitigate or reject each one at every phase gate (§11.1); none is accepted yet.

- **Unacceptable today (Open-Blocker):** H-02 missed red flag and H-03 alert not seen, both at residual 15. H-13 stale draft, H-15 translation errors and H-17 lock-out affecting responders are also Open-Blocker until the CSO re-scores them after the 2026-11-18 fixes. H-08 voice mis-transcription is a blocker if voice is enabled.
- **Free text is checked by a word list only** (revision 4): Danger-word Rules (FR-98) match listed phrases in free-text and Interview Answers. A red flag described in words that are not on the list, misspelt past the normalisation, or given as "Yes" to an AI Follow-up Question raises no alert. The list is a placeholder until clinicians approve it.
- **Unapproved paper in the consulting room** (revision 4): the Patient Sheet is printed before any clinician has checked it. A doctor may act on a wrong AI statement or a Suggested Test without reading the source lines. The controls are the labels on every page, sources printed beside each statement, catalogue-only tests and the drop rules (FR-96, FR-97). The hazard log has not yet assessed this hazard. **[Planned]** Add it to `docs/clinical-safety.md` and have the CSO score it.
- **A lost sheet discloses data:** it carries the patient's name, token and history (Open Question 34).
- **Escalation is display-only:** there is no pager, phone or overhead call; an alert reaches only people looking at a MediDesk screen (FR-41; Open Question 24).
- **AI faithfulness is partly checked:** outside medicines and allergies, statements are checked for citation, banned terms and negation, not for meaning; medicines mentioned outside the medicines Question are not captured (FR-30, FR-35). Banned-term lists are a backstop, not a guarantee; every instruction needs CSO wording review.
- **Single server:** one on-premise server; recovery after site loss loses up to about 24 hours (NFR-16); rate limiters are in memory per process.
- **Insiders:** the host administrator (operating-system or Docker rights) can read every record and secret; a database owner or superuser can rewrite the audit trail (FR-46, FR-89); one Facility Admin can reset a Clinician's password and second factor and act as them (Open Question 26).
- **Approval Fingerprint is unkeyed:** it shows paper matches the database, not that the database was untouched (FR-71).
- **Identity on paper:** age and sex are not on every PDF page (FR-45). Devanagari names in the header and footer have been shaped correctly since 2026-11-18.
- **Pseudonymisation is best-effort:** redaction before AI can miss identifiers in free text (FR-30).

## 8. Roles and Permissions

### 8.1 Permission matrix

This table is the single source of permissions (FR-3). FA = Facility Admin, RS = Registration Staff, CL = Clinician, TA = Technical Admin.

| Capability | FA | RS | CL | TA | Patient (Intake Code) |
| --- | --- | --- | --- | --- | --- |
| Manage Staff Users, Roles, Departments, Facility settings (AI, voice, two-step) | ✓ | — | — | — | — |
| Reset another user's password or Two-Step Sign-In; unlock another user's sign-in | ✓ | — | — | — | — |
| Manage own Two-Step Sign-In | ✓ | ✓ | ✓ | ✓ | — |
| Register, search, edit Patients; view profile | ✓ | ✓ | ✓ (search/view) | — | — |
| Create, cancel Encounters; manage OPD Queue; issue/reissue Intake Codes | ✓ | ✓ | view | — | — |
| Start Staff-Assisted intake and view its answers during the session | — | ✓ | ✓ | — | — |
| Answer own Intake Session (typed or voice) | — | — | — | — | ✓ |
| Correct or void Original Answers (FR-81) | — | ✓ | ✓ | — | — |
| View Original Answers, Intake Draft, Intake Report | — | Approved Report only | ✓ | — | own answers during session |
| Edit, approve, reject, request follow-up; Clinician Dictation | — | — | ✓ | — | — |
| Download PDF | — | Approved only | ✓ | — | — |
| Read and post Care-Team Messages | ✓ | ✓ | ✓ | — | — |
| Draft Questionnaires, Safety Rules, Privacy Notices; publish approved versions | ✓ | — | — | — | — |
| Approve Questionnaires, Safety Rules (not one's own draft); approve retiring a Safety Rule **[Planned]** | — | — | Clinician Approver | — | — |
| Mark a Department live (FR-88) **[Planned]** | ✓ | — | — | — | — |
| Raise manual Safety Alert | ✓ | ✓ | ✓ | — | — |
| Acknowledge, attend, resolve Safety Alerts; use Alert Station (alert endpoints only, FR-1) | Alert Responder | Alert Responder | Alert Responder | — | — |
| View dashboard | ✓ | ✓ | ✓ | — | — |
| View and export Audit Events | ✓ | — | — | system events only | — |
| View System Status; run AI Quality Runs | ✓ | — | — | ✓ | — |
| Verify an Approval Fingerprint | ✓ | ✓ | ✓ | — | — |
| Grant Technical Admin support access **[Planned]** | ✓ | — | — | — | — |
| Export Patient data, record correction requests **[Planned]** | ✓ | — | — | — | — |

A Staff User may hold more than one Role (for example, a doctor who is also Facility Admin), but approval actions are always attributed to the Clinician Role. A nurse who responds to alerts is normally Registration Staff or Clinician with Alert Responder permission; a dedicated nurse Role is not needed for the pilot `[ASSUMPTION]`. **[Planned]** Registration Staff access to Approved Reports is limited to their Departments' recent Encounters; other access is audited break-glass with a reason.

## 9. Compliance, Regulatory and Approvals

Sources: the domain research report [D], with the technical [T] and competitive [C] reports. The report is not legal advice; key primary sources (CDSCO, CERT-In, ICMR PDFs) could not be read directly. **MediDesk must not claim compliance or certification.** Every item needs confirmation by qualified Indian counsel.

### 9.1 Data protection (DPDP Act 2023, DPDP Rules 2025, IT Act SPDI Rules)
- **Dates:** the DPDP Rules were notified on 13 November 2025. Board provisions applied at once; Consent Manager rules from 13 November 2026; notice, consent, security, breach, children's data, rights and cross-border duties from **13 May 2027** [D §1]. MeitY consulted on shortening this to 12 months; no notification was found. If it was notified, the core duties (notice, security, breach, children, rights) have applied since 13 November 2026; the proposal may cover only Significant Data Fiduciaries [D §1]. Re-check now (§0.1; Open Question 2).
- **Now:** IT Act s.43A and the SPDI Rules 2011 still apply until replaced; they treat medical records and biometrics as sensitive data needing written consent. Whether an on-screen accept (Consent Record with notice version, language, time and channel) satisfies "written" consent is for counsel (§11.2 item 1). Design to the DPDP standard now [D §1].
- **Significant Data Fiduciary:** none designated as of the research date (stale; re-check). If the pilot hospital is designated, it owes a DPIA and a 12-monthly audit, checks that algorithmic software (including AI drafting) does not put Data Principals' rights at risk, and possibly data localisation [D §1].
- **Roles:** the hospital is the Data Fiduciary and stays liable regardless of contracts; MediDesk's vendor, the hosting provider, the AI Provider and the Speech-to-Text Provider are processors or sub-processors acting only under a valid contract [D §1 / A1].
- **Processor contract terms** (each processor): security safeguards; breach notice to the hospital within about 2 hours; sub-processor list; erasure on termination; no training on hospital data; zero data retention (AI and speech); recorded data region [D §1 / B6, C1].
- **Notice and consent:** standalone, itemised notice in the patient's chosen language; voice, audio retention and AI listed as separate items; links to withdraw, exercise rights and complain to the Board (FR-17, FR-18, FR-52) [D §1 / A2, A4]. Emergencies never wait for consent [D §1 / A8].
- **Children and persons with disability:** clinical establishments are exempt from verifiable parental consent only "to the extent necessary" for the child's health services; other uses (analytics, AI-quality datasets) are not covered (NFR-11). The 2026 Removal of Difficulties Order reads s.9(1) as "child or person with disability" [D §1]. MediDesk routes under-18 patients to Staff-Assisted intake with a Guardian (FR-18). **[Planned]** A "lawful guardian" Respondent for adults, with a reference to the appointment document [D §1 / A7]. Whether the exemption extends to a vendor processor and AI drafting is Open Question 2 [D §1 / A6–A7].
- **Breach:** notify affected patients and the Board without delay, and give the Board a detailed report within **72 hours**; this runs in parallel with CERT-In's 6-hour report (FR-79) [D §1].
- **Logs:** keep logs and the audit trail at least **1 year** (NFR-23) [D §1 / B1].
- **Pseudonymised AI text remains personal data** on the hospital's side; the AI Provider is treated as a processor [D §1 / C1]. This is an inference and a conservative stance; counsel to confirm.
- **Cross-border:** transfers are currently allowed unless a country is restricted; a Facility can force India-region processing, and the restricted list is re-checked before each deployment [D §1 / C2]. MediDesk's own rule is stricter: real patient data goes only to India-resident processing (FR-74).

### 9.2 Security reporting (CERT-In Directions 2022)
- Report cyber incidents to CERT-In within **6 hours** of noticing them; keep 180-day rolling ICT logs; synchronise clocks to NIC/NPL NTP; name a CERT-In point of contact [D §5]. Who files when the vendor operates the system is Open Question 15.
- A CERT-In-empanelled security assessment before the pilot (NFR-27).

### 9.3 Clinical records and electronic approval
- The IMC 2002 regulations remain operative (the NMC 2023 regulations are in abeyance): indoor-patient records 3 years, copies within 72 hours. No national OPD retention period was found; MediDesk sets a **3-year floor** (FR-80) [D §4].
- Password plus two-step approval is not a statutory electronic signature. Use "Approved electronically by <name> via authenticated system login" (today the PDF prints "Approved electronically by <name> on <time>"; FR-70), never "digitally signed"; store SHA-256 hashes of the content and the PDF, with time and authentication method in the audit export, to support a court certificate under BSA 2023 s.63 (content hash built; PDF hash Planned; FR-70) [D §4 / F1–F4]. Whether an unkeyed hash is enough is Open Question 23. Aadhaar eSign or DSC only after legal review.

### 9.4 Medical-device software (CDSCO, Medical Devices Rules 2017)
- Software intended for diagnosis, prevention, monitoring, treatment or alleviation of disease is a regulated device in India (S.O. 648(E)); CDSCO's 2026 software guidance (non-binding) treats software that may guide "triage or the next clinical step" or can "screen, diagnose, alert, monitor" as in scope, while software is excluded only **where its functions are limited to** scheduling, billing, storage, validation, communication or management [D §2]. MediDesk's alerting means its functions are not so limited (inference).
- Risk by feature (inference): provenance-linked restructuring of patient answers — low to medium; deterministic Safety Alerts — medium to high (likely Class A/B as "informs clinical management", or B/C if it "drives" the next step); any urgency score, triage category or possible condition — high [D §2].
- If in device scope: licensing under the Medical Devices Rules 2017 (mandatory for Class A/B since 1 October 2022), lifecycle documentation, an SBOM (NFR-10), cybersecurity and AI-drift monitoring are expected [D §2].
- Rules: written intended use (§7.2); neutral alert wording (§4.10); triage/urgency wording banned from AI text (FR-75); no urgency queue ordering; obtain a regulatory opinion or class determination before the pilot [D §2 / G1–G5].

### 9.5 Telemedicine, AI ethics and ABDM
- Patient-to-clinician chat would fall under the Telemedicine Practice Guidelines 2020; Care-Team Messages stay staff-only [D §4 / E1].
- ICMR Ethical Guidelines for AI in Healthcare 2023: human oversight, the option to decline AI involvement (FR-18 "no AI" choice — **[Planned]**, not built), validation before deployment; ethics committee review and written consent if the pilot is research [D §5]. Open Question 12.
- ABDM: later (§6).

### 9.6 Accessibility
- WCAG 2.2 AA (NFR-18).

### 9.7 Pilot approvals (stakeholders)

| Approval | Owner at pilot hospital |
| --- | --- |
| Pilot go-ahead, scope and go/no-go | Medical Superintendent |
| Questionnaires, Red-Flag Screen, Safety Rules, translations, safety case, voice accuracy threshold | Clinical safety lead (Clinician Approver) |
| Privacy Notice (three languages, itemised), processor contracts, AI and speech data flows | Legal / data-protection contact |
| Retention periods; whether messages and audio are records | Medical-records committee |
| Installation, network, HTTPS, backups, security assessment, NTP, log location | Hospital IT head |
| Ethics review, if applicable | Institutional ethics committee |

## 10. Deployment and Operations (On-Premise)

- Runs on hospital-provided servers inside the hospital network; patient devices reach it over HTTPS (FR-76). `[ASSUMPTION: Patient Phone access works on hospital Wi-Fi unless hospital IT publishes the intake address externally; Open Question 5.]`
- Certificates: a hospital-controlled domain with automated renewal (for example ACME DNS-01 and split-horizon DNS); a private certificate authority only for hospital-managed devices. Let's Encrypt's default certificate lifetime falls to 64 days in February 2027 and 45 days in February 2028, and the CA/Browser Forum maximum falls to 100 days in 2027 and 47 days in 2029, so renewal is automatic at about two-thirds of the certificate's lifetime, never on a fixed calendar schedule [T §3.3 / R8]. Until HTTPS with a trusted certificate is live, voice is available only on Kiosks with a locally trusted certificate, and phones get "please type".
- Container-based package with install, upgrade, backup, restore and rollback guides (FR-76, FR-77). Backups: point-in-time recovery plus nightly logical dumps, an encrypted off-server copy on hospital storage, restore drill before the pilot and quarterly [T R9].
- Clock synchronisation to NIC/NPL NTP (NFR-24); logs kept at least 1 year in India (NFR-23).
- Updates are versioned releases applied by hospital IT, with migrations and a tested rollback; the vendor commits to a security patch window `[ASSUMPTION: 14 days for critical fixes]`.
- No vendor remote access by default; support access only through a time-boxed, audited arrangement agreed with hospital IT.
- The AI worker runs with the API; the speech-to-text engine runs either as an optional on-premise service (GPU recommended) or as an approved hosted service.
- The API container has no internet route; outbound calls go only through the egress allow-list (FR-90). The server process uses a data-only database login (FR-89).
- The production host passes real client addresses to the API (a Linux host or VM; Docker Desktop hides them, so every patient would share one intake limit); per-client limits are verified at installation.
- **[Planned]** Staff and sign-in routes are reachable only from staff networks; the patient network reaches only the kiosk, intake link and intake API routes. If the intake address is published externally (Open Question 5), only patient intake routes are exposed, and the penetration test covers that exposure.
- Host administrators (operating-system or Docker rights) can see all data; their access is limited to named staff, logged, and covered by the hospital's confidentiality agreement; production data is never copied to test systems (§7.5).

## 11. Rollout and Change Management

### 11.1 Phases

| Phase | Data | Entry criteria | Exit criteria | Decides |
| --- | --- | --- | --- | --- |
| 1. Synthetic demo | Synthetic, Demo Mode | Package installed at hospital | Staff walkthroughs done; training material reviewed | Product owner + Medical Superintendent |
| 2. Shadow pilot (one Department) | Real, after §11.2 | All §11.2 items done (including item 14); every **[Planned — pilot blocker]** item built and tested; FR-88 gate passed; residual risks (§7.5) accepted | SM-2 = 0 over at least 300 audited drafts `[ASSUMPTION]`; SM-1 ≥ 75%; no missed alerts (defined below); SM-12 target met (Open Question 25) | Medical Superintendent + clinical safety lead |
| 3. Supervised pilot (one Department, 4–8 weeks `[ASSUMPTION]`) | Real | Phase 2 exit; §7.5 re-accepted | Go/no-go review of all SMs against thresholds written down before phase 3 starts | Same |
| 4. Second Department | Real | Go decision | — | Same |

In the shadow pilot, doctors still take their usual history and compare it with the Intake Report (SM-12). Voice stays off until FR-60 passes; a Hosted AI Provider stays off until FR-74's conditions are met — the pilot can run with Basic Drafts.

`[NOTE FOR PM]` If phase 2 runs on Basic Drafts only, SM-2 is trivially zero (Basic Drafts contain no AI statements), and a Hosted AI Provider could later be enabled with no shadow evidence. Whether enabling a hosted provider, or changing its model or prompt version, restarts a shadow period with an independent auditor is Open Question 21.

**Missed alert** (for the phase 2 exit and the stop criteria): a Safety Alert with no Alert Station delivery within 5 seconds, or not Acknowledged within the escalation threshold (2 minutes), or not Attended within 10 minutes `[ASSUMPTION]`, measured from FR-41/FR-42 timestamps. **[Planned]** The system records "not delivered" when no responder session polled the alert list between the alert's creation and +10 seconds, and shows the count on System Status.

**Stop criteria (any one pauses live use):** an Intake Draft statement not supported by an Original Answer that reached an Approved Report (switch the Facility to Basic Draft first); a missed alert; a wrong-patient report; a privacy breach; a voice answer saved without confirmation; an approval of a Report Version built on superseded answers; patient data sent to an AI or speech configuration that has not passed its gate (FR-60, FR-74); a safety-critical AI Quality Run failure; a lock-out that stops an Alert Responder signing in; an Alert Station shown online while it is not polling.

Training: 30-minute sessions `[ASSUMPTION]` for Registration Staff, Clinicians and Alert Responders; printed quick guides at counters, including the manual fallback (NFR-17), that free-text answers are not checked by Safety Rules, that a printed fingerprint should be verified before relying on an old paper copy, and that patient matters go in Care-Team Messages, not WhatsApp.

### 11.2 Approvals checklist before any real patient use

None of these is done (2026-11-18).

1. Legal opinion: fiduciary/processor split; SPDI compliance until May 2027 then DPDP, including whether an on-screen accept is "written" consent; whether the 12-month DPDP compression was gazetted; cross-border use of AI and speech services; reach of the children's exemption; whether two-step approval is sufficient authentication [D Approvals 1].
2. CDSCO position (regulatory counsel or class determination) on Safety Alerts and AI drafts (§9.4).
3. Clinical approval of questionnaires, Red-Flag Screen, Safety Rules (neutral wording), patient and staff instructions and translations (with fluent reviewer and back-translation, FR-21); FR-86 suite passed.
4. Hospital approvals: medical-records committee (retention, messages, audio); IT security (assessment by a CERT-In-empanelled auditor, NTP, log location, restore drill).
5. Ethics committee decision on whether the pilot is research.
6. Processor contracts for hosting, AI and speech: zero retention, no training, data region, breach notice ≤ 2 hours, erasure.
7. Privacy Notice and consent text approved in English, Hindi and the regional language, with separate voice, audio-retention and AI lines.
8. Incident runbook rehearsed in a tabletop exercise (CERT-In 6 hours, Board 72 hours, patient notice); CERT-In contact named.
9. Two-Step Sign-In required (FR-67) for Facility Admins, all Clinicians and Clinician Approvers; approval fingerprints live; decision on a phishing-resistant factor (Open Question 19).
10. HTTPS with a trusted certificate and automatic renewal; backup and restore drill done at the pilot site; base backups and WAL encrypted; backup passphrase and two-step key held off the server; the list of what is not backed up (retained audio, internal CA key) accepted by hospital IT.
11. Voice accuracy test (FR-60) passed in every language voice will be used in, if voice will be used.
12. Staff policy and training: in-app Care-Team Messages replace WhatsApp for patient matters.
13. ABDM decision: is the hospital an NMC medical college or a Scan & Share user?
14. A named Clinical Safety Officer has accepted `docs/clinical-safety.md`: no hazard has a residual risk of 15 or more; every hazard at 10–14 has written CSO acceptance; every Open-Blocker hazard is Controlled; scenario tests S-01…S-33 have been run on the pilot build in the pilot configuration with recorded evidence, and every test the document marks as failing today now passes. The residual risks in §7.5 are accepted in writing.
15. **Kiosk Interview and Patient Sheet (revision 4), if used:**
    - **Regulatory:** a written CDSCO position covers AI Follow-up Questions and printed Suggested Tests (Open Question 30); otherwise the test cap is set to 0.
    - **Clinical approvals:** the Test Catalogue is approved by Clinician Approvers; the Follow-up topics, the Danger-word list and the sheet labels are approved by the CSO; a fluent Hindi review of all of these is done.
    - **Hosted AI:** quality runs pass for `kiosk-interview-v1` and `intake-draft-v3` on the chosen hosted provider.
    - **Paper process:** the medical-records committee decides how Patient Sheets are filed or destroyed (Open Question 34).
    - **Kiosk machine:** printer, Hindi voice, microphone and autostart are tested on the actual machine (FR-101).

## 12. Non-Goals (Explicit)

- Not an AI doctor, symptom checker or clinical decision support system, and not designed as a triage tool. (Whether the Red-Flag Screen and Safety Alerts are a regulated alerting function is Open Question 4.)
- No diagnosis, differential, urgency score, treatment advice, test ordering, prescriptions or e-prescribing. Suggested Tests on the Patient Sheet are suggestions for the doctor, not orders (§7.1).
- No free conversation with an AI for patients. Chat View is scripted. The Kiosk Interview asks single, validated Follow-up Questions about the complaint; it never answers patient questions or talks about other topics.
- No laboratory module: no test orders, sample barcodes, results or OCR. The tick boxes on paper are the only test step.
- No self-registration at the kiosk; the patient needs a reception token.
- No patient-to-staff or patient-to-clinician messaging (telemedicine).
- No ambient recording of consultations; no always-on microphone; no voiceprints or speaker identification.
- ~~No read-aloud of questions in the pilot~~: superseded in revision 4. The kiosk reads questions aloud (FR-94). Spoken read-back of voice transcripts is still not built (Open Question 20).
- No camera, face recognition or emotion detection.
- No contact with external emergency services.
- No "digitally signed" claims; no Aadhaar eSign or DSC in the pilot.
- No live HIS integration, ABDM/ABHA, lab, pharmacy, billing, payments or appointment booking in the pilot.
- No WhatsApp, SMS or email notifications to patients.
- No patient accounts, patient portal, or pre-visit remote intake from home.
- No document upload or OCR.
- No multi-hospital rollout in the pilot (data model stays multi-tenant).
- No automatic Patient merging.

## 13. Pilot Scope

### 13.1 In Scope
- FR-1 to FR-50 (v1 core OPD workflow), FR-51 to FR-88 (v2: voice answers and dictation, Chat View, Care-Team Messages, Two-Step Sign-In, approval hardening, background AI and the hosted route, deployment and operations, review-gap requirements) FR-89 to FR-91 (platform hardening) and FR-92 to FR-101 (Kiosk Interview and Patient Sheet; FR-100 Demo Quick Access is demo-only and absent on a pilot installation). Within these, only **[Planned — pilot blocker]** items must be built before phase 2; other **[Planned]** items may follow unless §11.2 requires them.
- The Mock AI Provider and Basic Draft until a Hosted AI Provider is approved; the mock speech provider until a speech engine passes FR-60.
- On-premise installation package and operations guide.
- Documentation set — drafted: architecture (`docs/architecture.md`), threat model (`docs/threat-model.md`), clinical safety (`docs/clinical-safety.md`), deployment and operations (`docs/deployment.md`, `docs/operations.md`), voice acceptance (`docs/voice-acceptance-test.md`). **[Planned]** A test plan. None is approved.

### 13.2 Out of Scope
- SSO / directory sign-in — unless hospital IT makes it a pilot condition (Open Question 6).
- HIS and ABDM integration — standalone keeps the pilot independent of vendor timelines.
- Patient merge tooling — duplicates are reported to the Facility Admin.
- Machine translation of answers for clinicians. `[NOTE FOR PM: may matter if some doctors do not read the regional language; revisit after choosing it.]`
- Text-to-speech outside the kiosk, staff-assisted voice beyond the built consent flow, and A/B tests of Chat View (later, per [C §10 / V8, C4]).
- Thermal receipt printing of the Patient Sheet (A4 only).
- Analytics beyond pilot metrics.

### 13.3 End-to-end acceptance scenario
On a non-demo installation with HTTPS: Registration Staff register a Patient and create an Encounter → the Patient completes intake on a Kiosk, answering one text Question by voice and confirming it, and an approved Safety Rule fires → the Alert Station receives it within 5 seconds, a responder acknowledges, attends and resolves it → a Basic Draft appears at once and an AI Draft (mock or approved provider) follows → a Clinician with Two-Step Sign-In reviews, edits, acknowledges the alert, approves → the PDF shows identity on every page, "Approved electronically", and an Approval Fingerprint that verifies → the Audit Log shows each step without patient text → the System Status page is ok. The negative scenarios S-08, S-11, S-24, S-25, S-30 and S-33 (`docs/clinical-safety.md` §6), and a hosted-AI configuration change without a new quality run, all show the safe behaviour. The v2 live workflow (47/47 after the fix round) covers the positive path on Demo Mode with mock providers, and a v1 non-demo go-live rehearsal passed 33/33; the full non-demo HTTPS run with the negative scenarios is **[Planned]**.

## 14. Success Metrics

Measured during the shadow and supervised pilot, per Department. Targets are `[ASSUMPTION]` until baseline data exists.

**Primary**
- **SM-1: Intake completion rate** — Encounters with consent accepted that reach Intake submitted ÷ Encounters with consent accepted. Target ≥ 75%. Split by Intake Channel, age band, Input Mode and view (Chat View / One Question Per Screen). Validates FR-23–FR-28, FR-61.
- **SM-2: Draft fidelity** — statements in Intake Drafts not supported by an Original Answer, from clinician audits plus the in-app "mark incorrect" flags. Target: **zero**; any occurrence is a safety incident and a stop criterion. Audit at least 300 drafts before leaving the shadow pilot (about a 1% upper bound at 95% confidence) `[ASSUMPTION]`. Validates FR-30, FR-32, FR-75.
- **SM-3: Clinician adoption** — Encounters with a submitted intake that a Clinician reviews (approves, rejects or requests follow-up). Target ≥ 80%. Validates FR-34–FR-37.
- **SM-12: Clinical usefulness** — in the shadow pilot, history items present in the Intake Report vs the clinician's own notes for the same patient, and clinician-rated usefulness (1–5) and time saved per patient. Baseline: the clinician's usual history. Target: to be pre-registered before phase 2 starts and used in the phase 2 exit (Open Question 25). Validates the core value (§1).

**Secondary**
- **SM-4: Median intake time** per Intake Channel, Input Mode and view. Baseline first. Validates FR-23–FR-25, FR-53.
- **SM-5: Median clinician review time** (open to decision). Validates FR-35–FR-37, FR-68.
- **SM-6: Field edit rate** — share of draft fields a Clinician edits. Validates FR-30.
- **SM-7: Safety Alert acknowledgement time** — 95th percentile and maximum. Target: p95 below the 2-minute escalation threshold; maximum reviewed weekly. Validates FR-41, FR-42.
- **SM-8: AI failure rate** — share of submissions ending with a Basic Draft only when AI is on. Target ≤ 5%. Validates FR-31, FR-73.
- **SM-9: Staff help rate** — Intake Sessions with a Staff Help Request, by Intake Channel, language, age band and view. Validates FR-26.
- **SM-10: Consent decline rate**, separately for intake and voice. Validates FR-18, FR-52.
- **SM-11: Cost per Encounter** (AI + speech + hosting share). Validates §7.4.
- **SM-13: Voice accuracy acceptance** — before enabling voice: WER, keyword error rate and silence hallucination on the FR-60 set (about 200 clips in English, Hindi, Hinglish and the regional language, including drug names, numbers and silence/noise clips), split by gender, age band and literacy; threshold set by the clinical safety lead (FR-60). During the pilot: share of voice answers edited before confirmation, voice fallback rate (3-failure), and clinician-flagged voice errors in approved reports (target zero). Validates FR-53–FR-56, FR-60.
- **SM-14: Summary read time** — share of reports a Clinician can read in 60 seconds or less (observed sample) [C §10 / S1]. Validates FR-35.
- **SM-15: Operational quality** — safety and privacy incidents (target zero), System Usability Scale for staff, training time per Role, support requests per week.
- **SM-16: Printed report kept** — share of Approved Reports filed in the paper case file (Open Question 10).

**Counter-metrics (do not optimise)**
- **SM-C1: Review time going down alone.** A falling SM-5 with a falling SM-6 can mean rubber-stamping; pair with SM-2 audits. Counterbalances SM-5.
- **SM-C2: Completion rate via fewer questions.** Completion must not be raised by dropping clinically needed Questions or forcing answers; track Don't Know rates per Question. Counterbalances SM-1.
- **SM-C3: Edit rate pushed to zero.** Fewer edits is only good if SM-2 stays at zero. Counterbalances SM-6.
- **SM-C4: Fewer Safety Alerts.** Alert volume is not a quality target; tuning rules to reduce alerts requires Clinician Approver review. Counterbalances SM-7.
- **SM-C5: Voice usage rate.** More voice use is not a goal; equity across gender, age and literacy matters more than uptake. Counterbalances SM-13.
- **SM-C6: Message volume.** More Care-Team Messages is not success; urgent messages must not replace Safety Alerts. The positive measure for Care-Team Messages is a staff survey on WhatsApp use for patient matters before and after the pilot (part of SM-15).

## 15. Open Questions

| # | Question | Owner | Needed by | Affects |
| --- | --- | --- | --- | --- |
| 1 | Which regional language does the pilot hospital need, and who reviews its translations? | Product owner + hospital | Go-live | FR-21, FR-29 |
| 2 | DPDP: confirm fiduciary/processor roles, notice and consent wording (including SPDI "written" consent), children's exemption reach (vendor, AI drafting), Significant Data Fiduciary status, contract terms for a foreign AI provider, and retention. Separately and first: was the 12-month compression gazetted? | Counsel | Compression: before any processor contract or real-data use; rest: Go-live | FR-17, FR-18, FR-80, §9.1 |
| 3 | Hosted AI: confirm AWS data processing terms, Bedrock India pricing, and that the India profile exists for the chosen model; run the quality suite on it. | Product owner + hospital IT/legal | Before enabling AI | FR-74 |
| 4 | Does the intended use, including Safety Alerts, keep MediDesk outside CDSCO device scope, or which class applies? | Regulatory counsel | Go-live | §7.2, §9.4 |
| 5 | Patient Phone on hospital Wi-Fi only, or will IT publish the intake address externally? | Hospital IT | Install | FR-76, UJ-2 |
| 6 | Does hospital IT require directory/SSO sign-in or specific certifications? | Hospital IT | Install | §6 |
| 7 | Pilot Department's daily OPD volume and realistic number of Kiosks? | Hospital | Install | NFR-1 |
| 8 | Who is the Alert Responder per shift, and which escalation protocol must MediDesk point to? | Clinical safety lead | Go-live | FR-41, FR-88 |
| 9 | ~~Should Registration Staff see Approved Reports?~~ Resolved 2026-10-31: Approved Reports only. | — | — | — |
| 10 | How does the hospital file printed reports; will doctors accept a printed Approved Report in the case file? | Medical-records committee | Supervised pilot | FR-45, SM-16 |
| 11 | Commercial model for on-premise (licence vs subscription); no hospital on-prem pricing data exists in the research [C §2]. | Product owner | Before contract | — |
| 12 | Is ethics committee review needed? | Ethics committee | Go-live | §9.5 |
| 13 | Which speech engine: self-hosted Indic model (needs a GPU and a licence check) or Sarvam (default indefinite retention, disputed training terms, no processing agreement found, 39% clinical Hindi WER — §6)? | Product owner + hospital IT | Before enabling voice | FR-60 |
| 14 | What voice accuracy threshold (WER and drug-name keyword error rate) is acceptable? | Clinical safety lead | Before enabling voice | FR-60, SM-13 |
| 15 | Who files the CERT-In 6-hour report when the vendor operates the system? Must a copy of the logs stay in India? Do CERT-In's 2025 audit-policy guidelines require annual re-audits? | Counsel + hospital IT | Go-live | FR-79, NFR-23, NFR-27 |
| 16 | Are Care-Team Messages and retained audio part of the medical record, and for how long? | Medical-records committee | Go-live | FR-57, FR-62, FR-80 |
| 17 | Does the hospital need ABDM (NMC medical college, Scan & Share user)? | Hospital | Supervised pilot | §6 |
| 18 | Is voice audio "biometric" sensitive data under SPDI when used only for transcription? | Counsel | Before enabling voice | FR-52, FR-57 |
| 19 | Is a phishing-resistant second factor (security key / passkey, FR-91) required for admins and approvers before the pilot, or only offered? NIST SP 800-63B-4 expects one to be offered at AAL2 [C §7 / A1]. | Hospital IT + product owner | Go-live | FR-67, FR-91, NFR-8 |
| 20 | Voice: what should the clinician-side label say ("Voice — patient confirmed" vs "from voice — check" [C §10 / V5 vs D §6 / D4]); is voice allowed for Respondents who cannot read the transcript; is spoken read-back needed; is voice offered on closed Questions? | Clinical safety lead + product owner | Before enabling voice | FR-35, FR-54, FR-58, §12 |
| 21 | Hosted AI shadow evidence: does enabling a Hosted AI Provider, or changing its model or prompt version, restart a shadow period (drafts labelled "shadow — do not rely") with SM-2 measured on at least 300 AI Drafts by a clinician independent of the approver? Who is the independent auditor? | Clinical safety lead + Medical Superintendent | Before enabling hosted AI | FR-74, SM-2, §11.1 |
| 22 | What does "identity confirmed in person" mean when the Clinician approves after the patient has left; is an after-visit approval (identity checked against the banner only, printed on the PDF) allowed? | Clinical safety lead + medical-records committee | Shadow pilot | FR-37, FR-68 |
| 23 | Is an unkeyed content hash enough evidence for a BSA 2023 s.63 certificate, or is a keyed fingerprint and a PDF-bytes hash needed? | Counsel | Supervised pilot | FR-70, FR-71, §9.3 |
| 24 | Does the pilot need out-of-band escalation (for example a phone call to the in-charge) once an alert is unacknowledged at level 2, and who carries that phone? | Clinical safety lead + Medical Superintendent | Go-live | FR-41, §7.5 |
| 25 | SM-12 target (share of the clinician's history items present; median usefulness) for the phase 2 exit, and go / extend / no-go thresholds for SM-1, SM-3, SM-7 and SM-12 at phase 3. | Product owner + clinical safety lead | Before phase 2 | §11.1, §14 |
| 26 | Can the pilot hospital supply two Facility Admins, so that resetting a Clinician's second factor needs a second admin (threat T-07)? If not, T-07 is an accepted residual risk. | Hospital IT + Medical Superintendent | Go-live | FR-2, FR-66, §7.5 |
| 27 | May the pilot Department include clinicians who do not read every patient language (then the FR-35 "verify verbally" banner becomes a pilot blocker)? | Product owner + clinical safety lead | Go-live | FR-35, FR-29 |
| 28 | Deferred rev1 review items: 2-of-4 identity confirmation on "Use existing" and a father/spouse field (A-4); ±1-year tolerance for approximate ages (A-7); alert-fatigue budgets per rule (B-10); audited reveal of the name on alert tiles (B-12); post-outage reconciliation of in-flight Encounters and open alerts (G-2); trainee/consultant approval model (D-2); shared Alert Station attribution and "patient located" on resolve (B-2, B-5). | Product owner + clinical safety lead | Phase 3 entry | FR-12, FR-41, FR-42, FR-37 |
| 29 | Do NABH Digital Health Standards / hospital accreditation rules and the NHA Health Data Management Policy bind this deployment (authentication, abbreviations, retention)? | Counsel + hospital | Supervised pilot | §9 |
| 30 | Do AI-written Follow-up Questions and AI-chosen Suggested Tests printed for the doctor bring MediDesk within CDSCO device scope (and which class)? If yes, keep the Kiosk Interview with test cap 0, or pursue registration? | Regulatory counsel + product owner | Before any real patient sees a Patient Sheet | FR-92, FR-96, FR-97, §7.2 |
| 31 | Which tests go in the pilot Test Catalogue, which Follow-up topics are allowed per Department, and what is the follow-up cap? | Clinician Approvers + CSO | Before phase 2 | FR-92, FR-95 |
| 32 | Should Danger-word Rules ever ignore negated phrases ("no chest pain")? Built: no suppression, so every mention alerts. Who approves the word list and its Hindi and romanised variants? | CSO | Before phase 2 | FR-98 |
| 33 | Should a "Yes" to an AI Follow-up Question that names a danger sign raise an alert (needs a mapping from AI questions to rules), or is the fixed danger-sign screening enough? | CSO | Before phase 2 | FR-92, FR-98 |
| 34 | Patient Sheet privacy and records: full name or initials plus token; is the sheet part of the medical record; who files or shreds it; is the doctor's pen decision captured anywhere digitally? | Medical-records committee + counsel | Supervised pilot | FR-97 |
| 35 | Which kiosk hardware (touch PC, A4 printer, handset vs speaker) does the hospital buy, and who maintains printer paper and toner? | Hospital IT + product owner | Install | FR-101 |

## 16. Assumptions Index

- UJ-1 / FR-28 — Kiosk inactivity timeout 90 seconds with 20-second warning; planned kiosk pause on a safety instruction up to 5 minutes.
- UJ-5 / FR-41 — Alert sound on by default (planned); 2-minute escalation; 5-second delivery; responder online = request within 2 minutes; re-escalation after 10 minutes (planned).
- FR-1 — Lockout after 5 failures in 15 minutes per username per device (50 per username across devices, 30 per device); 30-minute idle and 8-hour absolute staff session limits; Alert Station sessions end 24 hours after sign-in.
- FR-2 — Deactivated sessions end within 1 minute.
- FR-5 — Intake Code expiry 2 hours; year-of-birth check is mistake prevention, not authentication.
- FR-9 — Review Queues per Department with optional assigned Clinician; no room-level queues.
- FR-10 — Sex is collected, with inclusive options.
- FR-11 — Minimum search input; 25 results per page by default, at most 100.
- FR-13 — Patient edits audit field names, not values.
- FR-14 — Token slip printed via browser on existing printers.
- FR-16, FR-26 — Queue refresh and help-request visibility within 15 seconds.
- FR-17 — Privacy Notice publication requires legal-review confirmation.
- FR-21 — Comprehension check with at least 5 lay native speakers.
- FR-24 — Server idle expiry 10 minutes for Patient Phone and Kiosk, 30 minutes for Staff-Assisted.
- FR-29 — Regional language configurable; not yet chosen.
- FR-31 — AI timeout 20 seconds, 2 attempts per job, 3 job attempts.
- FR-33 — Safety-critical checks 100%, others ≥ 95%; which checks are safety-critical.
- FR-35 — No machine translation of answers for clinicians; AI Draft in English quoting original text.
- FR-37 — Re-authentication within 2 hours for approval.
- FR-53 — 30 recordings per Intake Session.
- FR-61 — Chat View is the default on Patient Phone.
- FR-64 — Message polling every 10–15 seconds.
- FR-69 — Step-up window 10 minutes.
- FR-86 — Scenario suite pass mark 100%; failing release not installable for a Live Department.
- §8.1 — No dedicated nurse Role for the pilot.
- §11.1 — Missed-alert definition: not Attended within 10 minutes.

Research-derived defaults (cited, not assumptions): retained audio deleted after 72 hours [T R4] (FR-57); about 200 clips in the speech acceptance set [T Open risk 1] (FR-60); vendor breach notice to the hospital within 2 hours [D §1 / B6] (FR-79).
- NFR-1 — 1,500 Encounters/day, 20 patient sessions, 30 staff concurrently.
- NFR-2, NFR-3, NFR-4, NFR-29 — Response-time targets.
- NFR-6 — OWASP ASVS Level 2.
- NFR-15, NFR-16 — OPD-hours availability 99.5%; RPO 15 minutes (server failure) and 24 hours (site loss), RTO 2 hours.
- NFR-19 — Patient text sizes.
- §7.4 — AI cost under ₹2 per Encounter, read as AI only.
- §10 — Patient Phone limited to hospital Wi-Fi unless IT publishes it; 14-day critical patch window.
- §11 — Shadow-pilot exit after 300 audited drafts; supervised pilot 4–8 weeks; 30-minute training sessions.
- §12 — No text-to-speech in the pilot.
- §14 — All metric targets.
- FR-92 — Follow-up cap 8 by default (range 1–15); next-question target 4 seconds.
- FR-93 — 8-worker shared AI pool; 3 consecutive failures stop follow-ups.
- FR-95, FR-96 — Test suggestion cap 6 by default (range 0–10).
- FR-97 — Sheet Token valid for 10 minutes; AI wait 25 seconds, at most 8 at once; A4 laser printing; the sheet carries the full patient name (Open Question 34); unclaimed tokens purged 24 hours after expiry.
- FR-98 — No negation suppression (Open Question 32).
- FR-101 — Hardware minimums and price ranges in `docs/kiosk-machine.md` are estimates, not quotes.

## 17. Revision History

- **Revision 4.1 (2026-11-25):**
  - **New requirement:** FR-102 (chosen language only, switch mid-chat, guarded AI translations, prompt `kiosk-interview-v2`).
  - **Audit fixes reflected in the build:**
    - demo quick access is off by default and works from the local computer only;
    - logs no longer contain database parameters;
    - DB-level immutability triggers (migration 0011);
    - the Patient Sheet has a bilingual "NOT CHECKED BY A DOCTOR" banner and says "Not answered — ask the patient".
  - **Owner decisions:**
    - prescriptions and test orders stay on paper (§7.1/§12 unchanged);
    - walk-in visit steps are planned;
    - the HOD will see statistics and department records (planned; needs a DPDP purpose policy).

- **Revision 1 (2026-10-31):** first draft — 7 UJs, 50 FRs, 22 NFRs.
- **Revision 2 (2026-11-18):** applied the 2026-11-02 review triage (critical and high findings, cheap medium and low fixes) to the text; added build status (§0.2) from `CLAUDE.md`; added UJ-8 and FR-51–FR-88; added NFR-23 to NFR-31; rewrote §9 from the domain research report; added phase entry/exit criteria, stop criteria and the approvals checklist (§11); added SM-12 to SM-16 and SM-C5, SM-C6; restructured Open Questions with owners. Deferred review items are listed in `.memlog.md`.
- **Revision 3 (2026-11-18, validation pass):** ran four reviewers (rubric, build-state, adversarial safety/security, research alignment; `validation-report.md`). Re-derived build labels from `CLAUDE.md` after the 2026-11-18 safety/security fix round (15 defects), least-privilege database logins, deployment hardening (Caddy 2.11.9, egress proxy) and the speech benchmark tool. Wrote the fixed controls into FR-1, FR-2, FR-5, FR-11, FR-18, FR-21, FR-24, FR-37, FR-38, FR-39, FR-41, FR-46, FR-50, FR-55, FR-57, FR-67, FR-68, FR-74, FR-81. Added FR-89 (least-privilege database logins), FR-90 (outbound allow-list) and FR-91 (security keys/passkeys, in progress) in §4.23. Added the pilot-blocker tag, §7.5 residual risks, the §0.1 re-check register, §11.2 item 14 (hazard log acceptance), a missed-alert definition and more stop criteria, and Open Questions 19–29. Regenerated the Encounter Status table from the built transitions; restated FR-88 as a per-Department live switch. Removed over-claims ("approved route", "not triage", prompt injection "no effect", "via authenticated system login" as built, kiosk location and alert sound as built). Fixed research misstatements and citation tags. Nothing in this revision is clinical or legal approval; the hazard log still lists Open-Blocker hazards.
- **Revision 4 (2026-11-25, kiosk scope):**
  - Added the owner's 2026-11-18 Kiosk AI Interview direction, built as stories 1–8 of `_bmad-output/specs/spec-kiosk-ai-interview/`.
  - **New content:** UJ-9, eight glossary terms, §4.24 with FR-92 to FR-101, Open Questions 30–35, §11.2 item 15, and assumptions.
  - **§7.1:** records the two owner overrides, scoped to the Patient Sheet.
  - **§7.2:** adds the CDSCO risk and the cap-0 fallback.
  - **§7.5:** the free-text risk is narrowed (now word-list matching); added unapproved paper and lost-sheet risks; corrected the PDF identity risk.
  - **§12:** non-goals updated (kiosk read-aloud is now built; no lab module; no self-registration).
  - **§13:** scope updated.
  - **Labels:** FR-91 marked Built; §0.2 table and verification paragraph re-derived from `CLAUDE.md` (2026-11-19).
  - **Not changed:** NFRs, success metrics and the hazard log. A Patient Sheet hazard and kiosk metrics (sheet print time, follow-up count, suggestion drop rate) are left for the CSO and product owner.
  - **Status:** stays draft, because the reviewer gate was not run on revision 4.
