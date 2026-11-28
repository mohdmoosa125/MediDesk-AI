"""Add the placeholder free-text danger-word rule to the demo Facility. Development / Demo Mode
only (spec-kiosk-ai-interview story 8).

Usage (from backend/):  uv run python -m scripts.seed_demo_free_text_rule
Inserts "Danger words in free text (placeholder — not clinically validated)" (status
placeholder, created by admin.demo) into an existing demo Facility. Placeholder rules run only
while DEMO_MODE is on; a Clinician Approver must approve a real list. Safe to run again: when
the Facility already has any version of the rule key (any status, including retired or
approved), nothing is added. Refuses to run when APP_ENV=production or DEMO_MODE=false.
"""

import sys
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_engine
from app.models import Clinic, SafetyRule
from app.models.constants import RULE_PLACEHOLDER
from app.services.sample_content import (
    PLACEHOLDER_FREE_TEXT_PATIENT_INSTRUCTION,
    PLACEHOLDER_FREE_TEXT_RULE,
    PLACEHOLDER_STAFF_INSTRUCTION,
)
from scripts.seed_demo_tests import DEMO_CLINIC_NAME, _demo_accounts, demo_skip_reason

TOP_UP_ACCOUNTS = ("admin.demo", "lead.demo")


def seed_free_text_rule(db: Session, clinic_id: uuid.UUID, created_by_id: uuid.UUID | None) -> bool:
    """Insert the placeholder free-text rule unless the rule key exists. Returns True when it
    was added. Does not commit."""
    key = PLACEHOLDER_FREE_TEXT_RULE["rule_key"]
    exists = db.scalar(
        select(SafetyRule.id).where(SafetyRule.clinic_id == clinic_id, SafetyRule.rule_key == key)
    )
    if exists is not None:
        return False
    db.add(
        SafetyRule(
            id=uuid.uuid4(),
            clinic_id=clinic_id,
            rule_key=key,
            version_no=1,
            name=PLACEHOLDER_FREE_TEXT_RULE["name"],
            status=RULE_PLACEHOLDER,
            condition={
                **PLACEHOLDER_FREE_TEXT_RULE["condition"],
                "value": list(PLACEHOLDER_FREE_TEXT_RULE["condition"]["value"]),
            },
            patient_instruction=dict(PLACEHOLDER_FREE_TEXT_PATIENT_INSTRUCTION),
            staff_instruction=dict(PLACEHOLDER_STAFF_INSTRUCTION),
            created_by_id=created_by_id,
        )
    )
    db.flush()
    return True


def top_up_demo(db: Session, clinic_name: str = DEMO_CLINIC_NAME) -> bool | None:
    """Add the rule to the demo Facility. None (nothing changed) when there is no demo
    Facility, the demo accounts are missing, or the demo is closed."""
    if demo_skip_reason(db, clinic_name, TOP_UP_ACCOUNTS) is not None:
        return None
    clinic = db.scalar(select(Clinic).where(Clinic.name == clinic_name))
    admin = _demo_accounts(db, clinic.id, TOP_UP_ACCOUNTS)[TOP_UP_ACCOUNTS[0]]
    return seed_free_text_rule(db, clinic.id, admin.id)


def main() -> int:
    settings = get_settings()
    if settings.is_production or not settings.demo_mode:
        print("Refusing to seed: demo data is allowed only with DEMO_MODE=true outside production.")
        return 1
    with Session(get_engine(), expire_on_commit=False) as db:
        reason = demo_skip_reason(db)
        if reason is not None:
            print(f"Free-text danger-word rule skipped: {reason}. Nothing changed.")
            return 1
        added = bool(top_up_demo(db))
        db.commit()
    print(
        "Free-text danger-word rule (placeholder): "
        + ("added." if added else "already present, nothing changed.")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
