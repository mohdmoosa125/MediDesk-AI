"""Add the sample test catalogue to the demo Facility. Development / Demo Mode only.

Usage (from backend/):  uv run python -m scripts.seed_demo_tests
Inserts the 12 sample tests (created by admin.demo, approved by lead.demo, marked
"Sample — not clinically validated") into an existing demo Facility. Safe to run again: a code
that already has an entry of any status (including a retired one) is left as it is.
Refuses to run when APP_ENV=production or DEMO_MODE=false.
"""

import sys
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_engine
from app.models import Clinic, TestCatalogueEntry, User
from app.models.constants import CATALOGUE_APPROVED
from app.services.sample_content import SAMPLE_TEST_CATALOGUE

DEMO_CLINIC_NAME = "Demo City Hospital (synthetic)"
TOP_UP_ACCOUNTS = ("admin.demo", "lead.demo")


def seed_sample_tests(
    db: Session, clinic_id: uuid.UUID, created_by_id: uuid.UUID, approved_by_id: uuid.UUID
) -> int:
    """Insert missing sample entries (approved, is_sample=True). Returns how many were added.
    Does not commit."""
    existing = set(
        db.scalars(
            select(TestCatalogueEntry.code).where(TestCatalogueEntry.clinic_id == clinic_id)
        ).all()
    )
    now = datetime.now(UTC)
    added = 0
    for item in SAMPLE_TEST_CATALOGUE:
        if item["code"] in existing:
            continue
        db.add(
            TestCatalogueEntry(
                id=uuid.uuid4(),
                clinic_id=clinic_id,
                code=item["code"],
                name_en=item["name_en"],
                name_hi=item["name_hi"],
                status=CATALOGUE_APPROVED,
                is_sample=True,
                created_by_id=created_by_id,
                approved_by_id=approved_by_id,
                approved_at=now,
            )
        )
        added += 1
    db.flush()
    return added


def demo_skip_reason(
    db: Session,
    clinic_name: str = DEMO_CLINIC_NAME,
    accounts: tuple[str, str] = TOP_UP_ACCOUNTS,
) -> str | None:
    """Why the demo top-up must not run, or None when it may. ``accounts`` = (creator,
    approver) usernames, admin.demo and lead.demo by default."""
    clinic = db.scalar(select(Clinic).where(Clinic.name == clinic_name))
    if clinic is None:
        return "no demo Facility"
    users = _demo_accounts(db, clinic.id, accounts)
    if len(users) < len(accounts):
        return "demo accounts missing (admin.demo / lead.demo)"
    if not all(u.is_active for u in users.values()):
        return "demo closed (demo accounts deactivated)"
    return None


def _demo_accounts(db: Session, clinic_id: uuid.UUID, accounts: tuple[str, str]) -> dict:
    return {
        u.username: u
        for u in db.scalars(
            select(User).where(User.clinic_id == clinic_id, User.username.in_(accounts))
        )
    }


def top_up_demo(
    db: Session,
    clinic_name: str = DEMO_CLINIC_NAME,
    accounts: tuple[str, str] = TOP_UP_ACCOUNTS,
) -> int | None:
    """Add missing sample tests to the demo Facility. None (nothing changed) when there is no
    demo Facility, admin.demo / lead.demo are missing, or the demo is closed; see
    demo_skip_reason for the reason."""
    if demo_skip_reason(db, clinic_name, accounts) is not None:
        return None
    clinic = db.scalar(select(Clinic).where(Clinic.name == clinic_name))
    users = _demo_accounts(db, clinic.id, accounts)
    creator, approver = accounts
    return seed_sample_tests(db, clinic.id, users[creator].id, users[approver].id)


def main() -> int:
    settings = get_settings()
    if settings.is_production or not settings.demo_mode:
        print("Refusing to seed: demo data is allowed only with DEMO_MODE=true outside production.")
        return 1
    with Session(get_engine(), expire_on_commit=False) as db:
        reason = demo_skip_reason(db)
        if reason is not None:
            print(f"Sample test catalogue skipped: {reason}. Nothing changed.")
            return 1
        added = top_up_demo(db) or 0
        db.commit()
    print(f"Sample test catalogue: {added} entr{'y' if added == 1 else 'ies'} added.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
