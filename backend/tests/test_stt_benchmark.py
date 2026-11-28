"""Speech engine acceptance benchmark (FR-60, SM-13, H-08): normalisation, metrics,
hallucination counting, breakdowns, thresholds, report privacy and the CLI with the mock
provider on the synthetic sample manifest. No database needed."""

import importlib.util
import json
from pathlib import Path

import httpx
import pytest

from app.providers.stt_base import STTError, STTResult
from app.providers.stt_mock import MOCK_TEXTS, MockSTTProvider
from app.providers.stt_openai_compatible import OpenAICompatibleSTTProvider
from app.services import stt_benchmark as bench
from app.services.stt_benchmark import (
    Clip,
    EditCounts,
    Keyword,
    NormaliseOptions,
    Thresholds,
    normalise,
)
from tests.conftest import make_settings

SAMPLE_DIR = Path(__file__).resolve().parent / "data" / "stt_bench"
LOOSE = NormaliseOptions(loose_devanagari=True)

EN_DRUG_REFERENCE = "I take Dolo 650 twice a day."
HIEN_REFERENCE = "मुझे Pan 40 दी गई थी"


def _sample_module():
    spec = importlib.util.spec_from_file_location(
        "stt_bench_sample", SAMPLE_DIR / "make_sample_audio.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def sample(tmp_path) -> Path:
    """Sample manifests + generated WAV/placeholder audio in a temporary folder."""
    return _sample_module().write_sample(tmp_path / "bench").parent


def make_clip(
    clip_id="c1",
    reference="",
    keywords=(),
    language="en",
    environment="quiet",
    **speaker,
) -> Clip:
    return Clip(
        clip_id=clip_id,
        audio_path=Path(f"{clip_id}.wav"),
        language=language,
        reference_text=reference,
        keywords=tuple(Keyword(tuple(k) if isinstance(k, tuple) else (k,)) for k in keywords),
        environment=environment,
        content_type="audio/wav",
        speaker=speaker,
    )


def scored(clip: Clip, outcome="transcribed", text="", latency_ms=100) -> bench.ClipResult:
    return bench.score_clip(clip, outcome, text, latency_ms=latency_ms)


# --- normalisation -------------------------------------------------------------------


def test_latin_is_case_folded_and_punctuation_removed():
    assert normalise("  I take DOLO-650, twice a day!  ") == "i take dolo 650 twice a day"
    assert normalise("Pan-D (40 mg)?") == "pan d 40 mg"
    assert normalise("650mg") == normalise("650 mg") == "650 mg"
    assert normalise("Vitamin B12") == "vitamin b 12"


def test_numbers_keep_decimal_point_and_drop_thousands_separators():
    assert normalise("2.5 ml.") == "2.5 ml"
    assert normalise("1,000 and 1,00,000") == "1000 and 100000"
    assert normalise("end. Start") == "end start"
    assert normalise("Devanagari ५०० mg") == "devanagari 500 mg"


def test_devanagari_danda_and_whitespace():
    assert normalise("मुझे बुखार है।") == "मुझे बुखार है"
    assert normalise("दो दिन से॥  सिर   दर्द।") == "दो दिन से सिर दर्द"
    # Vowel signs and virama stay attached to their letters.
    assert normalise("क्या दर्द है?") == "क्या दर्द है"
    assert normalise("रिकॉर्ड") == "रिकॉर्ड"


def test_nfc_and_zero_width_characters():
    precomposed = "क़"  # DEVANAGARI LETTER QA (composition-excluded)
    decomposed = "क़"  # KA + NUKTA
    assert normalise(precomposed) == normalise(decomposed)
    assert normalise("क्‍ष") == normalise("क्ष")  # zero-width joiner
    assert normalise("﻿नमस्ते‌") == "नमस्ते"


def test_loose_devanagari_is_optional():
    assert normalise("ज़रा") != normalise("जरा")
    assert normalise("ज़रा", LOOSE) == normalise("जरा", LOOSE)
    assert normalise("आँख") != normalise("आंख")
    assert normalise("आँख", LOOSE) == normalise("आंख", LOOSE)


def test_no_transliteration_between_scripts():
    assert normalise("Pan 40") != normalise("पैन 40")


# --- edit distance, WER, CER ----------------------------------------------------------


def test_edit_counts_on_hand_checked_examples():
    assert bench.edit_counts("a b c d".split(), "a x c d e".split()) == EditCounts(1, 0, 1, 4)
    assert bench.edit_counts(list("abc"), []) == EditCounts(0, 3, 0, 3)
    assert bench.edit_counts([], ["a"]) == EditCounts(0, 0, 1, 0)
    assert bench.edit_counts([], ["a"]).rate is None
    assert bench.edit_counts(["x"], ["x"]).rate == 0


def test_wer_counts_substitution_deletion_and_insertion():
    reference = normalise(EN_DRUG_REFERENCE)
    hypothesis = normalise("i take dolo 6 50 twice day")
    counts = bench.word_counts(reference, hypothesis)
    # 3 edits over 7 reference words (650 -> 6, 50 and "a" misaligned; two equally short
    # alignments exist, so only the total is fixed).
    assert (counts.errors, counts.reference_length) == (3, 7)
    assert counts.rate == pytest.approx(3 / 7)
    # Unique alignments: one deletion; one substitution plus one insertion.
    assert bench.word_counts("take dolo 650 daily", "take dolo 650") == EditCounts(0, 1, 0, 4)
    assert bench.word_counts("dolo 650", "dolo 500 mg") == EditCounts(1, 0, 1, 2)


def test_cer_on_latin_and_devanagari():
    assert bench.char_counts("abc", "abd").rate == pytest.approx(1 / 3)
    # The nukta is one extra code point over the 5 of "बुखार".
    counts = bench.char_counts(normalise("बुखार"), normalise("बुख़ार"))
    assert counts == EditCounts(0, 0, 1, 5)
    assert bench.char_counts(normalise("बुखार", LOOSE), normalise("बुख़ार", LOOSE)).errors == 0
    # Spaces count as characters.
    assert bench.char_counts("a b", "ab") == EditCounts(0, 1, 0, 3)


# --- keywords ---------------------------------------------------------------------------


def test_keywords_must_appear_exactly_as_whole_words():
    keywords = [Keyword(("Dolo 650",)), Keyword(("twice",)), Keyword(("Pan 40",))]
    hypothesis = normalise("I take Dolo-650 twice, and Pantop 40")
    assert bench.keyword_outcomes(keywords, hypothesis) == [True, True, False]
    assert bench.keyword_outcomes([Keyword(("Dolo 650",))], normalise("dolo 6 50")) == [False]
    assert bench.keyword_outcomes([Keyword(("650",))], normalise("1650 mg")) == [False]


def test_keyword_alternative_spellings_and_repeats():
    pan = Keyword(("Pan 40", "पैन 40"))
    assert bench.keyword_outcomes([pan], normalise("मुझे पैन 40 दी")) == [True]
    assert bench.keyword_outcomes([pan], normalise("मुझे पैन चालीस दी")) == [False]
    two = [Keyword(("2",)), Keyword(("2",))]
    assert bench.keyword_outcomes(two, normalise("2 tablets")) == [True, False]
    assert bench.keyword_outcomes(two, normalise("2 tablets 2 times")) == [True, True]


def test_keyword_kind():
    assert bench.keyword_kind(Keyword(("500",))) == "number"
    assert bench.keyword_kind(Keyword(("2.5",))) == "number"
    assert bench.keyword_kind(Keyword(("५००",))) == "number"
    assert bench.keyword_kind(Keyword(("Dolo 650",))) == "term"


# --- outcomes and hallucinations --------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "duration_ms", "error", "expected"),
    [
        ("", 2000, None, "no_speech"),
        ("  ...  ", 2000, None, "no_speech"),
        ("Thank you.", 2000, None, "no_speech"),
        ("धन्यवाद।", 2000, None, "no_speech"),
        ("I have fever", 2000, "timeout", "timeout"),
        ("I have fever", 900, None, "audio_too_short"),
        ("I have fever", 32_001, None, "audio_too_long"),
        ("I have fever", 32_000, None, "transcribed"),
        ("I have fever", None, None, "transcribed"),
    ],
)
def test_outcome_follows_voice_service_rules(text, duration_ms, error, expected):
    assert bench.outcome_for(text, duration_ms, error, max_seconds=30) == expected


