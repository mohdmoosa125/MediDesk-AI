---
title: 'Domain research: MediDesk AI regulatory and domain rules for India (voice, care-team chat, MFA approval, hosted LLM)'
type: domain
topic: MediDesk AI India clinic intake (domain)
decision: Set the legal, regulatory and design rules MediDesk AI must follow before adding voice answers, staff care-team chat, MFA for approving clinicians and a hosted LLM, and before any hospital pilot
source: native run (6 parallel web researchers + lead spot-checks), 2026-11-18
status: complete
preset: standard (breadth-first, 6 researchers, 1 round + lead spot-checks)
validation: normal
created: 2026-10-31
updated: 2026-11-18
claims_ledger: 9 verified, 4 unverified (memlog tally); the per-claim confidence is given in the text and in the source table
---

# MediDesk AI: regulatory and domain rules for India

> **Not legal advice.** This is desk research by an AI analyst, compiled on 2026-11-18 from public web sources. Several primary government sites (meity.gov.in, pib.gov.in, indiacode.nic.in) returned HTTP 403 to the research tools. Several official PDFs (CDSCO guidance, CERT-In Directions, ICMR guidelines, EHR Standards 2016) could not be read as text. Many statements therefore rest on law-firm summaries or unofficial reproductions of statutes. A qualified Indian lawyer, together with the hospital's legal, medical-records and IT security teams, must confirm every rule before anyone relies on it. Items marked **(unverified)** or **(inference)** are especially uncertain.

**Decision this research serves:** what MediDesk AI must do, and must avoid, to stay lawful and credible in an Indian hospital OPD pilot. It covers the four new features (voice answers, care-team chat, MFA for approving clinicians, hosted LLM) and the existing intake and review workflow.

---

## Executive summary

1. **DPDP is notified but its core duties are not yet in force.** The DPDP Rules 2025 were notified on 13 Nov 2025.
   - The Board provisions applied immediately. Consent Manager registration applies from 13 Nov 2026.
   - Notice and consent, security safeguards, breach notification, children's data, rights and cross-border provisions apply from **13 May 2027** [1][2].
   - MeitY proposed shortening this to 12 months, but no notification of that change was found [3].
   - Until then, IT Act s.43A and the SPDI Rules 2011 still apply to private bodies [11].
   - Design to the DPDP standard now, because a pilot will probably overlap with 2027.
2. **The hospital is the Data Fiduciary.** It stays liable "irrespective of any agreement" [6].
   - MediDesk, any cloud host, the speech-to-text service and the LLM provider are Data Processors, and may act only under a valid contract [6].
   - Security safeguards include encryption or masking, access control, monitoring logs, backups and **1-year retention of logs** [5].
   - A breach must be notified to affected patients and the Board "without delay", with a detailed report to the Board within **72 hours** [1][10].
   - A separate **6-hour report to CERT-In** is also required [53][10].
3. **Children.** The DPDP Rules exempt clinical establishments and healthcare professionals from verifiable parental consent, but only "to the extent necessary" for health services to the child [7].
   - MediDesk's guardian rules already go further.
   - Any other use of a child's data, such as product analytics or AI improvement, is not covered by the exemption.
4. **Medical-device status (CDSCO).** CDSCO finalised its *Guidance on Medical Device Software* in July 2026. It is non-binding [19][20][21].
   - Hospital information systems (HIS) and EMRs that only schedule, store, validate, communicate or manage patient information are **outside** device scope.
   - Software that does decision support, screening, triage, alerting or treatment recommendation is **inside** device scope [20][21].
   - MediDesk's intake capture, documentation and clinician-approved reports fit the exclusion.
   - **The deterministic safety alerts are the biggest device-status risk.** So is any LLM output that suggests or rules out a condition.
   - If classified as a device, MediDesk would most likely be Class A or B *(inference)*. Get regulatory counsel's opinion or a CDSCO class determination before the pilot.
5. **ABDM** is not mandatory for private hospitals in general.
   - It is mandatory for NMC-regulated medical colleges and their attached hospitals (NMC memo, July 2026; secondary source only) [33].
   - Plan now for ABHA fields, HFR/HPR IDs, Scan & Share token intake and FHIR R4 export of approved reports [26][27][32].
6. **Records.** The IMC 2002 regulations still apply: indoor records are kept 3 years, and copies go to patients within 72 hours [39][40]. No national OPD retention period was found.
   - A password + MFA "approve" is a well-authenticated, audited electronic record. It is **not** an electronic signature under the IT Act's Second Schedule [50].
   - No source was found that requires Aadhaar eSign or a digital signature certificate (DSC) on hospital record entries. A lawyer must confirm this.
7. **Voice.** Treat audio as personal health data.
   - Tell the patient before recording, and let them choose typing instead.
   - Delete the audio once the patient confirms the transcript, unless the Facility turns on retention for a stated purpose. This follows the DPDP s.8(7) erasure duty and NHS England's ambient-scribe guidance [6][64].
8. **Chat.** Staff chat about a patient is clinical content and part of the visit record. It is not a disposable channel [76][77].
   - Any chat **with patients** that gives clinical advice is telemedicine. Under the Telemedicine Practice Guidelines it needs a registered medical practitioner (RMP) and records [49][78].
   - MediDesk chat therefore stays staff-only.

**Biggest caveat:** Indian primary texts could not be read directly in this run. The DPDP start dates, the CDSCO exclusion wording and the CERT-In log-location rule need re-checking against the Gazette and the regulators' PDFs.

---

## Method and limitations

- **Approach:** six researchers worked in parallel, one per topic. Each used web sources only and never saw project files. The lead spot-checked the DPDP commencement and notice-language claims.
- **Validation level: normal.** Load-bearing regulatory claims got a second independent source where one could be found. Claims with only one source are marked.
- **Sources that were blocked or unreadable:**
  - MeitY and PIB pages (403)
  - the CDSCO guidance PDF and the CERT-In Directions PDF
  - the ICMR guidelines PDF (over 10 MB)
  - the EHR Standards 2016 PDF
  - nrces.in (certificate error)
  - abdm.gov.in (a single-page app the tools could not read)
- **Substitutes used:** law-firm alerts, official FAQs read through search extracts, and unofficial reproductions of the statute (dpdpa.com).
- **Confidence scale:**
  - **high:** two independent credible sources
  - **medium:** one credible source
  - **low:** a weak or snippet-level source, or sources that disagree

---

## 1. DPDP Act 2023 and DPDP Rules 2025

**Commencement.** MeitY notified the Rules on 13 Nov 2025; some PIB releases say 14 Nov [1][2]. (high)
- Rules 1, 2 and 17–21 (the Board) applied immediately.
- Rule 4 (Consent Managers) applies from 13 Nov 2026.
- Rules 3, 5–16 and 22–23, and the substantive sections of the Act, apply from **13 May 2027**.

**Proposed shorter timeline.** MeitY consulted in Jan–Feb 2026 on cutting the 18-month window to 12 months, at least for Significant Data Fiduciaries (SDFs). No notification of that change was found [3]. (medium)
- **Re-check this.** If it was notified, the core duties would already apply from Nov 2026.

**Removal of Difficulties Order.** The DPDP (Removal of Difficulties) Order 2026 (S.O. 5458(E), 5–7 Oct 2026) only changes wording. Section 9(1) now reads "child or person with disability", and s.10(2) now says "data audit" [2][4]. (medium)

**SPDI Rules still apply.** Section 44(2) repeals IT Act s.43A, and with it the legal basis of the SPDI Rules. Sources disagree on when that repeal takes effect; the better view is 13 May 2027 [11]. (medium)
- Until then, **the SPDI Rules still bind private hospitals and vendors**.
- They treat medical records and biometrics as sensitive personal data needing written consent [12][11].

**Notice and consent.**
- The notice must be standalone and clear [1]. (high) It must:
  - describe the personal data item by item;
  - state the specific purpose, and the service the processing enables;
  - give links to withdraw consent, exercise rights and complain to the Board.
