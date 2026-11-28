"""Create a real (non-demo) Facility with its first Facility Admin, and optionally close the demo.

Usage (from backend/):
    uv run python -m scripts.setup_facility --name "City Hospital OPD"
    uv run python -m scripts.setup_facility --name "City Hospital OPD" --close-demo

What it creates:
- the Facility (Hindi + English), one department "General Medicine OPD" (token prefix GM);
- the first Facility Admin (username "admin" unless --admin-username) with a random
  temporary password printed once; it must be changed at first sign-in;
- the sample questionnaire as a DRAFT version: a Clinician Approver must approve it and a
  Facility Admin must publish it (Admin > Questionnaires) before visits can be registered;
- the sample privacy notice (marked as sample; replace after legal review);
- the sample safety rules as PLACEHOLDERS: with Demo Mode off they stay inactive until a
  Clinician Approver approves them (Admin > Safety rules).

--close-demo deactivates every account of the synthetic demo Facility and signs them out.
Nothing is deleted; the demo rows stay in the database (and in the audit trail).
"""

import argparse
import secrets
import string
import sys
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.security import hash_password, password_problem
from app.db.session import get_engine
from app.models import (
    Clinic,
    Department,
    PrivacyNotice,
    Questionnaire,
    QuestionnaireVersion,
    SafetyRule,
    User,
    UserSession,
)
from app.models.constants import FACILITY_ADMIN, Q_DRAFT, RULE_PLACEHOLDER
from app.services import audit
from app.services.clock import utcnow
from app.services.sample_content import (
    GENERAL_OPD_QUESTIONNAIRE,
    PLACEHOLDER_FREE_TEXT_PATIENT_INSTRUCTION,
    PLACEHOLDER_FREE_TEXT_RULE,
    PLACEHOLDER_PATIENT_INSTRUCTION,
    PLACEHOLDER_SAFETY_RULES,
    PLACEHOLDER_STAFF_INSTRUCTION,
    SAMPLE_PRIVACY_NOTICE,
)

DEMO_CLINIC_NAME = "Demo City Hospital (synthetic)"


def temporary_password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        candidate = "".join(secrets.choice(alphabet) for _ in range(14))
        if password_problem(candidate) is None:
            return candidate


def close_demo(db: Session) -> int:
    demo = db.scalar(select(Clinic).where(Clinic.name == DEMO_CLINIC_NAME))
    if demo is None:
        return 0
    users = db.scalars(select(User).where(User.clinic_id == demo.id, User.is_active)).all()
    for user in users:
        user.is_active = False
        db.execute(
            update(UserSession)
            .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
            .values(revoked_at=utcnow())
        )
        audit.record(
            db,
            action="user.deactivate",
            clinic_id=demo.id,
            actor_type="system",
            target_type="user",
            target_id=user.id,
            details={"reason": "demo_closed"},
        )
    return len(users)


