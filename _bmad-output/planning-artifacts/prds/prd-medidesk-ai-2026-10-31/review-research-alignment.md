# Review: PRD rev 2 vs research reports [T] [D] [C]

Scope: `prds/prd-medidesk-ai-2026-10-31/prd.md` (rev 2) and `addendum.md`. Checked against `research/technical-…/report.md` [T], `research/domain-…/report.md` [D] and `research/competitive-…/report.md` [C]. This was a read-only review: no project file was changed. Line numbers refer to prd.md as of 2026-11-18.

Verdict: The PRD gets most of the load-bearing research facts right: DPDP phase dates, CERT-In 6 h and 180 days, the 72 h Board report, the 1-year logs, the Bedrock India route, the clinical WER spread, the IMC 3-year and 72-hour rules, and "not a statutory e-signature". It still needs one revision pass before it can be called research-faithful. That pass covers a few misstatements (the cross-region profile ban, certificate lifetimes, the HPR ID, the CDSCO class range), several mis-sectioned `[D §5]` tags, no re-check dates for facts the reports already mark as stale, and some missing research rules and caveats (Sarvam retention and accuracy, phishing-resistant MFA, the incident export, SDF duties, the SPDI written-consent question, and the STT benchmark design).

Counts: 0 critical · 4 high · 16 medium · 14 low (34 findings).

---

## High

- **[high]** Time-sensitive facts have no re-check dates, and §0.1 understates how stale they are (§0.1 line 31; §6; §9.1–9.4; §10; FR-74; §15). The PRD says: "cloud/model claims to re-check by 2026-12-01 [T Staleness], DPDP commencement by January 2027 and before 2027-05-13". The reports say more. [T Staleness] marks five items as **already due**: the Azure South India model list, FastAPI native SSE, the Let's Encrypt 45-day plan, the DPDP Rules phases, and the CERT-In Directions ("confirm no 2025–26 amendment"). [D Staleness] marks six items as **already stale**: CERT-In, DHIS, the final status of NABH DHS 2nd ed., "DPDP cross-border restrictions: none notified", "SDF designations: none", and Hindi speech-recognition accuracy. The PRD relies directly on four of these: §9.1 cross-border, §9.2 CERT-In, §10 Let's Encrypt, and the §4.15 WER basis. [C §13] also dates hosted-LLM residency for re-check by 2027-02. That is later than T's 2026-12-01, so the earlier date should win. *Fix:* replace the line-31 sentence with a "Re-check register" table in §0.1, and point each dependent PRD statement to its row:

  | Fact relied on (PRD location) | Source | Re-check by |
  |---|---|---|
  | CERT-In Directions 2022: 6 h, 180-day logs, NTP (§9.2, FR-79) | T, D | **overdue**: re-check before legal review |
  | DPDP phases and possible 12-month compression (§9.1) | T (overdue), D 2027-01-12, C before 2027-05-13 | **overdue** per T; immediately if gazetted |
  | DPDP s.16 cross-border: no country restricted (§9.1) | D | **overdue** |
  | SDF designations: none (§9.1, see the SDF finding) | D | **overdue** |
  | Hindi STT accuracy figures (§4.15, FR-60) | D | **overdue** |
  | Let's Encrypt 64/45-day schedule (§10, FR-76) | T | **overdue** |
  | FastAPI native SSE (FR-64 push, planned) | T | **overdue** |
  | Azure South India model list (§6 fallback) | T | **overdue** |
  | Bedrock `in.anthropic.claude-sonnet-5` profile; Bedrock India price (FR-74, §7.4, OQ3) | T | 2026-12-01 |
  | Anthropic direct API `inference_geo` = global/us only (FR-74) | T | 2026-12-01 |
  | Sarvam retention, zero-retention scope, ₹0.49/min (§6, OQ13) | T | 2026-12-01 |
  | Indic-Transcribe-Flex WER and licence (OQ13) | T | 2026-12-01 |
  | Google Chirp 3 asia-south1 (disputed) | T | 2026-12-01 |
  | OpenAI India inference residency (C [77] says launched; T [15] says transcription is processed in the US/EU) | C vs T | 2026-12-01 |
  | NMC memo: ABDM HMIS mandatory for medical colleges (§6) | D | 2027-01-17 |
  | Scan & Share figures | C, D | 2027-01 |
  | CDSCO MDSW guidance: exclusion, alert/triage scope (§9.4) | D 2027-02-14; C before 2027-05-13 | 2027-02-14 |
  | NHA–EkaCare scribe, TatvaPractice pre-visit intake (§1 positioning) | C | 2027-02 |
  | NMC 2023 regulations in abeyance (§9.3) | D | 2027-04-23 |
  | NHS England ambient-scribe guidance (voice rules) | D | 2027-06-04 |

  Add one sentence: "No research-derived statement in §9 may be used for a contract, legal opinion or go-live decision after its re-check date until it has been re-verified against a primary source."

