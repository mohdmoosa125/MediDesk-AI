---
title: "Technical research: voice (STT), hosted LLM, on-prem security and staff messaging for MediDesk AI"
type: technical
intent: run (native, parallel web research)
status: complete
date: 2026-11-18
updated: 2026-11-18
author: Mary (bmad-agent-analyst) via bmad-deep-recon
decision: "Lock the voice (M8) adapter design, the hosted-LLM route to propose to a hospital, the M9 security controls (MFA, TLS, logs, backups) and the staff-messaging transport"
claims_ledger: "15 tracked claims: 8 verified, 6 unverified, 1 disputed (recon_kit tally of .memlog.md)"
---

# Technical research: voice, hosted LLM, security and staff messaging for MediDesk AI

**As of 18 November 2026.** All sources were accessed on 2026-11-18. Four research assistants did the search. The lead then re-read five sources that the recommendations depend on: the Bedrock Sonnet 5 model card, Sarvam's data-retention page, the Speaches speech-to-text docs, the Indic-Transcribe-Flex model card, and vLLM's speech-to-text docs. Confidence labels: **H** = primary source, re-read or unambiguous. **M** = primary source read through a summary, or a credible secondary source. **L** = search snippet, a single secondary source, or a vendor's own benchmark. **UNVERIFIED** means no source was retrieved during this run.

Model availability and prices in this report change monthly. Re-check every cloud or model claim before a contract or a go-live (see the staleness map).

---

## Executive summary

1. **Speech-to-text (STT): write one adapter that speaks the OpenAI `/v1/audio/transcriptions` format, plus one native Sarvam adapter.** The OpenAI format is served by:
   - Speaches (faster-whisper) [33];
   - vLLM, for Whisper, Canary and others [37];
   - whisper.cpp, with a route flag [35][36] (L);
   - OpenAI itself.

   The models that are most accurate on Hindi and Hinglish do not ship with an OpenAI-compatible server: Indic-Transcribe-Flex [21] and IndicConformer [20]. MediDesk would need a small "sidecar" service that serves them on that same route. Sarvam (`saaras:v4`) is the strongest Indian *hosted* option. It covers English plus 22 Indic languages, has a code-mix mode and costs ₹0.49/min [1][2]. Its API is its own format, not OpenAI's.
2. **Do not use plain Whisper for Hindi in production.** Third parties measure zero-shot large-v3 at roughly 27–62 % word error rate (WER) on Hindi [27] (M). Whisper also invents text during silence: about 1 % of transcripts contained hallucinated phrases, and 38 % of those were harmful [38]. The AP found similar invented text in clinical use [39]. Indic-specific models report far lower Hindi WER: Indic-Transcribe-Flex reports 4.1 on its own benchmark (L) [21], and IndicWhisper scored 10.3 on Kathbath [24]. Spontaneous, noisy speech is still much harder than read speech [25].
3. **Voice on patients' own phones needs HTTPS.** The browser exposes the microphone only in a "secure context" [17]. A plain `http://<LAN-IP>` address will not work. The practical fix is a real domain with a publicly trusted certificate issued through the ACME DNS-01 challenge, plus internal DNS that points that name at the hospital server (split-horizon DNS). Certificates will soon last only about 45 days, so renewal must be automatic [77][78].
4. **Hosted LLM: propose Claude Sonnet 5 on Amazon Bedrock through the India geographic inference profile `in.anthropic.claude-sonnet-5`.** That profile routes only between Mumbai and Hyderabad [42] (H). Bedrock gives model providers no access to prompts or completions [46], supports structured outputs [42], and lists no abuse-detection retention for Sonnet [47] (M).
   - The Anthropic API direct offers only `global` or `us` processing [51] (H).
   - Claude on Vertex AI has no India endpoint [55][56].
   - Fallbacks: Gemini 3.5 Flash or Flash-Lite in asia-south1 [56] (M); Azure South India, which has older models only [57] (M); Sarvam-105b, which is India-hosted and cheapest but has unresolved training and DPA terms [3][5] (M).
5. **Security, messaging and the main caveat.**
   - MFA: TOTP via pyotp 2.12 [68], with the replay check done in our code [64][68]. Store seeds encrypted [65] and recovery codes hashed [66][67].
   - Logs: keep ≥ 1 year, which covers both CERT-In's 180 days [69][70] and DPDP Rule 8(3) [73].
   - Staff chat: Server-Sent Events (SSE), using FastAPI's native support [82], served over HTTP/2.
   - **Biggest caveat:** no source measures how well any of these engines recognise Hindi drug names [41]. A local evaluation on hospital-like audio must come before voice goes live.

---

## 1. Speech-to-text for Indian patients

### 1.1 Self-hostable models

| Model | Languages | Hindi WER (benchmark) | Hardware | Licence / commercial use | Conf. |
|---|---|---|---|---|---|
| **Indic-Transcribe-Flex** (Bodhan AI / AI4Bharat, Sep 2026). 1.2B parameters, built on `nvidia/canary-1b-v2` | 27: Indian English, 22 scheduled languages, 4 dialects. Hinglish mixed-script output; `auto` language ID | **4.1** on "Voice of India" (self-reported); Core variant 3.5. About 13–15 on Hinglish CoSHE (community port) [23] | 4.6 GB checkpoint (fp16). 1 h of audio in 48 s using 9.2 GiB GPU memory (batch 8). One call refuses audio over 45 s; trained on clips up to 30 s. No CPU guidance | Indic Open Model License v1.0. Self-hosting is free, including commercially. Running it as a hosted API **for others** needs Bodhan's written approval. Share-alike. Download is gated | H (card re-read) / L (WER is a vendor number) [21][22] |
| **IndicConformer-600M** (AI4Bharat) | 22 scheduled languages | 13.2 on Vaani-Benchmark-V1.0 | ONNX Runtime (CPU or GPU); size not stated | MIT. Download is gated | H [20] |
| **IndicWhisper** (Vistaar) | 12 Indian languages | 10.3 Kathbath, 12.0 Kathbath-Hard, 11.4 FLEURS, 26.8 GramVaani (average 13.6). The same table gives Google STT 23.9 and Azure 20.0, from an older comparison | Whisper-sized | MIT | H [24] |
| Whisper large-v3 / large-v3-turbo (OpenAI) | 99 | No official Hindi figure. Third parties report about 27–62 WER zero-shot; the spread comes from different text normalisation | Turbo is 809M parameters and can run on CPU at int8 via faster-whisper or whisper.cpp | MIT | M [26][27] |
| Oriserve Whisper-Hindi2Hinglish (a fine-tuned Whisper) | Hindi transcribed as romanised Hinglish | 28.7 FLEURS, 60.8 IndicVoices | As large-v3 | Apache-2.0 | M [27] |
| NVIDIA Parakeet 1.1b RNNT multilingual (NIM container) | Includes hi-IN; no Hindi-English code-switch model | Not published | GPU with compute capability ≥ 8.0 and ≥ 16 GB VRAM; no CPU path | NVIDIA EULA | H [30] |
| NVIDIA Canary-1b-v2 | 25 European languages, **no Hindi** | n/a | about 1B parameters | CC-BY-4.0 | H [29] |
| Meta Omnilingual ASR | 1,600+ | Hindi figure not read (it is in a CSV) | 2–20 GiB VRAM; clips under 40 s | Apache-2.0 | H [31] |
| Sarvam | No open-weight speech model found (Saaras is API-only) | n/a | n/a | n/a | M (absence of evidence) [32] |

