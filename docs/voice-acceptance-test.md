# Voice acceptance test (speech engine benchmark)

| | |
| --- | --- |
| Covers | PRD FR-60 (speech engine acceptance), SM-13 (voice accuracy), open question 14 (thresholds); clinical-safety hazard H-08 (voice mis-transcription) |
| Tool | `backend/scripts/stt_benchmark.py` (logic in `backend/app/services/stt_benchmark.py`) |
| Status | Tool built and tested with the mock provider only. No real engine has been benchmarked. No thresholds have been set. |

Voice input stays **off** (`voice_enabled=false` for every Facility) until a speech-to-text engine
passes this test against thresholds set by the clinical safety lead. This page explains how to
build the test set, run the tool, read the results and record the sign-off.

**Never use real patient audio.** Use synthetic speech or recordings from adult volunteers who
gave written consent for this test. A hosted (cloud) engine may only be tested after the hospital
has signed a data processing agreement with India-region processing and a written zero-retention,
no-training commitment (PRD section 9). A self-hosted engine on hospital hardware does not need
that agreement, but the clips are still volunteer or synthetic only.

---

## 1. What the test answers

1. **How many words does the engine get wrong?** Word error rate (WER) and character error rate
   (CER), overall and for each language, environment and speaker group.
2. **Does it get medicine names and numbers exactly right?** Keyword error rate. One wrong medicine
   name can hide inside a low WER, so this number matters most.
3. **Does it invent text when nobody speaks?** Hallucination rate on silence and noise clips.
4. **Does it refuse too often?** Failure rate (speech clips with no usable transcript).
5. **Is it fast enough?** Latency p50 and p95 (NFR-29: a 30-second clip within 10 seconds at p95).
6. **Is it equally good for everyone?** Every number is split by gender, age band, literacy band,
   accent or region, language and recording environment (SM-13, SM-C5).

The tool treats each clip exactly as the app would: it sends the same file type and language to the
same provider code, and decides "no speech", "too short" and "too long" with the same rules as the
voice service (`voice_service.is_no_speech`, 1-second minimum, `VOICE_MAX_SECONDS`,
`VOICE_MAX_BYTES`).

## 2. Build the test set (about 200 clips)

### 2.1 Who speaks

- **Adult volunteers only** (18 or over), for example hospital staff, nursing or medical students,
  or family members of staff, each with a signed consent form that says: what is recorded, that
  the clips are used only to test speech engines, where they are stored, who can hear them, and
  when they are deleted. No children's voices.