def create_facility(db: Session, name: str, admin_username: str, admin_name: str) -> str:
    password = temporary_password()
    clinic = Clinic(
        id=uuid.uuid4(),
        name=name,
        timezone="Asia/Kolkata",
        supported_languages="en,hi",
        kiosk_timeout_seconds=90,
        ai_enabled=False,
    )
    db.add(clinic)
    db.flush()

    admin = User(
        id=uuid.uuid4(),
        clinic_id=clinic.id,
        username=admin_username,
        full_name=admin_name,
        password_hash=hash_password(password),
        roles=[FACILITY_ADMIN],
        permissions=[],
        department_ids=[],
        is_active=True,
        must_change_password=True,
    )
    db.add(admin)
    db.flush()

    questionnaire = Questionnaire(
        id=uuid.uuid4(), clinic_id=clinic.id, name="General OPD intake (sample)"
    )
    db.add(questionnaire)
    db.flush()
    db.add(
        QuestionnaireVersion(
            id=uuid.uuid4(),
            questionnaire_id=questionnaire.id,
            version_no=1,
            status=Q_DRAFT,
            definition=GENERAL_OPD_QUESTIONNAIRE,
            is_sample=True,
            created_by_id=admin.id,
        )
    )
    db.add(
        Department(
            id=uuid.uuid4(),
            clinic_id=clinic.id,
            name="General Medicine OPD",
            code="GM",
            questionnaire_id=questionnaire.id,
            is_active=True,
        )
    )
    db.add(
        PrivacyNotice(
            id=uuid.uuid4(),
            clinic_id=clinic.id,
            version_no=1,
            texts=SAMPLE_PRIVACY_NOTICE,
            is_sample=True,
            published_at=utcnow(),
            created_by_id=admin.id,
        )
    )
    for rule in PLACEHOLDER_SAFETY_RULES:
        db.add(
            SafetyRule(
                id=uuid.uuid4(),
                clinic_id=clinic.id,
                rule_key=rule["rule_key"],
                version_no=1,
                name=rule["name"],
                status=RULE_PLACEHOLDER,
                condition=rule["condition"],
                patient_instruction=PLACEHOLDER_PATIENT_INSTRUCTION,
                staff_instruction=PLACEHOLDER_STAFF_INSTRUCTION,
                created_by_id=admin.id,
            )
        )
    # Free-text danger words (placeholder; inactive outside Demo Mode until approved).
    db.add(
        SafetyRule(
            id=uuid.uuid4(),
            clinic_id=clinic.id,
            rule_key=PLACEHOLDER_FREE_TEXT_RULE["rule_key"],
            version_no=1,
            name=PLACEHOLDER_FREE_TEXT_RULE["name"],
            status=RULE_PLACEHOLDER,
            condition={
                **PLACEHOLDER_FREE_TEXT_RULE["condition"],
                "value": list(PLACEHOLDER_FREE_TEXT_RULE["condition"]["value"]),
            },
            patient_instruction=PLACEHOLDER_FREE_TEXT_PATIENT_INSTRUCTION,
            staff_instruction=PLACEHOLDER_STAFF_INSTRUCTION,
            created_by_id=admin.id,
        )
    )
    audit.record(
        db,
        action="system.facility_created",
        clinic_id=clinic.id,
        actor_type="system",
        target_type="clinic",
        target_id=clinic.id,
        details={"first_admin_id": str(admin.id)},
    )
    return password


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", required=True, help="Facility name shown on screens and PDFs")
    parser.add_argument("--admin-username", default="admin")
    parser.add_argument("--admin-name", default="Facility Administrator")
    parser.add_argument("--close-demo", action="store_true", help="deactivate demo accounts")
    args = parser.parse_args()

    name = args.name.strip()
    username = args.admin_username.strip().lower()
    if not name or not username:
        print("Facility name and admin username must not be empty.")
        return 1

    with Session(get_engine(), expire_on_commit=False) as db:
        if db.scalar(select(Clinic).where(Clinic.name == name)) is not None:
            print(f"A Facility named '{name}' already exists; nothing changed.")
            return 1
        if db.scalar(select(User).where(User.username == username)) is not None:
            print(f"The username '{username}' is already taken; use --admin-username.")
            return 1
        password = create_facility(db, name, username, args.admin_name.strip() or username)
        closed = close_demo(db) if args.close_demo else 0
        db.commit()

    print(f"Created Facility '{name}'.")
    print(f"  First Facility Admin: {username}")
    print(f"  Temporary password:   {password}   (shown once; must be changed at first sign-in)")
    if args.close_demo:
        print(f"  Demo Facility closed: {closed} demo account(s) deactivated and signed out.")
    print("Next steps in the app: create staff in Admin > Users (give one clinician the")
    print("'Clinician approver' permission); that clinician approves the questionnaire and the")
    print("safety rules; the Facility Admin publishes the questionnaire.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
