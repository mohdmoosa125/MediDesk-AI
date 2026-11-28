"""Ended staff sign-in sessions are pruned after 30 days (housekeeping)."""

import secrets
import uuid
from datetime import timedelta

from app.core.security import hash_token
from app.models import UserSession
from app.services import session_cleanup, voice_service
from app.services.clock import utcnow


def _session(db, user, *, created_days_ago, expires_in_hours=8, revoked_days_ago=None):
    start = utcnow() - timedelta(days=created_days_ago)
    row = UserSession(
        id=uuid.uuid4(),
        token_hash=hash_token(secrets.token_urlsafe(16)),
        user_id=user.id,
        created_at=start,
        last_seen_at=start,
        authenticated_at=start,
        expires_at=start + timedelta(hours=expires_in_hours),
        revoked_at=(
            utcnow() - timedelta(days=revoked_days_ago) if revoked_days_ago is not None else None
        ),
    )
    db.add(row)
    db.commit()
    return row.id


def _exists(db, session_id):
    db.expire_all()
    return db.get(UserSession, session_id) is not None


def test_prunes_only_sessions_that_ended_over_30_days_ago(db, facility):
    user = facility.staff
    old_expired = _session(db, user, created_days_ago=40)
    old_revoked = _session(db, user, created_days_ago=35, revoked_days_ago=31)
    recent_expired = _session(db, user, created_days_ago=10)
    recent_revoked = _session(
        db, user, created_days_ago=40, expires_in_hours=24 * 30, revoked_days_ago=5
    )
    current = _session(db, user, created_days_ago=0)

    assert session_cleanup.prune_ended_sessions(db) >= 2
    db.commit()

    assert not _exists(db, old_expired)
    assert not _exists(db, old_revoked)
    assert _exists(db, recent_expired)
    assert _exists(db, current)
    # Revoked 5 days ago, but its expiry is ~10 days old too: within 30 days, kept.
    assert _exists(db, recent_revoked)


def test_housekeeping_reports_pruned_sessions(db, facility, db_settings):
    old = _session(db, facility.staff, created_days_ago=45)
    result = voice_service.run_housekeeping(db, db_settings)
    db.commit()
    assert result.sign_in_sessions_pruned >= 1
    assert not _exists(db, old)