- **[high]** FR-74 bans the very profile type it approves (FR-74 line 931). The PRD says: "**[Planned]** … refuses to use it if any lies outside India; global or cross-region profiles are never used [T §2]." But the approved route is itself a *geographic cross-region* profile. [T §2] describes "Bedrock, India geo profile `in.anthropic.*` … routes to Mumbai and Hyderabad only; **no in-Region option**". [T R5] says "Never use `global.*` profiles", and [C §7] says "India-only cross-region inference (Mumbai and Hyderabad)". Read literally, the planned start-up check would block the only approved route. *Fix:* reword as: "At start-up, the system calls `GetInferenceProfile` from the source region and refuses to use the profile if any destination region lies outside {ap-south-1, ap-south-2}. `global.*` profiles are never used [T §2 / R5]."

- **[high]** Sarvam is recommended without the caveats the reports attach to it, and a conflict between the reports is not surfaced (§6 line 1076; OQ13; addendum B2). The PRD says: "otherwise Sarvam, after written zero-retention, no-training and contract terms". The addendum says "Sarvam `saaras:v4` (hosted India, ₹0.49/min, retention unclear)". The reports say more:
  - Retention is not unclear. T §1.2 says "**Workspace data is kept indefinitely until an Owner sets a period.** Zero retention … can be set for 'Model APIs'; the page does not say whether STT is included."
  - The training terms are disputed (T Contrary evidence).
  - No DPA was found (T §2).
  - Sarvam is not OpenAI-compatible. It needs a native adapter (T R1), but the PRD lists only an `openai_compatible` adapter as built.
  - C §5, on real Indian OPD and ward audio: "Sarvam 39.0%" Hindi WER, and "About 39% of Sarvam's Hindi errors were insertions of words not spoken". T R2 recommends Sarvam for hospitals without a GPU on vendor and benchmark evidence. C measured it among the weaker engines on clinical audio. (C does not state which Sarvam model version it tested.)

  *Fix:* in §6 and OQ13 add: "Sarvam caveats: data is kept indefinitely by default until an Owner sets a period; whether zero retention covers STT is unconfirmed; training terms are disputed; no DPA found; it needs a native adapter (not OpenAI-compatible) [T §1.2, §2, R1]. On real Indian clinical audio Sarvam measured 39% Hindi WER, with about 39% of errors being inserted words [C §5]. It must pass FR-60 like any other engine." In the addendum, replace "retention unclear" with the T wording. Choosing between Sarvam and a self-hosted engine stays a human decision (OQ13).

