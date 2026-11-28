# Deep-research prompt — Domain / regulatory: AI patient intake for Indian clinics

_Paste everything below the line into your deep-research tool (ChatGPT Deep Research, Gemini Deep Research, Perplexity, etc.)._

---

## Role and purpose

You are a research analyst preparing a decision-grade briefing for a small software team in India. Today's date is **31 October 2026**. Treat anything you "know" without a retrieved source as unverified.

**Decision this research serves:** what an MVP of an AI-assisted patient intake product for Indian clinics must do (and must avoid) to be lawful and credible, so it can be scoped *before* the PRD and architecture are written.

**The product (context only, not evidence):** a web app where outpatients answer a structured, clinic-approved questionnaire (Hindi and English) before a consultation. An LLM summarises the patient's own answers into a draft intake report. A qualified doctor reviews, edits and approves or rejects it. Deterministic, clinician-approved rules raise safety alerts. The product does **not** diagnose, prescribe or decide treatment. Initial buyers are private clinics and hospital outpatient departments (OPDs). Patient data could be processed by a third-party LLM provider.

## Research questions (priority order)

### 1. Rules of the game (highest priority)
1. **DPDP Act 2023 and DPDP Rules:** What is the current status of the Digital Personal Data Protection Rules, including notification date, phased commencement dates, and which obligations are in force as of today? What do they require of a clinic (Data Fiduciary) and of a SaaS vendor (Data Processor) for: consent and notice (including language requirements), processing health data, children's data (parental consent for under-18s), breach notification timelines, data retention and erasure, cross-border transfer, and Significant Data Fiduciary criteria? Cover any Data Protection Board guidance, FAQs or enforcement actions so far.
2. **Medical-device software (SaMD):** Under the Medical Devices Rules 2017 and CDSCO notifications, is software that *summarises patient-reported history for a clinician*, with no diagnosis, a "medical device"? What are the risk-class criteria and the licensing route? Cite any CDSCO draft guidance on SaMD or AI/ML software issued in 2024–2026 and its status. Where does the line fall between "administrative/documentation" software and regulated clinical decision support? Compare with US FDA CDS guidance and EU MDR Rule 11 only where Indian guidance is silent.
3. **ABDM / ABHA:** What does integrating with the Ayushman Bharat Digital Mission involve for a clinic software vendor (HIP/HIU roles, Health Information Exchange & Consent Manager, sandbox and certification steps, mandated FHIR profiles, and any milestone-based incentive schemes such as DHIS)? Is ABDM integration mandatory for private clinics or for software vendors? Is it a commercial necessity in practice?
4. **Clinical records and telemedicine norms:** Cover NMC rules on medical records (retention periods, e.g. 3 years), Electronic Health Record Standards for India (MoHFW 2016 or any successor), the IT Act 2000 and SPDI Rules 2011 status after DPDP, and whether e-signature or e-records rules apply to doctor-approved reports.
5. **State-level and institutional rules:** Cover any state Clinical Establishments Act requirements on records, and hospital accreditation (NABH digital health standards) expectations for documentation software.
6. **AI-specific guidance:** Cover ICMR's Ethical Guidelines for AI in Biomedical Research and Healthcare (2023), MeitY AI governance guidelines/advisories (2024–2026), and any guidance specific to LLMs or generative AI in clinical settings.
7. **Pending changes:** List bills, draft rules or consultations open or expected within 12 months that could change the answers above.

### 2. Key players and gatekeepers
Identify the bodies whose approval, APIs or standards this product must work with or around: MeitY, the Data Protection Board, CDSCO, NHA/ABDM, NMC, state medical councils, NABH, and any industry bodies (e.g. NATHEALTH, IAMAI health committees) shaping rules.

### 3. Language and mental models (build a glossary)
Produce a glossary of 30–50 terms Indian clinic staff, doctors and health-IT practitioners actually use. Include OPD workflow terms (OPD slip, case paper, token/queue system, walk-in vs appointment, chief complaint, history of present illness, "known case of" (k/c/o) abbreviations, HMIS, HIS, EMR vs EHR in Indian usage), ABDM terms (ABHA, HIP, HIU, HFR, HPR, care context, Scan & Share) and DPDP terms (Data Fiduciary, Data Principal, Consent Manager). Give a one-line definition and a source for each.

### 4. Industry structure and the clinic workflow
How does a typical Indian private clinic or OPD run intake today: who registers patients, paper vs digital, average consult time, and where the documentation burden falls? How do clinic chains, standalone clinics and hospital OPDs differ?

### 5. Technology adoption
What share of Indian clinics and doctors use EMR/practice software, and what share of the AI-scribe/AI-intake products in India are in use rather than in pilots (2025–2026 data only)? What do surveys say about patients' comfort with Hindi/vernacular digital forms and self-service kiosks or QR-code check-in at hospitals (e.g. ABDM Scan & Share uptake)?

## Recency requirements
- **Regulatory status:** verify the *current* status of every load-bearing regulatory claim against the regulator's own site (meity.gov.in, cdsco.gov.in, abdm.gov.in, nmc.org.in, egazette.gov.in), whatever the publication date. Say explicitly if you could not confirm current status.
- Player landscape and adoption: no older than ~18 months (i.e. since May 2025). AI-adoption claims: no older than 6 months (since May 2026).
- Industry structure: no older than 3 years.

## Evidence standard (non-negotiable)
- **Every claim carries a source URL and a publication date.** No naked numbers.
- **Two independent sources** for: regulatory and compliance assertions (one should be the primary text or regulator page), quantitative industry figures, and claims about a gatekeeper's policy. Mark single-source claims "single source".
- Prefer primary sources: Gazette notifications, regulator circulars, official FAQs, enforcement orders. Then law-firm client alerts (e.g. Cyril Amarchand, Trilegal, Nishith Desai, AZB, Khaitan). Avoid vendor marketing blogs as evidence for legal claims.
- **Report contrary evidence and disagreement** between sources (e.g. law firms reading SaMD scope differently).
- **Admit gaps.** If something is unclear or unpublished, say so; do not pad. Mark interpretations as interpretations, not law.
- This is research, not legal advice; flag where a qualified lawyer must confirm.

## Output format
1. **Executive summary** (≤ 250 words) that answers the decision: the must-do, must-avoid and still-unclear items for the MVP.
2. **Findings by research question** (sections 1–5 above). Each finding is one or two sentences, with inline citation markers like [1], [2] and a confidence label (high / medium / low).
3. **Compliance requirements table:** requirement | source rule | applies to clinic, vendor or both | in force since (or expected) | MVP impact.
4. **Contrary evidence and open questions.**
5. **Glossary** (term | definition | source).
6. **Source list** as a table: [n] | title | publisher | URL | publication date | date accessed.
