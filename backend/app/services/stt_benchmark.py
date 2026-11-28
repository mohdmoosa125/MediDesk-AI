"""Speech engine acceptance benchmark (PRD FR-60, SM-13; clinical-safety hazard H-08).

A hospital runs this before turning voice on, against a candidate speech-to-text engine,
with about 200 synthetic or consented-volunteer clips (never real patient audio). Pure
logic lives here (manifest parsing, normalisation, metrics, thresholds, report rendering);
``scripts/stt_benchmark.py`` is the command line around it.

Metrics (all rates are fractions 0-1 internally, shown as percentages):
- WER / CER: corpus word / character error rate = (substitutions + deletions + insertions)
  / reference length, over speech clips (reference not empty). A speech clip that got no
  transcript (no speech, too short, timeout, provider error ...) counts as an empty
  transcript, so an engine cannot look accurate by refusing hard clips. The same figures on
  transcribed clips only are reported too.
- Keyword error rate: share of keyword instances (medicine names, numbers) that do not
  appear exactly, as a whole-word sequence, in the normalised transcript.
- Hallucination rate: silence / noise clips (empty reference) whose transcript would be
  shown to the speaker, i.e. not refused as ``no_speech`` by the same rules as
  ``voice_service.transcribe``. Clips that failed with timeout / provider error are left
  out of this rate (they are counted as failures).
- Failure rate: speech clips that got no transcript.
- Latency p50 / p95 / max over every clip the engine was called for.

No pass mark is built in: the clinical safety lead sets the thresholds (PRD open question 14).
Reference and transcript text never appear in results unless ``show_text`` is set.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import time
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from app.providers.stt_base import (
    AUDIO_TOO_SHORT,
    NO_SPEECH,
    PROVIDER_ERROR,
    TIMEOUT,
    STTError,
    STTProvider,
)
from app.services.voice_service import (
    ACCEPTED_AUDIO,
    AUDIO_TOO_LONG,
    DURATION_GRACE_MS,
    MIN_DURATION_MS,
    is_no_speech,
)

BENCHMARK_VERSION = "1"

LANGUAGES = ("hi", "en", "hi-en")
ENVIRONMENTS = ("quiet", "ward", "waiting_hall")
SPEAKER_FIELDS = ("gender", "age_band", "literacy_band", "accent")
BREAKDOWN_FIELDS = ("language", "environment", *SPEAKER_FIELDS)
UNKNOWN = "unknown"
# FR-60: "about 200 clips"; smaller sets get a note in the report.
RECOMMENDED_CLIPS = 200
# Groups smaller than this get a "small group" note.
SMALL_GROUP = 10

TRANSCRIBED = "transcribed"
AUDIO_TOO_LARGE = "audio_too_large"  # refused before calling the engine (VOICE_MAX_BYTES)
# Outcomes that say nothing about hallucination (the engine did not answer).
ENGINE_FAILURES = (TIMEOUT, PROVIDER_ERROR, AUDIO_TOO_LARGE)

KEYWORD_SEPARATOR = "|"
ALTERNATIVE_SEPARATOR = ";"

_EXTENSION_TYPES = {f".{ext}": ctype for ctype, ext in ACCEPTED_AUDIO.items()}
_EXTENSION_TYPES[".wav"] = "audio/wav"
_EXTENSION_TYPES[".mp4"] = "audio/mp4"

NO_THRESHOLDS_NOTE = (
    "No pass thresholds were given, so this run only reports. The clinical safety lead sets "
    "the WER, keyword error and hallucination thresholds (PRD open question 14, FR-60) "
    "before voice can be enabled."
)


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------


class ManifestError(ValueError):
    """The manifest cannot be used. Messages name rows and fields, never reference text."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class Keyword:
    """One required keyword; any of ``alternatives`` (e.g. "Pan 40" / "पैन 40") counts."""

    alternatives: tuple[str, ...]

    @property
    def label(self) -> str:
        return " / ".join(self.alternatives)


@dataclass(frozen=True)
class Clip:
    clip_id: str
    audio_path: Path
    language: str
    reference_text: str
    keywords: tuple[Keyword, ...]
    environment: str
    content_type: str
    speaker: dict[str, str] = field(default_factory=dict)
    speaker_id: str | None = None

    def attribute(self, name: str) -> str:
        if name == "language":
            return self.language
        if name == "environment":
            return self.environment
        return self.speaker.get(name) or UNKNOWN


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, int | float) and not isinstance(value, bool):
        return str(value)
    raise TypeError


def _parse_keywords(value: object) -> tuple[Keyword, ...]:
    """CSV: "Dolo 650|Pan 40;पैन 40" ("|" between keywords, ";" between spellings).
    JSONL: a list of strings and/or lists of alternative spellings (or the CSV string form)."""
    if value is None or value == "":
        return ()
    items: list[object]
    if isinstance(value, str):
        items = [part for part in value.split(KEYWORD_SEPARATOR)]
    elif isinstance(value, list):
        items = list(value)
    else:
        raise TypeError
    keywords: list[Keyword] = []
    for item in items:
        if isinstance(item, str):
            alternatives = [alt.strip() for alt in item.split(ALTERNATIVE_SEPARATOR)]
        elif isinstance(item, list) and all(isinstance(alt, str) for alt in item):
            alternatives = [alt.strip() for alt in item]
        else:
            raise TypeError
        alternatives = [alt for alt in alternatives if alt]
        if alternatives:
            keywords.append(Keyword(tuple(alternatives)))
    return tuple(keywords)


