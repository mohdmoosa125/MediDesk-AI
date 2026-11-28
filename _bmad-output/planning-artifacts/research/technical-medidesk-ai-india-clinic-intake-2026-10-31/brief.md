# Deep-research prompt — Technical: stack and AI provider choices for a Hindi/English clinical intake app in India

_Paste everything below the line into your deep-research tool (ChatGPT Deep Research, Gemini Deep Research, Perplexity, etc.)._

---

## Role and purpose

You are a senior software architect preparing a decision-grade technical briefing. Today's date is **31 October 2026**. Treat anything you "know" without a retrieved source as unverified, and check that version-specific facts are current.

**Decision this research serves:** which LLM, speech, PDF and platform choices to lock into the architecture for an MVP, and which integration risks to plan for.

**The system (context only):** React + Vite + TypeScript frontend; Python FastAPI + SQLAlchemy + Alembic + Pydantic backend; PostgreSQL. Patients answer a deterministic questionnaire in Hindi and English. An LLM, behind a provider abstraction, turns the answers into strict JSON (chief concern, history, medications, allergies, missing, contradictions, uncertain items), which is validated with Pydantic. Doctors review the output, and a server-side PDF report is generated. Voice input (speech-to-text and text-to-speech) comes in a later phase. Data is personal health data of Indian residents, subject to the DPDP Act.

## Research questions (priority order)

### 1. LLM providers for Indian health data (highest priority)
For each candidate: Anthropic Claude (direct API, AWS Bedrock Mumbai/Hyderabad, Google Vertex AI), OpenAI (direct and Azure OpenAI in Indian regions), Google Gemini (Vertex AI India regions), and Indian or open-weight models (Sarvam AI, Krutrim, BharatGen, Llama/Qwen/Gemma self-hosted). Find:
- **India data residency:** is inference and storage available *in India* regions today? Which specific models?
- **Data-use terms:** zero data retention options, no-training commitments, and DPA/BAA-style agreements available to Indian customers.
- **Structured-output support:** native JSON-schema or strict tool-use modes, and documented failure rates or caveats.
- **Hindi and Hinglish quality:** published benchmarks (IndicGenBench, MILU, IndicEval or similar) and any medical-domain Indic evaluations.
- **Pricing** per million input/output tokens as of now, with an estimated cost per intake summary (assume about 2,000 input + 800 output tokens).
- **Latency** and rate limits in Indian regions.

### 2. Speech for a later phase (Hindi, English, code-mixed)
Compare STT/TTS options: Sarvam (Saaras/Saarika/Bulbul), AI4Bharat IndicConformer/IndicWhisper, Google Chirp, Azure Speech, AWS Transcribe, ElevenLabs, OpenAI and Whisper variants, and Bhashini APIs. Cover word error rate on Hindi and code-mixed medical speech, medicine-name accuracy, India hosting, pricing, and on-device options.

### 3. Integration and interoperability
- **ABDM integration technically:** current API version (ABDM v3 / M1–M3 milestones), FHIR R4 profiles mandated by NRCES, the sandbox-to-production certification process and timeline, and open-source SDKs or reference implementations (Python preferred). Report developer pain points from GitHub issues and forums.
- **Auth patterns:** session vs JWT for a FastAPI + React app with patient kiosks; OWASP-aligned recommendations current for 2026.

### 4. Implementation reality
- **PDF generation with Devanagari:** ReportLab vs WeasyPrint vs Typst vs headless Chromium (Playwright). Which correctly shape Hindi conjuncts and matras (HarfBuzz support)? Cite known bugs and whether they are fixed in current versions.
- **LLM output reliability:** current production patterns for schema-validated extraction (Instructor, Pydantic AI, native structured outputs), hallucination guards such as source-span grounding (every extracted item must quote the answer it came from), and evaluation harnesses for clinical summarisation faithfulness.
- **Multi-tenant Postgres:** row-level security vs application-level tenant scoping with SQLAlchemy, and audit-log immutability patterns.

### 5. Ecosystem health and hosting
- **Hosting in India:** AWS ap-south-1/2, Azure Central India, GCP Mumbai/Delhi, and Indian clouds (E2E Networks, Yotta, CtrlS). Cover managed Postgres availability, cost for a small deployment, and MeitY empanelment status where relevant.
- **Versions:** current stable versions and support windows for FastAPI, SQLAlchemy 2.x, Pydantic v2, React, Vite and Python. Flag breaking changes made in the last 12 months.

## Recency requirements
- Versions, compatibility, model availability and pricing: last ~1 month (since October 2026). Always state the "as of" date.
- AI-adjacent landscape (models, speech, benchmarks): last 3 months.
- Ecosystem signals: last 6 months. Architecture patterns: last 2 years.
- Before citing a pain point or bug, check whether it has been fixed in the current version.

## Evidence standard (non-negotiable)
- **Every claim carries a source URL and a publication date.** No naked numbers.
- **Two independent sources** for: version and compatibility claims, performance, latency or accuracy numbers, and claims that a technology failed (one post-mortem is an anecdote). Mark single-source claims "single source".
- Prefer official docs, pricing pages, region-availability tables, changelogs, issue trackers and benchmark papers over blog roundups. Favour accounts with production numbers over advocacy.
- **Report contrary evidence** (e.g. benchmarks that disagree).
- **Admit gaps.**

## Output format
1. **Executive summary** (≤ 250 words) that answers the decision: the recommended LLM provider (plus fallback), the PDF library, the hosting region, and the top 3 technical risks.
2. **Findings by research question** (1–5), with inline [n] markers and high/medium/low confidence.
3. **LLM provider comparison table:** provider/model | India region | zero retention | structured output | Hindi quality evidence | price per 1M in/out | est. cost per intake.
4. **Speech comparison table** (same style).
5. **Contrary evidence and open questions.**
6. **Source list** as a table: [n] | title | publisher | URL | publication date | date accessed.