- Language: the Data Principal may choose to read the notice and the consent request in English or in any of the 22 Eighth-Schedule languages (Act s.5(3) and s.6(3)) [9]. (high; lead spot-check)
- Legitimate uses that need no consent (s.7) [8]: (high)
  - a medical emergency involving a threat to life or health;
  - health services during an epidemic;
  - data the person gave voluntarily for a specified purpose, where they have not objected.

**Children and persons with disability.**
- The default is verifiable parental consent [1]. The fiduciary checks that the parent is an identifiable adult, either from data it already holds or through a token such as DigiLocker. A lawful guardian's appointment by a court or authority must be verified.
- The Fourth Schedule switches off s.9(1) (parental consent) and s.9(3) (no tracking) for clinical establishments, mental-health establishments and healthcare professionals [7]. (high)
  - This applies only where processing "is restricted to provision of health services to the child… to the extent necessary for the protection of her health".
  - Allied healthcare professionals get a narrower exemption.

**Fiduciary and processor.** The definitions are in s.2(i) and s.2(k) [6]. (high)
- The fiduciary stays responsible for processing done by its processors (s.8(1)).
- Processors may act only under a valid contract (s.8(2)).
- For MediDesk *(inference)*: the hospital is the fiduciary. The MediDesk vendor (if it hosts or supports), the cloud host, the speech-to-text service and the LLM provider are processors or sub-processors.

**Security (Rule 6).** The listed measures are examples, not a closed list [5]: (high)
- encryption, obfuscation, masking or virtual tokens;
- access control;
- logs, monitoring and review;
- continuity and backups;
- **one-year retention of logs and personal data**, unless another law says otherwise;
- security clauses in processor contracts.

**Breach (Rule 7).**
- Tell each affected Data Principal without delay [1][10]. (high)
- Notify the Board without delay, then send a detailed report within 72 hours. The Board can allow longer on request.
- No materiality threshold was found; every personal-data breach counts [10]. (medium)
- This duty runs alongside CERT-In's 6-hour report; meeting one does not satisfy the other [10]. (medium)

**Retention and erasure.**
- Under Act s.8(7), personal data is erased when consent is withdrawn or the purpose is no longer served, unless a law requires retention. Processors must erase it too [6].
- Rule 8 and the Third Schedule set 3-year inactivity erasure with 48-hour notice. This applies only to large e-commerce, gaming and social-media platforms, **not hospitals** [1].
- Rule 8 also requires keeping personal data, traffic data and logs for at least 1 year for the purposes in the Seventh Schedule [1].
- A NALSAR commentary argues that Rule 8(3) itself creates a "required by law" retention duty [13]. (low)

**Significant Data Fiduciaries (Rule 13).** (medium)
- SDF duties: a DPIA and an audit every 12 months, checks that algorithmic software does not put Data Principals' rights at risk, and possible localisation of data [1].
- No designations have been notified. One low-reliability blog expects large hospital chains to be designated.

**Cross-border transfer (s.16, Rule 15).** (medium)
- Transfers are allowed unless a country is restricted by notification, and no country has been notified [1][3].
- MeitY floated cross-border restrictions for SDFs in 2026.

**Consent Managers (Rule 4).** These must be Indian companies, keep records for 7 years and be audited. Registration is from 13 Nov 2026 [1]. MediDesk does not need one; they matter only if ABDM-style consent flows are added later.

**Penalties (Schedule).** Ceilings per breach [1]: (medium; Schedule text not read directly)
- up to ₹250 crore for failing to keep reasonable security safeguards;
- up to ₹200 crore for failing to notify a breach;
- up to ₹200 crore for failures on children's data.

**What changes for MediDesk's new data types:**
- **De-identified text sent to an LLM.** "Personal data" is data about an individual "identifiable by or in relation to such data" (s.2(t)) [6].
  - Redacted free text that MediDesk can link back to an encounter (for example through a run ID) is still personal data from the fiduciary's side. *(Inference; the Act sets no de-identification standard.)*
  - Treat the LLM provider as a processor under contract even with redaction.
- **Voice recordings and transcripts.** The DPDP Act appears to have no "sensitive" or "biometric" category (not verified directly). Under DPDP, audio and transcripts are therefore ordinary personal data.
  - Under the SPDI Rules, which apply until s.44 commences, "biometrics" lists "voice patterns", framed around authentication [12].
  - A recording used only for transcription, with no voiceprint, is arguably not biometric. It is still medical information. *(inference; low)*
- **Staff chat messages about patients.** These are personal data processed for the same health-service purpose. The same notice, safeguards, retention and breach duties apply *(inference)*.

---

## 2. CDSCO, Medical Devices Rules 2017 and Software as a Medical Device

**Software has been regulated since 2020.** S.O. 648(E) (11 Feb 2020, effective 1 Apr 2020) made every medical device a regulated "drug" under D&C Act s.3(b)(iv) [15]. (high)
- This includes software intended for diagnosis, prevention, monitoring, treatment or alleviation of disease.
- Licensing was mandatory for Class A/B from 1 Oct 2022 (State Licensing Authority) and for Class C/D from 1 Oct 2023 (Central Licensing Authority) [16]. (medium-high)

**The 2025 draft and the 2026 final guidance.**
- CDSCO issued a *Draft Guidance Document on Medical Device Software* on 21 Oct 2025 [17][18].
- It was finalised as **CDSCO/MD/GD/MDSW/01/2026, dated about 21–23 Jul 2026** [19][20][23]. (high)
- It replaces the separate terms SaMD and SiMD with one term, MDSW (medical device software).
- The guidance is interpretive and "should not be misconstrued as a new regulatory control". The binding law is still the D&C Act and MDR 2017 [21][22]. (medium)

**Classification.** Software that drives a hardware device takes that device's class. Standalone software uses an IMDRF-style matrix [19]: (high)

| Healthcare situation | Treats or diagnoses | Drives clinical management | Informs clinical management |
| --- | --- | --- | --- |
| Critical | D | C | B |
| Serious | C | B | A |
| Non-serious | B | A | A |

**What is excluded and what is in scope.** (medium-high; the primary PDF was not read)
- **Excluded:** hospital, clinical, laboratory and image management information systems "where their functions are limited to scheduling, billing, storage, validation, communication or management" of patient information [20].
- **In scope:** software that does "clinical decision support, disease screening, treatment recommendation or real-time patient monitoring" [20][21].
- "Drive clinical management" covers software that "may guide treatment, diagnosis, triage or the next clinical step" [20].
- Software intended to "screen, diagnose, alert, monitor" is not covered by the wellness exclusion [20].

**Intended use.** Intended use is judged from the manufacturer's labelling: the medical purpose, users, inputs and outputs, and whether the software informs, supports or drives decisions [20].
- Disclaimers do not override what the software actually does or how it is marketed [21]. (medium)

**Other expectations** [19] (medium-low; one industry source):
- lifecycle documentation;
- an SBOM (software bill of materials);
- cybersecurity;
- a statement of MeitY-empanelled hosting for SaaS;
- AI drift monitoring;
- change protocols (optional).

Makers can ask CDSCO for a class determination through the MD Online portal [19]. (medium-low)

**Comparators, used only where Indian guidance is silent.**
- **US FDA:** the revised CDS guidance (Jan 2026) keeps the four criteria of s.520(o)(1)(E). Under them, a healthcare professional (HCP) must be able to independently review the basis for the output. Time-critical outputs can make software a device [24].
- **EU:** MDCG 2019-11 rev.1 (Jun 2025) made no substantive change to how software qualifies as a device [25].

**What this means for MediDesk** *(inference, medium to low confidence):*

| Feature | Device risk | Why |
| --- | --- | --- |
| Questionnaire, answer storage, review screen, approved PDF, audit | Low | Matches "storage, validation, communication or management" [20] |
| LLM organising answers with quotes and provenance, no clinical inference | Low–medium | Out of scope only while it restructures what the patient said. Suggesting or ruling out conditions brings it into scope [17][20] |
| Deterministic safety alerts (e.g. a chest-pain answer alerts staff) | **Medium–high** | "Alert", "triage" and flagging urgent cases are named medical purposes [20][21]. If in scope: likely Class A/B as "informs clinical management", or B/C if it "drives" the next step [19] |
| Voice transcription | Low | Data capture, provided the transcript is shown back to patient and clinician |
| Staff chat | Low | A communication function [20] |
| Any urgency score, triage category, differential, "possible condition" or advice | **High** | Clinical decision support or triage [20] |

