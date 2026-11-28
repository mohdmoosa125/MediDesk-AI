# Deep-research prompt — Market: Indian clinics and OPDs as buyers of AI intake software

_Paste everything below the line into your deep-research tool (ChatGPT Deep Research, Gemini Deep Research, Perplexity, etc.)._

---

## Role and purpose

You are a market analyst preparing a decision-grade briefing. Today's date is **31 October 2026**. Treat anything you "know" without a retrieved source as unverified.

**Decision this research serves:** which Indian customer segment an AI-assisted patient-intake MVP should target first, and whether the hypothesised pricing is realistic, before the PRD is written.

**The product (context only):** a web app where outpatients answer a clinic-approved questionnaire (Hindi and English) before the consultation. An LLM drafts a structured intake summary for the doctor to review and approve, with deterministic safety alerts and a PDF report. It is sold as SaaS to clinics. **Pricing hypotheses to test** (unverified): Starter ₹2,499–₹3,999/month; Professional ₹6,999–₹9,999/month; Advanced ₹12,000–₹25,000/month; hospital/custom ₹30,000+/month.

## Research questions (priority order)

1. **Reachable market size and growth.** Skip headline "Indian healthtech TAM" figures. Estimate the *reachable* market:
   - The number of private allopathic clinics, polyclinics, nursing homes and hospital OPDs in India, split by city tier (metros, Tier 2, Tier 3) where possible. Use sources such as the National Health Profile, the Clinical Establishments registry, NSSO/NFHS, the ABDM Health Facility Registry (HFR) counts, and the Health Professional Registry (HPR) doctor counts.
   - Daily OPD volumes per doctor and per clinic, and average consult duration (look for studies such as BMJ Open / Lancet work on Indian consultation length).
   - EMR/practice-software penetration among these clinics and its growth (2024–2026).
   - Build a bottom-up estimate: clinics × adoption × realistic price. Show the arithmetic and label every assumption.
2. **Customer segments and buying behaviour.** Who decides and pays: solo GP, specialist clinic owner, clinic-chain operations head, or hospital IT/medical director? What is the buying cycle, and what software budgets do Indian clinics actually have per month? Do they pay per doctor, per clinic or per patient? How do segments differ in patient language mix (Hindi vs other Indic languages vs English) and in tolerance for patient-facing tablets or QR self-check-in?
3. **Pain points and unmet needs.** What do Indian doctors and clinic staff complain about in OPD intake and documentation: crowding, short consults, history-taking time, illegible notes, repeated questions, language barriers, medicolegal documentation? Use doctor surveys, IMA/association statements, and 1–3★ reviews of existing clinic software. Look for complaints that persist across years.
4. **Competitive landscape and substitutes.** Who competes for this budget: EMRs with built-in templates, AI scribes, paper case-sheets, junior doctors or assistants taking history, and "do nothing"? What is the realistic switching cost?
5. **Go-to-market and pricing dynamics.** Which channels work for selling software to Indian clinics: direct field sales, pharma-company partnerships, medical-representative networks, IMA chapters, ABDM incentive schemes (e.g. DHIS) or app stores? What pricing models are accepted, and what are typical prices for comparable Indian clinic software in 2026? What CAC, payback, churn and pilot-to-paid conversion benchmarks exist for Indian SMB healthtech SaaS? **Test each pricing tier above against the evidence and say whether it looks low, plausible or high for each segment.**

## Recency requirements
- Market size and growth: no older than 18 months (since May 2025). Older official census-type counts are acceptable if labelled with their date and no newer figure exists.
- Pricing and feature claims: last 3 months (since August 2026).
- Behaviour and survey data: no older than 2 years.
- GTM benchmarks: no older than 12 months.

## Evidence standard (non-negotiable)
- **Every claim carries a source URL and a publication date.** No naked numbers.
- **Two independent sources** for: market size and growth figures, any quantitative claim a recommendation rests on, and competitor traction claims. Mark single-source claims "single source".
- Prefer government statistics, peer-reviewed studies, and the industry sections of annual reports and DRHPs/prospectuses of listed Indian health companies over paid-report press-release summaries (which often quote unverifiable TAMs).
- **Report contrary evidence**, especially anything suggesting Indian clinics will not pay for this.
- **Admit gaps.** If reliable data does not exist, say so and give a range with stated assumptions instead.

## Output format
1. **Executive summary** (≤ 250 words) that answers the decision: the recommended beachhead segment, a pricing verdict per tier, and the biggest market risk.
2. **Findings by research question** (1–5), with inline [n] markers and high/medium/low confidence.
3. **Bottom-up sizing table:** segment | count | adoption assumption | price | annual revenue pool. Every number is cited or labelled as an assumption.
4. **Segment comparison table:** segment | decision-maker | budget | pain intensity | language needs | sales motion | fit score.
5. **Contrary evidence and open questions**, plus a short list of interview questions to validate willingness to pay with 10–20 clinics.
6. **Source list** as a table: [n] | title | publisher | URL | publication date | date accessed.