def test_hallucination_rate_counts_text_on_silence_and_skips_engine_failures():
    results = [
        scored(make_clip("s1"), "transcribed", "I have a headache"),
        scored(make_clip("s2"), "no_speech", ""),
        scored(make_clip("s3"), "audio_too_short", ""),
        scored(make_clip("s4"), "timeout", ""),
        scored(make_clip("s5"), "provider_error", ""),
        scored(make_clip("speech", "hello there"), "transcribed", "hello there"),
    ]
    summary = bench.summarise(results)
    assert summary["silence_clips"] == 5
    assert summary["silence_clips_judged"] == 3
    assert summary["hallucinated_clips"] == 1
    assert summary["hallucination_rate"] == pytest.approx(1 / 3)
    assert results[-1].hallucinated is None


def test_refused_speech_clips_count_as_empty_transcripts():
    clip = make_clip("x", "take Dolo 650", keywords=["Dolo 650"])
    result = scored(clip, "no_speech", "ignored")
    assert result.hypothesis == ""
    assert result.words == EditCounts(0, 3, 0, 3)
    assert result.keywords_found == [False]
    good = scored(make_clip("y", "fever"), "transcribed", "fever")
    summary = bench.summarise([result, good])
    assert summary["wer"] == pytest.approx(3 / 4)
    assert summary["wer_transcribed_only"] == 0
    assert summary["failure_rate"] == pytest.approx(1 / 2)
    assert summary["keyword_error_rate"] == 1


