---
type: competitive + user-voice
topic: MediDesk AI — Indian OPD intake competitors, voice and chat-style intake, care-team chat, clinician approval, hosted LLM
decision: Which features and UX decisions to build next (voice answers, chat-style intake, care-team chat, MFA and signed approval, summary format, hosted LLM) and how to position against Indian products
source: native run (bmad-deep-recon, Run mode, 4 parallel researchers + lead spot-checks)
status: complete
created: 2026-11-18
updated: 2026-11-18
validation: normal (load-bearing claims spot-checked; others single-source and flagged)
---

# MediDesk AI — Competitive and user-voice research: Indian OPD intake, voice, chat and clinician approval

All sources accessed 2026-11-18. `[n]` markers resolve to the source appendix. Confidence is per claim: **high** (verified by an independent source, or a primary source read in full), **medium** (one credible source, or a search-result extract), **low** (old, weak publisher, or vendor claim). "Vendor claim" means the company said it and nobody independent confirmed it. Several sites blocked automated reading (PIB, PMC, BMJ Open, YourStory), so many findings rest on search extracts. Their confidence is lowered to match.

---

## 1. Executive summary

**Decision answer.** Build patient-side, pre-consultation intake: scripted questions, voice as an extra way to answer, and a one-page, clinician-approved summary. No Indian competitor we found ships this. Doctor-side ambient scribing is crowded, and as of November 2026 it has government backing. Position MediDesk as the step **before** the consultation, which a scribe used during the consultation does not cover. Do not compete as a scribe.

The three findings that drive this:

1. **Scribes now set the norm for review before approval.**
 - The National Health Authority (NHA) has picked EkaCare to build an ambient voice scribe for public health facilities. It handles 15+ Indian languages (vendor claim). A verified doctor must review and approve each note before it is linked to the patient's ABHA [1][2][78].
 - Augnito (Apollo, Medanta, Max and others), HealthPlix H.A.L.O and TatvaPractice AmbientRx all draft notes during the consultation [5][6][8][16].
 - None of them shows patient self-intake on a kiosk, QR or phone. ABDM Scan & Share covers identity and the queue token only: 6.64 crore tokens at 17,481 facilities by November 2024 [21]. We found no evidence that it collects symptoms or history.
 - The waiting time this step can use is large. Consultations last about 2–13 minutes [28][30][31], but in public tertiary OPDs patients wait 1–4+ hours before seeing the doctor [30][31].
2. **Speech recognition on real Indian OPD audio is not good enough to trust without confirmation.**
 - On phone recordings from Indian wards and OPDs, Hindi word error rate (WER) ran from 18.5% (Gemini-2.5-pro) to 39% (Sarvam) to 72% (Whisper-large-v3).
 - Patients were transcribed worse than clinicians, and women and less-educated speakers worse still [58].
 - So every voice answer must be shown back to the patient and confirmed.
3. **Clinicians sign errors that look plausible.**
 - Ontario's Auditor General found that 12 of 20 government-approved scribes recorded the wrong drug. They recommended making clinicians confirm in software that they reviewed the note [45][46].
 - Real-world notes showed 18% omissions and 11.5% hallucinations [47] (single secondary source).
 - MediDesk's existing design already answers this: answers traceable to their source, verbatim medicine quotes, and missing items shown. Make that the core of the positioning.

**Biggest caveat.** We found no direct evidence on whether to use push-to-talk or continuous listening, on chief-complaint-first summaries, or on how Indian elderly and low-literacy patients use kiosks. Recommendations on these points are reasoned from neighbouring evidence and labelled as such. A supervised pilot must measure them.

**Riskiest competitor: EkaCare.** It has NHA backing, open-weight Indic speech recognition, an existing EMR and patient app, and integration hooks into hospital systems (HMIS) [1][3]. It could add patient pre-visit intake quickly.

---

## 2. Competitor comparison

Key: ✓ = shown in a source; ✗ = looked for, no evidence found; ? = unclear. All feature claims are vendor claims unless stated otherwise.

| Product | Target user | Patient self-intake (kiosk/QR/phone) | Languages | Voice | Chat | AI drafting | Clinician sign-off | Deployment | ABDM | Pricing (public?) |
|---|---|---|---|---|---|---|---|---|---|---|
| **EkaCare – EkaScribe / NHA Voice Scribe** [1][2][3][4] | Private doctors; now public facilities via NHA | ✗ (doctor-side) | 15+ Indian languages, code-mixed (vendor) | ✓ ambient | ✗ | ✓ structured FHIR note | ✓ doctor verified via the national health professionals registry (HPR) reviews, edits and approves before ABHA linkage | Cloud; NHA instance on NHA's AWS ("air-gapped"); APIs for hospital systems (HMIS) via "MedScribe Alliance" | ✓ | Reportedly USD 20–25/month (low) |
| **Augnito – Spectra / Omni** [5][6][7] | Hospitals (Apollo, Medanta, Max, Fortis, Narayana), GCC | ✗ | "37+ languages" (vendor); no Hindi accuracy data found | ✓ dictation + ambient | ✗ | ✓ | ? (not described) | Cloud; no on-prem evidence | ✗ found | Quote only |
| **HealthPlix – H.A.L.O** [8][9][10] | Solo and clinic doctors (14,000+, vendor) | ✗ | ? (case study names accent and code-switching problems) | ✓ conversation to prescription | ✗ | ✓ | ? | Cloud EMR, offline EMR option | ? | Not public |
| **TatvaPractice (TatvaCare)** [16][17] | Clinics, hospitals | Partial: "pre-visit history conversation" in marketing only (low) | Hindi, English, regional (VoiceRx) | ✓ dictation (offline) + ambient | ? | ✓ SOAP note + prescription | ✓ "never auto-publishes" | Cloud | ✓ "ABDM Certified" | Free trial; prices not public |
| **Practo (Ray/Insta)** [11] | Clinics, marketplace | ✗ | ? | ✗ scribe found | AI calls/chats for bookings | ✗ found | — | Cloud | ? | Not checked |
| **DocOn** [12] | Indian doctors (EMR/prescriptions) | ✗ | ? | ✗ | ✗ | ✗ found | — | Cloud app | ? | Not found |
| **MediBuddy** [13] | Corporates, telemedicine | ✗ | — | ✗ | — | Claims-fraud AI only | — | Cloud | — | — |
| **Apollo (CIE, staff AI)** [14][15] | Apollo's own clinicians | ✗ | — | ✓ transcription (planned or experimental; uses Augnito) | — | Discharge summaries (aim) | ? | Internal | — | CIE free to doctors (2023) |
| **ABDM Scan & Share** [21][22][23] | Public and private hospitals | ✓ QR registration and queue token only | App languages | ✗ | ✗ | ✗ | — | National (NHA) | Core | Free |
| **DocBot pre-OPD kiosk** [18] | Hospitals | ✓ screening kiosk (brochure unreadable) | ? | ? | ? | ? | ? | Hardware kiosk | ? | ~₹6.79 lakh one-time (low) |
| **QualityKiosk digital OPD** [19] | Hospitals | ✓ check-in kiosks, tracking | ? | ✗ | ✗ | ✗ | — | ? | ? | Not public |
| **Ayu (research)** [20] | Frontline workers in primary care | Staff-assisted history taking | ? | ? | ? | ✓ | Teleconsult doctor | Research | — | — |
| **Microsoft Dragon Copilot** [24] | US and other enterprises | ✗ | Radiology edition US English only; no official India launch found | ✓ | — | ✓ | ✓ | Cloud | ✗ | Not public |
| **Heidi Health** [25] | Global clinicians | ✗ | "110 languages" (vendor) | ✓ | — | ✓ | ✓ | Cloud; no India launch found | ✗ | Freemium (not checked) |
| **Abridge / Suki / Nabla** [26][27] | US and EU clinicians | ✗ | 14–80 claimed (unverified) | ✓ | — | ✓ | ✓ | Cloud; no India presence found | ✗ | Third-party estimates only: Abridge ~USD 2.5–7.2k/clinician/year; Suki ~USD 299–399/month; Nabla Pro ~USD 119/month (low) |
| **MediDesk AI (for comparison)** | Hospital OPDs | ✓ kiosk, QR phone, staff-assisted | Hindi + English (+1 regional planned) | Planned | Planned (scripted) | ✓ mock, with traceability | ✓ approval with confirmed identity and recent re-authentication | **On-premise** | ✗ (not yet) | — |

