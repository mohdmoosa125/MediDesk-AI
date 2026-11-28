"""Sign staff out everywhere (incident response).

Usage (from backend/):
    uv run python -m scripts.revoke_sessions --all
    uv run python -m scripts.revoke_sessions --username lead.demo
Revokes server-side sessions immediately (cookies stop working at the next request).
Audited as system.sessions_revoked. Patients' intake sessions are not affected.
"""

import argparse
import sys

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.session import get_engine
from app.models import User, UserSession
from app.services import audit
from app.services.clock import utcnow


def revoke(db: Session, username: str | None = None) -> int:
    query = update(UserSession).where(UserSession.revoked_at.is_(None))
    clinic_id = None
    if username:
        user = db.scalar(select(User).where(User.username == username.strip().lower()))
        if user is None:
            raise SystemExit(f"No user named '{username}'.")
        query = query.where(UserSession.user_id == user.id)
        clinic_id = user.clinic_id
    count = db.execute(query.values(revoked_at=utcnow())).rowcount or 0
    audit.record(
        db,
        action="system.sessions_revoked",
        clinic_id=clinic_id,
        actor_type="system",
        details={"scope": "user" if username else "all", "count": count},
    )
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description="Sign staff out everywhere.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="every staff session")
    group.add_argument("--username", help="one user's sessions")
    args = parser.parse_args()
    with Session(get_engine()) as db:
        count = revoke(db, None if args.all else args.username)
        db.commit()
    print(f"Revoked {count} session(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