def test_percentile_nearest_rank_and_latency_summary():
    assert bench.percentile([], 95) is None
    values = list(range(1, 21))
    assert bench.percentile(values, 50) == 10
    assert bench.percentile(values, 95) == 19
    assert bench.percentile([5], 95) == 5
    results = [scored(make_clip(f"c{i}", "a"), "transcribed", "a", latency_ms=i) for i in values]
    results.append(scored(make_clip("big", "a"), "audio_too_large", "", latency_ms=None))
    latency = bench.summarise(results)["latency_ms"]
    assert latency == {"measured": 20, "p50": 10, "p95": 19, "max": 20}


# --- breakdowns -----------------------------------------------------------------------


def test_breakdowns_by_language_environment_and_speaker_attributes():
    results = [
        scored(make_clip("a", "one two", gender="female", age_band="60+"), "transcribed", "one"),
        scored(
            make_clip("b", "एक दो", language="hi", environment="ward", gender="male"),
            "transcribed",
            "एक दो",
        ),
        scored(make_clip("c", "", environment="waiting_hall"), "transcribed", "you know"),
    ]
    groups = bench.breakdowns(results)
    assert set(groups) == {
        "language",
        "environment",
        "gender",
        "age_band",
        "literacy_band",
        "accent",
    }
    assert groups["gender"]["female"]["wer"] == pytest.approx(1 / 2)
    assert groups["gender"]["male"]["wer"] == 0
    assert groups["gender"]["unknown"]["hallucination_rate"] == 1
    assert groups["language"]["hi"]["clips"] == 1
    assert groups["environment"]["waiting_hall"]["hallucinated_clips"] == 1
    assert groups["literacy_band"] == {"unknown": groups["literacy_band"]["unknown"]}
    assert groups["age_band"]["60+"]["word_edits"]["deletions"] == 1


def test_keyword_table_sorts_misses_first():
    results = [
        scored(make_clip("a", "Dolo 650 and 500", keywords=["Dolo 650", "500"]), text="dolo 650"),
        scored(make_clip("b", "Dolo 650", keywords=["Dolo 650"]), text="dolo"),
    ]
    table = bench.keyword_table(results)
    # Same number of misses: the higher miss rate comes first.
    assert table == [
        {"keyword": "500", "kind": "number", "instances": 1, "missed": 1, "miss_rate": 1.0},
        {"keyword": "Dolo 650", "kind": "term", "instances": 2, "missed": 1, "miss_rate": 0.5},
    ]


