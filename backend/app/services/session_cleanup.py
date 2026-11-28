"""Pruning of ended staff sign-in sessions.

``user_sessions`` gains a row per sign-in and nothing else removes them. Rows that ended (expired
or revoked) more than ``KEEP_DAYS`` ago are deleted: they hold only a token hash and timestamps,
nothing references them, and the sign-in history stays in the append-only audit log
(``auth.sign_in`` and related events). This also keeps the presence check
(``presence.responders_online``) fast without an extra index (docs/performance.md I-5).
"""

import logging
from datetime import timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.models import UserSession
from app.services.clock import utcnow

# Kept for a month after they end, for security investigations next to the audit log.
KEEP_DAYS = 30

logger = logging.getLogger(__name__)


def prune_ended_sessions(db: Session, keep_days: int = KEEP_DAYS, limit: int = 1000) -> int:
    """Delete up to ``limit`` sessions that expired or were revoked over ``keep_days`` ago.
    Caller commits."""
    cutoff = utcnow() - timedelta(days=max(1, keep_days))
    ids = db.scalars(
        select(UserSession.id)
        .where(or_(UserSession.expires_at < cutoff, UserSession.revoked_at < cutoff))
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    if not ids:
        return 0
    db.execute(delete(UserSession).where(UserSession.id.in_(ids)))
    return len(ids)


# Unclaimed kiosk sheet tokens are deleted this long after they expired.
SHEET_TOKEN_GRACE = timedelta(hours=24)


def purge_unused_sheet_tokens(db: Session, limit: int = 1000) -> int:
    """Delete kiosk-issued ``printed_sheets`` rows whose token was never used and expired more
    than 24 h ago. Claimed / printed rows are records and are never deleted. Caller commits."""
    from app.models import PrintedSheet
    from app.models.constants import SHEET_BY_KIOSK

    ids = db.scalars(
        select(PrintedSheet.id)
        .where(
            PrintedSheet.printed_by_kind == SHEET_BY_KIOSK,
            PrintedSheet.token_used_at.is_(None),
            PrintedSheet.printed_at.is_(None),
            PrintedSheet.report_version_id.is_(None),
            PrintedSheet.token_expires_at < utcnow() - SHEET_TOKEN_GRACE,
        )
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    if not ids:
        return 0
    db.execute(delete(PrintedSheet).where(PrintedSheet.id.in_(ids)))
    logger.info("Purged %d unused kiosk sheet token(s)", len(ids))
    return len(ids)