---

## 3. ABDM (Ayushman Bharat Digital Mission)

**ABHA.** An ABHA number (14 digits) and an ABHA address can be created by Aadhaar OTP, by biometric authentication at a facility, or (per the current FAQ) by driving licence [26]. An ABHA address alone can be self-created in a PHR app. (medium; FAQ read through search extracts)

**Scan & Share.** How it works [26][29]:
1. The patient scans the facility's QR code with the ABHA app or another PHR app.
2. The app shares name, gender, mobile, date of birth, ABHA address and ABHA number with the registration counter, under "implied consent… for token generation".
3. The patient gets a token and then collects the OP slip at the counter.

The 2023 onboarding manual sets these requirements [27]: (medium; may be outdated)
- an ABDM-enabled HMIS;
- the facility registered in HFR, and its professionals in HPR;
- configurable token expiry (about 30 minutes);
- unique, sequential tokens;
- scans accepted only during OPD hours.

PIB reports over 23 crore ABHA-linked tokens by June 2026. An IIHMR study cited by PIB found waiting time fell from about 1 hour to 2–5 minutes [28]. (medium)

**Milestones and certification.** (medium)
- **M1:** ABHA creation and verification, including Scan & Share.
- **M2:** HIP role (link care contexts, share records on consent).
- **M3:** HIU role (request records).

The certification path is [26][30]:
1. Build and test in the sandbox.
2. Demo to the ABDM integration team.
3. Pass functional testing.
4. Pass a security audit (WASA by a CERT-In-empanelled auditor).
5. Submit the exit form and receive production access.

Sources disagree on whether an M1-only exit is accepted [31]. (low)

Health records use the NRCeS *FHIR Implementation Guide for ABDM* (FHIR R4; v6.5.0, with a 7.0.0 preview), which includes an OPConsultRecord profile [32]. (medium)

**NHCX and DHIS.**
- NHCX is NHA's health-claims exchange. IRDAI told insurers to adopt it in 2023 [34][35]. A parliamentary committee criticised the missed June 2026 deadline [36]. It is not relevant to intake.
- The Digital Health Incentive Scheme (DHIS) was extended to Mar 2026 by Corrigendum 6 (20 Nov 2025) [37]. Its status after that is **unverified**.

**Mandates.**
- An NMC memo of 17 Jul 2026 restates that **ABDM-compliant HMIS is mandatory for NMC-regulated medical colleges and their attached hospitals** [33]. (medium; secondary report)
- No national mandate was found for private hospitals or software vendors in general. Claims of a "PM-JAY 2026 deadline" come from vendor blogs [31]. (low)

**Health Data Management Policy.** The policy (2020; draft v2, Apr 2022) requires consent that is free, informed, specific and revocable, and guardian consent for children [38]. Whether it was finalised or realigned to DPDP is **unverified**.

**For a standalone OPD intake tool** *(inference):*
- MediDesk does not need ABDM to run a pilot.
- If the pilot hospital is a medical college, or already uses Scan & Share, MediDesk should sit **behind** or feed the hospital's ABDM-certified HMIS.
- Taking an ABDM role itself would require sandbox certification.

---

## 4. Clinical documentation and records norms

**Which conduct rules apply.** The NMC *Registered Medical Practitioner (Professional Conduct) Regulations 2023* were put in abeyance on 23 Aug 2023 [39][40]. (high)
- The **IMC (Professional Conduct, Etiquette and Ethics) Regulations 2002 remain operative**, as a source dated Oct 2026 confirms.
- NMC's 2026 activity found so far concerns licensing and a unique ID for doctors, not records [41]. (medium)

**IMC 2002, clause 1.3** [40]: (medium-high; the nmc.org.in page returned 404)
- Indoor-patient records are kept for **3 years** from the start of treatment.
- Requests for records are acknowledged, and copies issued, **within 72 hours**.
- Computerisation of records is encouraged.

No national OPD retention period was found, and no source was found for the often-quoted "medico-legal cases: 10 years". Hospitals set these by policy. **(unverified)**

**Clinical Establishments Act.**
- Rule 9(iv) of the Clinical Establishments (Central Government) Rules 2012 says every establishment must "maintain and provide Electronic Medical Records or Electronic Health Records… as may be determined" by the Centre or the State [42]. (high)
- Adoption varies by state [43]. (medium; sources conflict)
  - About 19 States/UTs follow the central Act.
  - Maharashtra, Delhi, Tamil Nadu, Karnataka and others have their own laws.

**EHR Standards 2016 (MoHFW, Dec 2016).** A law firm calls them non-binding recommendations [46].
- They cover interoperability, privacy and security [44].
- They name ISO 27789 audit trails, ISO 17090 digital certificates, SHA-256 or stronger hashing, and TLS 1.2 [45]. (medium; snippets)
- They follow a model in which the provider holds records as custodian for the patient [46]. (low-medium)

**NABH.** (medium; chapter text not retrieved)
- Digital Health Standards for Hospitals, 1st edition, published 17 Sep 2023.
- A draft 2nd edition (2025) and draft standards for HIS/EMR systems (Jul 2024) followed [47].
- The 6th edition of the hospital accreditation standards emphasises digital health [48].

**Telemedicine Practice Guidelines 2020.** These are Appendix 5 of the IMC 2002 regulations [49][78]. (high)
- They cover video, audio and text/chat consultations.
- They cover patient→RMP, caregiver→RMP, health worker→RMP and RMP→RMP consultations.
- The RMP must keep a "digital trail or documentation" [49].
- For MediDesk *(inference)* [49]:
  - Clinical advice to a patient over chat is telemedicine.
  - Staff-to-staff chat that a clinician relies on for a decision looks like a documented RMP→RMP or health worker→RMP consultation.
  - Purely administrative chat is out of scope.

**E-signatures (IT Act).** (high)
- s.3A and the Second Schedule recognise only listed electronic-signature techniques: Aadhaar e-KYC eSign and the trusted-third-party signature-key method [50].
- s.5 gives these the force of a handwritten signature *where a law requires a signature* [50].
- A password + MFA "approve" is therefore **not** a statutory electronic signature *(inference)*.
- No NMC, CE Rules or EHR-standards text was found requiring a DSC or eSign on hospital record entries. Clinicians routinely sign records by authenticated EMR login. **(Unverified either way.)**
- A lawyer should confirm this, especially for any document a law requires to be "signed", such as prescriptions or certificates.

**Electronic evidence.** Section 63 of the Bharatiya Sakshya Adhiniyam (BSA), in force since 1 Jul 2024, requires a two-part certificate with a hash value for electronic records produced in court. The Supreme Court upheld the hash requirement [51]. (medium-high)

---

## 5. CERT-In Directions 2022, health IT security, and AI ethics

**CERT-In Directions (28 Apr 2022; effective 27 Jun 2022).** They apply to service providers, intermediaries, data centres, body corporates and Government organisations [52][53][54]. A private hospital and the MediDesk vendor are both "body corporates".

Duties [53][54]: (high)
- Report listed incidents, including **data breaches, data leaks and unauthorised access**, **within 6 hours** of noticing them. Partial information first is acceptable.
- Keep **ICT logs for a rolling 180 days**.
- **Synchronise clocks to NIC/NPL NTP**, or a source traceable to them. Cloud time services are allowed if they do not deviate.
- Name a point of contact for CERT-In.

Sources disagree on whether logs must stay in India [53][54]. (medium)
- One reading: a copy must be kept in India.
- Another reading: logs may be held abroad if they can be produced within a reasonable time.

CERT-In's *Comprehensive Cyber Security Audit Policy Guidelines* (Jul 2025) reportedly require annual audits by empanelled auditors. They reportedly also make MeitY's 282-control checklist mandatory for critical applications that handle sensitive data [55]. (low-medium)