**What the table shows.**
- No product we found combines four things: patient-side scripted multilingual intake, an AI draft linked to the patient's answers, deterministic safety alerts, and on-premise deployment.
- The closest overlaps are weakly evidenced:
- TatvaPractice's "pre-visit history" (one marketing snippet) [17]
- DocBot's pre-OPD screening kiosk (brochure unreadable) [18]
- Ayu, which is staff-assisted and a research project [20]
- We found no on-premise option from any Indian scribe vendor. The NHA scribe runs on NHA's own AWS environment, not on hospital premises [1][2].

---

## 3. Products in India (topic 1)

**EkaCare.**
- **NHA scribe (high).** On 11 November 2026 the NHA selected EkaCare through an expression-of-interest process for an ambient AI voice scribe in public health facilities [1][2][78].
- It turns consultations into structured notes covering complaints, history, medications, vitals, diagnosis and plan. Output is in FHIR format and uses specialty templates.
- A doctor verified through the national health professionals registry (HPR) reviews, edits and approves each note before it is saved and linked to the patient's ABHA (high).
- It runs on Parrotlet-A 2.5 Pro, an open-weight speech model, plus the open-source "Lipi" agent framework. It is benchmarked on Indian English, Hindi, Marathi, Kannada and Telugu (vendor claim, medium).
- It is hosted in NHA's "air-gapped" environment on AWS. Hospitals can embed it in their systems through APIs on the "MedScribe Alliance" standard [1].
- No rollout timeline, facility count or price was published.
- **EkaScribe itself:**
- Used by 1,000+ private doctors per one article and 3,000+ per another, so the figures conflict (medium) [1][3].
- Reported price is about USD 20–25 per month (low) [4].

**Augnito.**
- Spectra is a dictation product: "99% accuracy, 55+ specialties" (vendor) [5].
- Omni is the ambient scribe, claimed to support 37+ languages [5].
- The CEO claims 35,000+ doctors in 500+ Indian hospitals. Apollo reportedly saves 44 hours per physician per month (vendor claim; hospital counts conflict across 2023–2026) [6].
- Pricing is quote-only [7].
- We found no Hindi accuracy figures, no ABDM integration and no on-premise option.

**HealthPlix.**
- H.A.L.O turns conversations into prescriptions. Vendor claims: trained on 100M+ consultations, 14,000+ doctors [8][9].
- Its own case study with Sarvam names the problems: accent errors, "mangled" Indian brand drug names, and code-switching. It says: "When transcripts are unreliable, doctors correct and rewrite, which defeats the purpose." (vendor-published, medium) [10].

**TatvaPractice (found during this research).**
- An "ABDM Certified" cloud EMR [16]:
- VoiceRx: dictation in Hindi, English and regional languages, working offline.
- AmbientRx: drafts a SOAP note and prescription; the doctor approves, and it "never auto-publishes".
- Vendor claims 50,000+ doctors.
- A pre-visit history feature appears only in a marketing snippet (low) [17]. **This is the competitor to watch on patient-side intake.**

**Practo, DocOn, MediBuddy, Apollo.**
- Practo: an "AI brain" strategy and 20,000+ AI calls and chats per day, but no scribe or patient intake found [11].
- DocOn: EMR and prescriptions only [12].
- MediBuddy: AI work is claims-fraud detection and wellness [13].
- Apollo:
- Its Clinical Intelligence Engine is decision support (2023) [15].
- In March 2025 Apollo said it plans AI for transcription and discharge summaries, aiming to free 2–3 hours per clinician per day. That is a goal, not a result [14].

**Kiosks and queues.**
- DocBot sells a pre-OPD screening kiosk for about ₹6.79 lakh one-time (low; snippet only) [18].
- QualityKiosk claims a 40% cut in OPD waits for one client (vendor) [19].
- Public hospitals use printed token slips, display boards and keypad callers:
- GMCH-32 Chandigarh [34]
- Gurugram Civil Hospital (tender, May 2026) [35]

**ABDM Scan & Share** [21][22][23]:
- How it works: the patient scans the facility's QR code, the ABHA profile goes to the hospital system, a token appears on the counter display, and the patient collects a **paper OPD slip** [23].
- Scale:
- 6.64 crore tokens from 17,481 facilities by November 2024, saving about 3.3 crore person-hours (high) [21].
- 23.21 crore tokens by 18 June 2026 per a PIB backgrounder; the PDF was read only through a search extract (medium) [22].
- Registration rose mainly through assisted onboarding by frontline workers [55]. Volunteers create ABHA at the counter for patients without smartphones [80].

**Global benchmarks.**
- Dragon Copilot: the radiology edition is US English only, and no official India launch was found [24].
- Heidi: claims 110 languages, no India launch [25].
- Abridge, Suki, Nabla: no India presence found; pricing from third-party estimates only (low) [26][27].

---

## 4. What matters in real OPDs (topic 2)

**Time per patient.**
- Consultation lengths:
- Across 67 countries, 18 countries holding about half the world's population had mean primary-care consultations of 5 minutes or less [28]. India's figure was about 2 minutes (trade-press reading of the paper; medium) [29].
- At a North Indian government tertiary hospital (20 OPDs), consultation took 12.8 minutes (low-medium) [30].
- At a Kolkata tertiary hospital the longest consultation was surgery at 6.8 minutes [31].
- Waits:
- At the same North Indian hospital, arrival to consultation took 260 minutes [30].
- At Kolkata, waits were 122 minutes in general medicine [31].
- **Implication:** doctors have minutes to read a summary, while patients have hours to answer questions.

**What doctors want from pre-visit summaries.**
- Direct evidence is thin:
- In one study, all 16 providers found a patient-questionnaire summary useful. They preferred bullets for reviewing it and prose for pasting into notes, and wanted it less than a week old [32].
- A standardised summary format was about half the length of free narrative (302 vs 619 words) [81].
- **Not found:** direct evidence that chief complaint should come first, or on ideal length. That recommendation is our inference from the time data above.