Notes on the evidence:
- **Read speech is easier than real speech.** Adalat AI (Interspeech 2026) reports that models trained on read speech degrade sharply on spontaneous, noisy Hindi. On their benchmark IndicWhisper reached 25.01 WER, against 10.3 on Kathbath. They also report that Whisper's 448-token output cap can truncate dense Indic-script text [25] (M). Treat every published WER as optimistic for a hospital waiting hall.
- **CPU-only options exist but are weaker.** The faster-whisper README benchmark ran the *small* model on 8 CPU threads at int8 using 1.5 GB RAM [28]. No source gave CPU latency for 10–30 s clips with turbo, IndicConformer or Indic-Transcribe (UNVERIFIED). On GPU, faster-whisper large-v2 used 2.9 GB VRAM at int8 [28]. Realistically, a GPU with **≥ 8 GB** of memory is needed for good Indic accuracy at interactive speed. That figure is inferred from [21][28] and has not been measured.

### 1.2 Hosted STT APIs with an India option

| Provider | Indian languages | India processing | Retention options | Price (as of) | OpenAI `/v1/audio/transcriptions`? | Conf. |
|---|---|---|---|---|---|---|
| **Sarvam `saaras:v4`** | en-IN + 22 Indic. `unknown` auto-detects. Modes: transcribe, translate, verbatim, translit, codemix | Indian company; Trust Center claims full India residency [4] | **Workspace data is kept indefinitely until an Owner sets a period.** Zero retention ("No retention") can be set for "Model APIs"; the page does not say whether STT is included [3] | ₹0.49/min pay-as-you-go (₹0.38–0.45 on paid plans) [2] | No (own REST API). REST is for audio "under 30 seconds"; a Batch API handles longer audio [1] | H [1][2][3] / M [4] |
| Bhashini (Government of India) | Not retrieved | Government-run (presumed India; UNVERIFIED) | Not documented | Public APIs are "for PoC only"; production is paid, on request | No (search → config → compute pipeline API) | H [7] |
| Azure AI Speech, `centralindia` | Not checked per language | **Yes.** Data is stored and processed in the resource's region. `southindia` does **not** offer standalone speech. `mai-transcribe-2` in Voice Live is processed globally | Region-bound (documented) | Not retrieved | UNVERIFIED | H [10] |
| Google Chirp 3 | hi-IN and en-IN GA; 10 more Indian languages in Preview | **Disputed.** The model page lists `us` and `eu` only; a release-note snippet says preview in asia-south1 (Oct 2025) | Not retrieved | Not retrieved | No | H/L [8][9] |
| AWS Transcribe | hi, en-IN, bn, gu, kn, ml, mr, or, pa, ta, te (batch and streaming) | ap-south-1 availability not confirmed this run | Not retrieved | Not retrieved | No | H [11] |
| Deepgram Nova-3 | hi, ta, te, bn, mr, kn, gu (pa, ml, ur monolingual only) | **Yes.** `api.in.deepgram.com` "guarantees" India hosting and fails rather than falling back to another region (reportedly on AWS Hyderabad) | Not retrieved | Not retrieved | UNVERIFIED | H [13][14] |
| ElevenLabs Scribe | Not retrieved | India isolated environment, Enterprise plans only. Ask per model whether Scribe runs there | Zero Retention Mode (Enterprise) | Not retrieved | UNVERIFIED | H [12] |
| OpenAI gpt-4o-transcribe / whisper-1 | Not retrieved | **No.** India covers storage only for the transcription endpoints; processing happens in the US or EU | Endpoint eligible for zero data retention (needs approval) | Not retrieved | Yes (native) | H [15][16] |

Rough cost check: a 30 s Sarvam clip costs about ₹0.25. A 15-question voice intake (about 5 min of audio) costs about ₹2.5. This is arithmetic from [2], not a quote.

### 1.3 Self-hosted servers with an OpenAI-compatible transcription route (decides the adapter)

| Server | Route | Engines | Parameters documented | Notes | Conf. |
|---|---|---|---|---|---|
| **Speaches** (formerly faster-whisper-server), MIT | `POST /v1/audio/transcriptions` | faster-whisper only, so it **cannot** serve IndicConformer or Indic-Transcribe | `file` and `model` documented; others not shown | Runs on CPU or CUDA; no API key enforced | H [33][34] |
| **vLLM** | `POST /v1/audio/transcriptions`, `/translations`, and WebSocket `/v1/realtime` | whisper-large-v3-turbo, `nvidia/canary-1b-v2` (needs `language`), Voxtral, Fun-ASR-Nano, VibeVoice-ASR and others. **No Indic model listed** | `language`, `prompt`, `response_format` (json, text, verbose_json, diarized_json), `temperature`, `hotwords` (some models) | 25 MB default upload limit. `verbose_json` returns no `no_speech_prob` | H [37] |
| whisper.cpp server | Default `POST /inference`. Community configs remap it to `/v1/audio/transcriptions` with `--inference-path` | whisper.cpp | `file`, `temperature`, `prompt`, `response_format`; language set by `-l` | Built-in VAD flags. The README says to sandbox it and not run it as admin | H [35] / L for the remap [36] |
| NVIDIA Riva / ASR NIM | gRPC plus "HTTP REST"; OpenAI-compatible path not confirmed | Parakeet etc. | n/a | Needs a GPU of 16 GB or more | M [30] |
| LocalAI | Not fetched | n/a | n/a | n/a | UNVERIFIED |

**Lead: possible vLLM route for Indic-Transcribe.** vLLM serves `canary-1b-v2`, which is Indic-Transcribe-Flex's base architecture. vLLM might therefore serve Flex as well, but this is UNVERIFIED and not documented [21][37].

### 1.4 Medical vocabulary, failure modes, mitigations

- **Hallucination on silence or pauses (Whisper).** Hallucinations were disproportionately common for speakers with long pauses [38]. The AP reported invented text in clinical transcripts. It also noted that one vendor deletes the original audio, so transcripts cannot be checked against it [39] (H).
- **Repetition and script confusion.** With automatic language detection, Hindi can come out in Urdu or Perso-Arabic script. The fix is a fixed language and `condition_on_prev_tokens=False` [26]. A 2026 Interspeech paper finds that script confusion causes most of Whisper's failures on low-resource South Asian languages [40] (M, snippet).
- **Mitigations with sources:**
  - Silero voice-activity detection (VAD) via `vad_filter=True`. By default it removes only silences longer than 2 s, so tune `min_silence_duration_ms` [28].
  - whisper.cpp's built-in VAD [35].
  - A fixed language per question [26].
  - `hotwords` or a prompt listing expected vocabulary [37].
  - Show the transcript to the patient and have them confirm it before it is saved (design choice; sources show why it is needed [39]).