**Health-sector security guidance.** No current MoHFW cyber-security guideline for hospitals was found, and no health-sector CSIRT. NHA has an Information Security Policy for ABDM, but its text was not obtained [63]. **(gap)**

**ICMR AI ethics.** ICMR published *Ethical Guidelines for Application of AI in Biomedical Research and Healthcare* in March 2023 [56]. They set 10 principles [57]: (medium)
- autonomy;
- safety and risk minimisation;
- trustworthiness;
- data privacy;
- accountability and liability;
- data quality;
- accessibility, equity and inclusiveness;
- collaboration;
- non-discrimination and fairness;
- validity.

Main expectations [57][58]:
- **human oversight** of how the AI works;
- patients can **decline AI involvement**;
- regular internal and external audits;
- designers or manufacturers are liable for malfunctions;
- clinical or field **validation before deployment**;
- ethics-committee review and written informed consent **for research**.

**MeitY.**
- The *India AI Governance Guidelines* (5 Nov 2025) set seven principles. They are voluntary, rely on existing law and are not health-specific [59][60]. (high)
- The IT (Intermediary) Amendment Rules 2026 (in force 20 Feb 2026) require labels on "synthetically generated information" [61].
  - They target audio-visual content and intermediaries, and exclude good-faith transcription.
  - They likely do **not** apply to MediDesk's text drafts *(inference)*.

**WHO.** WHO's guidance on large multimodal models (Jan 2024) warns of inaccurate output, automation bias and cybersecurity risk, and recommends audits after deployment [62]. (high)

---

## 6. Voice answers and care-team chat

**Voice.**
- No Indian regulator (NMC, NABH, ICMR) guidance on recording patient audio was found. **(gap)**
- **NHS England comparator.** Ambient-scribe guidance, core version Apr 2025; IG guidance last edited Jun 2026 [64][65]:
  - Patients "must be told at the beginning of a session" and may object. If they object, "you cannot then use the tool".
  - Output "must always be checked and verified".
  - After a professional signs off, "the original recording and transcript could be deleted", unless kept to monitor the tool's safety and accuracy.
  - A DPIA is "highly likely" to be required.
- The UK regulator, the MHRA, published guidance on the device status of ambient voice technology in Jul 2026 [66].
- **Australia (Ahpra, RACGP, MJA)** [67][68][69]: (high for Ahpra)
  - explicit informed consent, ideally recorded;
  - the clinician stays responsible for the accuracy of the record;
  - check where audio is stored, and whether it is used for training.
- **Vendors vary.** Some delete audio as soon as it is transcribed; others let the customer set retention [70]. (low)
- **Indian-language accuracy.** No clinical Hindi word-error-rate benchmark was found. The best model on a general Hindi benchmark had about 18% word error rate [71]. (low)
  - A vendor reports that drug names and numbers are misheard while overall error rates still look low [71]. (low, vendor)
  - Bhashini's published terms cover crowdsourced data donation, not its transcription API [72]. **(gap)**

**Staff messaging.**
- Indian doctors commonly share patient data on WhatsApp. In one survey, 59% had not obtained consent before sharing records by app [73][74]. (low-medium; studies from 2017)
- NMC's social-media guidance bars posting patient images. No NMC, IMA or NABH guidance specific to WhatsApp was found [75].
- **UK comparators** [76][77][79][80]:
  - Instant messaging is not the formal record.
  - Advice should be transcribed into the record, with attribution.
  - Minimise identifiable data.
  - Messages may be disclosable under subject-access requests.
  - The Scottish code counts instant messages as records.

---

## Cross-topic insights

1. **Safety alerts are where the device, privacy and ethics risks meet.**
   - They are the feature most likely to bring MediDesk into CDSCO scope [20].
   - They are also the main reason to need 24/7 incident handling (CERT-In) and clinician accountability (ICMR).
   - Keeping them deterministic, written by the Facility's clinicians, and worded as "patient gave answer X" rather than "patient is at risk" serves all three.
2. **DPDP's 2027 start does not mean nothing applies now.** The SPDI Rules, CERT-In and the IMC regulations apply today [11][53][40], and a pilot in 2027 will meet DPDP directly. Build once to the strictest overlap [5][53]:
   - written or explicit consent;
   - 1-year log retention, which covers CERT-In's 180 days;
   - a 6-hour incident report plus a 72-hour Board report.
3. **Retention pulls two ways.** DPDP says erase when the purpose is served [6]; medical-record rules and hospital policy say keep [40][42].
   - Audio and chat need an explicit classification, or the conflict gets settled case by case.
   - Audio is a *transient input*. Chat is part of the *visit record*.
4. **The MFA approval and evidence law fit together.** An audited, re-authenticated approval plus a hashed, immutable approved version gives the hospital what it needs for a BSA s.63 certificate, even without eSign [51].
   - The eSign question then matters only where a law specifically requires a "signature".

---

## Requirements and design rules for MediDesk AI

Each rule is written so it can be tested. Columns:
- **Source:** the citation(s) the rule rests on.
- **Conf.:** confidence in the legal basis (H/M/L).
- **Existing?:** status against the current build per CLAUDE.md. ✓ already met; ◐ partly met; ✗ new work.

### A. Roles, contracts, notice and consent

| # | Rule | Source | Conf. | Existing? |
| --- | --- | --- | --- | --- |
| A1 | The hospital is documented as Data Fiduciary. MediDesk, hosting, the speech-to-text (STT) provider and the LLM provider are documented as processors. No processor is enabled in production until the Facility records a contract reference (as the existing DPA gate already does for AI). | [6][5] | H | ◐ (AI only) |
| A2 | The privacy notice is a standalone screen. It lists each data item (answers, voice audio if used, transcripts, contact details), each purpose, and each processor category (including "AI service, possibly outside India" when enabled). It also gives how to withdraw, the grievance contact, and the right to complain to the Data Protection Board. | [1][9] | H | ◐ (versioned notice exists; content to update) |
| A3 | The notice and consent are offered in English and in every intake language (Hindi plus the regional language). The language chosen is recorded with the consent record. | [9] | H | ◐ |
| A4 | Consent is itemised. Voice recording, retention of audio beyond transcription, and AI processing are **separate optional lines**. Declining any of them still allows intake (typing, or a Basic Draft). | [1][57][64] | M | ✗ (voice, AI lines) |
| A5 | Consent can be withdrawn from the patient flow or through staff. After withdrawal there is no new processing, and the withdrawal is audited. Erasure follows F5. | [6] | H | ◐ |
| A6 | Under-18s cannot self-start (current rule). Staff-assisted intake records the guardian. A child's data is used only for the child's health services (Fourth Schedule) and is excluded from analytics, AI-quality datasets and any non-care purpose. | [7] | H | ◐ (exclusion from non-care use to enforce) |
| A7 | For adults with a lawful guardian, the respondent role "lawful guardian" is captured together with a reference to the appointment document. | [1] | M | ✗ |
| A8 | A medical emergency (s.7) never waits for consent. Declining consent routes the patient to manual intake, and staff safety escalation still works. | [8] | H | ✓ |

### B. Security, logging and breach response

| # | Rule | Source | Conf. | Existing? |
| --- | --- | --- | --- | --- |
| B1 | Audit and access logs are kept for **at least 1 year** (DPDP Rules 6 and 8), which covers CERT-In's 180 days. Logs are append-only and exportable. | [5][1][53] | H | ◐ (append-only ✓; retention policy to set) |
| B2 | All servers sync to NIC/NPL NTP or a traceable source. Log timestamps carry a timezone. Install docs include an NTP check. | [53][54] | H | ✗ |
| B3 | A copy of security logs stays in India, and log location is documented for each deployment. | [53][54] | M (disputed) | ✗ |
| B4 | An incident runbook, owned jointly by hospital and vendor, sets the deadlines: CERT-In **≤ 6 h**; Board intimation and patient notices **without delay**; detailed Board report **≤ 72 h**. The product can export the affected-patient list and data categories for an incident's time window. | [53][1][10] | H | ✗ |
| B5 | Personal data is encrypted at rest and in transit (TLS 1.2+), with SHA-256-or-better hashing. Backups are encrypted and restore-tested. | [5][45] | M | ◐ |
| B6 | Processor contracts include: security safeguards; breach notice to the hospital (target ≤ 2 h, so the 6-h CERT-In window can be met); sub-processor lists; erasure on termination; no training on hospital data. | [5][6][53] | M | ✗ |
| B7 | Before the pilot, the vendor's production stack passes a web application security audit (WASA) or VAPT by a CERT-In-empanelled auditor. | [30][55] | M | ✗ |