**Who can use kiosks and phones.**
- Internet use (NFHS-5, 2019–21):
- Women 33.3%, men 57.1%.
- Rural women 25%, rural men 49% [36].
- About 44% of Indian internet users have used AI features, including voice search (IAMAI–Kantar 2025) [37].
- About 1 in 5 users use voice commands, and 98% use Indic languages (IAMAI 2024) [38].
- Uptake of pre-visit questionnaires in a US safety-net clinic was 3% vs 10% elsewhere. The barriers were device, internet and caregiver support [33].
- At a Bengaluru hospital, a registration staffer said online slots are "filled by people who can operate smartphones" [56].
- **Not found:** any Indian OPD kiosk study with elderly or low-literacy users.

**Family members answering.**
- In a Punjab hypertension OPD study, 42% of 3,501 participants were caregivers. This reflects how the study recruited, not how often caregivers accompany patients [39].
- 43% of patients with severe mental illness had a proxy consultation in the past year [39b].
- No general OPD rate was found. The staff-assisted and guardian flows are justified, but how often they will be used is unknown.

**WhatsApp.**
- All nurses at a large South Indian hospital were in work WhatsApp groups. They chose it even where it was banned [40].
- 59.2% of 207 mostly Indian medical professionals had not obtained consent before sharing patient records through apps [41].
- An Indian Journal of Medical Ethics letter calls indiscriminate sharing a "very serious breach of confidentiality" [42].
- **Not found:** studies of WhatsApp for OPD token updates.

**Paper.**
- Scan & Share still ends with a paper OPD slip [23].
- NIC e-Hospital runs in roughly 1,000+ hospitals, and OPD registration is the first module installed [44].
- **Not found:** evidence on whether printed summaries are kept in paper case files. The print-first design remains an assumption to test in the pilot.

---

## 5. User voice: AI scribes and digital intake (topic 3)

**Clinicians: errors and review.**
- Error evidence (from the Ontario Auditor General, May 2026, unless noted):
- 12 of 20 approved scribes recorded the wrong drug; 9 of 20 invented treatment steps; 17 of 20 missed mental-health details (high) [45][46].
- Accuracy counted for only about 4% of the procurement score, and products were not required to have a review sign-off [45][46].
- The Auditor General recommended that clinicians confirm review before a note is saved [45][46].
- Real-world use: 356 notes from 31 physicians had 18% omissions, 11.5% hallucinations and 9.3% "accidental inclusions"; 94.7% had no significant error (JMIR Med Inform 2026, via a secondary report; medium) [47].
- A 2026 BMJ Digital Health & AI review found scribes drop the patient's own narrative and signs of hesitation that signal uncertainty, and consent practice is "largely ad hoc" [47].
- AI notes were more thorough but had more hallucinations: 31% vs 20% (medium) [48].
- Time saved is modest:
- UCLA trial: −9.5% time-in-note with Nabla; no significant change with DAX (medium) [49].
- Kaiser: 2.5M+ encounters, with the benefit concentrated in heavy users (medium) [50].
- "Errors that look wrong get caught. Errors that look right get signed." [51]
- NHS England guidance (v3, April 2026): review before output enters the record, a clinical safety officer, and possible medical-device status for tools that summarise (medium) [52].
- **Prevalence:** "review of every AI note is mandatory" is consistent across four independent sources [45][47][49][52] (high).

**India-specific.**
- Code-switching is normal in consultations [53].
- Indian clinicians' AI use is 42–48% (outlets differ). 35% report high trust and 57% moderate trust (Elsevier 2026, medium) [54].
- **Not found:** an independent evaluation of an AI scribe in an Indian OPD, or a clinical measurement of Hinglish error rates.

**Patients.**
- ABHA adoption depended on assisted onboarding [55][80].
- Older patients are crowded out of online slots [56].
- 62% of 154 patients rated a hospital kiosk good to excellent (2013; low) [57].
- **Not found:** Indian patients' preferences between kiosk, phone and staff-assisted intake, or India-specific surveys on AI privacy and trust among patients.

**Speech recognition on clinical audio** (high) [58]:
- Setting: Android phones in busy wards and OPDs of an Indian tertiary hospital; 162 recordings, 117 speakers.

| Model | Hindi WER | English WER | Kannada WER |
|---|---|---|---|
| Gemini-2.5-pro | 18.5% | 14.2% | 35.0% |
| Sarvam | 39.0% | — | — |
| Whisper-large-v3 | 71.7% | — | 98.6% |
| Google STT | 85.6% | — | — |

- Patients had higher WER than clinicians: 56.8% vs 50.5%.
- In Hindi, women were transcribed worse across the Whisper models, and less-educated patients were transcribed worse.
- About 39% of Sarvam's Hindi errors were insertions of words not spoken.
- The abstract confirms gaps by speaker role and gender, and failures on code-mixed speech.
- The same family of models scores 13.6% Hindi WER on the clean Vistaar benchmark [59]. Clinical audio is 3–5× worse.

**App reviews.** Too few reviews to identify themes. Eka Care has a single 1-star Capterra review, and nothing usable was found for Augnito, HealthPlix or Practo.

---

## 6. Voice and conversational UX patterns (topic 4)

**Confirmation.**
- Google's conversation-design guidance: use explicit confirmation "sparingly, only when the cost of misunderstanding the user is high", and before actions that are hard to reverse. Confirmation can be skipped for input that is usually recognised with high confidence (high; legacy platform docs) [61].
- Health answers about medicines, allergies and red-flag symptoms are high-cost by any reading.

**No-input and no-match handling** [60]:
- Common causes: silence, background noise, the user thinking, speaking too quietly, or being unsure how to answer.
- Re-prompt with the question restated.
- Exit after at most 3 consecutive errors.
- Handle errors for each turn separately.

**Low-literacy voice evidence (older, LMIC):**
- Speech interfaces beat touch-tone for task completion, for both literate and low-literate health workers in Pakistan [62].
- Voice surveys showed potential with rural North Indian women (low) [63].

**Push-to-talk vs continuous listening.** **No evidence found** in health intake. The recommendation below is an inference: waiting-hall noise is a top no-input and no-match cause [60], and clinical-audio error rates are high [58].

**Chat-style vs one question per screen:**
- The NHS service manual recommends one question per page as the default (high) [64].
- In a within-subject study, 69.9% preferred a chatbot over a REDCap form. The chatbot scored higher on Net Promoter Score (24 vs 13), usability was not significantly different (69.7 vs 67.7), and **the chatbot took longer**. The sample was highly educated (medium) [65].
- In a family-medicine pilot of conversational history-taking, patients were split [66].
- A 2024 systematic review of history-taking chatbots exists, but its findings were not retrieved [79].
- **No RCT** shows that chat-style intake improves completion or data quality.

**Care-team messaging:**
- In an 880-bed hospital over 2 weeks: about 3.4 interruptions per message sent, and nurses interrupted every 6–7 minutes (medium) [67].
- More secure messaging did not reduce phone calls [68].
- Epic Secure Chat use is linked to EHR time and frequent patient switching [69].
- In India, WhatsApp groups are the real alternative [40][41].

---

## 7. Approval, signing and hosted-LLM constraints

**MFA (NIST SP 800-63B-4, final, July 2025; high)** [70]:
- AAL2 must offer at least one phishing-resistant option.
- OTP, including TOTP, is **not** phishing-resistant.
- Re-authentication and timeouts:

| Level | Overall | Inactivity |
|---|---|---|
| AAL2 | ≤24 h | ≤1 h |
| AAL3 | ≤12 h | ≤15 min |

- Synced passkeys are allowed at AAL2, not AAL3.
- One device may be registered by several users, which suits shared workstations.

**Signing in India:**
- MoHFW EHR Standards 2016 reference ISO 17090 (health PKI), ISO 27789 (audit trails) and SHA-256 for integrity [71]. Whether digital signatures on records are *mandatory* was **not confirmed**.
- CCA eSign:
- Legally recognised signing under the IT Act 2000 and the 2015 rules.
- The signer is authenticated through Aadhaar e-KYC (OTP or biometric).
- The signature is created by an empanelled provider (eMudhra, Protean and others) over an API [72].
- Aadhaar is mandatory, and the service is outward-facing.
- **Not retrieved:** the wording on signatures in the Telemedicine Practice Guidelines 2020 (PDF returned 404).

**Hosted LLM:**
- DPDP Rules 2025, notified 13 November 2025, come in three stages (high) [43]:

| Stage | Date | What comes into force |
|---|---|---|
| 1 | Immediately | Data Protection Board |
| 2 | November 2026 (now) | Consent managers |
| 3 | 13 May 2027 | Notice and consent duties, breach reporting, children's data, rights, cross-border rules |

One secondary source claims earlier dates; we follow AZB [43].
- ICMR's 2023 AI guidelines stress accountability and audits [73].
- CDSCO:
- Its October 2025 draft guidance on medical-device software covers only software that meets the device definition (medium) [74].
- A final version was reported in July 2026, with no primary source retrieved (low) [75].
- Data residency for LLM APIs:
- AWS Bedrock offers India-only cross-region inference (Mumbai and Hyderabad) for Claude models, with zero data retention by default (high) [76].
- OpenAI's India API inference residency was reported launched in November 2026 (secondary; medium-low) [77].

---

## 8. Gaps and differentiation for MediDesk (topic 5)

**Where MediDesk is different:**

| Differentiator | Why it matters |
|---|---|
| **The step before the consultation** | Uses hours of waiting [30][31] that scribes cannot reach, because scribes start when the consultation starts. |
| **On-premise** | No Indian scribe vendor offers it [1]. It matters for hospitals cautious under the DPDP rules [43]. |
| **Every statement linked to the patient's own answer** | This answers the errors regulators found — wrong drugs, invented content, omissions [45][47] — better than a free ambient transcript. "Look-right" errors become checkable [51]. |
| **Deterministic safety alerts** | No competitor advertises them. |
| **Staff-assisted channel** | Matches how Indian digital health adoption actually happened [55][80]. |

**Threats:**
- EkaCare plus NHA could make a free public-sector scribe the default note-taker [1][2].
- Review before approval is now standard, not a differentiator [1][16][52].
- If TatvaPractice's pre-visit history is real and ABDM-linked, it overlaps directly [17].

**Integration opportunities:**
- Take identity and token from Scan & Share. Patients already scan a QR code at the counter [21][23].
- Hand the approved intake summary to the doctor-side scribe or HMIS as FHIR. The "MedScribe Alliance" API [1] is unverified and worth reading.

---

## 9. Cross-dimension insights

- **Voice makes the confirmation design more important, not less.** Patients are transcribed worse than clinicians, and women and less-educated patients worse still [58]. Those are the patients the staff-assisted and voice channels exist for [36][55]. Voice raises equity risk exactly where it is meant to help, unless every transcript is confirmed and a tap or staff fallback is always one step away.
- **Short consultations plus an overloaded review step lead to rubber-stamping.** With 2–13 minute consultations [28][30], a long draft will be skimmed, and look-right errors get signed [51]. Keep the summary short, put alerts, medicines and allergies first, and keep the reviewer's attention on statements written by the AI.
- **Care-team chat competes with WhatsApp, not with Epic.** Staff will not leave WhatsApp unless the in-app thread is faster for the visit at hand [40]. Interruption data says notifications must be rationed [67].

---

## 10. Product recommendations for MediDesk AI

Priority: **P1** = build in the current increment; **P2** = next; **P3** = later or only with approval. Each item states its evidence and confidence. "Inference" marks reasoning without a direct study.

### 10.1 Voice answers (microphone)

| # | Recommendation | Evidence | Confidence |
|---|---|---|---|
| V1 (P1) | **Voice is a way to answer, not a separate intake.** It answers the current scripted question only. Closed questions map speech to the listed options ("haan/nahin", option labels). Tap buttons always stay on screen. | No-input/no-match causes [60]; high clinical WER [58] | Medium (inference from evidence) |
| V2 (P1) | **Tap-to-talk with auto-stop** (start on tap; stop on ~2 s silence or tap; hard cap ~60 s). No always-on listening in waiting halls or on kiosks. | Noise and silence are top failure causes [60]; privacy in shared halls. No direct push-to-talk study found. | Low-medium (inference) |
| V3 (P1) | **Show the transcript and require explicit confirmation of every voice answer**, with three choices: "Yes, correct" / "Say again" / "Type or choose instead". Offer optional spoken read-back for low-literacy users. Do not save or run safety rules until the answer is confirmed. The critical-answer confirmation stays on top of this. | Confirm when misunderstanding is costly [61]; patients 56.8% WER; women and less-educated speakers worse [58] | High |
| V4 (P1) | **Fallback after 3 failed attempts** goes to tap/type, plus a "Need help" button that raises the existing help request. Never trap the patient in voice. | Max 3 consecutive errors [60] | Medium |
| V5 (P1) | **Record where each answer came from:** store the confirmed transcript as the original answer, with `input_mode=voice` and the speech model and version. Show a "Voice — patient confirmed" label in clinician review. **Do not keep audio by default** (data minimisation). If a facility turns retention on, keep it short, encrypted and audited. | DPDP duties from May 2027 [43]; traceability rationale [45][47] | Medium (design inference) |
| V6 (P1) | **Language is chosen per session, with a visible switch; accept code-mixed Hinglish.** Do not auto-detect language mid-answer. | Code-switching is normal [53]; models fail on code-mixed speech [58] | Medium |
| V7 (P2) | **Pick the speech model by testing on our own audio.** Run it on-premise or India-hosted. Benchmark Hindi candidates on OPD-like audio before choice: Whisper-large-v3 (72% Hindi WER on clinical audio), Indic models, and EkaCare's open-weight Parrotlet (vendor claim). Report WER separately for women, elderly and low-literacy speakers. | 18.5–85.6% Hindi WER spread [58]; open weights [1] | High (spread); low (Parrotlet quality) |
| V8 (P2) | **Voice in staff-assisted mode:** staff read the question, the patient answers aloud, and staff confirm the transcript. The read-back step already exists. | Assisted onboarding drives adoption [55][80] | Medium |

### 10.2 Chat-style intake view (scripted, no free LLM chat)

