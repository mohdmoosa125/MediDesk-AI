"""Who is on duty: Alert Responders whose screen is open right now (dashboard, alerts, status).

A session counts only while its screen keeps polling (badges poll every 15 s; the Alert Station
polls continuously). A closed or crashed Alert Station therefore stops counting within
ONLINE_WINDOW, and the "No Alert Responder is signed in" warning appears. Sessions still waiting
for their two-step code do not count.
"""

import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import User, UserSession
from app.models.constants import ALERT_RESPONDER
from app.services.clock import utcnow

ONLINE_WINDOW = timedelta(minutes=2)


def responders_online(db: Session, clinic_id: uuid.UUID) -> int:
    """Active Alert Responders with an unexpired, fully signed-in session whose screen made a
    request (user action or background poll) within ONLINE_WINDOW."""
    now = utcnow()
    last_contact = func.coalesce(UserSession.last_poll_at, UserSession.last_seen_at)
    rows = db.execute(
        select(User.id, User.permissions)
        .join(UserSession, UserSession.user_id == User.id)
        .where(
            User.clinic_id == clinic_id,
            User.is_active.is_(True),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            UserSession.mfa_pending.is_(False),
            last_contact >= now - ONLINE_WINDOW,
        )
    ).all()
    return len({user_id for user_id, permissions in rows if ALERT_RESPONDER in (permissions or [])})