# --- thresholds ------------------------------------------------------------------------


def _summary_and_groups():
    results = [
        scored(make_clip("a", "one two three four", gender="female"), text="one two three four"),
        scored(make_clip("b", "one two three four", gender="male"), text="one two"),
        scored(make_clip("s"), "no_speech"),
    ]
    return bench.summarise(results), bench.breakdowns(results)


def test_no_thresholds_reports_only_and_exits_zero():
    summary, groups = _summary_and_groups()
    thresholds = Thresholds()
    checks = bench.check_thresholds(summary, groups, thresholds)
    assert checks == []
    assert bench.verdict(checks, thresholds) == "no_thresholds"
    assert bench.exit_code("no_thresholds") == 0


def test_thresholds_pass_and_fail():
    summary, groups = _summary_and_groups()  # WER 2/8 = 25 %, hallucination 0 %
    passing = Thresholds(max_wer=0.25, max_hallucination=0.0)
    checks = bench.check_thresholds(summary, groups, passing)
    assert [c["passed"] for c in checks] == [True, True]
    assert bench.verdict(checks, passing) == "pass"
    failing = Thresholds(max_wer=0.2)
    checks = bench.check_thresholds(summary, groups, failing)
    assert bench.verdict(checks, failing) == "fail"
    assert bench.exit_code("fail") == 1


def test_unmeasurable_metric_fails_its_threshold():
    results = [scored(make_clip("a", "one"), text="one")]
    thresholds = Thresholds(max_hallucination=0.05, max_keyword_error=0.01)
    checks = bench.check_thresholds(bench.summarise(results), bench.breakdowns(results), thresholds)
    assert all(not c["passed"] for c in checks)
    assert checks[0]["note"] == "not measurable with this manifest"


def test_group_thresholds_catch_a_group_the_overall_figure_hides():
    summary, groups = _summary_and_groups()
    overall_only = Thresholds(max_wer=0.3)
    assert bench.verdict(bench.check_thresholds(summary, groups, overall_only), overall_only) == (
        "pass"
    )
    per_group = Thresholds(max_wer=0.3, check_groups=True, min_group_clips=1)
    checks = bench.check_thresholds(summary, groups, per_group)
    failed = [c["scope"] for c in checks if not c["passed"]]
    assert failed == ["gender=male"]  # WER 50 % for male speakers
    small_groups_skipped = Thresholds(max_wer=0.3, check_groups=True, min_group_clips=5)
    checks = bench.check_thresholds(summary, groups, small_groups_skipped)
    assert [c["scope"] for c in checks] == ["overall"]


def test_latency_threshold():
    summary, groups = _summary_and_groups()
    checks = bench.check_thresholds(summary, groups, Thresholds(max_latency_p95_ms=50))
    assert checks[0]["metric"] == "latency_p95_ms" and not checks[0]["passed"]
    checks = bench.check_thresholds(summary, groups, Thresholds(max_latency_p95_ms=100))
    assert checks[0]["passed"]


# --- results and report ---------------------------------------------------------------


def _document(show_text: bool, thresholds: Thresholds | None = None) -> dict:
    results = [
        scored(
            make_clip("en-drug", EN_DRUG_REFERENCE, ["Dolo 650"], gender="female"),
            text="I take Dolly six fifty twice a day",
        ),
        scored(
            make_clip("hien", HIEN_REFERENCE, [("Pan 40", "पैन 40")], language="hi-en"),
            text="मुझे पैन 40 दी गई थी",
        ),
        scored(make_clip("quiet-room"), text="Subscribe to my channel"),
    ]
    return bench.build_results(
        results,
        provider="openai_compatible",
        model="candidate-model",
        endpoint="http://stt.local:8000/v1/audio/transcriptions",
        manifest_name="manifest.csv",
        manifest_sha256="0" * 64,
        run_at="2026-11-18T10:00:00+00:00",
        thresholds=thresholds or Thresholds(),
        show_text=show_text,
    )