### C. Hosted LLM

| # | Rule | Source | Conf. | Existing? |
| --- | --- | --- | --- | --- |
| C1 | The hosted LLM is treated as a **processor of personal data** even after redaction. It is allowed only with a contract, zero data retention, no training, and a recorded data-location region. | [6][1] | M | ◐ (DPA gate ✓) |
| C2 | Cross-border calls are allowed only while no s.16 restriction is notified. A Facility setting can force an India-region-only provider, and its value is shown on the AI settings page. Re-check the s.16 list and any SDF restriction before each deployment. | [1][3] | M | ✗ |
| C3 | No name, UHID, mobile number, patient number or birth year is ever sent, and free text is redacted. Audio is **never** sent to the LLM. | [6] | M | ✓ (text); ✗ (audio rule to add) |
| C4 | LLM output may only restructure and quote what the patient said. Outputs that suggest or rule out conditions, assign urgency or triage levels, recommend tests, or give advice are rejected by the validator and replaced by a Basic Draft. | [20][17] | M | ✓ (banned-terms validator; extend to urgency/triage terms) |
| C5 | Every AI draft is labelled and needs clinician approval, with the source answers shown side by side. A patient who declined AI gets a Basic Draft only. | [57][62] | M | ✓ (except the opt-out line in A4) |
| C6 | AI quality is monitored: rejection and edit rates per facility are reviewed monthly. Model and prompt version changes are logged in `ai_runs`. | [19][57][62] | M | ◐ |

### D. Voice answers

| # | Rule | Source | Conf. | Existing? |
| --- | --- | --- | --- | --- |
| D1 | Voice is **off by default per Facility** and opt-in per patient. Before the microphone starts, the patient sees and hears a short notice that their voice will be recorded to type their answer. The patient can always type instead; declining never blocks intake. | [64][67][1] | M | ✗ |
| D2 | Recording happens only while the patient holds or presses a record control for **one answer**. There is no ambient listening. A visible indicator shows when the microphone is on. | [64][67] | M (design) | ✗ |
| D3 | The transcript is shown back (and read aloud where possible), and the patient confirms or corrects it. **Only the confirmed text becomes the original answer.** The answer stores `input_mode = voice` and whether the patient edited the transcript. | [64][67][71] | M | ✗ |
| D4 | Numbers, medicine names and allergy answers given by voice are flagged "from voice — check" in clinician review. | [71][68] | L–M | ✗ |
| D5 | Audio is deleted **once the transcript is confirmed, or within 24 h at most** if the session is abandoned. The exception is when the Facility enables audio retention. That needs a stated purpose (e.g. checking transcription accuracy), a maximum period, and its own consent line (A4). Deletion is audited, without the audio content. | [6][64][70] | M | ✗ |
| D6 | No voiceprints, speaker identification or voice biometrics are created, and the notice says so. This keeps MediDesk clear of the SPDI "biometrics" definition. | [12] | M | ✗ |
| D7 | Audio is never written to browser storage or logs and is uploaded over TLS. If stored at all (see D5), it is encrypted and kept outside the database row. STT providers are processors under contract (A1, B6), with an India-region preference. | [5][53] | M | ✗ |
| D8 | Safety rules run on the **confirmed** transcript only, exactly as for typed answers. Voice never bypasses critical-answer confirmation. | CLAUDE.md safety rules; [20] | — | ✗ |

### E. Care-team chat

| # | Rule | Source | Conf. | Existing? |
| --- | --- | --- | --- | --- |
| E1 | Chat is **staff-only**, inside MediDesk, and scoped to one encounter and one Facility. There is no patient-facing chat, because patient messaging that gives clinical advice is telemedicine. | [49][78] | H | ✗ |
| E2 | Chat messages are part of the visit record. They are immutable once sent: an edit creates a new version, and a deletion becomes a "retracted" marker, not erasure. They are kept for the encounter's retention period, and sending, reading and exporting are audited. | [76][77][80][49] | M | ✗ |
| E3 | A clinician can "copy into report" a message. It becomes a clinician-origin statement attributed to its sender and time. The approved report, not the chat, is the clinical document. | [76] | M | ✗ |
| E4 | Chat never triggers or replaces safety alerts. Alerts remain deterministic rules plus manual alerts. | CLAUDE.md; [20] | — | ✗ |
| E5 | There are no file or image uploads at first. Message text does not repeat patient identifiers; the encounter header gives the context. Notifications show no patient data on lock screens or kiosks. | [76][75] | M | ✗ |
| E6 | The product states a policy that staff use this chat **instead of WhatsApp** for patient matters. Exports from chat are audited. | [73][74][76] | L–M | ✗ |

### F. Clinician approval, MFA and records

| # | Rule | Source | Conf. | Existing? |
| --- | --- | --- | --- | --- |
| F1 | Approval requires: the approver permission; the current version; recent re-authentication **with MFA** (TOTP or similar); and explicit confirmation of identity. There is never bulk approval. | [50][45] | M | ◐ (MFA ✗) |
| F2 | Each approved version stores the approver ID, HPR ID (when available), an NTP-synced time, the authentication method, and a **SHA-256 hash** of both the canonical content and the PDF. The hash appears in the audit export so it can support a BSA s.63 certificate. | [51][45][53] | M | ◐ (hash ✗) |
| F3 | Approved versions are immutable. Corrections create new linked versions, and original answers are never overwritten. | [45][40] | H | ✓ |
| F4 | The architecture keeps a hook for Aadhaar eSign or a DSC on the approved PDF, for when counsel or the hospital requires it. Until then the PDF says "Approved electronically by <name> via authenticated system login", not "digitally signed". | [50] | M | ✗ |
| F5 | Retention is a Facility setting with a **minimum of 3 years** from the visit. This uses the IMC 2002 indoor-record minimum as the floor for OPD; the default follows hospital policy. Erasure is blocked before the period ends. After it, erasure follows DPDP s.8(7), and processors erase too. | [40][6] | M | ✗ |
| F6 | A patient copy of the approved record can be produced within **72 hours** (IMC): staff export, with an audit entry. | [40] | M–H | ◐ (PDF ✓) |

### G. Medical-device boundary

| # | Rule | Source | Conf. | Existing? |
| --- | --- | --- | --- | --- |
| G1 | A written intended-use statement says MediDesk captures, organises, stores and communicates patient-reported information for clinician review. It does **not** diagnose, screen, triage, prioritise or recommend treatment. Marketing, the UI and the documentation must match it. | [20][21] | M | ◐ |
| G2 | Safety rules are authored and approved by **the Facility's clinicians**. The UI wording is "Patient answered X to question Y — staff to check now", with no risk score, triage colour, condition name or priority ranking. Vendor sample rules stay labelled "Placeholder — not clinically validated" and appear only in Demo Mode. | [20][19] | M–L | ◐ |
| G3 | The patient-facing alert instruction never states or implies a condition, an urgency level, or that the patient is safe. | [20] | M | ✓ |
| G4 | No feature that scores, ranks or reorders the queue by clinical urgency is added without a fresh CDSCO assessment. | [19][20] | M | ✓ (none exists) |
| G5 | Before the pilot, a regulatory opinion or a CDSCO class determination (via MD Online) is on file, covering the safety-alert feature specifically. | [19] | M | ✗ |

### H. ABDM readiness (later; no integration now)