- **[high]** The speech acceptance test is internally inconsistent and leaves out the method the reports give (FR-60 line 793; SM-13 line 1283; §11.2 item 11).
  - The PRD gives three different language sets: FR-60 says "about 200 synthetic Hindi and English clips", SM-13 says "about 200 synthetic Hindi clips", and §11.2 #11 says "Hindi (and regional)". D Approvals 9 says "Hindi and the regional language".
  - Code-mixed speech is missing. [C §5] says models fail on code-mixed speech; [C V6] says "accept code-mixed Hinglish".
  - There are no silence or noise-only clips, although Whisper hallucinates on silence [T §1.4, [38]] and C found insertion-heavy errors [C §5].
  - No candidate engines are listed. T Open risk 1 says "compare Indic-Transcribe-Flex, IndicConformer, Sarvam and Whisper-turbo on WER *and* keyword WER". C V7 adds EkaCare's open-weight Parrotlet and says "benchmark … on OPD-like audio".
  - The PRD does not repeat the warning "Do not choose an engine on published WER alone" (T Contrary evidence), or that clinical audio is "3–5× worse" than clean benchmarks [C §5].

  *Fix:* rewrite FR-60's first two consequences as follows. "The test set is about 200 synthetic clips [T Open risk 1] in English, Hindi, code-mixed Hinglish and (once chosen) the regional language. It includes drug names, dosages, numbers, noisy-hall audio, and silence-only and noise-only clips, spoken by a mix of genders, ages and literacy levels. Candidates include at least Indic-Transcribe-Flex, IndicConformer-600M, Sarvam `saaras:v4` and Whisper-large-v3-turbo (baseline) [T Open risk 1; C V7]. Results report WER, keyword error rate on medicine names and numbers, insertion rate, and output on silence/noise clips (which must be empty). They are reported overall and split by gender, age band and literacy. Published vendor WER is never sufficient [T Contrary evidence; C §5]." Make SM-13 and §11.2 #11 match. The pass threshold stays a human decision (OQ14).

## Medium

- **[medium]** Certificate lifetimes are attributed to all public certificates when they are Let's Encrypt defaults (§10 line 1185). The PRD says: "Public certificate lifetimes shorten to 64 days in February 2027 and 45 days in February 2028". T §3.3 says that is *Let's Encrypt's default*. The CA/Browser Forum maximums (SC-081) are "200 days from 15 March 2026, 100 days from 2027, and 47 days from 2029". T also says: "Clients should renew at about two-thirds of the lifetime, so a fixed 60-day renewal schedule will break". *Fix:* write "Let's Encrypt's default lifetime falls to 64 days in February 2027 and 45 days in February 2028; the CA/Browser Forum maximum falls to 100 days in 2027 and 47 days in 2029 [T §3.3]. Renewal is automatic at about two-thirds of the certificate's lifetime, never on a fixed calendar schedule [T R8]."

- **[medium]** The TLS expiry warning would fire on every healthy renewal cycle (FR-49 line 695). The PRD says: "TLS certificate expiry (warning at 30 days)". With the 45-day certificates T describes, renewal happens at about day 30 (two-thirds), so a fixed 30-day warning would be active for the whole first two-thirds of every normal cycle. *Fix:* "TLS certificate: days remaining, and a warning when renewal is overdue (less than one-third of the certificate's lifetime remains) or the last renewal attempt failed [T §3.3 / R8]."

- **[medium]** FR-70 misreads D F2 and only partly delivers the evidence it requires (FR-70 line 899; §9.3 line 1156). The PRD says: "**[Planned]** Record the clinician's medical council registration number on approval and print it [D §4 / F2]". D F2 actually says: "Each approved version stores the approver ID, **HPR ID (when available)**, an NTP-synced time, the authentication method, and a **SHA-256 hash of both the canonical content and the PDF**. The hash appears in the audit export so it can support a BSA s.63 certificate." The PRD hashes only the canonical content (FR-70), and the addendum confirms the PDF hash is "not built". It does not say the fingerprint goes into the audit export. *Fix:* replace that FR-70 consequence with "**[Planned]** Store the approver's HPR ID when available [D §4 / F2; D H1]; whether to also print a council registration number is a hospital decision." Add "**[Planned]** Also store the SHA-256 of the generated PDF bytes. The approval Audit Event and the FR-47 CSV export include the fingerprint(s) and the authentication method, so the hospital can issue a BSA 2023 s.63 certificate [D §4 / F2]."