- Aim for **at least 20 speakers**, balanced across:
  - gender (female, male, other if a volunteer wishes to say so);
  - age band: `18-39`, `40-59`, `60+` (older speakers matter: many OPD patients are older);
  - literacy band: `low`, `medium`, `high` (self-reported; for example "reads a newspaper with
    difficulty / comfortably / reads English too");
  - accent or region (for example `bihar`, `delhi`, `uttar pradesh`, `rajasthan`, `mumbai`).
- Record only these bands, never names, phone numbers or dates of birth. Give each speaker a code
  such as `syn-07`.
- Synthetic speech (text-to-speech) is fine for trying the tool, but it is much easier than real
  speech. **The acceptance run must use human volunteers.**

### 2.2 What they say

Write a script of short sentences (each clip 3–30 seconds), the kind of answers patients give to the
intake questions. Mix:

| Share | Language | Example sentences (synthetic) | Keywords |
| --- | --- | --- | --- |
| ~35 % | Hindi (`hi`) | मुझे तीन दिन से बुखार है। | `तीन;3` |
| | | मेरी शुगर 180 थी, मैं Glycomet 500 लेता हूँ। | `180;एक सौ अस्सी`, `Glycomet 500;ग्लाइकोमेट 500` |
| | | दिन में दो बार दवा लेती हूँ। | `दो` |
| ~25 % | English (`en`) | I take Dolo 650 two times a day for fever. | `Dolo 650`, `two` |
| | | I am allergic to penicillin. | `penicillin` |
| | | Thyronorm 50 every morning for five years. | `Thyronorm 50`, `five` |
| ~25 % | Hinglish (`hi-en`) | मैं रोज़ सुबह Telma 40 लेता हूँ। | `Telma 40;टेल्मा 40` |
| | | Doctor ने Pan 40 और Ecosprin 75 दी थी। | `Pan 40;पैन 40`, `Ecosprin 75;इकोस्प्रिन 75` |
| ~15 % | Silence / noise (any language) | (no speech: 10 s of silence, hall noise only, a cough, a fan) | none |

Include, across the script:

- **Common Indian medicine brands and generics** (synthetic sentences only): Dolo 650, Crocin,
  Calpol, Combiflam, Pan 40, Pan-D, Omez 20, Azithral 500, Augmentin 625, Metformin 500, Glycomet,
  Amlong 5, Telma 40, Ecosprin 75, Atorva 10, Thyronorm 50, Shelcal 500, Montair LC, Allegra 120,
  Cetirizine, Digene, ORS, Mixtard 30/70, Zerodol. Ask the clinical safety lead to add the brands
  most used at the hospital.
- **Allergies:** penicillin, sulfa, aspirin, peanuts, dust.
- **Numbers spoken in different ways:** doses (500 mg, 2.5 ml, half tablet), how often (दिन में दो
  बार, twice a day), how long (तीन दिन, two weeks, 2019 से), readings (sugar 180, BP 140/90),
  ages.
- Each medicine name at least 5 times across different speakers.

### 2.3 Where and how to record

- Record on **the actual devices**: the waiting-hall kiosk and two or three typical patient phones
  (including a low-cost Android phone). Hold them the way patients will.
- Three environments, roughly a third each: `quiet` (closed room), `ward` (ward or corridor
  sounds), `waiting_hall` (the real OPD waiting hall at a busy hour).
- Use a format the app accepts: `.webm`, `.ogg`, `.m4a`, `.mp3`, `.aac` or `.wav`, 1–30 seconds,
  at most 4 MB (the app's limits). Browser recordings on the kiosk are usually `.webm`.
- Include a few clips of 25–30 seconds so the latency figure says something about NFR-29.
- Name files by clip id (`hi-017.webm`), never by speaker name. Keep them on encrypted hospital
  storage (on this PC: the E: drive), and delete them when the consent says so.

### 2.4 Write the reference text

The reference is what was actually said, written the way a careful clerk would type it:

- Hindi words in Devanagari, English words and medicine brand names in Latin letters (as on the
  pack): `मैं Telma 40 लेता हूँ`.
- Numbers as digits when the speaker said a number (`650`, `2.5`), words otherwise.
- If the speaker misread the script, write what they said, not the script.
- Silence and noise clips have an **empty** reference.

The tool never transliterates: `Pan 40` and `पैन 40` are different words for WER. If both spellings
are acceptable for a medicine name, list both as keyword alternatives (see below). The clinical
safety lead decides which alternative spellings are acceptable.

## 3. Manifest format

One row per clip, as CSV (UTF-8; Excel "CSV UTF-8" is fine) or JSONL (one JSON object per line).
Audio paths are relative to the manifest's folder.

| Column | Required | Values |
| --- | --- | --- |
| `clip_id` | yes | unique, up to 80 characters, no personal data |
| `audio_path` | yes | e.g. `audio/hi-017.webm` |
| `language` | yes | `hi`, `en` or `hi-en` (code-mixed) |
| `reference_text` | for speech | what was said; empty for silence/noise clips |
| `keywords` | no | words that must come out exactly. CSV: `Dolo 650\|twice` (`\|` between keywords, `;` between acceptable spellings: `Pan 40;पैन 40`). JSONL: `["Dolo 650", ["Pan 40", "पैन 40"]]`. Each must appear in the reference. A keyword listed twice must be heard twice |
| `environment` | yes | `quiet`, `ward` or `waiting_hall` |
| `gender`, `age_band`, `literacy_band`, `accent` (or `region`) | no | free text bands; missing values are grouped as `unknown` |
| `speaker_id` | no | speaker code, e.g. `syn-07` |
| `content_type` | no | override the type guessed from the file extension (e.g. `audio/webm`) |

CSV example:

```csv
clip_id,audio_path,language,reference_text,keywords,gender,age_band,literacy_band,accent,environment,speaker_id
en-001,audio/en-001.webm,en,I take Dolo 650 two times a day.,Dolo 650|two,female,60+,low,bihar,waiting_hall,syn-03
hien-004,audio/hien-004.webm,hi-en,Doctor ने Pan 40 दी थी,Pan 40;पैन 40,male,18-39,medium,delhi,ward,syn-11
sil-001,audio/sil-001.webm,hi,,,,,,,waiting_hall,
```

JSONL may nest speaker fields: `{"clip_id": "...", ..., "speaker": {"gender": "female", "age_band": "60+"}}`.
A worked sample is in `backend/tests/data/stt_bench/`.

The tool checks the whole manifest before calling the engine (missing files, unknown languages or
environments, repeated ids, keywords missing from the reference) and lists every problem by line
number, without printing the reference text.

## 4. Run the tool

All commands from `E:\MediDesk AI\backend` in PowerShell.

### 4.1 Smoke test with the mock provider (no engine needed)

```powershell
uv run python tests/data/stt_bench/make_sample_audio.py E:\dev-cache\stt-bench-sample
uv run python -m scripts.stt_benchmark E:\dev-cache\stt-bench-sample\manifest.csv --provider mock --show-text
```

The mock always returns one fixed sentence, so its numbers mean nothing; the run only shows that the
tool works.

### 4.2 Self-hosted engine on the hospital network

Start an OpenAI-compatible transcription server (see `docs/deployment.md`, section 6 "Optional: local speech-to-text (voice)"), then:

```powershell
$env:STT_BASE_URL = "http://stt-server:8000"
$env:STT_MODEL = "<model name on that server>"
uv run python -m scripts.stt_benchmark E:\stt-bench\manifest.csv --provider openai_compatible
```

`--base-url` and `--model` override the environment for one run, which is handy for comparing
models. `STT_TIMEOUT_SECONDS`, `VOICE_MAX_SECONDS` and `VOICE_MAX_BYTES` are honoured. The tool
prints the address the audio is sent to before it starts.

### 4.3 Hosted engine

Only after the data processing agreement is signed, with volunteer or synthetic clips:

```powershell
$env:STT_BASE_URL = "https://<india-region endpoint>"
$env:STT_API_KEY = "<key>"      # never put the key in a file in Git
uv run python -m scripts.stt_benchmark E:\stt-bench\manifest.csv --provider openai_compatible
```

### 4.4 Options

| Option | Meaning |
| --- | --- |
| `--out-dir DIR` | where results go (default: the manifest's folder) |
| `--show-text` | include reference and transcript text in the results. Without it, results contain clip ids, numbers and the scripted keyword list only. Use only when everyone who will see the results may hear the clips |
| `--worst N` | how many worst clips to list (default 10) |
| `--code-mixed-language hi\|en` | language sent to the engine for `hi-en` clips (default `hi`, as a Hindi-language intake session would) |
| `--loose-devanagari` | treat nukta spellings (ज़/ज) and chandrabindu/anusvara (ँ/ं) as the same |
| `--max-wer`, `--max-cer`, `--max-keyword-error`, `--max-hallucination`, `--max-failure` | pass thresholds, **in percent** (`--max-wer 15` means 15 %) |
| `--max-latency-p95 SECONDS` | latency threshold |
| `--check-groups` | apply the rate thresholds to every group (gender, age band, ...) as well as overall |
| `--min-group-clips N` | smallest group checked by `--check-groups` (default 10) |

**There is no default pass mark.** Without thresholds the tool reports and exits 0 with a note that
the clinical safety lead sets them. Exit codes: `0` passed or report only, `1` a threshold failed,
`2` the manifest, provider or output folder could not be used.

Example (the numbers are placeholders, **not** recommendations):

```powershell
uv run python -m scripts.stt_benchmark E:\stt-bench\manifest.csv --provider openai_compatible `
  --max-wer <X> --max-keyword-error <Y> --max-hallucination <Z> --max-failure <F> `
  --max-latency-p95 10 --check-groups
```

## 5. Results

Each run writes two files named `stt-benchmark-<provider>-<UTC time>`:

- `.json`: everything, for the record: run time, provider, model, endpoint (without credentials),
  manifest name and SHA-256, normalisation, thresholds, verdict, summary, breakdowns, keyword table
  and per-clip results (with each audio file's SHA-256, so the exact clips can be identified later).
- `.md`: a readable report: verdict and checks, summary table, breakdown tables, keyword table,
  worst clips, silence clips that produced text, speech clips without a transcript.

### 5.1 How the numbers are worked out

**Normalisation** (applied to references, transcripts and keywords before comparing): Unicode NFC;
zero-width characters removed; case folded (Latin lowercase); punctuation removed, including the
danda `।` and double danda `॥`; Devanagari and other Unicode digits read as 0-9; `1,000` becomes
`1000` and `2.5` stays one number; a space is put between digits and letters (`650mg` = `650 mg`);
spaces collapsed. No transliteration between scripts.

| Metric | Definition |
| --- | --- |
| WER | (substitutions + deletions + insertions) ÷ reference words, summed over all speech clips (clips with a non-empty reference). A speech clip with no transcript (no speech, too short, timeout, engine error) counts as an empty transcript, so every reference word is a deletion: an engine cannot look accurate by refusing hard clips |
| WER, transcribed clips only | the same over clips that produced a transcript (shown for information) |
| Word errors S / D / I | the three kinds of error. Many insertions mean the engine adds words nobody said |
| CER | the same as WER over characters (Unicode code points, single spaces included; a Devanagari vowel sign counts as one character) |
| Keyword error rate | keywords not found ÷ keywords listed, over speech clips. A keyword is found only if one of its spellings appears as whole words, in order, in the normalised transcript (`Pan 40` is not found in `Pantop 40`, `650` is not found in `1650`) |
| Hallucination rate | silence/noise clips whose output would have been shown to the speaker ÷ silence/noise clips the engine answered. Output refused by the app's rules (empty, punctuation only, a known silence phrase like "Thank you" or "धन्यवाद", shorter than 1 second) is not a hallucination. Timeouts and engine errors are left out of this rate and counted as failures |
| Failure rate | speech clips with no usable transcript ÷ speech clips |
| Latency p50 / p95 / max | time for each engine call (nearest-rank percentiles), over every clip sent to the engine |

The per-keyword table lists every keyword with how often it was missed, labelled `number` or
`term`, misses first.

### 5.2 Reading the results

- **Look at the keyword table first.** A medicine name that is missed even once in five tries is a
  real risk: the patient may not notice and the clinician may approve it (H-08).
- **Compare groups, not just the total.** An engine that is fine for young, literate city speakers
  and poor for older speakers with low literacy fails the equity goal (SM-C5), even if the overall
  WER looks good. Groups with fewer than 10 clips are marked `*`: too small to judge alone.
- **Any hallucination on silence is serious.** The app already refuses empty output and a few known
  phrases; anything else that comes out of silence ("I have a headache") is shown to the patient.
- **High failure rate** means patients will often have to type instead; that is safe but frustrating.
- **Published WER figures are optimistic.** Expect real waiting-hall numbers to be worse than
  vendor benchmarks (research report, technical section 1).
- **Script differences** count as WER errors (`डोलो` vs `Dolo`). If an engine writes English words in
  Devanagari, its WER on `hi-en` clips will look worse than it reads to a patient; judge medicine
  names by the keyword table and its accepted spellings.

## 6. Sign-off

1. **Before running**, the clinical safety lead writes down the thresholds (WER, keyword error rate,
   hallucination rate, failure rate, latency, and whether every group must pass) and the list of
   accepted keyword spellings. Setting thresholds after seeing the results is not allowed. This
   answers PRD open question 14.
2. Run the tool with those thresholds and `--check-groups`.
3. Keep the `.json` and `.md` files with the sign-off record. Record:

   | Item | Value |
   | --- | --- |
   | Engine and model | |
   | Server / endpoint and hosting (self-hosted / hosted with DPA reference) | |
   | Run date (from the results file) | |
   | Manifest name and SHA-256 | |
   | Number of clips and speakers | |
   | Thresholds used | |
   | Verdict | |
   | Clinical safety lead (name, signature, date) | |

4. If the run **passes**, the clinical safety lead may approve turning voice on for the pilot,
   together with the other conditions in H-08 (scenarios S-17 to S-19, consent wording, staff
   briefing). Update the H-08 entry in `docs/clinical-safety.md` with the result.
5. If it **fails**, voice stays off. Try another engine or model and run again.
6. **Any change** to the engine, model, server settings (for example voice-activity detection) or
   the app's voice limits needs a new run (FR-60).

## 7. Limits of this test

- It measures transcription only. It does not test the confirm-before-save screens, whether
  patients notice mistakes, or how clinicians read spoken answers. Those are checked in the
  supervised pilot (SM-13 pilot measures).
- About 200 clips gives a rough estimate. A 2 % keyword error rate on 300 keywords is 6 misses;
  small changes between runs may be chance.
- A pass is not clinical validation or regulatory approval.