| # | Rule | Source | Conf. | Existing? |
| --- | --- | --- | --- | --- |
| H1 | A future migration adds optional fields: patient `abha_number` and `abha_address`, facility `hfr_id`, user `hpr_id`. All are nullable and never required for intake. | [26][27] | M | ✗ |
| H2 | Each encounter can become a future ABDM "care context". Approved report versions can be mapped to an NRCeS FHIR R4 document (OPConsultRecord or a generic health document). | [32] | M | ✗ |
| H3 | If the hospital uses Scan & Share, MediDesk accepts the HMIS-issued token and demographic profile instead of registering the patient again. Token validity (about 30 min) is configurable. | [27][26] | M | ✗ |
| H4 | MediDesk does not act as an HIP or HIU itself until it has passed ABDM sandbox exit (functional test plus a WASA by a CERT-In-empanelled auditor). | [26][30] | M | ✓ (none) |

---

## Approvals checklist before pilot

Owners are in brackets. None of these items has been done yet.

1. **Legal opinion** (Indian health and data-protection counsel) on:
   - the fiduciary/processor split;
   - SPDI compliance until 13 May 2027, then DPDP;
   - cross-border use of the LLM and STT services;
   - the reach of the Fourth Schedule for children;
   - whether password + MFA approval is sufficient authentication for a record.
2. **CDSCO position** (regulatory counsel; optionally a CDSCO class determination) on the safety-alert feature and the LLM draft, under the July 2026 MDSW guidance [19][20].
3. **Hospital approvals:**
   - medical superintendent and medical-records committee: retention period, and whether chat and audio count as records;
   - clinical governance: questionnaire, safety rules, patient instructions and translations;
   - IT security: VAPT/WASA, NTP, log location, and a backup restore drill.
4. **Ethics committee** decision on whether the pilot is research. If it is, written informed consent and a validation protocol are needed under ICMR [56][57].
5. **Contracts and DPAs**, hospital ↔ vendor and vendor ↔ hosting, LLM and STT providers. Required terms: zero retention, no training, data region, breach notice ≤ 2 h, erasure.
6. **Privacy notice and consent text** approved in English, Hindi and the regional language, with separate voice, audio-retention and AI lines.
7. **Incident runbook** tested in a tabletop exercise: CERT-In within 6 h, the Board within 72 h, and patient notice. A CERT-In point of contact is named.
8. **MFA live** for approving clinicians and admins, with approval hashing implemented.
9. **Voice accuracy check** in Hindi and the regional language, using synthetic scripts that include medicine names and numbers. The clinical lead sets the go/no-go threshold.
10. **Staff training and policy:** the in-app chat replaces WhatsApp for patient matters.
11. **ABDM decision:** is the pilot hospital an NMC medical college, or a Scan & Share user? If so, plan how MediDesk coexists with its HMIS.

---

## Open questions for a lawyer / the hospital

1. Has MeitY notified the DPDP timeline compression to 12 months? If so, do the core duties apply from 13 Nov 2026 [3]?
2. Does the Fourth Schedule children's exemption cover processing by a **vendor-processor** on the hospital's behalf, including AI drafting for the clinician [7]?
3. Is redacted free text sent to an LLM still personal data in the hospital's hands? What contract terms satisfy s.8(2) for a foreign LLM provider [6]?
4. Until the SPDI Rules lapse, is a voice recording used only for transcription "biometric" data under them [12]?
5. Is an MFA-authenticated, hashed and audited approval sufficient for an OPD intake record? Which documents, if any, legally need Aadhaar eSign or a DSC [50]?
6. What OPD and medico-legal retention period does the hospital, and its state law, require? Are staff chat and audio part of the medical record under hospital policy [40][42]?
7. Do CDSCO's "alert" and "triage" examples cover deterministic, clinician-authored red-flag notifications to staff? If they do, is the class A or B [20]?
8. On CERT-In: must a copy of the logs stay in India? Who files the 6-hour report when the vendor hosts and the hospital is the fiduciary [53][54]?
9. Is the hospital an NMC-regulated medical college, or subject to a state ABDM directive? Odisha's reported Aug 2026 deadline is **unverified** [33].
10. Does NABH DHS 2nd edition (when final), or the 6th-edition hospital standards, set EMR rules on authentication, abbreviations or retention that MediDesk must meet [47][48]?
11. Is any version of the NHA Health Data Management Policy binding on a vendor that is not part of ABDM [38]?

## Not verified in this run

- the official DPDP Rules Gazette text (G.S.R. 846(E)) and the start date of s.44(2);
- the exact wording of the CDSCO MDSW guidance: its exclusions, its alert and triage examples, and the hosting statement;
- the CERT-In Annexure I incident list and the log-location wording;
- what ICMR 2023 says about consent for AI in clinical care, as opposed to research;
- what the EHR Standards 2016 say about ownership, retention and digital signatures;
- the text of the NABH chapters on medical records;
- any national OPD or medico-legal retention period;
- that DPDP has no "sensitive data" category (believed true, but not fetched);
- the status of DHIS after Mar 2026;
- Bhashini's API data terms;
- the accuracy of Indian clinical speech recognition.

---

## Source appendix

All sources accessed 2026-11-18.

