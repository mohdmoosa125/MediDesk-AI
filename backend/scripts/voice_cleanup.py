"""Voice housekeeping without the AI worker.

Usage (from backend/):
    uv run python -m scripts.voice_cleanup

Runs the intake/voice cleanups once (until nothing is left, in batches):
- active intake sessions past their idle limit or code expiry are closed (visit back to
  "waiting for intake"; their unconfirmed transcripts are discarded);
- unconfirmed voice transcripts older than 24 h are discarded (text cleared, audio deleted);
- staff sign-in sessions that ended over 30 days ago are deleted (history stays in the audit log);
- unused kiosk sheet tokens (never claimed) expired for over 24 h are deleted;
- retained audio older than VOICE_RETAIN_HOURS (default 72) is deleted (audited as
  ``voice.audio_deleted`` with counts and transcript ids only).

The AI worker does the same every 10 minutes. Installs with AI_WORKER_ENABLED=false must run
this on a schedule (e.g. hourly Task Scheduler / cron job), with the same VOICE_AUDIO_DIR and
MFA_ENCRYPTION_KEY as the server. Prints counts only — never transcript text.
"""

import sys

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_engine
from app.services import voice_service

# Safety stop for the batch loop (each batch handles up to a few hundred rows).
MAX_BATCHES = 100


def cleanup(session_factory, settings) -> voice_service.HousekeepingResult:
    """Run the cleanups in committed batches until a batch finds nothing more to do."""
    total = voice_service.HousekeepingResult()
    for _ in range(MAX_BATCHES):
        with session_factory() as db:
            result = voice_service.run_housekeeping(db, settings)
            db.commit()
        total.stale_discarded += result.stale_discarded
        total.audio_deleted += result.audio_deleted
        total.sessions_expired += result.sessions_expired
        total.sign_in_sessions_pruned += result.sign_in_sessions_pruned
        total.sheet_tokens_purged += result.sheet_tokens_purged
        if not (
            result.stale_discarded
            or result.audio_deleted
            or result.sessions_expired
            or result.sign_in_sessions_pruned
            or result.sheet_tokens_purged
        ):
            break
    return total


def main() -> int:
    settings = get_settings()
    engine = get_engine()
    result = cleanup(lambda: Session(engine), settings)
    print(
        f"Closed {result.sessions_expired} idle or expired intake session(s); "
        f"discarded {result.stale_discarded} stale voice transcript(s); "
        f"deleted {result.audio_deleted} expired retained recording(s); "
        f"pruned {result.sign_in_sessions_pruned} ended sign-in session(s); "
        f"purged {result.sheet_tokens_purged} unused kiosk sheet token(s)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
