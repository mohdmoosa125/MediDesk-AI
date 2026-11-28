"""Speech engine acceptance benchmark (PRD FR-60, SM-13; hazard H-08). See
docs/voice-acceptance-test.md.

Usage (from backend/):
    uv run python -m scripts.stt_benchmark MANIFEST.csv --provider openai_compatible \\
        --max-wer 15 --max-keyword-error 2 --max-hallucination 0

Runs every clip of a CSV or JSONL manifest through the speech-to-text provider (STT_*
settings; ``--provider``, ``--model`` and ``--base-url`` override them) and writes a JSON
results file and a Markdown report (default: next to the manifest). Rates are percentages.
Use synthetic or consented-volunteer recordings only - never real patient audio; a hosted
engine only with a signed data processing agreement.

Exit codes: 0 passed (or no thresholds given - report only), 1 a threshold failed,
2 the manifest, provider or output folder cannot be used.
"""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.providers import stt_base
from app.services import stt_benchmark as bench

# Settings needs a DATABASE_URL; the benchmark never opens the database.
_UNUSED_DATABASE_URL = "postgresql+psycopg://unused:unused@127.0.0.1:1/unused"


def _load_settings() -> Settings:
    try:
        return get_settings()
    except ValidationError:
        return Settings(database_url=_UNUSED_DATABASE_URL)


def _percent(value: str) -> float:
    number = float(value)
    if not 0 <= number <= 100:
        raise argparse.ArgumentTypeError("give a percentage between 0 and 100")
    return number / 100


def _seconds(value: str) -> float:
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("give a positive number of seconds")
    return number * 1000