def test_report_and_json_never_contain_text_without_show_text():
    document = _document(show_text=False)
    markdown = bench.render_markdown(document)
    as_json = json.dumps(document, ensure_ascii=False)
    for secret in (EN_DRUG_REFERENCE, "Dolly six fifty", "मुझे", "Subscribe to my channel"):
        assert secret not in markdown
        assert secret not in as_json
    assert "reference_text" not in as_json and 'transcript"' not in as_json
    # Ids, metrics and the scripted keyword list are still there.
    assert "en-drug" in markdown and "quiet-room" in markdown
    assert "| Dolo 650 | term | 1 | 1 | 100.0 % |" in markdown
    assert "REPORT ONLY" in markdown
    assert bench.NO_THRESHOLDS_NOTE in markdown
    assert "--show-text" in markdown
    assert document["worst_clips"] == ["en-drug", "hien"]
    assert document["summary"]["hallucinated_clips"] == 1


def test_report_includes_text_with_show_text():
    document = _document(show_text=True)
    markdown = bench.render_markdown(document)
    assert EN_DRUG_REFERENCE in markdown
    assert "I take Dolly six fifty twice a day" in markdown
    assert "Subscribe to my channel" in markdown
    row = next(c for c in document["clips"] if c["clip_id"] == "en-drug")
    assert row["missed_keywords"] == ["Dolo 650"]


def test_report_shows_checks_and_verdict():
    document = _document(False, Thresholds(max_wer=0.1, max_hallucination=0.0))
    markdown = bench.render_markdown(document)
    assert document["verdict"] == "fail"
    assert "**FAIL**" in markdown
    assert "| overall | Hallucination rate | 100.0 % | 0.0 % | FAIL |" in markdown
    assert bench.NO_THRESHOLDS_NOTE not in markdown


def test_table_cells_cannot_break_the_markdown_table():
    assert bench._cell("a | b\nc") == "a \\| b c"


# --- manifest -------------------------------------------------------------------------


def test_csv_and_jsonl_manifests_give_the_same_clips(sample):
    from_csv = bench.load_manifest(sample / "manifest.csv")
    from_jsonl = bench.load_manifest(sample / "manifest.jsonl")
    assert from_csv == from_jsonl
    assert [c.clip_id for c in from_csv] == [
        "en-exact",
        "hi-exact",
        "en-drug",
        "hien-drug",
        "silence-wav",
        "digital-silence",
        "too-short",
    ]
    hien = from_csv[3]
    assert hien.keywords == (Keyword(("Pan 40", "पैन 40")),)
    assert hien.speaker == {
        "gender": "male",
        "age_band": "18-39",
        "literacy_band": "medium",
        "accent": "mumbai",
    }
    assert from_csv[2].speaker["accent"] == "uttar pradesh"  # "region" alias in JSONL
    assert from_csv[0].content_type == "audio/wav"
    assert from_csv[5].content_type == "audio/webm"
    assert from_csv[4].speaker == {} and from_csv[4].attribute("gender") == "unknown"