- **Drug names.** No public Hindi drug-name ASR benchmark was found. Eka Care argues that WER hides critical errors: one missed drug name can sit inside a low 8.3 % WER. It proposes a keyword WER instead [41] (M, vendor material). **Gap:** this has to be measured locally.

### 1.5 Browser audio capture

| Topic | Finding | Conf. |
|---|---|---|
| Secure context | `getUserMedia` is available only in secure contexts: HTTPS, `localhost` or `file:`. Elsewhere `navigator.mediaDevices` is **undefined**. The user must grant permission at least the first time. iframes need `allow="microphone"` [17] | H |
| Chrome Android | Records `audio/webm;codecs=opus` (widely documented; secondary sources only) | M |
| Safari iOS | 14.1–18.3 records MP4/AAC only. **Safari 18.4 (March 2025)** added WebM/Opus and Ogg recording [18]. Choose the format with `MediaRecorder.isTypeSupported()` | H [18] / M |
| Kiosk Chromium | Enterprise policy `AudioCaptureAllowedUrls` grants microphone access to listed URLs without a prompt (title only verified) [19] | M |
| Clip length and format | Sarvam REST: under 30 s; works best at 16 kHz mono; accepts WebM, MP4/M4A and OGG [1]. Indic-Transcribe: trained on clips up to 30 s, refuses over 45 s [21]. vLLM: 25 MB [37]. Omnilingual: under 40 s [31] | H |

---

## 2. Hosted LLM with India data residency

| Route | Models processed only in India | Retention / training | DPA | Structured output | Price per 1M tokens in/out (as of) | Cost per intake (2k in / 800 out) | Conf. |
|---|---|---|---|---|---|---|---|
| **Bedrock, India geo profile `in.anthropic.*`** (source region ap-south-1 or ap-south-2) | **Sonnet 5** (routes to Mumbai and Hyderabad only; no in-Region option) [42]; Haiku 4.5 (end of life "no sooner than" 2026-10-16, already passed) [43]; Opus 5 per the region table [44]. Haiku 5.5, Opus 5.5 and Fable/Mythos are **Global-only** in India [44] | Model providers cannot see Bedrock logs, prompts or completions [46]. Abuse-detection retention is listed for Fable 5.x, not for Sonnet, Haiku or Opus [47] | AWS (UNVERIFIED this run) | Yes [42] | Sonnet 5: $2/$10 on Anthropic's list [54]. Bedrock possibly $3/$15 after a promotion ended (L) [50] | about $0.012–0.018 | H [42] / M [44][47] / L price |
| Anthropic API direct | **None.** `inference_geo` accepts only `global` or `us` [51] | Not retained by default, except Fable/Mythos (30 days). Zero data retention via sales; flagged content may be kept up to 2 years [52] | Built into the Commercial Terms [53] | Yes | Haiku 5.5 $0.10/$0.50; Sonnet 5.5 $2/$10 [54] | about $0.0006 / $0.012 | H |
| Claude on Vertex AI | **None.** Regional endpoints serve only Sonnet 4.6 and older; multi-region is `us` or `eu` only [55][56] | Google terms | Google | Yes | +10 % for regional | n/a | H |
| Azure OpenAI / Foundry, South India Standard | gpt-4o (2024-11-20) and gpt-4.1-mini only. Central India: none. "Data Zone APAC" may process anywhere in Asia-Pacific [57] | Not used for training and not sent to OpenAI. The abuse-monitoring store stays in the customer's geography. Modified abuse monitoring (the opt-out from storage and human review) is **not offered for models released on or after 2026-11-01** [58] | Microsoft DPA [58] | Yes for the gpt-4.1 family [59] | gpt-4.1-mini about $0.44/$1.76 regional (L) | about $0.0023 | H/M |
| Gemini on Vertex AI, asia-south1 | Gemini 3.5 Flash, 3.5 Flash-Lite and 2.5 Flash (128k) [56]. An endpoint's location alone does not guarantee residency [60] | No training. Disable the 24 h in-memory cache. Prompts may be logged for abuse detection. Grounding keeps 3-day logs, so do not use it [61] | Google (UNVERIFIED) | `responseSchema` (UNVERIFIED this run) | 3.5 Flash $1.50/$9; Flash-Lite $0.30/$2.50 (L) | about $0.010 / $0.0026 | M |
| Sarvam (`sarvam-105b`) | India-hosted, per the Trust Center [4] | **Kept indefinitely by default.** Zero retention configurable [3]. Training terms conflict between sources | Not found | `json_schema` with `strict: true` [6] | ₹10 / ₹25 introductory pricing through 2026, plus GST [5] | about ₹0.04 | H/M |
| Krutrim | Pivoted to AI cloud; foundation-model work paused | n/a | n/a | n/a | n/a | n/a | M [63] |

Additional points:
- **Check the real routing from code.** AWS warns not to trust the profile prefix and to call `GetInferenceProfile` from each source region [45] (H).
- **Turn off thinking for this workload.** Sonnet 5 runs adaptive thinking by default; send `"thinking": {"type": "disabled"}`, because thinking adds output cost and latency [42] (H).
- **No primary launch announcement found.** Press reports say Claude in-country inference in India went live in Aug–Oct 2026 [48][49]. No primary Anthropic post was found.

---

## 3. Security practices for the on-prem web app

### 3.1 TOTP MFA, recovery and re-authentication

| Control | Requirement (source) | Conf. |
|---|---|---|
| Time step and window | 30 s step [64]; at most one extra step for network delay [64]; maximum TOTP lifetime 30 s (ASVS 6.5.5) [66] | H |
| Replay | The verifier "MUST NOT accept the second attempt" [64]. Each code is usable once (ASVS 6.5.1) [66]. pyotp's `verify()` has **no** memory of used codes: use `verify_and_get_timecode()`, store the last accepted time step, and do an atomic check-and-set [68] | H |
| Secret | ≥ 112 bits (NIST) [67]; from a cryptographically secure random generator (ASVS 6.5.3) [66]. OWASP: **store seeds encrypted** and decrypt only during verification; a password change does not invalidate a seed [65]. NIST asks for "strong protection" and access control, not explicitly encryption [67] | H |
| Attempt limits | Rate limiting is mandatory; at most 100 consecutive failures [67]; OWASP: "strict attempt limits" [65] | H |
| Recovery codes | Single-use, issued at enrolment [65]. Stored **hashed** with a password-hashing algorithm and a ≥ 32-bit salt when under 112 bits of entropy [66][67]. A password reset must not bypass MFA (ASVS 6.4.3) [66] | H |
| Factor changes and sensitive actions | Changing a factor needs re-authentication with an enrolled factor, and the user is notified [65]. MFA is endorsed for sensitive actions [65]. AAL3 sessions ≤ 12 h with ≤ 15 min idle; AAL2 ≤ 24 h with ≤ 1 h idle [67] | H |
| Library | pyotp **2.12.0** (2026-11-15), Production/Stable, Python ≥ 3.10 [68] | H |