def _content_type(path: Path, override: str) -> str | None:
    if override:
        base = override.split(";", 1)[0].strip().lower()
        return base if base in ACCEPTED_AUDIO else None
    return _EXTENSION_TYPES.get(path.suffix.lower())


def parse_rows(
    rows: Iterable[tuple[int, dict]],
    base_dir: Path,
    *,
    check_files: bool = True,
    options: NormaliseOptions | None = None,
) -> list[Clip]:
    """Validate manifest rows (``(line number, mapping)``) and build clips.

    Audio paths are relative to ``base_dir`` (the manifest's folder) unless absolute. Every
    problem is collected; a ``ManifestError`` lists them all."""
    options = options or NormaliseOptions()
    errors: list[str] = []
    clips: list[Clip] = []
    seen: set[str] = set()
    for line, row in rows:
        where = f"line {line}"
        errors_before = len(errors)
        if not isinstance(row, dict):
            errors.append(f"{where}: expected an object")
            continue
        speaker_raw = row.get("speaker")
        merged = dict(row)
        if isinstance(speaker_raw, dict):
            merged = {**speaker_raw, **{k: v for k, v in row.items() if k != "speaker"}}
        try:
            clip_id = _text(merged.get("clip_id"))
            audio = _text(merged.get("audio_path"))
            language = _text(merged.get("language")).lower()
            reference = _text(merged.get("reference_text"))
            environment = _text(merged.get("environment")).lower()
            content_override = _text(merged.get("content_type"))
            speaker_id = _text(merged.get("speaker_id")) or None
            speaker = {}
            for name in SPEAKER_FIELDS:
                raw = merged.get(name)
                if name == "accent" and not raw:
                    raw = merged.get("region")
                value = _text(raw).lower()
                if value:
                    speaker[name] = value[:60]
        except TypeError:
            errors.append(f"{where}: fields must be text")
            continue
        try:
            keywords = _parse_keywords(merged.get("keywords"))
        except TypeError:
            errors.append(f"{where}: keywords must be text or a list of text")
            continue

        if not clip_id:
            errors.append(f"{where}: clip_id is missing")
        elif len(clip_id) > 80:
            errors.append(f"{where}: clip_id is longer than 80 characters")
        elif clip_id in seen:
            errors.append(f"{where}: clip_id {clip_id!r} is repeated")
        seen.add(clip_id)
        if language not in LANGUAGES:
            errors.append(f"{where}: language must be one of {', '.join(LANGUAGES)}")
        if environment not in ENVIRONMENTS:
            errors.append(f"{where}: environment must be one of {', '.join(ENVIRONMENTS)}")
        path = Path(audio)
        if not audio:
            errors.append(f"{where}: audio_path is missing")
        else:
            if not path.is_absolute():
                path = base_dir / path
            if check_files and not path.is_file():
                errors.append(f"{where}: audio file not found ({audio})")
        content_type = _content_type(path, content_override) if audio else None
        if audio and content_type is None:
            errors.append(
                f"{where}: unsupported audio type (use .wav, .webm, .ogg, .m4a, .mp3, .aac "
                "or a content_type column)"
            )
        normalised_reference = normalise(reference, options)
        if keywords and not normalised_reference:
            errors.append(f"{where}: a silence/noise clip (empty reference) cannot have keywords")
        for number, keyword in enumerate(keywords, start=1):
            if not any(
                count_occurrences(normalise(alt, options), normalised_reference)
                for alt in keyword.alternatives
            ):
                errors.append(f"{where}: keyword {number} does not appear in the reference text")
        if len(errors) > errors_before:
            continue
        clips.append(
            Clip(
                clip_id=clip_id,
                audio_path=path,
                language=language,
                reference_text=reference,
                keywords=keywords,
                environment=environment,
                content_type=content_type or "",
                speaker=speaker,
                speaker_id=speaker_id,
            )
        )
    if not clips and not errors:
        errors.append("the manifest has no clips")
    if errors:
        raise ManifestError(errors)
    return clips