| # | Recommendation | Evidence | Confidence |
|---|---|---|---|
| C1 (P1) | **Use the same question engine with a chat-style layout:** each bubble is one scripted question, with answer chips and a mic button. Keep **one question per screen as the kiosk default**; offer chat on phones (QR). | One-thing-per-page default [64]; chat preferred but slower, with no data-quality gain [65]; patients split [66] | Medium |
| C2 (P1) | **Do not let the system pose as a person.** Label it "Automated questions from the hospital — not a doctor". No typing-indicator theatre and no generated replies. Messages to patients come only from approved question and instruction text. The no-reassurance rule still applies. | Clinical safety rules; trust evidence [54] | High (policy) |
| C3 (P1) | **Earlier answers stay visible in the thread with a "Change" action**, and a summary card appears before submit (review before submit). | Supports the confirm step; reduces omissions [47] | Medium (inference) |
| C4 (P2) | **Pilot test chat vs one-per-screen** for completion rate, time, abandonment, and "needs help" rate, split by age and channel. | No RCT exists [65][79] | — |

### 10.3 Care-team chat per visit

| # | Recommendation | Evidence | Confidence |
|---|---|---|---|
| T1 (P1) | **One thread per encounter, Facility-scoped, role-based.** Quick structured messages ("Patient needs help at kiosk", "Vitals done", "Ready for doctor", "Interpreter needed") plus short free text. **Safety alerts stay separate and deterministic**; chat never replaces or acknowledges an alert. | Safety rules; interruption burden [67] | High (policy) / medium |
| T2 (P1) | **Ration notifications.** Badge counts by default; push only for @mentions and "urgent" messages, which need a reason. No notifications to a clinician during an active review screen. Mute by role. | 3.4 interruptions per message; nurses interrupted every 6–7 min [67]; messaging does not cut calls [68] | Medium |
| T3 (P1) | **Messages are part of the visit record:** append-only (edits create new rows), audited, kept with the encounter, and excluded from the patient PDF by default. No patient name or UHID in notification text. | Consent and confidentiality failures on WhatsApp [41][42]; audit rules | High (policy) |
| T4 (P2) | **Must be faster than WhatsApp:** works on mobile browsers, opens from the queue row in one tap, and uses no attachments or images in v1. Add images later only with consent capture. | Nurses choose WhatsApp even where it is banned [40]; image sharing without consent [41] | Medium |

### 10.4 Stronger clinician approval