Digit count: RFC 6238 sets no default (its test vectors use 8 digits) [64]. Six digits is authenticator-app convention, and NIST allows 6 [67].

### 3.2 Indian regulatory logging and incident duties

- **CERT-In Directions** (28 April 2022, under s.70B(6) of the IT Act, in force 27 June 2022):
  - Report incidents **within 6 hours** of noticing them.
  - Keep ICT system logs for a **rolling 180 days** within Indian jurisdiction.
  - Synchronise clocks to NIC or NPL NTP servers.
  - Applies to service providers, intermediaries, data centres, body corporates and government organisations [69][70][71] (M: the official PDF could not be text-extracted, so this rests on secondary legal sources).
- **CERT-In FAQ (May 2022):** incidents may be reported with partial information and completed later. Logs may sit outside India if they can be produced in time [72] (M). No source said explicitly whether hospitals are covered; a hospital run by a company is presumably a "body corporate" (inference).
- **DPDP Rules 2025** (G.S.R. 846(E), 13 Nov 2025): the security-safeguard rule (Rule 6) and the breach rule (Rule 7) take effect on **13 May 2027** [73][74] (M).
  - Rule 6 lists encryption or masking, access control, logs and monitoring, and backups [75] (M).
  - Breach: inform the Board without delay, then send a detailed report **within 72 hours** [73] (M).
  - **Rule 8(3):** keep personal data, the related traffic data and processing logs for **at least one year** [73] (M).

### 3.3 TLS on a hospital LAN

- **Phones need HTTPS for the microphone** [17] (H). Patients cannot be asked to install a private root certificate on their own phones. That means a private CA (step-ca, mkcert) works only for devices the hospital manages (inference; UNVERIFIED as a sourced claim).
- **Public certificates for a private server.** A publicly trusted certificate for a real domain, issued through the DNS-01 challenge and resolved internally through split-horizon DNS, needs no inbound internet access (standard pattern; no single source retrieved).
- **IP-address certificates do not help here.** Let's Encrypt has issued IP-address certificates since January 2026, but they last only about 6 days and need http-01 or tls-alpn-01 validation, so the CA must be able to reach the address. Private RFC 1918 addresses therefore cannot get them (inference from [79]).
- **Certificate lifetimes are shrinking:**
  - The CA/Browser Forum's ballot SC-081 sets maximums of 200 days from 15 March 2026, 100 days from 2027, and 47 days from 2029 [76] (M).
  - Let's Encrypt's default lifetime moves to 64 days in February 2027 and 45 days in February 2028. Clients should renew at about two-thirds of the lifetime, so a fixed 60-day renewal schedule will break [77][78] (H).

### 3.4 Backup and restore

- `pg_dump` is a logical copy and cannot support point-in-time recovery. Point-in-time recovery needs a base backup plus WAL archiving. Archiving must be tested before the first base backup and then monitored [81] (H).
- PostgreSQL (incremental backup appears in the PG 18 docs) supports `pg_basebackup --incremental` with `pg_combinebackup`. The operator must keep track of which backups depend on which [81] (H).
- Not researched this run: pgBackRest and Barman, a primary source for the 3-2-1 rule, and Indian EHR/NABH backup guidance.

---

## 4. Staff messaging (care-team chat per visit)

| | Polling (3–5 s) | **SSE** (FastAPI native) | WebSocket |
|---|---|---|---|
| Complexity | Lowest | Low: one streaming GET; sending stays a normal POST | Highest: two-way framing, heartbeat and reconnect all hand-written |
| Proxy configuration | None | Buffering must be off; FastAPI sends `X-Accel-Buffering: no` and a ping every 15 s [82] | Upgrade/Connection headers needed; nginx closes the connection after 60 s of silence by default [85] |
| Authentication | Existing cookie + CSRF header | Same-origin cookie; it is a GET, so the CSRF header is not needed. Custom headers cannot be set (UNVERIFIED) | Cookie on the handshake; check Origin (UNVERIFIED) |
| Reconnect | n/a | The browser reconnects automatically and sends `Last-Event-ID`; **the app must resume from it** [82][84] | All hand-written |
| Limits | Load grows with users × polling rate | **At most 6 connections per browser per domain on HTTP/1.1**; serve over HTTP/2 [84] | — |
| Fit for a few dozen staff | Good and very robust | **Best balance** | More than this use case needs |

FastAPI 0.135+ ships `fastapi.sse.EventSourceResponse` [82] (H for the feature; release date UNVERIFIED). Before that, sse-starlette was the usual third-party option [83].

---

## Cross-dimension insights

- **HTTPS is a precondition for voice, not just hygiene.** The TLS decision (§3.3) blocks voice on phones (§1.5). Packaging for M9 therefore has to ship automatic certificate renewal (DNS-01 + split-horizon DNS) before M8 voice can work through the phone QR channel. Until then, voice is possible only on the kiosk, which can run on localhost or a managed device.
- **Indian-hosted options are the weakest on contract evidence.** The vendors whose STT and LLM data most clearly stay in India (Sarvam; India-only processing on Bedrock) are also the ones with the least documented retention and DPA terms (Sarvam [3][5]) or unconfirmed prices (Bedrock [50]). Residency and contract terms have to be checked together for each provider.
- **The longest logging requirement sets the policy.** DPDP Rule 8(3) (1 year) is stricter than CERT-In (180 days). A single policy of "keep app/security logs ≥ 1 year, in India" covers both [69][73].

## Contrary evidence

- **Indic-Transcribe's lead is self-reported.** Its WER numbers come from its own benchmark [21] and the press [22]. Independent work shows that "studio-trained" models collapse on spontaneous speech [25]. Do not choose an engine on published WER alone.
- **Google Chirp 3 in India is disputed** [8][9]: the model page and the release notes disagree.
- **Sarvam's training terms are disputed:** its developer page says inputs are never used for training, while a third-party summary says the terms allow it (M/L).

---

## Recommendations for MediDesk AI

Each recommendation names the evidence it rests on. "Decision" items should be logged in CLAUDE.md §13 when they are adopted.

**R1. STT adapter shape.** Add a `SpeechProvider` protocol next to the existing `AIProvider`: `transcribe(audio: bytes, mime: str, language: str, prompt: str | None) -> Transcript{text, language, duration_s, engine, model, no_speech: bool, confidence: float | None}`.

Implementations, in this order:
1. `mock` (deterministic, offline, like the AI mock).
2. **`openai_compatible`**: multipart `POST {base_url}/v1/audio/transcriptions` with `file`, `model`, `language`, `prompt`, `response_format=json`, `temperature=0`. Configure it with `STT_BASE_URL`, `STT_MODEL` and `STT_API_KEY`. One adapter then covers Speaches, vLLM, remapped whisper.cpp and our own sidecar [33][35][37].
3. `sarvam` (native REST, `saaras:v4`, `mode=transcribe|codemix`) [1].
4. `disabled`. This is the default; text intake always works.

Confidence: H for the API shapes.