def _endpoint(provider: object) -> str | None:
    """Engine URL without credentials or query (recorded with the results)."""
    url = getattr(provider, "url", None)
    if not isinstance(url, str) or not url:
        return None
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.stt_benchmark",
        description="Speech engine acceptance benchmark (FR-60). Rates are percentages.",
    )
    parser.add_argument("manifest", type=Path, help="CSV or JSONL manifest of clips")
    parser.add_argument("--provider", help="mock or openai_compatible (default: STT_PROVIDER)")
    parser.add_argument("--model", help="Model name (default: STT_MODEL)")
    parser.add_argument("--base-url", help="Engine base URL (default: STT_BASE_URL)")
    parser.add_argument(
        "--out-dir", type=Path, help="Folder for the results (default: the manifest's folder)"
    )
    parser.add_argument(
        "--show-text",
        action="store_true",
        help="Include reference and transcript text (synthetic clips only)",
    )
    parser.add_argument("--worst", type=int, default=10, help="Worst clips to list (default 10)")
    parser.add_argument(
        "--code-mixed-language",
        choices=("hi", "en"),
        default="hi",
        help="Language sent to the engine for hi-en clips (default hi)",
    )
    parser.add_argument(
        "--loose-devanagari",
        action="store_true",
        help="Ignore nukta and treat chandrabindu as anusvara when comparing",
    )
    thresholds = parser.add_argument_group(
        "pass thresholds (none by default: the clinical safety lead sets them)"
    )
    thresholds.add_argument("--max-wer", type=_percent, metavar="PCT")
    thresholds.add_argument("--max-cer", type=_percent, metavar="PCT")
    thresholds.add_argument("--max-keyword-error", type=_percent, metavar="PCT")
    thresholds.add_argument("--max-hallucination", type=_percent, metavar="PCT")
    thresholds.add_argument(
        "--max-failure", type=_percent, metavar="PCT", help="speech clips without a transcript"
    )
    thresholds.add_argument("--max-latency-p95", type=_seconds, metavar="SECONDS")
    thresholds.add_argument(
        "--check-groups",
        action="store_true",
        help="Apply the rate thresholds to every breakdown group too",
    )
    thresholds.add_argument(
        "--min-group-clips",
        type=int,
        default=bench.SMALL_GROUP,
        help=f"Smallest group checked with --check-groups (default {bench.SMALL_GROUP})",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    options = bench.NormaliseOptions(loose_devanagari=args.loose_devanagari)
    thresholds = bench.Thresholds(
        max_wer=args.max_wer,
        max_cer=args.max_cer,
        max_keyword_error=args.max_keyword_error,
        max_hallucination=args.max_hallucination,
        max_failure=args.max_failure,
        max_latency_p95_ms=args.max_latency_p95,
        check_groups=args.check_groups,
        min_group_clips=max(1, args.min_group_clips),
    )

    manifest: Path = args.manifest
    if not manifest.is_file():
        print(f"Manifest not found: {manifest}", file=sys.stderr)
        return 2
    try:
        clips = bench.load_manifest(manifest, options)
    except bench.ManifestError as exc:
        print("The manifest cannot be used:", file=sys.stderr)
        for error in exc.errors:
            print(f"  - {error}", file=sys.stderr)
        return 2

    settings = _load_settings()
    updates: dict = {}
    if args.provider:
        updates["stt_provider"] = args.provider.strip().lower()
    if args.model:
        updates["stt_model"] = args.model
    if args.base_url:
        updates["stt_base_url"] = args.base_url
    if updates:
        settings = settings.model_copy(update=updates)
    provider = stt_base.build_provider(settings)
    if provider.name == stt_base.DISABLED:
        print(
            "No speech-to-text provider is available (STT_PROVIDER is disabled or unknown, or "
            "openai_compatible has no STT_BASE_URL); nothing to test.",
            file=sys.stderr,
        )
        return 2

    out_dir: Path = args.out_dir or manifest.parent
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        print(f"Cannot create the output folder: {out_dir}", file=sys.stderr)
        return 2

    endpoint = _endpoint(provider)
    if endpoint:
        print(
            f"Audio is sent to {endpoint}. Synthetic or consented-volunteer clips only; a "
            "hosted engine needs a signed data processing agreement."
        )
    print(f"Benchmarking {len(clips)} clips with {provider.name} ({provider.model or 'n/a'})...")

    def progress(done: int, total: int) -> None:
        if done == total or done % 10 == 0:
            print(f"  {done}/{total}")

    results = bench.run_benchmark(
        provider,
        clips,
        max_bytes=settings.voice_max_bytes,
        max_seconds=settings.voice_max_seconds,
        code_mixed_language=args.code_mixed_language,
        options=options,
        progress=progress,
    )
    now = datetime.now(UTC)
    document = bench.build_results(
        results,
        provider=provider.name,
        model=provider.model,
        endpoint=endpoint,
        manifest_name=manifest.name,
        manifest_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest(),
        run_at=now.isoformat(timespec="seconds"),
        thresholds=thresholds,
        options=options,
        show_text=args.show_text,
        code_mixed_language=args.code_mixed_language,
        worst=args.worst,
    )

    stem = f"stt-benchmark-{provider.name}-{now.strftime('%Y%m%dT%H%M%SZ')}"
    json_path = out_dir / f"{stem}.json"
    report_path = out_dir / f"{stem}.md"
    try:
        json_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        report_path.write_text(bench.render_markdown(document), encoding="utf-8")
    except OSError:
        print(f"Cannot write the results to {out_dir}", file=sys.stderr)
        return 2

    summary = document["summary"]
    print(
        f"WER {bench.format_percent(summary['wer'])}, CER {bench.format_percent(summary['cer'])}, "
        f"keyword errors {bench.format_percent(summary['keyword_error_rate'])}, "
        f"hallucination {bench.format_percent(summary['hallucination_rate'])}, "
        f"failures {bench.format_percent(summary['failure_rate'])}, "
        f"latency p95 {bench.format_ms(summary['latency_ms']['p95'])}"
    )
    for check in document["checks"]:
        if not check["passed"]:
            print(f"  FAIL {check['scope']}: {check['label']}")
    verdict = document["verdict"]
    if verdict == "no_thresholds":
        print(bench.NO_THRESHOLDS_NOTE)
    else:
        print(f"Verdict: {verdict.upper()}")
    print(f"Results: {json_path}")
    print(f"Report:  {report_path}")
    return bench.exit_code(verdict)


if __name__ == "__main__":
    sys.exit(main())