- **[medium]** §9.4 drops qualifiers from the CDSCO research (§9.4 lines 1159–1161).
  - The PRD says: "Software is a regulated device in India". D §2 says S.O. 648(E) covers software "intended for diagnosis, prevention, monitoring, treatment or alleviation of disease".
  - The PRD says: "records and communication software is excluded". D says the exclusion applies "**where their functions are limited to** scheduling, billing, storage, validation, communication or management". MediDesk's alerting means its functions are not so limited.
  - The PRD says: "deterministic Safety Alerts — medium to high (likely Class A/B if in scope)". D says "likely Class A/B as 'informs clinical management', **or B/C if it 'drives' the next step**".
  - The PRD leaves out the other expectations D §2 lists: lifecycle documentation, an SBOM (present as NFR-10), cybersecurity, a statement of MeitY-empanelled hosting for SaaS, AI drift monitoring, and change protocols. It also leaves out the consequence that, if classed as a device, licensing has been mandatory for Class A/B since 1 Oct 2022 [D §2].

  *Fix:* restate these points with D's qualifiers ("limited to", "A/B, or B/C if it drives the next step", all marked as inference). Add a bullet: "If in device scope: licensing under MDR 2017 (Class A/B from the State Licensing Authority), lifecycle documentation, SBOM, cybersecurity and AI-drift monitoring are expected [D §2]."

- **[medium]** Several citation tags point to the wrong section (lines 97, 814, 1164, 716, 871).
  - `[D §5 / E1]` and `[D §5 / E1–E3]`: D §5 covers CERT-In and AI ethics. The Telemedicine Practice Guidelines are in **D §4**, and staff messaging is in **D §6**.
  - Line 716 `[T §3]` for secure-context microphone access: this is **T §1.5** (and R3). T §3 is security practice.
  - Line 871 `[T §3.1; C §10 / A1]` for a phishing-resistant factor: T §3.1 covers TOTP only. The phishing-resistant requirement comes from **C §7** (NIST 800-63B-4) and C A1. Technical Admin coverage comes from **T R6**.

  *Fix:* lines 97 and 1164 → `[D §4 / E1]`; line 814 → `[D §4, §6 / E1–E3; T §4 / R10]`; line 716 → `[T §1.5 / R3]`; line 871 → `[T R6; C §7, §10 / A1]`.

- **[medium]** The PRD uses D4 for something D4 does not say, and a conflict between D4 and C V5 is left unresolved (FR-56 line 760; FR-35; FR-54). The PRD says: "**[Planned]** The same check prompt applies to numbers and durations entered by voice [D §6 / D4]". D4 says: "Numbers, medicine names and allergy answers given by voice are flagged 'from voice — check' **in clinician review**." That is a reviewer-side flag, not a patient prompt. The PRD instead shows every voice answer to clinicians as "Voice — patient confirmed" (from C V5). Under FR-58, number and duration Questions cannot be answered by voice anyway. *Fix:* re-cite FR-56's planned bullet to `[T R3]` (the "Please check the medicine names" prompt) and scope it to numbers spoken inside text answers. Add a planned FR-35 consequence: "Voice answers to medicine and allergy Questions, and numbers within voice answers, show 'Voice — check' in clinician review [D §6 / D4]." The final label wording is a human decision (D4 vs C V5); log it in §16.

- **[medium]** Phishing-resistant MFA is "Planned" with no decision on whether it gates the pilot (FR-67 line 871; NFR-8; §11.2 item 9). [C §7 / A1] (high confidence) says: "NIST SP 800-63B-4: AAL2 must offer at least one phishing-resistant option. OTP, including TOTP, is **not** phishing-resistant", and recommends offering "a WebAuthn security key or device passkey". The PRD never names WebAuthn (only the addendum does), and §11.2 #9 accepts TOTP alone. *Fix:* in FR-67, name it: "a WebAuthn security key or platform passkey is offered as a phishing-resistant factor [C §7, §10 / A1]". Add an Open Question: "Is a phishing-resistant factor (WebAuthn) required before the pilot, or only offered?" (owner: hospital IT and product owner; needed by go-live). This needs a human decision.