**R2. Engine to build and evaluate first.** Build the `openai_compatible` adapter and develop against **Speaches + whisper-large-v3-turbo on CPU**. This is plumbing only and not clinically acceptable for Hindi [26][27][38].

For a pilot:
- **Hospitals with a GPU (≥ 8 GB):** a MediDesk "stt-indic" sidecar container serving **Indic-Transcribe-Flex** on `/v1/audio/transcriptions` [21]. Self-hosting is licence-free. Use IndicConformer (MIT) [20] as the fallback if legal review rejects the share-alike clause or the hosted-service clause.
- **Hospitals without a GPU:** **Sarvam `saaras:v4`**, gated exactly like the hosted LLM (Facility Admin toggle + recorded DPA reference), and only after Sarvam confirms in writing that zero retention covers STT and that inputs are not used for training [3].

Confidence: M. WER evidence is vendor-reported and drug-name accuracy is unmeasured.

**R3. Voice defaults.**
- Maximum clip **30 s**: auto-stop with a countdown at 25 s; minimum 1 s. Grounded in Sarvam's < 30 s REST limit [1], Indic-Transcribe's 30 s training clips and 45 s refusal [21], and Omnilingual's < 40 s limit [31].
- Record in `audio/webm;codecs=opus` when `isTypeSupported` says yes, otherwise `audio/mp4` [18]. The server downmixes to 16 kHz mono before STT [1].
- Enable voice only when `window.isSecureContext && navigator.mediaDevices` [17]. Otherwise hide the microphone button; text input is always available.
- Fixed `language` per session language. Use code-mix or `auto` only when the patient chooses Hinglish [1][26].
- VAD trim on the server. If no speech is detected, show "We could not hear an answer. Please try again or type", never an empty or invented transcript [28][38].
- **Confirm before save.** The patient (or staff, in assisted mode) sees the transcript, edits it or re-records, then confirms. Only the confirmed text becomes the original answer, with `input_mode=voice`, the engine, the model and a confirmed flag stored. Safety rules run on the confirmed answer as today.
- For medication and allergy questions, add the explicit prompt "Please check the medicine names" [41].

Confidence: H for the limits, M for the UX.

**R4. Audio retention.** Default **0**: keep audio in memory for the request only, never write it to disk, and never log it. A facility setting may keep encrypted audio for at most **72 h**, for clinician playback when a transcript is disputed. Every playback is audited. The AP case shows the cost of having no audio to check against [39]. DPDP Rule 6 asks for minimisation and safeguards [75]. Clinical safety review should confirm the default.

Confidence: M. This is a design judgment.

**R5. LLM route to propose to a hospital.** **Claude Sonnet 5 via Amazon Bedrock, inference profile `in.anthropic.claude-sonnet-5`, calls made from ap-south-1** [42].
- Thinking disabled. Structured outputs (JSON schema), plus our existing Pydantic validator, which remains authoritative.
- At startup, call `GetInferenceProfile` and refuse to run if any destination is outside {ap-south-1, ap-south-2} [45].
- Never use `global.*` profiles [43].
- Estimated cost about $0.012–0.018 per intake (price UNVERIFIED for Bedrock India [50]).
- Fallbacks to offer: (a) Gemini 3.5 Flash-Lite, asia-south1, regional endpoint, cache disabled, no grounding [56][61]; (b) Azure South India gpt-4.1-mini [57]; (c) Sarvam-105b with zero retention configured, only after the DPA and training terms are confirmed [3][5].
- Do **not** propose the Anthropic API direct or Vertex Claude for patient data (no India processing) [51][55].
- Before enabling any hosted route, move AI to a background job (CLAUDE.md §12).

Confidence: H for residency, L for price.

**R6. MFA.**
- Use pyotp 2.12 [68]. TOTP with SHA-1, 6 digits, 30 s step, ±1 step tolerance.
- Store the last accepted time step per user and reject any value ≤ it [64][68].
- 160-bit seed from `secrets` [66][67]. Encrypt it with AES-GCM using a key from the environment (`MFA_ENCRYPTION_KEY`, never stored in the database) [65].
- 10 single-use recovery codes, hashed with the existing scrypt [66][67].
- 5 failed codes → 15-minute lock, reusing the login lockout. This is stricter than NIST's 100 [67].
- Required for facility_admin, technical_admin and clinician_approver.
- **Approval re-authentication = password + current TOTP** (step-up).
- Password reset never removes MFA; an MFA reset by an admin is audited and notifies the user [65][66].

**R7. Logs and incidents.**
- Keep application and security logs and the audit trail for **≥ 1 year**, stored in India [69][73].
- Sync the server clock to NIC/NPL NTP [69].
- Ship an incident runbook: notify CERT-In within 6 h; for personal-data breaches, a detailed report to the Board within 72 h [69][73].
- The DPDP duties apply from 13 May 2027 [73]. Build to them now.

**R8. TLS.**
- Production: a hospital-controlled public domain (e.g. `opd.<hospital-domain>`), a certificate via ACME DNS-01, and split-horizon DNS on the hospital Wi-Fi. Renewal is automated at about two-thirds of the lifetime, with expiry monitoring (CLAUDE.md §15) [77][78].
- A private CA is acceptable only for staff and kiosk devices the hospital manages.
- `COOKIE_SECURE=true` stays mandatory.

**R9. Backups.**
- Base backup + continuous WAL archiving (point-in-time recovery), plus a nightly `pg_dump` as an independent logical copy [81].
- Encrypted copy kept off the server.
- **A restore drill before the pilot and every quarter after**, with archiving monitored [81].
- pgBackRest is a reasonable tool choice but was not researched (UNVERIFIED).

**R10. Staff messaging.**
- Messages are stored in Postgres (append-only, scoped to the Facility, audited). `GET /encounters/{id}/messages?after=<id>` lists them; `POST` sends.
- Push via **SSE**: `GET /encounters/{id}/messages/stream`, using FastAPI `EventSourceResponse`, event `id` = message id, resuming from `Last-Event-ID` [82][84].
- The reverse proxy serves **HTTP/2** to avoid the 6-connection limit [84].
- On the server, each stream checks the database every 2 s. That is simple and adequate for dozens of users; add LISTEN/NOTIFY later only if needed (UNVERIFIED for scale).
- The client falls back to 5 s polling of the same list endpoint if `EventSource` fails.
- No WebSockets.

---

## Open risks / what needs verification

1. **Hindi/Hinglish drug-name accuracy is unmeasured for every engine** [41]. Build a small synthetic test set (about 200 clips: drug names, dosages, numbers, noisy-hall audio) and compare Indic-Transcribe-Flex, IndicConformer, Sarvam and Whisper-turbo on WER *and* keyword WER before enabling voice.
2. **Indic-Transcribe-Flex.** Not yet confirmed:
   - CPU and int8 latency for 10–30 s clips;
   - whether vLLM can serve it;
   - a legal reading of the Indic Open Model License for a vendor that installs it on-prem at hospitals (is that "self-hosting" or "providing to others"?) [21].