| # | Recommendation | Evidence | Confidence |
|---|---|---|---|
| A1 (P1) | **MFA for clinician approvers and admins.** TOTP as the baseline (works with a personal phone on shared workstations). Also offer a **phishing-resistant option** (WebAuthn security key or device passkey). | NIST 800-63B-4: AAL2 must offer phishing-resistant; OTP is not [70] | High |
| A2 (P1) | **Step-up at approval:** require a fresh second factor if more than **15 minutes** have passed since last authentication (the AAL3 inactivity bar). No bulk approve, as now. | AAL3 inactivity ≤15 min [70] | High (standard); the window is a project choice |
| A3 (P1) | **Approval cannot be skipped in software.** The approve button stays disabled until the reviewer has (a) seen every AI-written statement, with medicines and allergies expanded, and (b) acknowledged each "missing" and "contradiction" item. Store this record with the approval. | Ontario AG: enforce review confirmation [45][46]; look-right errors get signed [51]; omissions most common [47] | High |
| A4 (P1) | **Tamper-evident reports.** Hash a canonical JSON of the approved version together with the PDF bytes using SHA-256. Chain each version hash to the previous one and to the approval audit event. Sign with a **Facility signing key** held on the server (Ed25519 or X.509; PAdES PDF signature if feasible). Print a short hash and verification code on the PDF. Add a staff-only verify endpoint. | EHR Standards: SHA-256, ISO 17090 PKI, ISO 27789 audit [71] | Medium |
| A5 (P3) | **Legally binding personal e-signature** (Aadhaar eSign through an empanelled provider, or a doctor's DSC) only after hospital legal review. It is outward-facing and requires Aadhaar. Until then the PDF says "approved by [name] — tamper-evident record", **not** "digitally signed" in the IT Act sense. | CCA eSign [72]; telemedicine-guideline wording not verified | Medium |

### 10.5 Summary format (what the doctor reads)

| # | Recommendation | Evidence | Confidence |
|---|---|---|---|
| S1 (P1) | **Target one A4 page, readable in 60 seconds**, in this order: active safety alerts → chief concern in the patient's words → onset/duration/change → medicines and allergies (verbatim, "as told by patient") → relevant history → missing/contradictions/uncertain → optional AI summary paragraph. | Consultations 2–13 min [28][30][31]; standardised format half the length [81]. Chief-complaint-first: no direct study (inference). | Medium |
| S2 (P1) | **Bullets on screen; an optional prose paragraph to paste into notes.** | Providers prefer bullets for review, prose for notes [32] | Medium |
| S3 (P1) | **Show who answered** (patient / family member / staff-assisted) and the input mode (typed / tapped / voice-confirmed) in the header. | Proxy answering is common in some groups [39][39b]; voice error rates [58] | Medium |
| S4 (P2) | **Pilot test the printed summary in the paper case file:** whether it is kept and read. Measure in the pilot. | Paper OPD slips remain [23]; no evidence on case files | Low |

### 10.6 Hosted LLM option

| # | Recommendation | Evidence | Confidence |
|---|---|---|---|
| H1 (P2) | **Allow only India-resident inference with zero retention,** pinned to a region (e.g. Bedrock India geo or a regional endpoint) and recorded in Facility settings next to the DPA reference. Keep the de-identified payload. Never send audio or raw transcripts without the same redaction. | Bedrock India CRIS, zero retention [76]; OpenAI India residency (secondary) [77] | High / medium-low |
| H2 (P2) | **Move the AI call to a background job** before enabling any hosted provider. This is a known issue already. | Latency (project note), not research | — |
| H3 (P1) | **Design consent and notice for voice and hosted AI now:** plain language, purpose, withdrawal, complaint route. The DPDP core duties start 13 May 2027. | DPDP phased dates [43] | High |
| H4 (P2) | **Keep the intended use to "documentation", not clinical decision support.** Track the final CDSCO medical-device software guidance. | CDSCO draft and final [74][75]; NHS view that summarising tools may be devices [52] | Low-medium |

### 10.7 Positioning and integration

- **P1:** Describe MediDesk as **"pre-consultation intake, on-premise, every line traceable to the patient's own answer"**, complementing ambient scribes rather than replacing them [1][45].
- **P2:** Accept the Scan & Share token and ABHA reference at intake start [21][23]. Export approved summaries as FHIR and evaluate the MedScribe Alliance spec [1].

---

## 11. What we could not verify

- **Patient-side intake by competitors.** Whether TatvaPractice really ships patient-side pre-visit history (channel, languages) [17], and what DocBot's pre-OPD kiosk does (brochure unreadable) [18].
- **The NHA Voice Scribe.** Rollout scale, cost to hospitals, any HMIS mandate, and the content of the "MedScribe Alliance" standard [1].
- **The 23.21 crore Scan & Share figure** (PIB PDF unreadable) [22]. A conflicting year-end 2025 PIB figure (~30 lakh) may use a different definition.
- **Competitor business data.** Pricing for EkaScribe, Augnito, HealthPlix and TatvaPractice; 2025–26 funding rounds (not searched); independent time-saved data for any Indian scribe.
- **Direct UX evidence.** Push-to-talk vs continuous listening in health intake; ASR confidence thresholds; Hinglish code-mixed error rates in clinical speech.
- **Doctors' summary preferences.** Direct evidence on chief-complaint-first ordering and ideal summary length.
- **Indian patients.** Kiosk and phone usability for elderly or low-literacy patients in OPDs; a general rate of family members answering for patients; patients' trust and privacy surveys on AI.
- **Paper records.** Whether printed summaries are kept in paper case files.
- **Indian legal texts.**
- The signature wording in the Telemedicine Practice Guidelines 2020.
- Whether the EHR Standards 2016 *require* digital signatures.
- Breach-notification hours and the exemptions for healthcare providers in the DPDP Rules gazette text.
- The primary CDSCO notice for the final software guidance.
- **Secondary-only research findings.** The JMIR Med Inform 2026 error rates [47] and the UCLA and Kaiser figures [49][50] come from secondary reports, not the full papers. The 2024 chatbot history-taking review findings [79] were not read.
- **Indian clinicians' reviews** of Augnito, HealthPlix and Practo (no usable review corpus found).

---

## 12. Source appendix

| [n] | Claim / finding supported | Publisher | Pub date | Accessed | Confidence |
|---|---|---|---|---|---|
| [1] | NHA selects EkaCare voice scribe; HPR doctor approval; FHIR; NHA AWS; MedScribe Alliance | [Analytics India Magazine](https://analyticsindiamag.com/ai-news/nha-selects-ekacare-for-ai-voice-scribe-in-public-health-facilities) | 2026-11-11 | 2026-11-18 | High |
| [2] | Same deal, independent coverage | [Digital Health News](https://www.digitalhealthnews.com/ekacare-partners-with-nha-to-deploy-ambient-ai-voice-scribe-for-public-healthcare-doctors) | 2026-11 | 2026-11-18 | High |
| [3] | EkaScribe launch, Parrotlet LLM, doctor counts | [Digital Health News](https://www.digitalhealthnews.com/eka-care-launches-india-s-first-ai-medical-scribe-powered-by-its-own-purpose-built-llm-parrotlet-) | undated | 2026-11-18 | Medium |
| [4] | EkaScribe price ~USD 20–25/month | [YourStory](https://yourstory.com/2025/11/healthtech-startup-eka-care-ai-standardise-medical-records-doctor-patient) | 2025-11 | 2026-11-18 | Low |
| [5] | Augnito Spectra and Omni features | [India Med Today](https://indiamedtoday.com/medical-voice-ai-solutions-are-redefining-emr-usability-rustom-lawyer-co-founder-augnito/) | ~2026-03 | 2026-11-18 | Medium |
| [6] | Augnito traction; Apollo time saved (vendor) | [Indian Pharma Post](https://www.indianpharmapost.com/opinion/ambient-clinical-intelligence-is-reshaping-future-of-healthcare-delivery-rustom-lawyer-co-founder-ceo-augnito-20776) | ~2026-06 | 2026-11-18 | Medium |
| [7] | Augnito pricing quote-only | [Capterra India](https://www.capterra.in/software/211142/augnito) | undated | 2026-11-18 | Medium |
| [8] | HealthPlix H.A.L.O | [Digital Health News](https://www.digitalhealthnews.com/healthplix-launches-ai-powered-h-a-l-o-for-doctor-patient-interactions) | undated | 2026-11-18 | Medium |
| [9] | HealthPlix scale and products | [HealthPlix](https://healthplix.com/overview-healthplix) | undated | 2026-11-18 | Medium |
| [10] | Accent, brand-name and code-switching problems; "defeats the purpose" | [Sarvam AI](https://www.sarvam.ai/stories/healthplix) | undated | 2026-11-18 | Medium |
| [11] | Practo "AI brain", 20,000+ AI calls/chats per day | [Indian Pharma Post](https://www.indianpharmapost.com/digitisation/practos-ai-led-healthcare-marketplace-crosses-100-million-gmv-amid-global-expansion-20110) | 2025–26 | 2026-11-18 | Medium |
| [12] | DocOn EMR; no AI found | [DocOn](https://docon.co.in/faq/docon) | undated | 2026-11-18 | Medium |
| [13] | MediBuddy Sherlock claims-fraud AI | [CXOToday](https://cxotoday.com/press-release/medibuddy-launches-ai-powered-sherlock-to-combat-healthcare-fraud-and-encourages-cashless-solutions/) | ~2025 | 2026-11-18 | Medium |
| [14] | Apollo staff-AI plan, 2–3 h/day aim | [Reuters via The Star](https://www.thestar.com.my/tech/tech-news/2025/03/13/india039s-apollo-hospitals-bets-on-ai-to-tackle-staff-workload) | 2025-03-13 | 2026-11-18 | High |
| [15] | Apollo Clinical Intelligence Engine | [BioSpectrum India](https://www.biospectrumindia.com/news/98/22594/apollo-hospitals-rolls-out-clinical-intelligence-engine-for-doctors-across-india.html) | 2023-02-06 | 2026-11-18 | High |
| [16] | TatvaPractice VoiceRx, AmbientRx, ABDM certified, doctor approval | [TatvaCare](https://tatvacare.in/products/tatvapractice) | undated | 2026-11-18 | Medium |
| [17] | TatvaPractice pre-visit history (marketing) | [TatvaCare blog](https://www.tatvacare.in/?p=8851) | undated | 2026-11-18 | Low |
| [18] | DocBot pre-OPD kiosk ~₹6.79 lakh | [DocBot brochure](https://docbot-public.s3.ap-south-1.amazonaws.com/website/DocBot+Hospital.pdf) | undated | 2026-11-18 | Low |
| [19] | QualityKiosk 40% wait reduction (vendor) | [QualityKiosk](https://qualitykiosk.com/case-studies/qk-helps-pharma-healthcare-leader-cut-opd-wait-times-by-40-and-improve-patient-satisfaction/) | undated | 2026-11-18 | Low |
| [20] | Ayu history-taking assistant, Indian primary care | [PMC11932404](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11932404/) | ~2025 | 2026-11-18 | Medium |
| [21] | Scan & Share 6.64 crore tokens, 17,481 facilities | [PIB](https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2081482&reg=48&lang=2) | 2024-11 | 2026-11-18 | High |
| [22] | 23.21 crore tokens by 2026-06-18; IIHMR wait reduction | [PIB ABDM backgrounder](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2026/jul/doc202676912801.pdf) | 2026-07-06 | 2026-11-18 | Medium |
| [23] | Scan & Share process; paper OPD slip | [Vikaspedia](https://vikaspedia.in/health/health-care-innovations/ayushman-bharat-digital-mission-health-care-innovations-1/abha-based-scan-share-service) | undated | 2026-11-18 | Medium |
| [24] | Dragon Copilot radiology US English only | [Microsoft Support](https://support.microsoft.com/en-us/dragon-copilot/radiologists/supported-regions-languages-and-input-devices-in-dragon-copilot-radiologists) | undated | 2026-11-18 | Medium |
| [25] | Heidi 110 languages, Asia hubs, no India | [BioSpectrum Asia](https://www.biospectrumasia.com/news/30/26907/australian-healthtech-firm-heidi-unveils-its-southeast-asia-hub-in-singapore-to-drive-healthcare-ai-innovation.html) | 2025 | 2026-11-18 | Medium |
| [26] | Abridge pricing estimate | [Sacra](https://sacra.com/research/abridge) | undated | 2026-11-18 | Low |
| [27] | Nabla and Suki pricing estimates | [getfreed.ai](https://www.getfreed.ai/resources/nabla-alternatives) | undated | 2026-11-18 | Low |
| [28] | Consultation length across 67 countries | [Imperial College (Irving et al., BMJ Open)](https://spiral.imperial.ac.uk/entities/publication/ce117921-e0d1-4b26-996a-72ab8d0430a4) | 2017-11 | 2026-11-18 | Medium-high |
| [29] | India ~2 min per consultation | [Medical Dialogues](https://medicaldialogues.in/doctors-in-india-see-patients-for-just-two-minutes-study) | 2017 | 2026-11-18 | Medium |
| [30] | North India tertiary OPD: 260 min wait, 12.8 min consultation | [IJCMPH](https://www.ijcmph.com/index.php/ijcmph/article/view/16572) | 2026 | 2026-11-18 | Low-medium |
| [31] | Kolkata OPD waits and consultation times | [DOAJ (IJCM)](https://doaj.org/article/eddf9f61ef654d8ea8c61cea48214dd9) | 2024-04 | 2026-11-18 | Medium |
| [32] | Providers value the pre-visit questionnaire summary; bullets vs prose | [Applied Clinical Informatics (Thieme)](https://thieme-connect.de/products/ejournals/html/10.1055/s-0041-1736223) | 2021 | 2026-11-18 | Medium |
| [33] | Pre-visit entry uptake 3% vs 10%; barriers | [DOAJ (HSRME)](https://doaj.org/article/14ce5baf40c2472495e24c96ff829056) | 2022-02 | 2026-11-18 | Medium |
| [34] | GMCH-32 digital token slips and displays | [The Tribune](https://www.tribuneindia.com/news/chandigarh/gmch-32-to-expand-digital-token-system-across-opds-to-ease-patient-congestion) | undated | 2026-11-18 | Medium |
| [35] | Gurugram centralised token system tender | [Medical Dialogues](https://medicaldialogues.in/news/health/hospital-diagnostics/gurugram-civil-hospital-plans-centralised-token-system-to-reduce-opd-wait-time-171170) | 2026-05 | 2026-11-18 | Medium |
| [36] | NFHS-5 internet use by gender and area | [CEDA, Ashoka University](https://ceda.ashoka.edu.in/picture-this-how-bad-is-indias-digital-divide/) | undated | 2026-11-18 | Medium-high |
| [37] | IAMAI–Kantar 2025: 958M users, 44% used AI features | [Business Today](https://www.businesstoday.in/technology/news/story/indias-internet-user-base-tops-950-million-as-rural-growth-ai-drive-adoption-513353-2026-01-29) | 2026-01-29 | 2026-11-18 | Medium |
| [38] | IAMAI 2024: ~1 in 5 use voice; 98% use Indic languages | [Business Standard](https://www.business-standard.com/india-news/use-of-indian-languages-key-for-increasing-internet-access-in-india-report-124031000395_1.html) | 2024-03 | 2026-11-18 | Medium |
| [39] | 42% caregivers among hypertension OPD participants | [touchCARDIO](https://touchcardio.com/hypertension/journal-articles/hypertension-knowledge-gaps-a-patient-caregiver-comparison-from-a-tertiary-care-centre-in-northern-india/) | undated | 2026-11-18 | Medium |
| [39b] | 43% proxy consultations in severe mental illness | [Int J Soc Psychiatry (RePEc)](https://econpapers.repec.org/RePEc:sae:socpsy:v:70:y:2024:i:6:p:1108-1117) | 2024 | 2026-11-18 | Medium |
| [40] | South Indian hospital nurses' WhatsApp groups | [Microsoft Research (CHI 2020)](https://www.microsoft.com/en-us/research/uploads/prod/2020/03/Making-Chat-at-Home.pdf) | 2020 | 2026-11-18 | Medium-high |
| [41] | 59.2% shared records without consent; NICU WhatsApp group | [JMIR Medical Informatics](https://medinform.jmir.org/2018/1/e13) | 2018 | 2026-11-18 | Medium |
| [42] | WhatsApp sharing a "serious breach of confidentiality" | [Indian Journal of Medical Ethics](https://ijme.in/articles/whatsapp-doc/?galley=html) | 2017-01 | 2026-11-18 | Medium |
| [43] | DPDP Rules 2025 phased dates | [AZB & Partners](https://www.azbpartners.com/bank/indias-digital-personal-data-protection-act-phased-rollout-and-key-compliance-milestones/) | 2025-11-14 | 2026-11-18 | High |
| [44] | NIC e-Hospital adoption; OPD registration first module | [NIC Informatics](https://informaticsweb.nic.in/sites/default/files/e-Hospital.pdf) | undated | 2026-11-18 | Medium |
| [45] | Ontario AG: wrong drugs, fabrication, review recommendation | [Canadian Healthcare Technology](https://www.canhealth.com/2026/05/13/ontario-ag-finds-flaws-in-ai-scribes/) | 2026-05-13 | 2026-11-18 | High |
| [46] | Same audit, independent coverage | [National Newswatch](https://nationalnewswatch.com/2026/05/12/ontario-auditor-general-finds-problems-with-medical-ai-transcription-tool) | 2026-05-12 | 2026-11-18 | High |
| [47] | JMIR 2026 error rates; BMJ DH&AI review on lost patient narrative | [Medical Economics](https://www.medicaleconomics.com/view/ai-scribes-fail-to-note-patient-experiences-u-k-review-finds) | 2026-09-04 | 2026-11-18 | Medium |
| [48] | AI notes more thorough, more hallucinations (31% vs 20%) | [Frontiers in AI](https://www.frontiersin.org/journals/artificial-intelligence/articles/10.3389/frai.2025.1691499/full) | 2025-10 | 2026-11-18 | Medium |
| [49] | UCLA randomised trial, time-in-note | [UCLA Health](https://www.uclahealth.org/news/release/ucla-study-finds-ai-scribes-may-reduce-documentation-time) | 2025 | 2026-11-18 | Medium |
| [50] | Kaiser TPMG rollout figures | [Kaiser Permanente Division of Research](https://divisionofresearch.kaiserpermanente.org/ai-assisted-notetaking-gains-steady-support-from-kaiser-permanente-physicians/) | 2025 | 2026-11-18 | Medium |
| [51] | "Errors that look right get signed" | [Medical Economics](https://www.medicaleconomics.com/view/is-ai-turning-you-from-physician-to-proofreader-) | 2026-06-23 | 2026-11-18 | Medium |
| [52] | NHS England ambient scribe guidance v3 | [Digital Health](https://www.digitalhealth.net/2026/04/nhse-publishes-fresh-guidance-on-safe-use-of-ambient-scribes/) | 2026-04 | 2026-11-18 | Medium |
| [53] | Code-switching normal in Indian consultations | [OmniCuris](https://www.omnicuris.com/medshots/daily_updates/ambient-ai-scribes-oncology-documentation-burden_18-Oct-26_09-18) | 2026-10-18 | 2026-11-18 | Medium |
| [54] | Elsevier 2026: Indian clinicians' AI use and trust | [Analytics India Magazine](https://analyticsindiamag.com/ai-news/indian-clinicians-trust-ai-more-than-global-peers-but-adoption-still-lags-reveals-report) | 2026 | 2026-11-18 | Medium |
| [55] | ABHA adoption driven by assisted onboarding | [IJCMPH](https://www.ijcmph.com/index.php/ijcmph/article/view/15283) | 2026-06-30 | 2026-11-18 | High |
| [56] | Seniors crowded out of online slots | [Deccan Herald](https://www.deccanherald.com/amp/story/india%2Fkarnataka%2Fbengaluru%2Ftangled-web-senior-citizens-navigate-a-complex-digital-world-2968208) | undated | 2026-11-18 | Medium |
| [57] | Kiosk ease of use, 62% good or excellent | [St John's Research Institute](https://archive.sjri.res.in/medical/publication_details/1290) | 2013 | 2026-11-18 | Low |
| [58] | Clinical Indic ASR WER; patients vs clinicians; gender and education gaps | [arXiv 2512.10967](https://arxiv.org/abs/2512.10967) | 2025-11-30 | 2026-11-18 | High |
| [59] | Vistaar clean-benchmark Hindi WER | [arXiv 2305.15386](https://arxiv.org/pdf/2305.15386) | 2023 | 2026-11-18 | Medium |
| [60] | No-input/no-match causes; max 3 errors | [Google Developers: Errors](https://developers.google.com/assistant/conversation-design/errors) | undated | 2026-11-18 | Medium |
| [61] | Explicit confirmation when misunderstanding is costly | [Google Developers: Confirmations](https://developers.google.com/assistant/conversation-design/confirmations?hl=en) | 2024-09-18 | 2026-11-18 | High |
| [62] | Speech beats touch-tone for low-literate health workers | [MIT CSAIL (ICTD 2009)](https://commit.csail.mit.edu/papers/2009/patnaik-ictd09.pdf) | 2009 | 2026-11-18 | Medium |
| [63] | Voice surveys with rural North Indian women | [ACM via Unpaywall](https://unpaywall.org/10.1145%2F3460112.3471963) | 2021 | 2026-11-18 | Low |
| [64] | One question per page | [NHS digital service manual](https://service-manual.nhs.uk/design-system/patterns/question-pages) | 2026-06 | 2026-11-18 | High |
| [65] | Chatbot vs form preference, usability, time | [Frontiers in Digital Health (PMC9606606)](https://pmc.ncbi.nlm.nih.gov/articles/PMC9606606/) | 2022-10 | 2026-11-18 | Medium |
| [66] | Patients split on conversational history-taking | [Annals of Family Medicine](https://www.annfammed.org/content/20/Supplement_1/2723) | 2022 | 2026-11-18 | Medium |
| [67] | Secure-messaging interruption rates | [SHM Abstracts](https://shmabstracts.org/abstract/interrupting-interruptions-the-ripple-effect-of-secure-messaging-on-safety/) | 2023–24 | 2026-11-18 | Medium |
| [68] | Secure messaging does not cut phone calls | [AMA](https://www.ama-assn.org/practice-management/digital-health/use-secure-messaging-doesn-t-cut-back-phone-calls) | undated | 2026-11-18 | Medium |
| [69] | Epic Secure Chat and EHR time | [JMIR](https://www.jmir.org/2025/1/e72768/PDF) | 2025 | 2026-11-18 | Medium |
| [70] | NIST SP 800-63B-4 reauthentication and phishing resistance | [NIST](https://pages.nist.gov/800-63-4/sp800-63b.html) | 2025-07 | 2026-11-18 | High |
| [71] | MoHFW EHR Standards 2016: ISO 17090, ISO 27789, SHA-256 | [Vikaspedia](https://vikaspedia.in/health/nrhm/national-health-policies/electronic-health-record-standards-for-india/) | undated | 2026-11-18 | Medium |
| [72] | CCA eSign: Aadhaar e-KYC, empanelled providers, IT Act | [Controller of Certifying Authorities](https://cca.gov.in/sites/files/pdf/esign/esignbrochure1.5.pdf) | ~2015 | 2026-11-18 | Medium |
| [73] | ICMR AI ethics guidelines (2023) | [ICMR](https://www.icmr.gov.in/icmrobject/custom_data/pdf/Ethical-guidelines/Ethical_Guidelines_AI_Healthcare_2023.pdf) | 2023-03 | 2026-11-18 | Medium |
| [74] | CDSCO draft medical-device software guidance | [India Briefing](https://www.india-briefing.com/news/cdsco-draft-guidance-medical-software-40691.html) | 2025-10 | 2026-11-18 | Medium |
| [75] | CDSCO final software guidance reported | [Digital Health News](https://www.digitalhealthnews.com/cdsco-unveils-final-medical-device-software-guidance-bringing-greater-regulatory-clarity-for-digital-health-innovators) | 2026-07-23 | 2026-11-18 | Low-medium |
| [76] | Bedrock India geo cross-region inference, zero retention | [AWS Machine Learning Blog](https://aws.amazon.com/blogs/machine-learning/amazon-bedrock-expands-claude-model-availability-to-india-cross-region-inference/) | 2026-09-29 | 2026-11-18 | High |
| [77] | OpenAI India API inference residency | [CRN Asia](https://www.crnasia.com/india/news/2026/openai-brings-api-inference-residency-to-india-addresses-enterprise-data-localisation-needs) | 2026-11 | 2026-11-18 | Medium-low |
| [78] | NHA–EkaCare deal (press release syndication) | [Outlook Business](https://www.outlookbusiness.com/spotlight/pr-wire/ekacare-selected-as-a-technology-partner-for-national-health-authoritys-ambient-ai-enabled-voice-scribe-solution-for-doctors) | 2026-11 | 2026-11-18 | Medium |
| [79] | Systematic review of history-taking chatbots (not read) | [JMIR Medical Informatics](https://medinform.jmir.org/2024/1/e56628/XML) | 2024 | 2026-11-18 | Low |
| [80] | Volunteers create ABHA at the counter; satisfaction index 87.9 | [Cureus](https://assets.cureus.com/uploads/original_article/pdf/358589/20250420-664036-m7dvqf.pdf) | 2025-04 | 2026-11-18 | Medium |
| [81] | Standardised summary about half the length of narrative | [PMC2277571](https://pmc.ncbi.nlm.nih.gov/articles/PMC2277571) | undated | 2026-11-18 | Low |

## 13. Staleness map (re-check first)

| Claim class | Re-check by | Claims |
|---|---|---|
| Competitor capability and pricing (≤3 months) | 2027-02 | [1][2][4][16][17] |
| Hosted LLM residency (fast-moving) | 2027-02 | [76][77] |
| Scan & Share traction | 2027-01 | [22] |
| DPDP and CDSCO regulatory | Before 2027-05-13 | [43][74][75] |
| Sentiment (≤18 months) | 2028-03 | [45][47] |

**Earliest re-check:** the NHA–EkaCare rollout and TatvaPractice pre-visit intake, February 2027.