- **[medium]** Recovery-code storage is called "equivalent", but the report says otherwise, and the admin-reset notification is missing (FR-66 lines 860–862; addendum B2 line 28). The addendum says: "8 recovery codes stored as SHA-256 hashes. The research suggested 10 scrypt-hashed codes and AES-GCM; **either meets the PRD**." T §3.1 says recovery codes are "Stored **hashed with a password-hashing algorithm** and a ≥ 32-bit salt when under 112 bits of entropy [66][67]" (ASVS/NIST). T R6 says "an MFA reset by an admin is audited **and notifies the user**". *Fix:* in FR-66, write "Recovery codes are stored only as salted password-hashes (scrypt), or as SHA-256 only if each code carries ≥ 112 bits of entropy [T §3.1 / R6]. An admin reset of Two-Step Sign-In is audited and the user is told at their next sign-in [T R6]." Delete "either meets the PRD" from the addendum.

- **[medium]** The SPDI "written consent" duty is stated but never squared with the tap-to-accept consent (§9.1 line 1140; FR-18). The PRD itself says the SPDI Rules "treat medical records and biometrics as sensitive data needing written consent". D §1 adds that the SPDI Rules "still bind private hospitals and vendors" until s.44(2) commences (better view: 13 May 2027), and D's cross-topic insight 2 says to build to "written or explicit consent". FR-18 records an on-screen accept. *Fix:* add to §11.2 item 1 and OQ2: "whether an on-screen accept (Consent Record with notice version, language, time and channel) satisfies the SPDI Rules' written-consent requirement until s.44(2) commences [D §1]." This needs a human (counsel) decision.

- **[medium]** If the 12-month DPDP compression was notified, the core duties already apply, but the PRD treats it as a go-live item (§9.1 line 1139; OQ2). The PRD says: "no notification was found — re-check by January 2027 (Open Question 2)", with OQ2 needed by "Go-live". D §1 says: "**Re-check this.** If it was notified, the core duties would already apply from Nov 2026." D's Staleness map says to re-check "immediately if MeitY gazettes the 12-month compression", and that the proposal was "at least for Significant Data Fiduciaries". *Fix:* append to the §9.1 Dates bullet: "If it was notified, the core duties (notice, security, breach, children, rights) have applied since 13 November 2026 [D §1]; the proposal may cover only SDFs." In OQ2, split out "Was the 12-month compression gazetted?" with Needed by = "before any processor contract or real-data use".

- **[medium]** Significant Data Fiduciary (Rule 13) duties are missing entirely (§9.1). D §1 says SDF duties are "a DPIA and an audit every 12 months, checks that algorithmic software does not put Data Principals' rights at risk, and possible localisation", that "No designations have been notified" and "One low-reliability blog expects large hospital chains to be designated". D also says MeitY floated cross-border restrictions for SDFs. *Fix:* add a §9.1 bullet: "**SDF:** none designated as of 2026-11-18 (stale; re-check). If the pilot hospital is designated, it owes a DPIA and a 12-monthly audit, checks that algorithmic software (including AI drafting) does not put Data Principals' rights at risk, and possibly data localisation [D §1]." Add it to OQ2.

- **[medium]** FR-79 omits the product capability D requires and mislabels a sourced figure (FR-79 line 970).
  - D B4: "The product can export the affected-patient list and data categories for an incident's time window." This is not in the PRD.
  - The vendor notice "within 2 hours `[ASSUMPTION]`" comes from D B6 ("target ≤ 2 h, so the 6-h CERT-In window can be met"), so it is sourced, not an assumption.
  - CERT-In accepts partial information first [D §5; T §3.2], which the PRD does not mention.
  - The PRD does not say that the DPDP Rule 7 breach duty applies from 13 May 2027, with CERT-In and SPDI in force now [D §1; T §3.2].

  *Fix:* add the consequence "**[Planned]** A Facility Admin can export, for a chosen time window, the list of affected Patients and data categories touched, without clinical text; the export is audited [D B4]." Change the tag to `[D B6]` and remove the item from the §16 index. Add "an initial CERT-In report may be partial and completed later [D §5]".

