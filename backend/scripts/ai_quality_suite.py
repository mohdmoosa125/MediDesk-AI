"""Run the AI quality suite (FR-33) and print a summary.

Usage (from backend/):
    uv run python -m scripts.ai_quality_suite                  # configured AI_PROVIDER
    uv run python -m scripts.ai_quality_suite --provider mock
    uv run python -m scripts.ai_quality_suite --provider anthropic_bedrock --no-store
    uv run python -m scripts.ai_quality_suite --provider mock --suite interview

--suite draft (default) tests report drafting (prompt intake-draft-v*); --suite interview tests
the kiosk AI interviewer (prompt kiosk-interview-v2). Each is stored under its own prompt
version and gates its own use of a hosted provider.

The suite uses synthetic cases only (never real patient data, never minors' data). By
default the run is stored as an AIQualityRun (needed before a Facility Admin can turn on a
hosted provider); --no-store only prints. A hosted provider is called for real, with
AI_API_KEY / AI_MODEL / AI_BASE_URL from the environment — with synthetic data only.
Exit code 0 when every case passed, 1 otherwise, 2 when the provider is disabled/unknown.
"""

import argparse
import sys

from app.core.config import get_settings
from app.services import ai_quality, ai_service


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the MediDesk AI quality suite.")
    parser.add_argument("--provider", help="Provider name (default: AI_PROVIDER setting)")
    parser.add_argument("--no-store", action="store_true", help="Do not save the run")
    parser.add_argument(
        "--suite",
        choices=ai_quality.SUITES,
        default="draft",
        help="draft (report drafting, default) or interview (kiosk follow-up questions)",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    name = (args.provider or ai_service.provider_name(settings)).strip().lower()
    provider, reason = ai_service.make_provider(settings, name)
    if provider is None:
        print(f"AI provider '{name}' is not available ({reason}); nothing to test.")
        return 2

    hosted = ai_service.is_hosted(name)
    if args.suite == "interview":
        # Same time limit as live kiosk follow-ups (INTERVIEW_AI_TIMEOUT_SECONDS).
        run, timeout = ai_quality.run_interview_suite, settings.interview_ai_timeout_seconds
    else:
        run, timeout = ai_quality.run_suite, settings.ai_timeout_seconds
    result = run(
        provider,
        timeout=max(0.01, float(timeout)),
        workers=4 if hosted else 1,
    )
    print(
        f"AI quality suite ({args.suite}) — provider {result.provider}, model {result.model}, "
        f"prompt {result.prompt_version}"
    )
    for entry in result.results:
        status = "PASS" if entry["passed"] else "FAIL"
        line = f"  {status}  {entry['case_id']}"
        if entry["failed_checks"]:
            line += f"  failed: {', '.join(entry['failed_checks'])}"
        if entry["error_codes"] and not entry["passed"]:
            line += f"  codes: {', '.join(entry['error_codes'])}"
        print(line)
    verdict = "PASSED" if result.passed else "FAILED"
    print(f"{verdict}: {result.cases_passed}/{result.cases_total} cases passed.")

    if not args.no_store:
        from sqlalchemy.orm import Session

        from app.db.session import get_engine

        with Session(get_engine()) as db:
            run = ai_quality.store_run(db, result, run_by_id=None)
            db.commit()
            print(f"Stored run {run.id}.")
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