def read_rows(path: Path) -> list[tuple[int, dict]]:
    """Rows of a CSV (header row) or JSONL (one object per line) manifest."""
    suffix = path.suffix.lower()
    if suffix not in (".csv", ".jsonl", ".ndjson"):
        raise ManifestError(["the manifest must be a .csv or .jsonl file"])
    text = path.read_text(encoding="utf-8-sig")
    if suffix in (".jsonl", ".ndjson"):
        rows: list[tuple[int, dict]] = []
        errors: list[str] = []
        for number, line in enumerate(text.splitlines(), start=1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            try:
                rows.append((number, json.loads(line)))
            except json.JSONDecodeError:
                errors.append(f"line {number}: not valid JSON")
        if errors:
            raise ManifestError(errors)
        return rows
    reader = csv.DictReader(io.StringIO(text, newline=""))
    missing = {"clip_id", "audio_path", "language", "environment"} - set(reader.fieldnames or [])
    if missing:
        raise ManifestError([f"CSV header is missing: {', '.join(sorted(missing))}"])
    # reader.line_num: file line where the row ends (the header is line 1).
    return [(reader.line_num, row) for row in reader]


def load_manifest(path: Path, options: NormaliseOptions | None = None) -> list[Clip]:
    return parse_rows(read_rows(path), path.parent, options=options)


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NormaliseOptions:
    """``loose_devanagari``: ignore nukta and treat chandrabindu as anusvara (spelling
    variants engines produce for the same word). Off by default. No transliteration is ever
    done: Latin "Pan 40" and Devanagari "पैन 40" are different words (list both spellings as
    keyword alternatives instead)."""

    loose_devanagari: bool = False

    def describe(self) -> str:
        parts = [
            "NFC",
            "case-folded",
            "punctuation and danda removed",
            "Unicode digits as 0-9",
            "digit/letter boundaries split",
            "whitespace collapsed",
            "no transliteration",
        ]
        if self.loose_devanagari:
            parts.append("nukta ignored, chandrabindu = anusvara")
        return ", ".join(parts)


_NUKTA = "\u093c"
_CHANDRABINDU = "\u0901"
_ANUSVARA = "\u0902"


def _kind(ch: str) -> str:
    """ "d" digit, "w" letter or mark (incl. Devanagari vowel signs and virama), else "p"."""
    if ch.isdecimal():
        return "d"
    return "w" if unicodedata.category(ch)[0] in "LMN" else "p"


def normalise(text: str, options: NormaliseOptions | None = None) -> str:
    """Comparison form of a reference, transcript or keyword (see NormaliseOptions)."""
    options = options or NormaliseOptions()
    text = unicodedata.normalize("NFC", text or "")
    # Drop format characters (zero-width joiner/non-joiner, BOM, soft hyphen).
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    if options.loose_devanagari:
        text = text.replace(_NUKTA, "").replace(_CHANDRABINDU, _ANUSVARA)
    text = text.casefold()
    out: list[str] = []
    previous = " "
    for index, ch in enumerate(text):
        kind = _kind(ch)
        if kind == "p":
            # Keep a decimal point inside a number ("2.5"); drop thousands separators
            # ("1,000" / "1,00,000" -> "1000" / "100000"); anything else separates words.
            before = text[index - 1] if index else ""
            after = text[index + 1] if index + 1 < len(text) else ""
            if ch in ".," and before.isdecimal() and after.isdecimal():
                if ch == ".":
                    out.append(".")
                continue
            out.append(" ")
            previous = " "
            continue
        if kind == "d":
            ch = str(unicodedata.decimal(ch))
        if previous != " " and out and (previous == "d") != (kind == "d"):
            out.append(" ")  # "650mg" -> "650 mg"
        out.append(ch)
        previous = kind
    return " ".join("".join(out).split())


# ---------------------------------------------------------------------------
# Edit distance and metrics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EditCounts:
    substitutions: int = 0
    deletions: int = 0
    insertions: int = 0
    reference_length: int = 0

    @property
    def errors(self) -> int:
        return self.substitutions + self.deletions + self.insertions

    def __add__(self, other: EditCounts) -> EditCounts:
        return EditCounts(
            self.substitutions + other.substitutions,
            self.deletions + other.deletions,
            self.insertions + other.insertions,
            self.reference_length + other.reference_length,
        )

    @property
    def rate(self) -> float | None:
        return self.errors / self.reference_length if self.reference_length else None


def edit_counts(reference: Sequence, hypothesis: Sequence) -> EditCounts:
    """Levenshtein alignment with substitution / deletion / insertion counts (minimum total
    edits; ties prefer substitution, then deletion). Pure Python, O(len * len) time."""
    # Each cell: (total, substitutions, deletions, insertions).
    previous = [(j, 0, 0, j) for j in range(len(hypothesis) + 1)]
    for i, ref_item in enumerate(reference, start=1):
        current = [(i, 0, i, 0)]
        for j, hyp_item in enumerate(hypothesis, start=1):
            diagonal = previous[j - 1]
            if ref_item == hyp_item:
                best = diagonal
            else:
                sub = (diagonal[0] + 1, diagonal[1] + 1, diagonal[2], diagonal[3])
                up = previous[j]
                dele = (up[0] + 1, up[1], up[2] + 1, up[3])
                left = current[j - 1]
                ins = (left[0] + 1, left[1], left[2], left[3] + 1)
                best = min((sub, dele, ins), key=lambda cell: cell[0])
            current.append(best)
        previous = current
    total, subs, dels, ins = previous[-1]
    return EditCounts(subs, dels, ins, len(reference))


def word_counts(reference: str, hypothesis: str) -> EditCounts:
    """Both arguments already normalised."""
    return edit_counts(reference.split(), hypothesis.split())


def char_counts(reference: str, hypothesis: str) -> EditCounts:
    """Unicode code points of the normalised text, single spaces included (a Devanagari
    vowel sign or virama is one character)."""
    return edit_counts(list(reference), list(hypothesis))


def count_occurrences(needle: str, haystack: str) -> int:
    """Non-overlapping whole-word occurrences of normalised ``needle`` in ``haystack``."""
    words = needle.split()
    tokens = haystack.split()
    if not words:
        return 0
    count = 0
    index = 0
    while index + len(words) <= len(tokens):
        if tokens[index : index + len(words)] == words:
            count += 1
            index += len(words)
        else:
            index += 1
    return count


def keyword_kind(keyword: Keyword, options: NormaliseOptions | None = None) -> str:
    """ "number" when every word of the first spelling is a number, else "term"."""
    words = normalise(keyword.alternatives[0], options).split()
    if words and all(word.replace(".", "").isdecimal() for word in words):
        return "number"
    return "term"


def keyword_outcomes(
    keywords: Sequence[Keyword], hypothesis: str, options: NormaliseOptions | None = None
) -> list[bool]:
    """Found / missed per keyword instance. A keyword listed twice must appear twice."""
    needed: dict[tuple[str, ...], int] = {}
    found: list[bool] = []
    for keyword in keywords:
        alternatives = tuple(normalise(alt, options) for alt in keyword.alternatives)
        needed[alternatives] = needed.get(alternatives, 0) + 1
        available = sum(count_occurrences(alt, hypothesis) for alt in alternatives)
        found.append(available >= needed[alternatives])
    return found


def percentile(values: Sequence[float], pct: float) -> float | None:
    """Nearest-rank percentile (p95 of 20 values is the 19th smallest)."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


# ---------------------------------------------------------------------------
# Running clips
# ---------------------------------------------------------------------------


@dataclass
class ClipResult:
    clip: Clip
    outcome: str  # "transcribed", "no_speech" or an error code
    hypothesis: str  # transcript as returned (stripped); "" unless outcome is transcribed
    latency_ms: int | None  # None when the engine was not called
    duration_ms: int | None
    audio_sha256: str
    words: EditCounts
    chars: EditCounts
    keywords_found: list[bool]

    @property
    def is_speech(self) -> bool:
        return bool(self.words.reference_length)

    @property
    def transcribed(self) -> bool:
        return self.outcome == TRANSCRIBED

    @property
    def hallucinated(self) -> bool | None:
        """Silence clips only: True when text would have been shown to the speaker; None
        for speech clips and silence clips the engine did not answer."""
        if self.is_speech or self.outcome in ENGINE_FAILURES:
            return None
        return self.transcribed


def outcome_for(
    text: str | None,
    duration_ms: int | None,
    error_code: str | None,
    max_seconds: int,
) -> str:
    """Same decision as ``voice_service.transcribe``: provider error, no speech (empty or a
    known silence hallucination), too short (< 1 s) or too long, else transcribed."""
    if error_code:
        return error_code
    if is_no_speech(text or ""):
        return NO_SPEECH
    if duration_ms is not None and duration_ms < MIN_DURATION_MS:
        return AUDIO_TOO_SHORT
    if duration_ms is not None and duration_ms > max_seconds * 1000 + DURATION_GRACE_MS:
        return AUDIO_TOO_LONG
    return TRANSCRIBED


def score_clip(
    clip: Clip,
    outcome: str,
    text: str,
    *,
    latency_ms: int | None,
    duration_ms: int | None = None,
    audio_sha256: str = "",
    options: NormaliseOptions | None = None,
) -> ClipResult:
    hypothesis = text.strip() if outcome == TRANSCRIBED else ""
    reference = normalise(clip.reference_text, options)
    shown = normalise(hypothesis, options)
    return ClipResult(
        clip=clip,
        outcome=outcome,
        hypothesis=hypothesis,
        latency_ms=latency_ms,
        duration_ms=duration_ms,
        audio_sha256=audio_sha256,
        words=word_counts(reference, shown),
        chars=char_counts(reference, shown),
        keywords_found=keyword_outcomes(clip.keywords, shown, options),
    )


def request_language(clip: Clip, code_mixed_language: str = "hi") -> str:
    """Language sent to the engine. The app sends the session language; code-mixed
    (hi-en) clips are sent as ``code_mixed_language`` (Hindi by default)."""
    return code_mixed_language if clip.language == "hi-en" else clip.language


def run_clip(
    provider: STTProvider,
    clip: Clip,
    *,
    max_bytes: int,
    max_seconds: int,
    code_mixed_language: str = "hi",
    options: NormaliseOptions | None = None,
    timer: Callable[[], float] = time.perf_counter,
    read: Callable[[Path], bytes] = Path.read_bytes,
) -> ClipResult:
    audio = read(clip.audio_path)
    digest = hashlib.sha256(audio).hexdigest()
    if not audio:
        return score_clip(
            clip, AUDIO_TOO_SHORT, "", latency_ms=None, audio_sha256=digest, options=options
        )
    if len(audio) > max_bytes:
        return score_clip(
            clip, AUDIO_TOO_LARGE, "", latency_ms=None, audio_sha256=digest, options=options
        )
    text = ""
    duration_ms = None
    error_code = None
    started = timer()
    try:
        result = provider.transcribe(
            audio, clip.content_type, request_language(clip, code_mixed_language)
        )
        text = (result.text or "").strip()
        duration_ms = result.duration_ms
    except STTError as exc:
        error_code = exc.code
    except Exception:  # an engine bug counts as a provider error, like in the app
        error_code = PROVIDER_ERROR
    latency_ms = int(round((timer() - started) * 1000))
    outcome = outcome_for(text, duration_ms, error_code, max_seconds)
    return score_clip(
        clip,
        outcome,
        text,
        latency_ms=latency_ms,
        duration_ms=duration_ms,
        audio_sha256=digest,
        options=options,
    )


def run_benchmark(
    provider: STTProvider,
    clips: Sequence[Clip],
    *,
    max_bytes: int,
    max_seconds: int,
    code_mixed_language: str = "hi",
    options: NormaliseOptions | None = None,
    timer: Callable[[], float] = time.perf_counter,
    read: Callable[[Path], bytes] = Path.read_bytes,
    progress: Callable[[int, int], None] | None = None,
) -> list[ClipResult]:
    results = []
    for number, clip in enumerate(clips, start=1):
        results.append(
            run_clip(
                provider,
                clip,
                max_bytes=max_bytes,
                max_seconds=max_seconds,
                code_mixed_language=code_mixed_language,
                options=options,
                timer=timer,
                read=read,
            )
        )
        if progress:
            progress(number, len(clips))
    return results


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def summarise(results: Sequence[ClipResult]) -> dict:
    """Metrics for a set of clip results (the whole run or one breakdown group)."""
    speech = [r for r in results if r.is_speech]
    silence = [r for r in results if not r.is_speech]
    transcribed_speech = [r for r in speech if r.transcribed]
    words = sum((r.words for r in speech), EditCounts())
    chars = sum((r.chars for r in speech), EditCounts())
    words_ok = sum((r.words for r in transcribed_speech), EditCounts())
    chars_ok = sum((r.chars for r in transcribed_speech), EditCounts())
    keyword_total = sum(len(r.keywords_found) for r in speech)
    keyword_missed = sum(r.keywords_found.count(False) for r in speech)
    judged_silence = [r for r in silence if r.hallucinated is not None]
    hallucinated = sum(1 for r in judged_silence if r.hallucinated)
    failed_speech = len(speech) - len(transcribed_speech)
    latencies = [r.latency_ms for r in results if r.latency_ms is not None]
    outcomes: dict[str, int] = {}
    for r in results:
        outcomes[r.outcome] = outcomes.get(r.outcome, 0) + 1
    return {
        "clips": len(results),
        "speech_clips": len(speech),
        "silence_clips": len(silence),
        "wer": words.rate,
        "cer": chars.rate,
        "word_edits": {
            "substitutions": words.substitutions,
            "deletions": words.deletions,
            "insertions": words.insertions,
            "reference_words": words.reference_length,
        },
        "char_edits": {
            "substitutions": chars.substitutions,
            "deletions": chars.deletions,
            "insertions": chars.insertions,
            "reference_chars": chars.reference_length,
        },
        "wer_transcribed_only": words_ok.rate,
        "cer_transcribed_only": chars_ok.rate,
        "keyword_instances": keyword_total,
        "keyword_missed": keyword_missed,
        "keyword_error_rate": _rate(keyword_missed, keyword_total),
        "silence_clips_judged": len(judged_silence),
        "hallucinated_clips": hallucinated,
        "hallucination_rate": _rate(hallucinated, len(judged_silence)),
        "failed_speech_clips": failed_speech,
        "failure_rate": _rate(failed_speech, len(speech)),
        "outcomes": dict(sorted(outcomes.items())),
        "latency_ms": {
            "measured": len(latencies),
            "p50": percentile(latencies, 50),
            "p95": percentile(latencies, 95),
            "max": max(latencies) if latencies else None,
        },
    }


def breakdowns(results: Sequence[ClipResult]) -> dict[str, dict[str, dict]]:
    """``{attribute: {group: summary}}`` for language, environment and speaker attributes."""
    out: dict[str, dict[str, dict]] = {}
    for name in BREAKDOWN_FIELDS:
        groups: dict[str, list[ClipResult]] = {}
        for r in results:
            groups.setdefault(r.clip.attribute(name), []).append(r)
        out[name] = {group: summarise(items) for group, items in sorted(groups.items())}
    return out


def keyword_table(
    results: Sequence[ClipResult], options: NormaliseOptions | None = None
) -> list[dict]:
    """Per keyword (by normalised spellings): instances, missed, miss rate, kind."""
    table: dict[tuple[str, ...], dict] = {}
    for r in results:
        if not r.is_speech:
            continue
        for keyword, found in zip(r.clip.keywords, r.keywords_found, strict=True):
            key = tuple(normalise(alt, options) for alt in keyword.alternatives)
            entry = table.setdefault(
                key,
                {
                    "keyword": keyword.label,
                    "kind": keyword_kind(keyword, options),
                    "instances": 0,
                    "missed": 0,
                },
            )
            entry["instances"] += 1
            entry["missed"] += 0 if found else 1
    rows = list(table.values())
    for row in rows:
        row["miss_rate"] = row["missed"] / row["instances"]
    rows.sort(key=lambda row: (-row["missed"], -row["miss_rate"], row["keyword"]))
    return rows


# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------

# (metric key in a summary, label, threshold attribute)
_CHECKS = (
    ("wer", "WER", "max_wer"),
    ("cer", "CER", "max_cer"),
    ("keyword_error_rate", "Keyword error rate", "max_keyword_error"),
    ("hallucination_rate", "Hallucination rate", "max_hallucination"),
    ("failure_rate", "Failure rate (speech clips without a transcript)", "max_failure"),
)


@dataclass(frozen=True)
class Thresholds:
    """Rates as fractions (0.15 = 15 %); ``max_latency_p95_ms`` in milliseconds. None = not
    checked. ``check_groups`` also applies the rate thresholds to every breakdown group with
    at least ``min_group_clips`` clips (equity across gender, age and literacy, SM-C5)."""

    max_wer: float | None = None
    max_cer: float | None = None
    max_keyword_error: float | None = None
    max_hallucination: float | None = None
    max_failure: float | None = None
    max_latency_p95_ms: float | None = None
    check_groups: bool = False
    min_group_clips: int = SMALL_GROUP

    @property
    def any(self) -> bool:
        return any(getattr(self, attr) is not None for _, _, attr in _CHECKS) or (
            self.max_latency_p95_ms is not None
        )

    def as_dict(self) -> dict:
        return {
            "max_wer": self.max_wer,
            "max_cer": self.max_cer,
            "max_keyword_error": self.max_keyword_error,
            "max_hallucination": self.max_hallucination,
            "max_failure": self.max_failure,
            "max_latency_p95_ms": self.max_latency_p95_ms,
            "check_groups": self.check_groups,
            "min_group_clips": self.min_group_clips,
        }


def check_thresholds(summary: dict, groups: dict[str, dict[str, dict]], t: Thresholds) -> list:
    """One check per threshold (overall), plus per group when ``check_groups``. An overall
    metric that cannot be measured (e.g. no silence clips) fails its check."""
    checks: list[dict] = []
    for key, label, attr in _CHECKS:
        limit = getattr(t, attr)
        if limit is None:
            continue
        value = summary[key]
        checks.append(
            {
                "scope": "overall",
                "metric": key,
                "label": label,
                "value": value,
                "threshold": limit,
                "passed": value is not None and value <= limit,
                "note": None if value is not None else "not measurable with this manifest",
            }
        )
        if not t.check_groups:
            continue
        for attribute, by_group in groups.items():
            for group, group_summary in by_group.items():
                group_value = group_summary[key]
                if group_summary["clips"] < t.min_group_clips or group_value is None:
                    continue
                checks.append(
                    {
                        "scope": f"{attribute}={group}",
                        "metric": key,
                        "label": label,
                        "value": group_value,
                        "threshold": limit,
                        "passed": group_value <= limit,
                        "note": None,
                    }
                )
    if t.max_latency_p95_ms is not None:
        p95 = summary["latency_ms"]["p95"]
        checks.append(
            {
                "scope": "overall",
                "metric": "latency_p95_ms",
                "label": "Latency p95 (ms)",
                "value": p95,
                "threshold": t.max_latency_p95_ms,
                "passed": p95 is not None and p95 <= t.max_latency_p95_ms,
                "note": None if p95 is not None else "no clip reached the engine",
            }
        )
    return checks


def verdict(checks: Sequence[dict], thresholds: Thresholds) -> str:
    """ "no_thresholds", "pass" or "fail"."""
    if not thresholds.any:
        return "no_thresholds"
    return "pass" if all(check["passed"] for check in checks) else "fail"


def exit_code(result_verdict: str) -> int:
    return 1 if result_verdict == "fail" else 0


# ---------------------------------------------------------------------------
# Results document and Markdown report
# ---------------------------------------------------------------------------


def _clip_row(r: ClipResult, show_text: bool) -> dict:
    row = {
        "clip_id": r.clip.clip_id,
        "language": r.clip.language,
        "environment": r.clip.environment,
        "speaker": dict(r.clip.speaker),
        "speaker_id": r.clip.speaker_id,
        "kind": "speech" if r.is_speech else "silence",
        "outcome": r.outcome,
        "wer": r.words.rate,
        "cer": r.chars.rate,
        "word_errors": r.words.errors,
        "reference_words": r.words.reference_length,
        "keyword_instances": len(r.keywords_found),
        "keyword_missed": r.keywords_found.count(False),
        "hallucinated": r.hallucinated,
        "latency_ms": r.latency_ms,
        "duration_ms": r.duration_ms,
        "audio_sha256": r.audio_sha256,
    }
    if show_text:
        row["reference_text"] = r.clip.reference_text
        row["transcript"] = r.hypothesis
        row["missed_keywords"] = [
            k.label for k, found in zip(r.clip.keywords, r.keywords_found, strict=True) if not found
        ]
    return row


def build_results(
    results: Sequence[ClipResult],
    *,
    provider: str,
    model: str | None,
    endpoint: str | None,
    manifest_name: str,
    manifest_sha256: str,
    run_at: str,
    thresholds: Thresholds,
    options: NormaliseOptions | None = None,
    show_text: bool = False,
    code_mixed_language: str = "hi",
    worst: int = 10,
) -> dict:
    """JSON-serialisable results. Reference and transcript text only with ``show_text``."""
    options = options or NormaliseOptions()
    summary = summarise(results)
    groups = breakdowns(results)
    checks = check_thresholds(summary, groups, thresholds)
    result_verdict = verdict(checks, thresholds)
    speech = [r for r in results if r.is_speech]
    worst_clips = sorted(
        speech,
        key=lambda r: (
            -(r.words.rate or 0.0),
            -r.keywords_found.count(False),
            r.clip.clip_id,
        ),
    )
    worst_clips = [r for r in worst_clips if r.words.errors or False in r.keywords_found]
    notes = []
    if result_verdict == "no_thresholds":
        notes.append(NO_THRESHOLDS_NOTE)
    if len(results) < RECOMMENDED_CLIPS:
        notes.append(
            f"This run has {len(results)} clips; the acceptance set should have about "
            f"{RECOMMENDED_CLIPS} (FR-60)."
        )
    if not summary["silence_clips"]:
        notes.append("No silence/noise clips: the hallucination rate cannot be measured.")
    if not summary["keyword_instances"]:
        notes.append("No keywords: the keyword error rate cannot be measured.")
    if provider == "mock":
        notes.append("Mock provider: these numbers say nothing about a real speech engine.")
    return {
        "benchmark_version": BENCHMARK_VERSION,
        "run_at": run_at,
        "provider": provider,
        "model": model,
        "endpoint": endpoint,
        "manifest": {"name": manifest_name, "sha256": manifest_sha256},
        "normalisation": options.describe(),
        "code_mixed_language": code_mixed_language,
        "text_included": show_text,
        "thresholds": thresholds.as_dict(),
        "verdict": result_verdict,
        "checks": checks,
        "notes": notes,
        "summary": summary,
        "breakdowns": groups,
        "keywords": keyword_table(results, options),
        "worst_clips": [r.clip.clip_id for r in worst_clips[: max(0, worst)]],
        "clips": [_clip_row(r, show_text) for r in results],
    }


def format_percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f} %"


def format_ms(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.0f} ms"


def _cell(value: object) -> str:
    """Table cell: no pipes or line breaks (text comes from the manifest or the engine)."""
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _table(header: Sequence[str], rows: Iterable[Sequence[object]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(_cell(value) for value in row) + " |" for row in rows]
    return lines


def _format_value(metric: str, value: float | None) -> str:
    return format_ms(value) if metric == "latency_p95_ms" else format_percent(value)


def render_markdown(results: dict) -> str:
    """Readable report from ``build_results`` output (text only if it was included)."""
    s = results["summary"]
    by_id = {row["clip_id"]: row for row in results["clips"]}
    lines = [
        "# Speech engine acceptance benchmark",
        "",
        "Synthetic or consented-volunteer clips only. Results apply to this engine, model and "
        "date; any engine or model change needs a new run (FR-60).",
        "",
        *_table(
            ("Item", "Value"),
            [
                ("Run at (UTC)", results["run_at"]),
                ("Provider", results["provider"]),
                ("Model", results["model"] or "n/a"),
                ("Endpoint", results["endpoint"] or "n/a"),
                ("Manifest", results["manifest"]["name"]),
                ("Manifest SHA-256", results["manifest"]["sha256"]),
                (
                    "Clips",
                    f"{s['clips']} ({s['speech_clips']} speech, "
                    f"{s['silence_clips']} silence/noise)",
                ),
                ("Code-mixed clips sent as", results["code_mixed_language"]),
                ("Normalisation", results["normalisation"]),
                ("Benchmark version", results["benchmark_version"]),
            ],
        ),
        "",
        "## Verdict",
        "",
    ]
    result_verdict = results["verdict"]
    if result_verdict == "no_thresholds":
        lines.append("**REPORT ONLY - no thresholds given.**")
    else:
        lines.append(f"**{result_verdict.upper()}**")
    lines.append("")
    if results["checks"]:
        lines += _table(
            ("Scope", "Metric", "Value", "Threshold", "Result"),
            [
                (
                    check["scope"],
                    check["label"],
                    _format_value(check["metric"], check["value"]),
                    _format_value(check["metric"], check["threshold"]),
                    ("PASS" if check["passed"] else "FAIL")
                    + (f" ({check['note']})" if check["note"] else ""),
                )
                for check in results["checks"]
            ],
        )
        lines.append("")
    for note in results["notes"]:
        lines.append(f"- {note}")
    if results["notes"]:
        lines.append("")

    edits = s["word_edits"]
    latency = s["latency_ms"]
    lines += [
        "## Summary",
        "",
        *_table(
            ("Metric", "Value", "Based on"),
            [
                ("WER", format_percent(s["wer"]), f"{edits['reference_words']} reference words"),
                (
                    "Word errors (S / D / I)",
                    f"{edits['substitutions']} / {edits['deletions']} / {edits['insertions']}",
                    "substitutions / deletions / insertions",
                ),
                (
                    "CER",
                    format_percent(s["cer"]),
                    f"{s['char_edits']['reference_chars']} characters",
                ),
                ("WER, transcribed clips only", format_percent(s["wer_transcribed_only"]), ""),
                ("CER, transcribed clips only", format_percent(s["cer_transcribed_only"]), ""),
                (
                    "Keyword error rate",
                    format_percent(s["keyword_error_rate"]),
                    f"{s['keyword_missed']} of {s['keyword_instances']} keywords missed",
                ),
                (
                    "Hallucination rate",
                    format_percent(s["hallucination_rate"]),
                    f"{s['hallucinated_clips']} of {s['silence_clips_judged']} silence/noise "
                    "clips produced text",
                ),
                (
                    "Failure rate",
                    format_percent(s["failure_rate"]),
                    f"{s['failed_speech_clips']} of {s['speech_clips']} speech clips got no "
                    "transcript",
                ),
                ("Latency p50", format_ms(latency["p50"]), f"{latency['measured']} engine calls"),
                ("Latency p95", format_ms(latency["p95"]), ""),
                ("Latency max", format_ms(latency["max"]), ""),
            ],
        ),
        "",
        "Outcomes: " + ", ".join(f"{name} {count}" for name, count in s["outcomes"].items()) + ".",
        "",
        "## Breakdowns",
        "",
        f"Groups with fewer than {SMALL_GROUP} clips are marked * (treat with caution).",
        "",
    ]
    for attribute, groups in results["breakdowns"].items():
        lines += [f"### By {attribute.replace('_', ' ')}", ""]
        lines += _table(
            (
                "Group",
                "Clips",
                "WER",
                "CER",
                "Keyword errors",
                "Hallucination",
                "Failures",
                "Latency p95",
            ),
            [
                (
                    group + (" *" if g["clips"] < SMALL_GROUP else ""),
                    f"{g['clips']} ({g['speech_clips']} speech)",
                    format_percent(g["wer"]),
                    format_percent(g["cer"]),
                    f"{format_percent(g['keyword_error_rate'])} ({g['keyword_missed']}/"
                    f"{g['keyword_instances']})",
                    f"{format_percent(g['hallucination_rate'])} ({g['hallucinated_clips']}/"
                    f"{g['silence_clips_judged']})",
                    f"{format_percent(g['failure_rate'])} ({g['failed_speech_clips']}/"
                    f"{g['speech_clips']})",
                    format_ms(g["latency_ms"]["p95"]),
                )
                for group, g in groups.items()
            ],
        )
        lines.append("")

    lines += ["## Keywords (medicine names and numbers)", ""]
    if results["keywords"]:
        lines += _table(
            ("Keyword", "Kind", "Instances", "Missed", "Miss rate"),
            [
                (
                    k["keyword"],
                    k["kind"],
                    k["instances"],
                    k["missed"],
                    format_percent(k["miss_rate"]),
                )
                for k in results["keywords"]
            ],
        )
    else:
        lines.append("No keywords in this manifest.")
    lines.append("")

    show_text = results["text_included"]
    lines += ["## Worst clips", ""]
    if results["worst_clips"]:
        header = ["Clip", "Language", "Environment", "Outcome", "WER", "Keywords missed"]
        if show_text:
            header += ["Reference", "Transcript", "Missed keywords"]
        rows = []
        for clip_id in results["worst_clips"]:
            row = by_id[clip_id]
            cells = [
                clip_id,
                row["language"],
                row["environment"],
                row["outcome"],
                format_percent(row["wer"]),
                f"{row['keyword_missed']}/{row['keyword_instances']}",
            ]
            if show_text:
                cells += [
                    row["reference_text"],
                    row["transcript"],
                    ", ".join(row["missed_keywords"]),
                ]
            rows.append(cells)
        lines += _table(header, rows)
    else:
        lines.append("No speech clip had an error.")
    lines.append("")

    hallucinated = [row for row in results["clips"] if row["hallucinated"]]
    lines += ["## Silence/noise clips that produced text", ""]
    if hallucinated:
        header = ["Clip", "Language", "Environment"] + (["Transcript"] if show_text else [])
        lines += _table(
            header,
            [
                [row["clip_id"], row["language"], row["environment"]]
                + ([row["transcript"]] if show_text else [])
                for row in hallucinated
            ],
        )
    else:
        lines.append("None.")
    lines.append("")

    failed = [
        row for row in results["clips"] if row["outcome"] != TRANSCRIBED and row["kind"] == "speech"
    ]
    lines += ["## Speech clips without a transcript", ""]
    if failed:
        lines += _table(
            ("Clip", "Language", "Environment", "Outcome"),
            [
                (row["clip_id"], row["language"], row["environment"], row["outcome"])
                for row in failed
            ],
        )
    else:
        lines.append("None.")
    lines.append("")
    if not show_text:
        lines.append(
            "Reference and transcript text are not included (run with --show-text for "
            "synthetic clips only)."
        )
        lines.append("")
    return "\n".join(lines)