3. **Sarvam.** Not yet confirmed:
   - whether zero retention covers STT;
   - the training clause;
   - a DPA;
   - where processing happens [3][4];
   - whether the STT API is OpenAI-compatible.
4. **Bedrock India:**
   - official Mumbai pricing for Claude [50];
   - the AWS DPA for Bedrock;
   - whether Sonnet 5.5 or Opus 5 have `in.` profiles [44];
   - run `GetInferenceProfile` from ap-south-1 [45];
   - no primary launch post found [48][49].
5. **Google Chirp 3 in asia-south1 is disputed** [8][9]. Also unchecked: AWS Transcribe in ap-south-1; Azure, Google, AWS, Deepgram and ElevenLabs STT prices; Deepgram's retention opt-out; Bhashini's language list and terms [7].
6. **Legal text.** The CERT-In Directions and the DPDP Gazette PDFs could not be text-extracted, so legal claims rest on secondary sources [70]–[75]. Get counsel to confirm the rule numbers and whether CERT-In applies to the hospital.
7. **Browser details.**
   - The format and behaviour of `AudioCaptureAllowedUrls` [19];
   - iOS Safari re-prompting for the microphone on each visit (UNVERIFIED);
   - whether EventSource can send custom headers (UNVERIFIED).
8. **Not researched:** pgBackRest/Barman, the primary 3-2-1 source, NABH/EHR-2016 backup guidance, Postgres LISTEN/NOTIFY limits, Caddy SSE behaviour, BharatGen, AWS Transcribe Medical languages.

---

## Source appendix