- **[medium]** The lawful guardian for adults, persons with disability, and the child-data purpose limit are cited but have no FR (§9.1 line 1144; FR-18; FR-27). §9.1 cites `[D §1 / A6–A7]`, but no FR implements them:
  - A7: "For adults with a lawful guardian, the respondent role 'lawful guardian' is captured together with a reference to the appointment document".
  - The Removal of Difficulties Order 2026 now reads s.9(1) as "child or person with disability" [D §1].
  - A6: "A child's data … is excluded from analytics, AI-quality datasets and any non-care purpose" (D marks it ◐ "to enforce").

  *Fix:* add to FR-27 "**[Planned]** Respondent role 'lawful guardian' for adults, with a reference to the appointment document [D A7]". Add to NFR-11 "**[Planned]** Data of Patients under 18 is excluded from analytics, AI quality datasets and any non-care use [D A6]".

- **[medium]** There is no code-mixed (Hinglish) voice path (FR-53 line 733). The PRD says: "The transcription language is the session language, never auto-detected [T §1.4]". T R3 says "Fixed `language` per session language. **Use code-mix or `auto` only when the patient chooses Hinglish**", and Sarvam has a `codemix` mode [T §1.2]. C V6 says "accept code-mixed Hinglish. Do not auto-detect language mid-answer." *Fix:* add "If the Patient chooses Hinglish (or a mixed option), the engine's code-mix mode is used; language is never auto-detected otherwise [T R3; C V6]." Whether Hinglish is offered as a session language is a human decision (OQ1).

- **[medium]** FR-74's testable enable gate does not check the processor terms §9.1 requires (FR-74 line 929). The gate checks only "written approval and data processing agreement reference" plus a passing quality run. D C1 says the hosted LLM "is allowed only with a contract, **zero data retention, no training, and a recorded data-location region**". C H1 says the region is "recorded in Facility settings next to the DPA reference". *Fix:* "A Facility Admin can enable a Hosted AI Provider only after recording: the hospital's written approval, the DPA reference, the data-processing region(s), and confirmation that zero data retention and no training are contracted [D C1; C H1]; the Facility AI screen shows these values."

- **[medium]** Voice answers do not record which engine produced them (FR-54 line 742). The PRD stores "Input Mode voice and a link to the transcript". T R3 says to store "`input_mode=voice`, **the engine, the model** and a confirmed flag". C V5 says "with `input_mode=voice` and the speech model and version". D3 says to store "whether the patient edited the transcript". FR-60 says "any engine or model change needs a new run", which cannot be audited per answer without this. *Fix:* "The Original Answer (or its linked transcript) records the Speech-to-Text Provider, model and version, and whether the confirmed text differs from the transcript [T R3; C V5; D D3]."

## Low

- **[low]** Sourced figures are tagged `[ASSUMPTION]` (FR-57 line 768; FR-60 line 793; FR-79 line 970; §16). "default at most 72 hours" comes from T R4 ("at most **72 h**"); "about 200 synthetic … clips" comes from T Open risk 1; "within 2 hours" comes from D B6. *Fix:* replace each tag with the citation, and in §16 list them as "research-derived defaults" (or delete them from the index).

- **[low]** "Extended thinking" is the wrong term (FR-74 line 927). The PRD says "with extended thinking off". T §2 says "Sonnet 5 runs **adaptive** thinking by default; send `"thinking": {"type": "disabled"}`". The PRD also never names the model, though OQ3 assumes one. *Fix:* "Claude Sonnet 5 via the `in.anthropic.claude-sonnet-5` profile …, with thinking disabled (`thinking: {type: disabled}`; adaptive thinking is the default) [T §2 / R5]" (as the addendum already says).

- **[low]** The WER range is understated (§4.15 line 709). The PRD says: "from about 18% to over 70% depending on the engine". C §5 gives 18.5% (Gemini-2.5-pro), 39.0% (Sarvam), 71.7% (Whisper-large-v3) and **85.6% (Google STT)**. *Fix:* "from about 18% to about 86% (Google STT) on real Indian ward and OPD audio, 3–5× worse than clean benchmarks [C §5]".