def test_manifest_errors_are_collected_without_echoing_reference_text(tmp_path):
    (tmp_path / "ok.wav").write_bytes(b"RIFF")
    rows = [
        (2, {"clip_id": "a", "audio_path": "ok.wav", "language": "fr", "environment": "quiet"}),
        (3, {"clip_id": "b", "audio_path": "ok.wav", "language": "en", "environment": "cafe"}),
        (
            4,
            {"clip_id": "c", "audio_path": "missing.wav", "language": "en", "environment": "quiet"},
        ),
        (
            5,
            {
                "clip_id": "d",
                "audio_path": "ok.wav",
                "language": "hi",
                "environment": "ward",
                "reference_text": "मुझे बुखार है",
                "keywords": "Crocin",
            },
        ),
        (
            6,
            {
                "clip_id": "e",
                "audio_path": "ok.wav",
                "language": "en",
                "environment": "quiet",
                "keywords": "Dolo",
            },
        ),
        (7, {"clip_id": "f", "audio_path": "ok.flac", "language": "en", "environment": "quiet"}),
        (8, {"clip_id": "g", "audio_path": "ok.wav", "language": "en", "environment": "quiet"}),
        (9, {"clip_id": "g", "audio_path": "ok.wav", "language": "en", "environment": "quiet"}),
        (10, {"clip_id": "", "audio_path": "", "language": "en", "environment": "quiet"}),
        (11, "not an object"),
    ]
    with pytest.raises(bench.ManifestError) as caught:
        bench.parse_rows(rows, tmp_path)
    errors = caught.value.errors
    assert any(e.startswith("line 2: language") for e in errors)
    assert any(e.startswith("line 3: environment") for e in errors)
    assert "line 4: audio file not found (missing.wav)" in errors
    assert "line 5: keyword 1 does not appear in the reference text" in errors
    assert any(e.startswith("line 6: a silence/noise clip") for e in errors)
    assert any(e.startswith("line 7: unsupported audio type") for e in errors)
    assert "line 9: clip_id 'g' is repeated" in errors
    assert "line 10: clip_id is missing" in errors
    assert "line 11: expected an object" in errors
    assert not any("बुखार" in e for e in errors)


def test_manifest_file_formats(tmp_path):
    bad_json = tmp_path / "m.jsonl"
    bad_json.write_text('{"clip_id": "a"\n', encoding="utf-8")
    with pytest.raises(bench.ManifestError, match="line 1: not valid JSON"):
        bench.load_manifest(bad_json)
    header_only = tmp_path / "m.csv"
    header_only.write_text("clip_id,audio_path\n", encoding="utf-8")
    with pytest.raises(bench.ManifestError, match="missing: environment, language"):
        bench.load_manifest(header_only)
    empty = tmp_path / "e.csv"
    empty.write_text("clip_id,audio_path,language,environment\n", encoding="utf-8")
    with pytest.raises(bench.ManifestError, match="no clips"):
        bench.load_manifest(empty)
    with pytest.raises(bench.ManifestError, match=r"\.csv or \.jsonl"):
        bench.load_manifest(tmp_path / "m.txt")


def test_csv_with_excel_bom_is_read(tmp_path):
    (tmp_path / "a.wav").write_bytes(b"RIFF")
    manifest = tmp_path / "m.csv"
    manifest.write_text(
        "clip_id,audio_path,language,reference_text,environment\na,a.wav,hi,हाँ,quiet\n",
        encoding="utf-8-sig",
    )
    (clip,) = bench.load_manifest(manifest)
    assert clip.clip_id == "a" and clip.reference_text == "हाँ"


def test_csv_line_numbers_follow_the_file(tmp_path):
    (tmp_path / "a.wav").write_bytes(b"RIFF")
    manifest = tmp_path / "m.csv"
    manifest.write_text(
        "clip_id,audio_path,language,reference_text,environment\n"
        'a,a.wav,en,"two\nlines",quiet\n'
        "b,a.wav,xx,ok,quiet\n",
        encoding="utf-8",
    )
    with pytest.raises(bench.ManifestError) as caught:
        bench.load_manifest(manifest)
    assert caught.value.errors == ["line 4: language must be one of hi, en, hi-en"]


# --- running clips ----------------------------------------------------------------------


class _Provider:
    name = "fake"
    model = "fake-1"

    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.calls = []

    def transcribe(self, audio, content_type, language):
        self.calls.append((len(audio), content_type, language))
        return self.behaviour()


def _ticks(*values):
    iterator = iter(values)
    return lambda: next(iterator)


def test_run_clip_measures_latency_and_sends_code_mixed_language():
    provider = _Provider(lambda: STTResult(text="मुझे पैन 40 दी गई थी", duration_ms=3000))
    clip = make_clip("h", HIEN_REFERENCE, [("Pan 40", "पैन 40")], language="hi-en")
    result = bench.run_clip(
        provider,
        clip,
        max_bytes=4_000_000,
        max_seconds=30,
        timer=_ticks(10.0, 10.25),
        read=lambda path: b"\x01" * 2000,
    )
    assert provider.calls == [(2000, "audio/wav", "hi")]
    assert result.latency_ms == 250
    assert result.outcome == "transcribed"
    assert result.keywords_found == [True]
    assert result.words == EditCounts(1, 0, 0, 6)  # "pan" vs "पैन" (no transliteration)
    english = bench.run_clip(
        provider,
        clip,
        max_bytes=4_000_000,
        max_seconds=30,
        code_mixed_language="en",
        read=lambda path: b"\x01" * 2000,
    )
    assert provider.calls[-1][2] == "en" and english.outcome == "transcribed"