| n | Supports | Publisher (link) | Pub date | Accessed | Conf. |
|---|---|---|---|---|---|
| 1 | Sarvam STT models, languages, modes, < 30 s REST, formats, 16 kHz | [Sarvam docs – Transcribe](https://docs.sarvam.ai/api-reference-docs/speech-to-text/transcribe) | undated | 2026-11-18 | H |
| 2 | Sarvam STT ₹0.49/min | [Sarvam API pricing](https://www.sarvam.ai/api-pricing) | 2026 | 2026-11-18 | H |
| 3 | Sarvam retention default indefinite; zero retention for Model APIs | [Sarvam docs – Data retention](https://docs.sarvam.ai/api/platform/data-retention) | undated | 2026-11-18 | H (lead re-read) |
| 4 | Sarvam India residency, ISO/SOC 2 claims | [Sarvam Trust Center](https://www.sarvam.ai/trust-center) | undated | 2026-11-18 | M |
| 5 | Sarvam LLM pricing | [Sarvam docs – Pricing](https://docs.sarvam.ai/api-reference-docs/pricing) | undated | 2026-11-18 | H |
| 6 | Sarvam `json_schema` strict | [Sarvam docs – Chat completion](https://docs.sarvam.ai/api-reference-docs/api-guides-tutorials/chat-completion/overview) | undated | 2026-11-18 | M |
| 7 | Bhashini PoC-only, pipeline API | [Bhashini API docs](https://dibd-bhashini.gitbook.io/bhashini-apis) | undated | 2026-11-18 | H |
| 8 | Chirp 3 regions us/eu; language status | [Google Cloud – Chirp 3](https://docs.cloud.google.com/speech-to-text/docs/models/chirp-3) | undated | 2026-11-18 | H |
| 9 | Chirp 3 asia-south1 preview (snippet) | [Google Cloud – STT release notes](https://docs.cloud.google.com/speech-to-text/docs/release-notes) | 2025-10-13 entry | 2026-11-18 | L |
| 10 | Azure Speech region-bound processing; centralindia vs southindia | [Microsoft Learn – Speech regions](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/regions) | 2026-11-10 | 2026-11-18 | H |
| 11 | AWS Transcribe Indian languages | [AWS – Transcribe supported languages](https://docs.aws.amazon.com/transcribe/latest/dg/supported-languages.html) | undated | 2026-11-18 | H |
| 12 | ElevenLabs India environment, Zero Retention Mode | [ElevenLabs – Data residency](https://elevenlabs.io/docs/overview/administration/data-residency) | undated | 2026-11-18 | H |
| 13 | Deepgram India endpoint | [Deepgram – Regional endpoints](https://developers.deepgram.com/reference/regional-endpoints) | undated | 2026-11-18 | H |
| 14 | Deepgram Hindi/Indic models | [Deepgram – Models & languages](https://developers.deepgram.com/docs/models-languages-overview) | undated | 2026-11-18 | H |
| 15 | OpenAI India: transcription storage only | [OpenAI – Data residency](https://developers.openai.com/api/docs/guides/data-residency) | undated | 2026-11-18 | H (single source) |
| 16 | OpenAI transcription eligible for zero retention | [OpenAI – Your data](https://developers.openai.com/api/docs/guides/your-data) | undated | 2026-11-18 | H |
| 17 | getUserMedia secure context, permission | [MDN – getUserMedia](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia) | 2025-11-30 | 2026-11-18 | H |
| 18 | Safari 18.4 WebM/Opus recording | [WebKit – Safari 18.4](https://webkit.org/blog/16574/webkit-features-in-safari-18-4/) | 2025-03-31 | 2026-11-18 | H |
| 19 | Chrome `AudioCaptureAllowedUrls` | [Chrome Enterprise policy](https://chromeenterprise.google/policies/audio-capture-allowed-urls/) | undated | 2026-11-18 | M (title only) |
| 20 | IndicConformer 600M: 22 languages, MIT, WER 13.2 | [Hugging Face – ai4bharat/indic-conformer-600m-multilingual](https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual) | undated | 2026-11-18 | H |
| 21 | Indic-Transcribe-Flex specs, WER, 45 s cap, licence | [Hugging Face – bodhan-ai/indic-transcribe-flex](https://huggingface.co/bodhan-ai/indic-transcribe-flex) | 2026-09 | 2026-11-18 | H (lead re-read) / L (WER) |
| 22 | Bodhan launch figures (press) | [Business Today](https://www.businesstoday.in/technology/artificial-intelligence/story/from-hindi-to-regional-accents-this-new-ai-model-is-built-to-understand-26-indian-languages-549708-2026-08-18) | 2026-08-18 | 2026-11-18 | L |
| 23 | Community int8 port, Hinglish WER | [Hugging Face – sookie90/indic-transcribe-flex-coreml](https://huggingface.co/sookie90/indic-transcribe-flex-coreml) | 2026-09 | 2026-11-18 | M |
| 24 | IndicWhisper / Vistaar WER table, MIT | [GitHub – AI4Bharat/vistaar](https://github.com/AI4Bharat/vistaar) | undated | 2026-11-18 | H |
| 25 | Read-speech bias; Whisper token cap | [Hugging Face blog – Adalat AI Vividh](https://huggingface.co/blog/adalat-ai/vividh-benchmark) | 2026-05-15 | 2026-11-18 | M |
| 26 | Whisper turbo specs, MIT, hallucination warning, mitigations | [Hugging Face – openai/whisper-large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) | undated | 2026-11-18 | H |
| 27 | Third-party Whisper Hindi WER; Oriserve model | [Hugging Face – Oriserve/Whisper-Hindi2Hinglish-Prime](https://huggingface.co/Oriserve/Whisper-Hindi2Hinglish-Prime) | undated | 2026-11-18 | M |
| 28 | faster-whisper benchmarks, VAD | [GitHub – SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) | undated | 2026-11-18 | H |
| 29 | Canary-1b-v2: no Hindi | [Hugging Face – nvidia/canary-1b-v2](https://huggingface.co/nvidia/canary-1b-v2) | 2025-08-14 | 2026-11-18 | H |
| 30 | NVIDIA ASR NIM Hindi models, GPU requirements | [NVIDIA – ASR NIM support matrix](https://docs.nvidia.com/nim/speech/latest/reference/support-matrix/asr.html) | 2026-11-06 | 2026-11-18 | H |
| 31 | Meta Omnilingual ASR | [GitHub – facebookresearch/omnilingual-asr](https://github.com/facebookresearch/omnilingual-asr) | 2025-12 | 2026-11-18 | H |
| 32 | Sarvam models (no open ASR found) | [Sarvam docs – Models](https://docs.sarvam.ai/api/getting-started/models) | undated | 2026-11-18 | M |
| 33 | Speaches `/v1/audio/transcriptions` | [Speaches – STT usage](https://speaches.ai/usage/speech-to-text/) | undated | 2026-11-18 | H (lead re-read) |
| 34 | Speaches repo, MIT, faster-whisper only | [GitHub – speaches-ai/speaches](https://github.com/speaches-ai/speaches) | undated | 2026-11-18 | M |
| 35 | whisper.cpp server route, VAD, security note | [GitHub – whisper.cpp server README](https://github.com/ggml-org/whisper.cpp/blob/master/examples/server/README.md) | undated | 2026-11-18 | H |
| 36 | whisper.cpp route remap (community) | [GitHub – llama-swap #41](https://github.com/mostlygeek/llama-swap/issues/41) | undated | 2026-11-18 | L |
| 37 | vLLM transcription API, models, parameters, 25 MB | [vLLM docs – Speech to text](https://docs.vllm.ai/en/latest/serving/online_serving/speech_to_text/) | 2026-11-09 | 2026-11-18 | H (lead re-read) |
| 38 | "Careless Whisper" hallucination study | [arXiv 2402.08021](https://arxiv.org/abs/2402.08021) | 2024-05-03 | 2026-11-18 | H |
| 39 | AP: Whisper hallucinations in hospitals | [AP via Anchorage Daily News](https://www.adn.com/nation-world/2024/10/26/researchers-say-an-ai-powered-transcription-tool-used-in-hospitals-invents-things-no-one-ever-said/) | 2024-10-26 | 2026-11-18 | H |
| 40 | Script confusion in South Asian ASR | [Interspeech 2026 paper (PDF)](https://aghaaliraza.com/publications/2026--Interspeech--Dissecting_ASR_Failures_in_Low-Resource_South_Asian_Languages.pdf) | 2026 | 2026-11-18 | M (snippet) |
| 41 | WER hides drug-name errors; keyword WER | [Eka Care](https://www.eka.care/services/beyond-traditional-wer-the-critical-need-for-semantic-wer-in-asr-for-indian-healthcare) | undated | 2026-11-18 | M (vendor) |
| 42 | Bedrock Sonnet 5: `in.` geo profile Mumbai↔Hyderabad, structured outputs, thinking default | [AWS – Claude Sonnet 5 model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-sonnet-5.html) | 2026 (model 2026-06-30) | 2026-11-18 | H (lead re-read) |
| 43 | Haiku 4.5 `in.` profile; Global profile leaves India; end-of-life date | [AWS – Claude Haiku 4.5 model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-4-5.html) | undated | 2026-11-18 | H |
| 44 | Region table (newer models Global-only in India) | [AWS – Model region compatibility](https://docs.aws.amazon.com/bedrock/latest/userguide/models-region-compatibility.html) | undated | 2026-11-18 | M |
| 45 | Don't trust prefixes; GetInferenceProfile | [AWS – Inference profiles support](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-support.html) | undated | 2026-11-18 | H |
| 46 | Bedrock zero operator access; providers have no access | [AWS – Bedrock data protection](https://docs.aws.amazon.com/bedrock/latest/userguide/data-protection.html) | undated | 2026-11-18 | H |
| 47 | Abuse-detection retention per model | [AWS – Bedrock abuse detection](https://docs.aws.amazon.com/bedrock/latest/userguide/abuse-detection.html) | undated | 2026-11-18 | M |
| 48 | Press: Claude in-country inference in India | [CRN Asia](https://www.crnasia.com/india/news/2026/anthropic-takes-claude-inference-live-in-india-opens-path-to-regulated-ai-deployments) | 2026 | 2026-11-18 | M |
| 49 | Press: Claude India local processing | [Business Today](https://www.businesstoday.in/technology/artificial-intelligence/story/anthropics-claude-ai-is-now-built-for-india-ai-model-now-supports-local-data-processing-why-it-matters-547033-2026-08-04) | 2026-08-04 | 2026-11-18 | M |
| 50 | Bedrock Claude price (snapshot) | [AWS – Bedrock pricing](https://aws.amazon.com/bedrock/pricing/) | undated | 2026-11-18 | L |
| 51 | Anthropic `inference_geo` global/us only | [Claude Platform – Data residency](https://platform.claude.com/docs/en/manage-claude/data-residency) | undated | 2026-11-18 | H |
| 52 | Anthropic API retention, zero retention, training | [Claude Platform – API and data retention](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention) | undated | 2026-11-18 | H |
| 53 | Anthropic DPA in Commercial Terms | [Anthropic – DPA](https://www.anthropic.com/legal/data-processing-addendum) | undated | 2026-11-18 | M |
| 54 | Anthropic list prices | [Claude Platform – Pricing](https://platform.claude.com/docs/en/about-claude/pricing) | undated | 2026-11-18 | H |
| 55 | Claude on Vertex: no India endpoint | [Claude Platform – Claude on Google Cloud](https://platform.claude.com/docs/en/build-with-claude/claude-models-on-google-cloud/google-managed) | undated | 2026-11-18 | H |
| 56 | Vertex data residency table (Gemini asia-south1; no Claude India) | [Google Cloud – Vertex data residency](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/data-residency) | undated | 2026-11-18 | M |
| 57 | Azure Foundry models by region (South India) | [Microsoft Learn – Model region availability](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/models-sold-directly-by-azure-region-availability) | 2026-10-19 | 2026-11-18 | M (single source) |
| 58 | Azure OpenAI data privacy, abuse monitoring changes | [Microsoft Learn – Data privacy](https://learn.microsoft.com/en-us/azure/ai-foundry/responsible-ai/openai/data-privacy) | 2026-06-05 | 2026-11-18 | H |
| 59 | Azure structured outputs (gpt-4.1) | [Microsoft Learn – Models](https://learn.microsoft.com/en-us/azure/ai-foundry/openai/concepts/models) | 2026-10-29 | 2026-11-18 | H |
| 60 | Vertex endpoints ≠ residency guarantee | [Google Cloud – Vertex locations](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/locations) | undated | 2026-11-18 | H |
| 61 | Vertex zero-retention conditions (cache, abuse logging, grounding) | [Google Cloud – Data governance](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/data-governance) | undated | 2026-11-18 | H |
| 62 | Sarvam Token Factory (India GPUs, zero retention on request) | [Sarvam – Token Factory](https://www.sarvam.ai/token-factory) | undated | 2026-11-18 | M |
| 63 | Krutrim pivot to cloud | [Outlook Business](https://www.outlookbusiness.com/corporate/krutrim-announces-strategic-pivot-to-ai-cloud-services-reports-3x-revenue-growth-and-first-net-profit-in-fy26) | 2026 | 2026-11-18 | M |
| 64 | TOTP step, window, replay, key store | [IETF – RFC 6238](https://www.rfc-editor.org/rfc/rfc6238) | 2011-05 | 2026-11-18 | H |
| 65 | Encrypt seeds, recovery codes, factor changes | [OWASP – MFA Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html) | living | 2026-11-18 | H |
| 66 | ASVS 5.0 V6 (6.5.x, 6.4.3) | [OWASP – ASVS 5.0 V6](https://github.com/OWASP/ASVS/blob/master/5.0/en/0x15-V6-Authentication.md) | 2025 | 2026-11-18 | H |
| 67 | NIST OTP and look-up secrets, rate limits, session limits | [NIST – SP 800-63B (63-4 suite)](https://pages.nist.gov/800-63-4/sp800-63b.html) | 2025-08-26 | 2026-11-18 | H |
| 68 | pyotp 2.12.0, replay guidance | [PyPI – pyotp](https://pypi.org/project/pyotp/) | 2026-11-15 | 2026-11-18 | H |
| 69 | CERT-In Directions (official, not text-extracted) | [CERT-In – Directions 28.04.2022 (PDF)](https://www.cert-in.org.in/PDF/CERT-In_Directions_70B_28.04.2022.pdf) | 2022-04-28 | 2026-11-18 | M |
| 70 | CERT-In summary | [Internet Society brief (PDF)](https://www.internetsociety.org/wp-content/uploads/2022/06/IIB-India-CERT-In-Directions-2022.pdf) | 2022-06 | 2026-11-18 | M |
| 71 | CERT-In legal analysis | [Linklaters](https://www.linklaters.com/en/insights/blogs/digilinks/2022/may/india-new-and-onerous-cyber-security-framework-and-breach-reporting-obligations) | 2022-05 | 2026-11-18 | M |
| 72 | CERT-In FAQ analysis | [Nishith Desai Associates](https://nishithdesai.com/research-and-articles/hotline/technology-law-analysis/cert-in-releases-faqs-explaining-the-direction-on-cybersecurity-6139) | 2022-05-25 | 2026-11-18 | M |
| 73 | DPDP Rules phases, 72 h breach, Rule 8(3) 1-year logs | [S.S. Rana & Co.](https://ssrana.in/articles/meity-notifies-final-digital-personal-data-protection-rules-2025/) | 2025-11 | 2026-11-18 | M |
| 74 | DPDP Rules reading | [The Leaflet](https://theleaflet.in/explainer/indias-new-digital-personal-data-protection-rules-2025-a-detailed-reading) | 2025-11 | 2026-11-18 | M |
| 75 | DPDP Rule 6 safeguards | [DSCI insight brief (PDF)](https://www.dsci.in/files/content/knowledge-centre/2025/Insight-Brief-on-DPDP-Rules.pdf) | 2025 | 2026-11-18 | M (snippet) |
| 76 | CA/Browser Forum SC-081 lifetimes | [The SSL Store](https://thesslstore.com/blog/47-day-ssl-certificate-validity-by-2029) | 2025 | 2026-11-18 | M |
| 77 | Let's Encrypt moving to 45-day certs | [Let's Encrypt – From 90 to 45](https://letsencrypt.org/2025/12/02/from-90-to-45) | 2025-12-02 | 2026-11-18 | H |
| 78 | Let's Encrypt rate limits for 45-day certs | [Let's Encrypt](https://letsencrypt.org/2026/02/24/rate-limits-45-day-certs) | 2026-02-24 | 2026-11-18 | H |
| 79 | Let's Encrypt IP certificates GA (short-lived) | [Let's Encrypt](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability) | 2026-01-15 | 2026-11-18 | H |
| 80 | Certbot shorter certs / `--ip-address` | [Let's Encrypt](https://letsencrypt.org/2026/03/11/shorter-certs-certbot) | 2026-03-11 | 2026-11-18 | H |
| 81 | PostgreSQL continuous archiving, PITR, incremental | [PostgreSQL docs – Continuous archiving](https://www.postgresql.org/docs/current/continuous-archiving.html) | PG 18 docs | 2026-11-18 | H |
| 82 | FastAPI native SSE | [FastAPI – Server-Sent Events](https://fastapi.tiangolo.com/tutorial/server-sent-events/) | 2026 | 2026-11-18 | H (feature) |
| 83 | sse-starlette | [GitHub – sysid/sse-starlette](https://github.com/sysid/sse-starlette) | n/a | 2026-11-18 | M |
| 84 | EventSource 6-connection limit, reconnect | [MDN – EventSource](https://developer.mozilla.org/en-US/docs/Web/API/EventSource) | living | 2026-11-18 | H |
| 85 | nginx WebSocket proxying, 60 s timeout | [nginx – WebSocket proxying](https://nginx.org/en/docs/http/websocket.html) | current | 2026-11-18 | H |

## Staleness map

These are the re-check dates from `recon_kit.py staleness`. Windows used: versions and model availability 1 month, pricing 1 month, AI performance 3 months, regulation 12 months.

| Claim | Class | Published | Re-check by |
|---|---|---|---|
| Bedrock `in.` profile for Sonnet 5 [42] | version | 2026-11 | 2026-12-01 |
| Anthropic direct `inference_geo` global/us only [51] | version | 2026-11 | 2026-12-01 |
| Sarvam retention / zero retention [3] | version | 2026-11 | 2026-12-01 |
| Sarvam STT ₹0.49/min [2] | pricing | 2026-11 | 2026-12-01 |
| Google Chirp 3 asia-south1 [8][9] | version | 2026-11 | 2026-12-01 |
| Indic-Transcribe-Flex WER and licence [21] | performance | 2026-09 | 2026-12-01 |
| Azure South India model list [57] | version | 2026-10 | **already due** |
| FastAPI native SSE [82] | version | 2026-03 | **already due** |
| Let's Encrypt 45-day plan [77] | version | 2025-12 | **already due** |
| DPDP Rules phases [73] | regulatory | 2025-11 | **already due** |
| CERT-In Directions [69] | regulatory | 2022-04 | **already due** (still in force as far as found; confirm no 2025–26 amendment) |

Five items are already past their window, the earliest being the CERT-In Directions (2022). Re-check them all before this report feeds an architecture or PRD decision. The rest fall due on **2026-12-01**.

