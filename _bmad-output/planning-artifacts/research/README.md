# MediDesk AI — Research Prompts (BMAD Deep Recon)

Four deep-research prompts, one per research type. Copy each prompt (from its `---` line to the end of its section) into ChatGPT Deep Research, Gemini Deep Research or Perplexity, then save the report into that type's `imports/` folder and ask Claude to "process the <type> report".

**Decision these serve:** scope and de-risk the MVP before writing the PRD and architecture.

## Contents

1. [Domain / regulatory](#prompt-1--domain)
2. [Competitive](#prompt-2--competitive)
3. [Market](#prompt-3--market)
4. [Technical](#prompt-4--technical)

---

## Prompt 1 — domain

**Domain / regulatory**

_Paste everything below the line into your deep-research tool (ChatGPT Deep Research, Gemini Deep Research, Perplexity, etc.)._

---

### Role and purpose

You are a research analyst preparing a decision-grade briefing for a small software team in India. Today's date is **31 October 2026**. Treat anything you "know" without a retrieved source as unverified.

**Decision this research serves:** what an MVP of an AI-assisted patient intake product for Indian clinics must do (and must avoid) to be lawful and credible, so it can be scoped *before* the PRD and architecture are written.

**The product (context only, not evidence):** a web app where outpatients answer a structured, clinic-approved questionnaire (Hindi and English) before a consultation. An LLM summarises the patient's own answers into a draft intake report. A qualified doctor reviews, edits and approves or rejects it. Deterministic, clinician-approved rules raise safety alerts. The product does **not** diagnose, prescribe or decide treatment. Initial buyers are private clinics and hospital outpatient departments (OPDs). Patient data could be processed by a third-party LLM provider.

### Research questions (priority order)

#### 1. Rules of the game (highest priority)
1. **DPDP Act 2023 and DPDP Rules:** What is the current status of the Digital Personal Data Protection Rules, including notification date, phased commencement dates, and which obligations are in force as of today? What do they require of a clinic (Data Fiduciary) and of a SaaS vendor (Data Processor) for: consent and notice (including language requirements), processing health data, children's data (parental consent for under-18s), breach notification timelines, data retention and erasure, cross-border transfer, and Significant Data Fiduciary criteria? Cover any Data Protection Board guidance, FAQs or enforcement actions so far.
2. **Medical-device software (SaMD):** Under the Medical Devices Rules 2017 and CDSCO notifications, is software that *summarises patient-reported history for a clinician*, with no diagnosis, a "medical device"? What are the risk-class criteria and the licensing route? Cite any CDSCO draft guidance on SaMD or AI/ML software issued in 2024–2026 and its status. Where does the line fall between "administrative/documentation" software and regulated clinical decision support? Compare with US FDA CDS guidance and EU MDR Rule 11 only where Indian guidance is silent.
3. **ABDM / ABHA:** What does integrating with the Ayushman Bharat Digital Mission involve for a clinic software vendor (HIP/HIU roles, Health Information Exchange & Consent Manager, sandbox and certification steps, mandated FHIR profiles, and any milestone-based incentive schemes such as DHIS)? Is ABDM integration mandatory for private clinics or for software vendors? Is it a commercial necessity in practice?
4. **Clinical records and telemedicine norms:** Cover NMC rules on medical records (retention periods, e.g. 3 years), Electronic Health Record Standards for India (MoHFW 2016 or any successor), the IT Act 2000 and SPDI Rules 2011 status after DPDP, and whether e-signature or e-records rules apply to doctor-approved reports.
5. **State-level and institutional rules:** Cover any state Clinical Establishments Act requirements on records, and hospital accreditation (NABH digital health standards) expectations for documentation software.
6. **AI-specific guidance:** Cover ICMR's Ethical Guidelines for AI in Biomedical Research and Healthcare (2023), MeitY AI governance guidelines/advisories (2024–2026), and any guidance specific to LLMs or generative AI in clinical settings.
7. **Pending changes:** List bills, draft rules or consultations open or expected within 12 months that could change the answers above.

#### 2. Key players and gatekeepers
Identify the bodies whose approval, APIs or standards this product must work with or around: MeitY, the Data Protection Board, CDSCO, NHA/ABDM, NMC, state medical councils, NABH, and any industry bodies (e.g. NATHEALTH, IAMAI health committees) shaping rules.

#### 3. Language and mental models (build a glossary)
Produce a glossary of 30–50 terms Indian clinic staff, doctors and health-IT practitioners actually use. Include OPD workflow terms (OPD slip, case paper, token/queue system, walk-in vs appointment, chief complaint, history of present illness, "known case of" (k/c/o) abbreviations, HMIS, HIS, EMR vs EHR in Indian usage), ABDM terms (ABHA, HIP, HIU, HFR, HPR, care context, Scan & Share) and DPDP terms (Data Fiduciary, Data Principal, Consent Manager). Give a one-line definition and a source for each.

#### 4. Industry structure and the clinic workflow
How does a typical Indian private clinic or OPD run intake today: who registers patients, paper vs digital, average consult time, and where the documentation burden falls? How do clinic chains, standalone clinics and hospital OPDs differ?

#### 5. Technology adoption
What share of Indian clinics and doctors use EMR/practice software, and what share of the AI-scribe/AI-intake products in India are in use rather than in pilots (2025–2026 data only)? What do surveys say about patients' comfort with Hindi/vernacular digital forms and self-service kiosks or QR-code check-in at hospitals (e.g. ABDM Scan & Share uptake)?

### Recency requirements
- **Regulatory status:** verify the *current* status of every load-bearing regulatory claim against the regulator's own site (meity.gov.in, cdsco.gov.in, abdm.gov.in, nmc.org.in, egazette.gov.in), whatever the publication date. Say explicitly if you could not confirm current status.
- Player landscape and adoption: no older than ~18 months (i.e. since May 2025). AI-adoption claims: no older than 6 months (since May 2026).
- Industry structure: no older than 3 years.

### Evidence standard (non-negotiable)
- **Every claim carries a source URL and a publication date.** No naked numbers.
- **Two independent sources** for: regulatory and compliance assertions (one should be the primary text or regulator page), quantitative industry figures, and claims about a gatekeeper's policy. Mark single-source claims "single source".
- Prefer primary sources: Gazette notifications, regulator circulars, official FAQs, enforcement orders. Then law-firm client alerts (e.g. Cyril Amarchand, Trilegal, Nishith Desai, AZB, Khaitan). Avoid vendor marketing blogs as evidence for legal claims.
- **Report contrary evidence and disagreement** between sources (e.g. law firms reading SaMD scope differently).
- **Admit gaps.** If something is unclear or unpublished, say so; do not pad. Mark interpretations as interpretations, not law.
- This is research, not legal advice; flag where a qualified lawyer must confirm.

### Output format
1. **Executive summary** (≤ 250 words) that answers the decision: the must-do, must-avoid and still-unclear items for the MVP.
2. **Findings by research question** (sections 1–5 above). Each finding is one or two sentences, with inline citation markers like [1], [2] and a confidence label (high / medium / low).
3. **Compliance requirements table:** requirement | source rule | applies to clinic, vendor or both | in force since (or expected) | MVP impact.
4. **Contrary evidence and open questions.**
5. **Glossary** (term | definition | source).
6. **Source list** as a table: [n] | title | publisher | URL | publication date | date accessed.

---

## Prompt 2 — competitive

**Competitive**

_Paste everything below the line into your deep-research tool (ChatGPT Deep Research, Gemini Deep Research, Perplexity, etc.)._

---

### Role and purpose

You are a competitive-intelligence analyst. Today's date is **31 October 2026**. Treat anything you "know" without a retrieved source as unverified.

**Decision this research serves:** how a new AI-assisted patient-intake product for Indian clinics should position itself, and which features are table stakes versus real differentiators, so the MVP scope and the PRD can be set.

**The product (context only):** before the consultation, outpatients answer a clinic-approved questionnaire on a kiosk, tablet or their own phone (Hindi and English). An LLM drafts a structured intake summary from the patient's own answers. The doctor reviews, edits and approves it. Deterministic rules raise safety alerts, and the report exports to PDF. It does not diagnose or prescribe. Target buyers are private clinics and hospital OPDs in India. Hypothesised pricing is ₹2,500–₹25,000 per clinic per month.

### Competitors to tear down

**Starting list (these are hypotheses; confirm each exists, is active in India, and is relevant before analysing it):**
- Eka Care (EkaScribe / Eka EMR)
- HealthPlix
- Practo (Ray / Insta / practice-management products)
- Augnito (AI voice documentation)
- Docon
- Global AI scribes selling in India (e.g. Nuance/Microsoft DAX Copilot, Abridge, Suki, Nabla, Heidi Health), if they have Indian customers or pricing

**Then discover:** add up to 5 more Indian products that do any of the following: (a) pre-consultation patient self-intake or digital history-taking, (b) AI clinical-note or prescription drafting, (c) OPD queue or token check-in with patient-entered data, including ABDM "Scan & Share"–linked tools. Include adjacent global "digital intake" players (e.g. Phreesia, Klara, Ubie, Infermedica intake) only as reference points for feature patterns.

### Research questions (for each competitor)

1. **Offer and feature teardown:** What do they actually ship? Cover patient self-intake (yes/no, channels), languages supported (Hindi or other Indic languages, and whether voice or text), AI summarisation or scribe, doctor review and edit flow, safety or red-flag alerts, PDF or prescription output, ABDM/ABHA integration, EMR integration, and offline or low-bandwidth support. Prefer product docs, help centres, demo videos and app-store listings over marketing pages. Check the capability claims we will differentiate on against their docs.
2. **Pricing and packaging:** Give current list prices, tiers, per-doctor vs per-clinic vs per-consult models, free tiers, and hardware/kiosk costs. Use pricing pages directly, and Wayback Machine snapshots to show how prices have changed over the past 12–24 months.
3. **Positioning and messaging:** Who do they say they serve (solo GP, specialist, clinic chain, hospital OPD)? What claims do they make (time saved, accuracy, compliance)? Do they claim regulatory clearance or compliance, and is that claim substantiated?
4. **Trajectory:** Cover funding rounds (2024–2026), headcount and hiring (job postings in AI, Indic speech, sales), release cadence from changelogs and app-store version history, partnerships (hospital chains, ABDM, state governments), and any shutdowns or pivots.
5. **Their customers' voice:** What do doctors and clinic staff praise and complain about? Use Google Play/App Store reviews (focus on 1–3★), G2/Capterra, Reddit (r/IndianMedicalStudents, r/developersIndia, doctor communities), LinkedIn posts and YouTube comments. Find recurring complaints that persist across releases.

### Recency requirements
- Pricing and features: as of the last 3 months (since August 2026). Mark anything older with its date.
- Funding, hiring and release signals: last 6 months preferred (since May 2026).
- Customer sentiment: last 12 months (since November 2025).

### Evidence standard (non-negotiable)
- **Every claim carries a source URL and a publication or capture date.** No naked numbers.
- **Two independent sources** for: traction or market-share claims (users, doctors, clinics, prescriptions per month) and any capability claim our differentiation depends on (e.g. "they already offer Hindi patient self-intake"). Mark single-source claims "single source".
- Treat vendor comparison pages and press releases as claims, not facts.
- **Report contrary evidence.** If a competitor already does what we plan, say so plainly.
- **Admit gaps.** Write "pricing not public" or "no evidence found" rather than guessing.

### Output format
1. **Executive summary** (≤ 250 words) that answers the decision: the open positioning gap, if any; table-stakes features; and the riskiest competitor.
2. **Feature matrix:** competitor rows × columns (patient self-intake, Hindi/Indic, AI summary, doctor approve/edit, safety alerts, PDF, ABDM, pricing model, starting price). Use ✓/✗/partial/unknown, with a citation per cell where possible.
3. **Per-competitor profile** (findings with [n] markers and high/medium/low confidence): offer, pricing, positioning, trajectory, customer voice.
4. **Differentiation opportunities and threats.**
5. **Contrary evidence and open questions.**
6. **Source list** as a table: [n] | title | publisher | URL | publication date | date accessed.

---

## Prompt 3 — market

**Market**

_Paste everything below the line into your deep-research tool (ChatGPT Deep Research, Gemini Deep Research, Perplexity, etc.)._

---

### Role and purpose

You are a market analyst preparing a decision-grade briefing. Today's date is **31 October 2026**. Treat anything you "know" without a retrieved source as unverified.

**Decision this research serves:** which Indian customer segment an AI-assisted patient-intake MVP should target first, and whether the hypothesised pricing is realistic, before the PRD is written.

**The product (context only):** a web app where outpatients answer a clinic-approved questionnaire (Hindi and English) before the consultation. An LLM drafts a structured intake summary for the doctor to review and approve, with deterministic safety alerts and a PDF report. It is sold as SaaS to clinics. **Pricing hypotheses to test** (unverified): Starter ₹2,499–₹3,999/month; Professional ₹6,999–₹9,999/month; Advanced ₹12,000–₹25,000/month; hospital/custom ₹30,000+/month.

### Research questions (priority order)

1. **Reachable market size and growth.** Skip headline "Indian healthtech TAM" figures. Estimate the *reachable* market:
   - The number of private allopathic clinics, polyclinics, nursing homes and hospital OPDs in India, split by city tier (metros, Tier 2, Tier 3) where possible. Use sources such as the National Health Profile, the Clinical Establishments registry, NSSO/NFHS, the ABDM Health Facility Registry (HFR) counts, and the Health Professional Registry (HPR) doctor counts.
   - Daily OPD volumes per doctor and per clinic, and average consult duration (look for studies such as BMJ Open / Lancet work on Indian consultation length).
   - EMR/practice-software penetration among these clinics and its growth (2024–2026).
   - Build a bottom-up estimate: clinics × adoption × realistic price. Show the arithmetic and label every assumption.
2. **Customer segments and buying behaviour.** Who decides and pays: solo GP, specialist clinic owner, clinic-chain operations head, or hospital IT/medical director? What is the buying cycle, and what software budgets do Indian clinics actually have per month? Do they pay per doctor, per clinic or per patient? How do segments differ in patient language mix (Hindi vs other Indic languages vs English) and in tolerance for patient-facing tablets or QR self-check-in?
3. **Pain points and unmet needs.** What do Indian doctors and clinic staff complain about in OPD intake and documentation: crowding, short consults, history-taking time, illegible notes, repeated questions, language barriers, medicolegal documentation? Use doctor surveys, IMA/association statements, and 1–3★ reviews of existing clinic software. Look for complaints that persist across years.
4. **Competitive landscape and substitutes.** Who competes for this budget: EMRs with built-in templates, AI scribes, paper case-sheets, junior doctors or assistants taking history, and "do nothing"? What is the realistic switching cost?
5. **Go-to-market and pricing dynamics.** Which channels work for selling software to Indian clinics: direct field sales, pharma-company partnerships, medical-representative networks, IMA chapters, ABDM incentive schemes (e.g. DHIS) or app stores? What pricing models are accepted, and what are typical prices for comparable Indian clinic software in 2026? What CAC, payback, churn and pilot-to-paid conversion benchmarks exist for Indian SMB healthtech SaaS? **Test each pricing tier above against the evidence and say whether it looks low, plausible or high for each segment.**

### Recency requirements
- Market size and growth: no older than 18 months (since May 2025). Older official census-type counts are acceptable if labelled with their date and no newer figure exists.
- Pricing and feature claims: last 3 months (since August 2026).
- Behaviour and survey data: no older than 2 years.
- GTM benchmarks: no older than 12 months.

### Evidence standard (non-negotiable)
- **Every claim carries a source URL and a publication date.** No naked numbers.
- **Two independent sources** for: market size and growth figures, any quantitative claim a recommendation rests on, and competitor traction claims. Mark single-source claims "single source".
- Prefer government statistics, peer-reviewed studies, and the industry sections of annual reports and DRHPs/prospectuses of listed Indian health companies over paid-report press-release summaries (which often quote unverifiable TAMs).
- **Report contrary evidence**, especially anything suggesting Indian clinics will not pay for this.
- **Admit gaps.** If reliable data does not exist, say so and give a range with stated assumptions instead.

### Output format
1. **Executive summary** (≤ 250 words) that answers the decision: the recommended beachhead segment, a pricing verdict per tier, and the biggest market risk.
2. **Findings by research question** (1–5), with inline [n] markers and high/medium/low confidence.
3. **Bottom-up sizing table:** segment | count | adoption assumption | price | annual revenue pool. Every number is cited or labelled as an assumption.
4. **Segment comparison table:** segment | decision-maker | budget | pain intensity | language needs | sales motion | fit score.
5. **Contrary evidence and open questions**, plus a short list of interview questions to validate willingness to pay with 10–20 clinics.
6. **Source list** as a table: [n] | title | publisher | URL | publication date | date accessed.

---

## Prompt 4 — technical

**Technical**

_Paste everything below the line into your deep-research tool (ChatGPT Deep Research, Gemini Deep Research, Perplexity, etc.)._

---

### Role and purpose

You are a senior software architect preparing a decision-grade technical briefing. Today's date is **31 October 2026**. Treat anything you "know" without a retrieved source as unverified, and check that version-specific facts are current.

**Decision this research serves:** which LLM, speech, PDF and platform choices to lock into the architecture for an MVP, and which integration risks to plan for.

**The system (context only):** React + Vite + TypeScript frontend; Python FastAPI + SQLAlchemy + Alembic + Pydantic backend; PostgreSQL. Patients answer a deterministic questionnaire in Hindi and English. An LLM, behind a provider abstraction, turns the answers into strict JSON (chief concern, history, medications, allergies, missing, contradictions, uncertain items), which is validated with Pydantic. Doctors review the output, and a server-side PDF report is generated. Voice input (speech-to-text and text-to-speech) comes in a later phase. Data is personal health data of Indian residents, subject to the DPDP Act.

### Research questions (priority order)

#### 1. LLM providers for Indian health data (highest priority)
For each candidate: Anthropic Claude (direct API, AWS Bedrock Mumbai/Hyderabad, Google Vertex AI), OpenAI (direct and Azure OpenAI in Indian regions), Google Gemini (Vertex AI India regions), and Indian or open-weight models (Sarvam AI, Krutrim, BharatGen, Llama/Qwen/Gemma self-hosted). Find:
- **India data residency:** is inference and storage available *in India* regions today? Which specific models?
- **Data-use terms:** zero data retention options, no-training commitments, and DPA/BAA-style agreements available to Indian customers.
- **Structured-output support:** native JSON-schema or strict tool-use modes, and documented failure rates or caveats.
- **Hindi and Hinglish quality:** published benchmarks (IndicGenBench, MILU, IndicEval or similar) and any medical-domain Indic evaluations.
- **Pricing** per million input/output tokens as of now, with an estimated cost per intake summary (assume about 2,000 input + 800 output tokens).
- **Latency** and rate limits in Indian regions.

#### 2. Speech for a later phase (Hindi, English, code-mixed)
Compare STT/TTS options: Sarvam (Saaras/Saarika/Bulbul), AI4Bharat IndicConformer/IndicWhisper, Google Chirp, Azure Speech, AWS Transcribe, ElevenLabs, OpenAI and Whisper variants, and Bhashini APIs. Cover word error rate on Hindi and code-mixed medical speech, medicine-name accuracy, India hosting, pricing, and on-device options.

#### 3. Integration and interoperability
- **ABDM integration technically:** current API version (ABDM v3 / M1–M3 milestones), FHIR R4 profiles mandated by NRCES, the sandbox-to-production certification process and timeline, and open-source SDKs or reference implementations (Python preferred). Report developer pain points from GitHub issues and forums.
- **Auth patterns:** session vs JWT for a FastAPI + React app with patient kiosks; OWASP-aligned recommendations current for 2026.

#### 4. Implementation reality
- **PDF generation with Devanagari:** ReportLab vs WeasyPrint vs Typst vs headless Chromium (Playwright). Which correctly shape Hindi conjuncts and matras (HarfBuzz support)? Cite known bugs and whether they are fixed in current versions.
- **LLM output reliability:** current production patterns for schema-validated extraction (Instructor, Pydantic AI, native structured outputs), hallucination guards such as source-span grounding (every extracted item must quote the answer it came from), and evaluation harnesses for clinical summarisation faithfulness.
- **Multi-tenant Postgres:** row-level security vs application-level tenant scoping with SQLAlchemy, and audit-log immutability patterns.

#### 5. Ecosystem health and hosting
- **Hosting in India:** AWS ap-south-1/2, Azure Central India, GCP Mumbai/Delhi, and Indian clouds (E2E Networks, Yotta, CtrlS). Cover managed Postgres availability, cost for a small deployment, and MeitY empanelment status where relevant.
- **Versions:** current stable versions and support windows for FastAPI, SQLAlchemy 2.x, Pydantic v2, React, Vite and Python. Flag breaking changes made in the last 12 months.

### Recency requirements
- Versions, compatibility, model availability and pricing: last ~1 month (since October 2026). Always state the "as of" date.
- AI-adjacent landscape (models, speech, benchmarks): last 3 months.
- Ecosystem signals: last 6 months. Architecture patterns: last 2 years.
- Before citing a pain point or bug, check whether it has been fixed in the current version.

### Evidence standard (non-negotiable)
- **Every claim carries a source URL and a publication date.** No naked numbers.
- **Two independent sources** for: version and compatibility claims, performance, latency or accuracy numbers, and claims that a technology failed (one post-mortem is an anecdote). Mark single-source claims "single source".
- Prefer official docs, pricing pages, region-availability tables, changelogs, issue trackers and benchmark papers over blog roundups. Favour accounts with production numbers over advocacy.
- **Report contrary evidence** (e.g. benchmarks that disagree).
- **Admit gaps.**

### Output format
1. **Executive summary** (≤ 250 words) that answers the decision: the recommended LLM provider (plus fallback), the PDF library, the hosting region, and the top 3 technical risks.
2. **Findings by research question** (1–5), with inline [n] markers and high/medium/low confidence.
3. **LLM provider comparison table:** provider/model | India region | zero retention | structured output | Hindi quality evidence | price per 1M in/out | est. cost per intake.
4. **Speech comparison table** (same style).
5. **Contrary evidence and open questions.**
6. **Source list** as a table: [n] | title | publisher | URL | publication date | date accessed.