| [n] | Supports | Publisher | Pub date | Conf. |
| --- | --- | --- | --- | --- |
| 1 | DPDP Rules commencement, notice, security, breach, retention, children, SDF, cross-border, penalties | [AZB & Partners](https://www.azbpartners.com/bank/update-indias-digital-personal-data-protection-framework-comes-into-effect/) | 2025-11-19 | high |
| 2 | DPDP in-force status; Removal of Difficulties Order 2026 | [S.S. Rana & Co.](https://ssrana.in/articles/dpdp-removal-of-difficulties-order-2026-what-has-been-changed-for-childrens-data-and-sdf-audits/) | 2026-10-12 | medium |
| 3 | Proposed 12-month compression; SDF cross-border plans | [S.S. Rana & Co.](https://ssrana.in/articles/meity-plans-to-cut-short-dpdp-compliance-timeline-and-notify-cross-border-restrictions-for-sdfs/) | 2026-02-13 | medium |
| 4 | Removal of Difficulties Order (date conflict noted) | [India Briefing (Dezan Shira)](https://www.india-briefing.com/news/dpdp-removal-of-difficulties-order-2026-consent-data-audit-47274.html/) | 2026-10-07 | medium |
| 5 | DPDP Rule 6 security safeguards, 1-year logs | [dpdpa.com (unofficial text)](https://dpdpa.com/dpdparules/rule6.html) | 2025-11 | high |
| 6 | DPDP s.2 definitions; s.8 fiduciary duties, processor contract, erasure | [dpdpa.com (unofficial text)](https://www.dpdpa.com/dpdpa2023/chapter-2/section8.html) | 2023 | high |
| 7 | Fourth Schedule healthcare exemption for children | [dpdpa.com (unofficial text)](https://www.dpdpa.com/schedule/schedule4.html) | 2025-11 | high |
| 8 | s.7 legitimate uses (medical emergency) | [dpdpa.com (unofficial text)](https://www.dpdpa.com/dpdpa2023/chapter-2/section7.html) | 2023 | high |
| 9 | s.5(3) notice in English or Eighth Schedule languages | [dpdpa.com (unofficial text)](https://dpdpa.com/dpdpa2023/chapter-2/section5.html) | 2023 | high |
| 10 | Breach timelines; CERT-In and DPDP run in parallel | [King Stubb & Kasiva](https://ksandk.com/md/data-protection-and-data-privacy/dpdp-data-breach-notification-timeline/) | 2026-09-02 | medium-high |
| 11 | Omission of IT Act s.43A; SPDI Rules status | [Sansa Legal](https://www.sansalegal.com/post/how-to-prepare-for-the-omission-of-section-43a-of-the-information-technology-act) | n.d. | medium |
| 12 | SPDI "biometrics" includes voice patterns | [AZB & Partners](https://www.azbpartners.com/bank/biometric-data-regulation-in-india-legal-landscape-and-risks/) | 2025-08-12 | medium |
| 13 | Commentary on retention under Rule 8(3) | [NALSAR Tech Law Forum](https://techlawforum.nalsar.ac.in/privacy-with-a-footnote-data-retention-under-the-dpdp-framework/) | n.d. | low |
| 15 | S.O. 648(E): software as a medical device | [Trilegal](https://trilegal.com/knowledge-repository/medical-devices-including-software-used-for-disease-prevention-to-be-regulated-as-drugs/) | 2020-04-20 | high |
| 16 | Licensing timeline for Class A/B and C/D | [Nishith Desai Associates](https://nishithdesai.com/research-and-articles/hotline/pharma-healthcare-update/regulatory-yearly-wrap-2022-medical-devices-in-india-8501) | 2022/23 | medium-high |
| 17 | CDSCO draft MDSW guidance, Oct 2025 | [Nishith Desai Associates](https://www.nishithdesai.com/default.aspx?id=15465) | 2025-10-31 | high |
| 18 | CDSCO draft MDSW guidance, Oct 2025 | [Business Standard](https://www.business-standard.com/industry/news/cdsco-draft-guidelines-medical-device-software-regulation-ai-ml-125102200764_1.html) | 2025-10-22 | high |
| 19 | Final MDSW guidance, Jul 2026; classification matrix; lifecycle, SBOM, hosting; class determination | [Asia Actual](https://asiaactual.com/blog/india-medical-device-software-guidance/) | 2026-08-06 | high |
| 20 | HIS/EMR exclusion; in-scope functions; triage and alert; intended use | [LexOrbis via Conventus Law](https://conventuslaw.com/?p=137843) | 2026-08-14 | medium-high |
| 21 | Guidance is non-binding; disclaimers do not override function | [MedDeviceGuide](https://meddeviceguide.com/blog/india-cdsco-medical-device-software-mdsw-guidance-2026-guide) | 2026-08-30 | medium |
| 22 | Draft guidance creates no new legal obligations | [Cyril Amarchand Mangaldas blog](https://corporate.cyrilamarchandblogs.com/2026/01/medical-device-as-software-has-cdsco-guidance-changed-the-rules/) | 2026-01-29 | medium |
| 23 | CDSCO guidance PDF (primary; not readable as text) | [CDSCO](https://cdsco.gov.in/opencms/export/sites/CDSCO_WEB/Pdf-documents/Guidance-document-on-Medical-Device-Software-under-MDR-2017.pdf) | 2026-07 | medium |
| 24 | FDA CDS guidance revision, Jan 2026 | [Covington](https://www.cov.com/en/news-and-insights/insights/2026/01/5-key-takeaways-from-fdas-revised-clinical-decision-support-cds-software-guidance) | 2026-01-08 | high |
| 25 | MDCG 2019-11 rev.1 | [Emergo by UL](https://www.emergobyul.com/news/european-revision-primary-software-guidance-mdcg-2019-11-revision-1-small-changes-meaningful) | 2025-06-20 | medium |
| 26 | ABHA creation; Scan & Share flow; sandbox exit | [NHA / ABDM FAQ](https://abdm.gov.in/faq/1000) | current | medium |
| 27 | Scan & Share onboarding: HFR/HPR, token rules | [NHA onboarding manual](https://abdm.gov.in/strapicms/uploads/ABDM_Scan_and_Share_Onboarding_Manual_18_01_2023_1_0600fe7747.pdf) | 2023-01-18 | medium |
| 28 | 23.21 crore Scan & Share tokens; waiting-time study | [PIB backgrounder](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2026/jul/doc202676912801.pdf) | 2026-07-06 | medium |
| 29 | Scan & Share description | [PIB](https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=1911656) | 2023-03 | medium |
| 30 | M1/M2/M3 milestones; WASA | [NHA sandbox M3 document](https://sandboxcms.abdm.gov.in/uploads/M3_Dcoument_03_03_2025_faf0c9aecb.pdf) | 2025-03-03 | medium |
| 31 | Certification levels contested; PM-JAY deadline claims | [ABDM developer forum](https://devforum.abdm.gov.in/t/what-are-any-certification-levels/2850) | n.d. | low |
| 32 | NRCeS FHIR R4 implementation guide for ABDM | [NRCeS (C-DAC)](https://nrces.in/ndhm/fhir/r4/toc.html) | 2025 | medium |
| 33 | NMC memo: ABDM HMIS mandatory for medical colleges | [Omnicuris](https://www.omnicuris.com/medshots/editorial_picks/nmc-hmis-compliance-abdm-integration-steps_17-Jul-26_22-01) | 2026-07-17 | medium |
| 34 | IRDAI HCX/NHCX adoption circular | [IRDAI](https://irdai.gov.in/documents/37343/365525/Circular+on+Testing+and+adoption+of+Health+Claims+Exchange+(HCX)+Specifications+and+e-claim+standards.pdf) | 2023-06 | medium |
| 35 | NHCX status, 2024 | [PIB](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2037634) | 2024-07 | medium |
| 36 | Missed June 2026 NHCX deadline | [PIB](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2296281) | 2026-08 | low-medium |
| 37 | DHIS Corrigendum 6 extension | [NHA](https://abdm.gov.in/strapicms/uploads/20_Nov_2025_vf_DHIS_Corrigendum_6_dba5b58a53.pdf) | 2025-11-20 | medium |
| 38 | Health Data Management Policy, draft v2 | [MediaNama](https://www.medianama.com/2022/06/223-new-health-data-management-policy/) | 2022-06 | medium |
| 39 | NMC 2023 conduct regulations in abeyance | [Medical Dialogues](https://medicaldialogues.in/health-news/nmc/breaking-news-nmc-puts-its-controversial-registered-medical-practitioner-professional-conduct-regulations-2023-put-on-hold-116314) | 2023-08-24 | high |
| 40 | IMC 2002 cl.1.3: 3-year records, 72-hour copies; still operative | [LawBhoomi](https://lawbhoomi.com/maintenance-of-medical-records-by-hospitals-in-india/) | 2026-10-23 | medium-high |
| 41 | NMC 2026 draft licensing amendment | [TeamLease RegTech](https://teamleaseregtech.com/updates/article/58849/draft-registration-of-medical-practitioners-and-licence-to-practice-medicine-amendment-regulations-2026/) | 2026-08 | medium |
| 42 | CE Rules 2012, Rule 9(iv): EMR/EHR | [LatestLaws (bare text)](https://www.latestlaws.com/mobile/app/bare-acts/65367) | 2012-05-23 | high |
| 43 | CEA adoption by states | [MoHFW CEA portal](https://clinicalestablishments.mohfw.gov.in/) | n.d. | medium |
| 44 | EHR Standards 2016 notified | [Medical Dialogues](https://medicaldialogues.in/health-ministry-notifies-electronic-health-records-standards-2016) | 2017-01-04 | high |
| 45 | EHR Standards: ISO 27789, ISO 17090, SHA-256, TLS | [MoHFW (eSanjeevani copy)](https://esanjeevani.mohfw.gov.in/assets/guidelines/ehr_guidlines.pdf) | 2016-12 | medium |
| 46 | EHR Standards non-binding; custodian model | [Nishith Desai Associates](https://www.nishithdesai.com/Content/document/pdf/Articles/200228_A_National_Digital_Health_Blueprint.pdf) | 2020-02-28 | low-medium |
| 47 | NABH Digital Health Standards and drafts | [NABH](https://portal.nabh.co/Announcement/Draft%20NABH%20DHS%202nd%20Edition.pdf) | 2025 | medium |
| 48 | NABH 6th edition hospital standards | [Digital Health News](https://www.digitalhealthnews.com/nabh-introduces-6th-edition-of-accreditation-standards-for-hospitals-with-emphasis-on-digital-health-technology) | n.d. | medium |
| 49 | Telemedicine Practice Guidelines 2020: scope and records | [Khaitan & Co](https://khaitanco.com/thought-leaderships/Telemedicine-Practice-Guidelines) | 2020-03-31 | high |
| 50 | IT Act s.3A, Second Schedule, s.5: e-signatures | [Shardul Amarchand Mangaldas](https://www.amsshardul.com/insight/modernizing-e-signature-laws-in-india/) | 2024-04-24 | high |
| 51 | BSA 2023 s.63 certificate and hash | [JSA Law](https://www.jsalaw.com/wp-content/uploads/2026/06/JSA-Prism-Dispute-Resolution-June-2026-Electronic-Evidence.Final_.pdf) | 2026-06 | medium-high |
| 52 | CERT-In Directions listing | [CERT-In](https://www.cert-in.org.in/Directions70B.jsp) | 2022 | high |
| 53 | CERT-In: 6 h reporting, 180-day logs, NTP, point of contact, scope | [AZB & Partners](https://www.azbpartners.com/bank/cert-in-directions/) | 2022-07-29 | high |
| 54 | CERT-In FAQs (reading that allows logs abroad) | [Khaitan & Co](https://www.khaitanco.com/thought-leaderships/Decoding-the-new-CERT-In-Directions:-Government-releases-the-much-awaited-FAQs) | 2022-05-20 | high |
| 55 | CERT-In audit policy guidelines 2025 | [Mondaq](https://www.mondaq.com/india/new-technology/1665256/what-do-cert-ins-cyber-security-audit-policy-guidelines-2025-mean-for-your-business) | 2025 | low-medium |
| 56 | ICMR AI ethics guidelines 2023 | [ICMR](https://www.icmr.gov.in/ethical-guidelines-for-application-of-artificial-intelligence-in-biomedical-research-and-healthcare) | 2023-03 | high |
| 57 | ICMR's 10 principles; oversight, accountability, validation | [King Stubb & Kasiva](https://ksandk.com/newsletter/icmr-releases-ethical-guidelines-for-ai-in-healthcare-and-biomedical-research/) | 2023-11-30 | high |
| 58 | ICMR consent and ethics-committee summary | [Nasscom Community](https://community.nasscom.in/communities/healthtech-and-life-sciences/icmrs-ethical-principles-ai-healthcare) | n.d. | medium |
| 59 | India AI Governance Guidelines, Nov 2025 | [AZB & Partners](https://www.azbpartners.com/?p=87771) | 2025-11-11 | high |
| 60 | India AI Governance Guidelines release date | [S.S. Rana & Co.](https://ssrana.in/articles/meity-unveils-india-ai-governance-guidelines/) | 2025-11-06 | high |
| 61 | IT Rules 2026 amendment on synthetic content | [Bar & Bench](https://www.barandbench.com/amp/story/news/law-policy/centre-amends-it-rules-to-regulate-ai-generated-content-takedown-timelines-reduced) | 2026-02-10 | high |
| 62 | WHO guidance on large multimodal models | [WHO](https://www.who.int/news/item/18-01-2024-who-releases-ai-ethics-and-governance-guidance-for-large-multi-modal-models) | 2024-01-18 | high |
| 63 | NHA security policy and HDM policy references | [ABDM document](https://abdm.gov.in:8081/uploads/ABDM_v3_b69454eed2.pdf) | n.d. | low-medium |
| 64 | NHS England ambient-scribe IG guidance: notice, objection, deletion, verification, DPIA | [NHS England (mirror)](https://nhsd-proxy.openprescribing.net/data-and-information/information-governance/guidance/using-ai-enabled-ambient-scribing-products-in-health-and-care-settings/guidance-for-ig-professionals) | 2026-06-04 | medium-high |
| 65 | NHS ambient-scribe guidance versions | [HTN](https://htn.co.uk/2026/03/30/ambient-scribe-technology-guidance-for-healthcare-and-information-governance-professionals-launches/) | 2026-03-30 | medium |
| 66 | MHRA: device status of ambient voice technology | [GOV.UK / MHRA](https://www.gov.uk/government/news/mhra-clarifies-regulatory-status-of-ambient-voice-technologies-used-in-the-nhs) | 2026-07-29 | medium |
| 67 | Ahpra: AI scribe consent and accuracy | [Ahpra](https://www.ahpra.gov.au/Resources/Artificial-Intelligence-in-healthcare.aspx) | 2024-08-22 | high |
| 68 | RACGP: AI scribe responsibility and errors | [RACGP](https://www.racgp.org.au/gp-news/media-releases/2024-media-releases/august-2024/ai-scribes-have-benefits-for-gp-care-but-must-be-u) | 2024-08-13 | medium |
| 69 | Consent needed even if audio is deleted | [MJA InSight+](https://insightplus.mja.com.au/2026/30/ai-in-health-care-what-australian-gps-should-know-before-they-adopt) | 2026-08-03 | medium |
| 70 | Vendor audio retention practices | [Iatrox blog](https://www.iatrox.com/blog/delete-everything-or-keep-an-audit-trail-healthcare-ais-retention-dilemma) | n.d. | low |
| 71 | Hindi speech-recognition error rates; clinical term errors | [Eka Care (vendor)](https://www.eka.care/services/beyond-traditional-wer-the-critical-need-for-semantic-wer-in-asr-for-indian-healthcare) | n.d. | low |
| 72 | Bhashini Bhashadaan terms | [Bhashini / MeitY](https://bhashini.gov.in/bhashadaan/en/terms-and-conditions) | 2021-04-01 | low-medium |
| 73 | Survey: record sharing via apps without consent | [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC5473802) | ~2017 | low-medium |
| 74 | WhatsApp sharing by Indian doctors | [Indian Journal of Medical Ethics](https://ijme.in/articles/whatsapp-doc/) | 2017-01-01 | medium |
| 75 | NMC social-media guidance on patient images | [Medical Dialogues](https://medicaldialogues.in/health-news/nmc/how-to-behave-on-social-media-nmc-releases-11-commandments-for-doctors-115773) | 2023 | medium |
| 76 | Instant messages are not the record; transcribe and attribute | [Medical Protection Society](https://medicalprotection.org/uk/articles/group-instant-messaging-in-an-acute-care-setting) | 2018-11-16 | high |
| 77 | NHS England records management and instant messaging | [NHS England](https://www.england.nhs.uk/ig/records-management/) | n.d. | medium |
| 78 | Telemedicine guidelines cover chat; RMP keeps logs | [PSA Legal](https://psalegal.com/telemedicine-guidelines-2020-faq/) | 2020 | medium |
| 79 | NHS instant-messaging guidance, 2018 | [Computer Weekly](https://www.computerweekly.com/news/252452350/NHS-issues-guidance-for-instant-messaging-use-in-acute-settings) | 2018-11 | medium |
| 80 | Scottish code lists instant messages as records | [Scottish Government](https://gov.scot/publications/records-management-code-practice-health-social-care/pages/2) | n.d. | medium |

(Reference 14 is not used.)

---

## Staleness map

Re-check dates were computed with `recon_kit.py staleness`. The windows used were: regulatory status 3 months; regulatory text 6 months; comparators 12 months; adoption 18 months; AI and speech-recognition claims 6 months.

| Claim | Re-check by | Stale now? |
| --- | --- | --- |
| CERT-In Directions 2022 (6 h, 180 days, NTP): check for newer CERT-In rules | 2023-01-29 | **yes** |
| DHIS extension end date | 2026-02-20 | **yes** |
| NABH DHS 2nd edition (draft): final status | 2026-03-01 | **yes** |
| DPDP cross-border restrictions: none notified | 2026-05-13 | **yes** |
| SDF designations: none | 2026-05-13 | **yes** |
| Hindi speech-recognition accuracy | 2026-07-01 | **yes** |
| DPDP commencement (13 May 2027) and possible compression | 2027-01-12 | no |
| CDSCO MDSW guidance (exclusion; alert and triage scope) | 2027-02-14 | no |
| NMC memo: ABDM HMIS mandatory for medical colleges | 2027-01-17 | no |
| NMC 2023 regulations in abeyance | 2027-04-23 | no |
| NHS England ambient-scribe guidance | 2027-06-04 | no |
| Scan & Share token figures | 2028-01-06 | no |

The earliest re-check date (CERT-In) has already passed. Six items should be re-checked against primary sources before the legal review: CERT-In, DHIS, NABH, cross-border restrictions, SDF designations and speech-recognition accuracy. Re-check the DPDP commencement by January 2027 at the latest, and immediately if MeitY gazettes the 12-month compression.