- **[low]** The clip limit departs from C V2 without saying so (FR-53 line 732). The PRD cites `[C §10 / V2]` for tap-to-talk and `[T R3]` for "at most 30 seconds". C V2 says "stop on ~2 s silence or tap; hard cap ~60 s". The PRD has no silence auto-stop. *Fix:* note "30 s cap per T R3 (Sarvam REST < 30 s; Indic-Transcribe trained on ≤ 30 s), stricter than C V2's ~60 s". Decide (human) whether to add C V2's ~2 s silence auto-stop.

- **[low]** "Voice for text Questions only" diverges from C V1 without a recorded decision (FR-58 line 776). C V1 says "Closed questions map speech to the listed options ('haan/nahin', option labels)". The PRD refuses voice for choice and yes/no Questions while citing V1 for a different point. *Fix:* add an `[ASSUMPTION]`/decision note: "Voice is not offered on closed Questions in the pilot (C V1 suggests mapping speech to options; deferred to reduce mis-mapping risk)", and index it in §16.

- **[low]** "No read-aloud" contradicts two research recommendations without citing them (§12 line 1234). D D3 says the transcript is "shown back (**and read aloud where possible**)". D D1 says the patient "sees **and hears**" the voice notice. C V3 says "Offer optional spoken read-back for low-literacy users". *Fix:* keep the non-goal if chosen, but cite the trade-off: "`[ASSUMPTION]` — D D1/D3 and C V3 recommend spoken read-back for low-literacy users; deferred for the pilot; staff read-back (FR-27) is the mitigation." This needs a human decision.

- **[low]** The retention floor's anchor differs from the source (FR-80 line 979; NFR-13). The PRD says "3 years from the last Encounter". D F5 says "a minimum of 3 years **from the visit**", based on IMC's "3 years from the start of treatment" for *indoor* records, used as an OPD floor by *inference*. *Fix:* "at least 3 years from each visit (from the last Encounter for Patient-level data) — a MediDesk floor inferred from the IMC 2002 indoor-record rule; no national OPD period exists [D §4 / F5]".

- **[low]** §9.5 presents a planned feature as built, and FR-18 has a wrong cross-reference (§9.5 line 1165; FR-18 line 413). §9.5 cites "(FR-18 'no AI' choice)" as the ICMR mitigation, but FR-18 marks it **[Planned]** (§0.2: "AI-only opt-out: Planned"). FR-18 says "(§9.2 children's data)", but children's data is in §9.1. *Fix:* "(FR-18 'no AI' choice, **[Planned]**)" and "(§9.1 children's data)". Re-cite the FR-18 planned bullet as `[D §5; D A4]`.

- **[low]** Keeping logs in India is presented as covering the legal duty, when the law is disputed (NFR-23 line 1068). D B3 is "M (disputed)": "One reading: a copy must be kept in India. Another reading: logs may be held abroad if they can be produced within a reasonable time." T §3.2 cites the CERT-In FAQ allowing logs abroad. *Fix:* add "Storing logs in India is MediDesk's policy; whether CERT-In requires it is disputed [D §5 / B3]". Add D's open question 8 ("must a copy of the logs stay in India?") to OQ15.

- **[low]** Some of D's open questions are missing from §15. Not carried over: D Q10, NABH DHS 2nd edition / 6th-edition hospital standards and EMR rules on authentication, abbreviations and retention [D §4]; D Q11, whether the NHA Health Data Management Policy binds a non-ABDM vendor [D §3]; and D Q3's contract terms for s.8(2) with a foreign LLM provider. §9.1 also states "Pseudonymised AI text remains personal data" as fact, while D marks it as *inference* and an open question. *Fix:* add OQ rows for NABH and HDM policy (owner: hospital and counsel). Mark the §9.1 bullet "(inference; conservative stance — counsel to confirm, D Q3)".