def test_run_clip_errors_and_size_limit():
    def boom():
        raise RuntimeError("engine bug with patient text")

    def slow():
        raise STTError("timeout")

    clip = make_clip("x", "fever")
    read = lambda path: b"\x01" * 2000  # noqa: E731
    result = bench.run_clip(_Provider(boom), clip, max_bytes=10**6, max_seconds=30, read=read)
    assert result.outcome == "provider_error" and result.words.deletions == 1
    result = bench.run_clip(_Provider(slow), clip, max_bytes=10**6, max_seconds=30, read=read)
    assert result.outcome == "timeout" and result.latency_ms is not None
    never = _Provider(boom)
    result = bench.run_clip(never, clip, max_bytes=1000, max_seconds=30, read=read)
    assert result.outcome == "audio_too_large" and never.calls == []
    assert result.latency_ms is None
    result = bench.run_clip(never, clip, max_bytes=1000, max_seconds=30, read=lambda p: b"")
    assert result.outcome == "audio_too_short" and never.calls == []


def test_openai_compatible_provider_is_reused_without_network(sample):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json={"text": "I take Dolo 650 twice a day", "duration": 3.0})

    settings = make_settings(stt_provider="openai_compatible", stt_base_url="http://stt.test")
    provider = OpenAICompatibleSTTProvider(settings, transport=httpx.MockTransport(handler))
    clips = [c for c in bench.load_manifest(sample / "manifest.csv") if c.clip_id == "en-drug"]
    (result,) = bench.run_benchmark(provider, clips, max_bytes=4_000_000, max_seconds=30)
    assert seen == ["/v1/audio/transcriptions"]
    assert result.outcome == "transcribed"
    assert result.words.errors == 0 and result.keywords_found == [True, True]


# --- end to end with the mock provider -------------------------------------------------


def test_mock_run_on_sample_manifest_matches_hand_checked_figures(sample):
    clips = bench.load_manifest(sample / "manifest.csv")
    results = bench.run_benchmark(MockSTTProvider(), clips, max_bytes=4_000_000, max_seconds=30)
    by_id = {r.clip.clip_id: r for r in results}
    assert by_id["en-exact"].hypothesis == MOCK_TEXTS["en"]
    assert by_id["en-exact"].words.errors == 0
    assert by_id["hi-exact"].words.errors == 0  # danda ignored
    # 7 reference words vs the 9-word mock sentence: 7 substitutions + 2 insertions.
    assert by_id["en-drug"].words == EditCounts(7, 0, 2, 7)
    # Sent as Hindi: 6 reference words vs the 9-word Hindi mock sentence.
    assert by_id["hien-drug"].words == EditCounts(6, 0, 3, 6)
    assert by_id["silence-wav"].hallucinated is True
    assert by_id["digital-silence"].outcome == "no_speech"
    assert by_id["digital-silence"].hallucinated is False
    assert by_id["too-short"].outcome == "audio_too_short"
    summary = bench.summarise(results)
    assert summary["word_edits"] == {
        "substitutions": 13,
        "deletions": 1,
        "insertions": 5,
        "reference_words": 32,
    }
    assert summary["wer"] == pytest.approx(19 / 32)
    assert summary["wer_transcribed_only"] == pytest.approx(18 / 31)
    assert (summary["keyword_missed"], summary["keyword_instances"]) == (3, 6)
    assert summary["hallucination_rate"] == pytest.approx(1 / 2)
    assert summary["failure_rate"] == pytest.approx(1 / 5)


def _cli(monkeypatch, *args):
    from scripts import stt_benchmark as cli

    monkeypatch.setattr(cli, "get_settings", lambda: make_settings())
    return cli.main([str(arg) for arg in args])


def _outputs(folder: Path) -> tuple[dict, str]:
    (json_path,) = folder.glob("stt-benchmark-*.json")
    (report_path,) = folder.glob("stt-benchmark-*.md")
    return (
        json.loads(json_path.read_text(encoding="utf-8")),
        report_path.read_text(encoding="utf-8"),
    )


def test_cli_reports_without_thresholds_and_exits_zero(monkeypatch, sample, tmp_path, capsys):
    out = tmp_path / "out"
    assert _cli(monkeypatch, sample / "manifest.csv", "--provider", "mock", "--out-dir", out) == 0
    printed = capsys.readouterr().out
    assert "clinical safety lead" in printed
    document, report = _outputs(out)
    assert document["verdict"] == "no_thresholds"
    assert document["provider"] == "mock" and document["model"] == "mock-stt-1"
    assert document["summary"]["wer"] == pytest.approx(19 / 32)
    assert len(document["manifest"]["sha256"]) == 64
    assert document["text_included"] is False
    for text in (EN_DRUG_REFERENCE, HIEN_REFERENCE, MOCK_TEXTS["en"], MOCK_TEXTS["hi"]):
        assert text not in report
        assert text not in json.dumps(document, ensure_ascii=False)
    assert "| hien-drug | hi-en | waiting_hall | transcribed | 150.0 % | 1/1 |" in report


def test_cli_thresholds_set_the_exit_code(monkeypatch, sample, tmp_path, capsys):
    manifest = sample / "manifest.jsonl"
    failing = ["--provider", "mock", "--max-wer", "50", "--out-dir", tmp_path / "fail"]
    assert _cli(monkeypatch, manifest, *failing) == 1
    assert "FAIL overall: WER" in capsys.readouterr().out
    passing = [
        "--provider",
        "mock",
        "--max-wer",
        "60",
        "--max-keyword-error",
        "50",
        "--max-hallucination",
        "50",
        "--max-failure",
        "20",
        "--max-latency-p95",
        "10",
        "--out-dir",
        tmp_path / "pass",
    ]
    assert _cli(monkeypatch, manifest, *passing) == 0
    document, report = _outputs(tmp_path / "pass")
    assert document["verdict"] == "pass" and "**PASS**" in report
    assert document["thresholds"]["max_wer"] == pytest.approx(0.6)
    assert document["thresholds"]["max_latency_p95_ms"] == 10_000


def test_cli_show_text_writes_text_next_to_the_manifest(monkeypatch, sample):
    assert _cli(monkeypatch, sample / "manifest.csv", "--provider", "mock", "--show-text") == 0
    document, report = _outputs(sample)
    assert document["text_included"] is True
    assert EN_DRUG_REFERENCE in report and MOCK_TEXTS["hi"] in report


def test_cli_refuses_unusable_input(monkeypatch, sample, tmp_path, capsys):
    manifest = sample / "manifest.csv"
    assert _cli(monkeypatch, manifest, "--provider", "disabled") == 2
    assert _cli(monkeypatch, manifest, "--provider", "openai_compatible") == 2  # no base URL
    assert _cli(monkeypatch, tmp_path / "nope.csv", "--provider", "mock") == 2
    broken = tmp_path / "broken.csv"
    broken.write_text("clip_id,audio_path,language,environment\na,x.wav,en,quiet\n", "utf-8")
    assert _cli(monkeypatch, broken, "--provider", "mock") == 2
    assert "audio file not found" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        _cli(monkeypatch, manifest, "--max-wer", "150")
    assert not list(sample.glob("stt-benchmark-*"))


def test_endpoint_is_recorded_without_credentials():
    from scripts.stt_benchmark import _endpoint

    class WithUrl:
        url = "https://user:secret@stt.example.in:8443/v1/audio/transcriptions?key=abc"

    assert _endpoint(WithUrl()) == "https://stt.example.in:8443/v1/audio/transcriptions"
    assert _endpoint(MockSTTProvider()) is None