- **[low]** Metrics do not support C C4 even informally (SM-1, SM-4, SM-9). C C4 says to "Pilot test chat vs one-per-screen for completion rate, time, abandonment, and 'needs help' rate, split by age and channel". §13.2 defers A/B tests, but the metrics do not split by view. *Fix:* add "and by view (Chat View / One Question Per Screen)" to the SM-1, SM-4 and SM-9 split lists.

- **[low]** The CERT-In 2025 audit-policy guidelines are not reflected (NFR-27). D §5 (low-medium) says they "reportedly require annual audits by empanelled auditors" and make "MeitY's 282-control checklist mandatory for critical applications that handle sensitive data". NFR-27 requires a single assessment before go-live. *Fix:* add "Whether annual re-audits apply under CERT-In's 2025 audit policy guidelines is for counsel and hospital IT to confirm [D §5]." This needs a human decision.

- **[low]** The voice cost is not reconciled with the cost target (§7.4 line 1098; SM-11). The PRD targets AI cost under ₹2 per Encounter. T §1.2 estimates "A 15-question voice intake (about 5 min of audio) costs about ₹2.5" on Sarvam, and SM-11 adds speech to the cost. *Fix:* add to §7.4 "Hosted STT estimate: about ₹2.5 per fully voiced intake on Sarvam (arithmetic from list price; re-check) [T §1.2]", and say whether the ₹2 target covers AI only.

- **[low]** ABDM readiness items are incomplete, and the addendum mis-quotes a hardware figure (§6 line 1077; addendum B2).
  - §6 omits D H1's facility `hfr_id` and user `hpr_id`, and D H4: "does not act as an HIP or HIU itself until it has passed ABDM sandbox exit (functional test plus a WASA by a CERT-In-empanelled auditor)".
  - The addendum's "~9 GiB GPU" for Indic-Transcribe-Flex is the batch-8 throughput figure ("1 h of audio in 48 s using 9.2 GiB GPU memory (batch 8)"). T R2's guidance is "a GPU with ≥ 8 GB", which is *inferred, not measured*.

  *Fix:* add "HFR/HPR IDs" and the H4 rule to §6. In the addendum, write "4.6 GB fp16 checkpoint; 9.2 GiB at batch 8; ≥ 8 GB GPU suggested (inferred) [T §1.1, R2]".

---

## Checked and consistent (no change needed)

- DPDP phase dates: 13 Nov 2025 notification, Board immediately, Consent Managers 13 Nov 2026, core duties 13 May 2027 [D §1; C §7].
- Breach: patients and Board "without delay", detailed report in 72 h, in parallel with CERT-In 6 h [D §1].
- CERT-In: 6 h, 180-day rolling logs, NIC/NPL NTP, point of contact [D §5; T §3.2].
- 1-year log retention covering CERT-In's 180 days [D B1; T R7].
- IMC 2002 still operative, NMC 2023 in abeyance, 3-year indoor records and copies within 72 h [D §4].
- Password + MFA approval is not an IT Act e-signature; PDF wording "Approved electronically by <name> via authenticated system login" [D F4].
- Children's exemption "to the extent necessary" [D §1].
- ABDM mandatory only for NMC colleges and attached hospitals [D §3].
- Bedrock India route, `GetInferenceProfile`, never `global.*` (addendum), Anthropic direct API and Vertex have no India processing, cost of about $0.012–0.018 per intake with India pricing unverified [T §2 / R5].
- TOTP RFC 6238, 30 s, ±1 step, replay blocked, encrypted secrets [T §3.1].
- Tap-to-talk, confirm before save, safety rules on confirmed text only, 3-failure fallback, no voiceprints, audio not stored by default [T R3–R4; D D2, D6, D8; C V3–V4].
- Backups: PITR plus nightly dump, encrypted off-server copy, restore drill before the pilot and quarterly [T R9].
- Staff-only chat replacing WhatsApp [D E1; C T1–T3].
- The §11.2 approvals checklist covers all 11 items of D's pre-pilot checklist.
