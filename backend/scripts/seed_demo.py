"""Seed a synthetic demo Facility. Development / Demo Mode only.

Usage (from backend/):  uv run python -m scripts.seed_demo
Password for every demo account: env DEMO_PASSWORD, else "Demo-Password-2026".
Refuses to run when APP_ENV=production or DEMO_MODE=false. Safe to run twice
(existing demo rows are left as they are). All names are fictional.
"""

import os
import sys
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import get_engine
from app.models import (
    Clinic,
    Department,
    Encounter,
    EncounterStatusEvent,
    Patient,
    PrivacyNotice,
    Questionnaire,
    QuestionnaireVersion,
    SafetyRule,
    User,
)
from app.models.constants import (
    ALERT_RESPONDER,
    CLINICIAN,
    CLINICIAN_APPROVER,
    FACILITY_ADMIN,
    Q_PUBLISHED,
    REGISTRATION_STAFF,
    RULE_PLACEHOLDER,
    TECHNICAL_ADMIN,
    WAITING_FOR_INTAKE,
)
from app.services.clock import local_today
from app.services.intake_codes import issue_intake_code
from app.services.sample_content import (
    GENERAL_OPD_QUESTIONNAIRE,
    PLACEHOLDER_PATIENT_INSTRUCTION,
    PLACEHOLDER_SAFETY_RULES,
    PLACEHOLDER_STAFF_INSTRUCTION,
    SAMPLE_PRIVACY_NOTICE,
)
from scripts.seed_demo_free_text_rule import seed_free_text_rule
from scripts.seed_demo_free_text_rule import top_up_demo as top_up_free_text_rule
from scripts.seed_demo_tests import demo_skip_reason, seed_sample_tests, top_up_demo

DEMO_CLINIC_NAME = "Demo City Hospital (synthetic)"
DEFAULT_PASSWORD = "Demo-Password-2026"

DEMO_USERS = [
    ("admin.demo", "Neha Admin (demo)", [FACILITY_ADMIN], []),
    ("reception.demo", "Farhan Reception (demo)", [REGISTRATION_STAFF], []),
    ("nurse.demo", "Anil Nurse (demo)", [REGISTRATION_STAFF], [ALERT_RESPONDER]),
    ("doctor.demo", "Dr. Meera (demo)", [CLINICIAN], [ALERT_RESPONDER]),
    ("lead.demo", "Dr. Prakash (demo)", [CLINICIAN], [CLINICIAN_APPROVER, ALERT_RESPONDER]),
    ("tech.demo", "Tech Support (demo)", [TECHNICAL_ADMIN], []),
]

DEMO_PATIENTS = [
    ("Ramesh Kumar Verma", 1964, "male", "hi", "UH-10001", "9000000001"),
    ("Sunita Sharma", 1992, "female", "en", "UH-10002", "9000000002"),
    ("Kamla Devi", 1956, "female", "hi", None, None),
    ("Imran Qureshi", 1985, "male", "hi", "UH-10004", "9000000004"),
]


def main() -> int:
    settings = get_settings()
    if settings.is_production or not settings.demo_mode:
        print("Refusing to seed: demo data is allowed only with DEMO_MODE=true outside production.")
        return 1
    password = os.environ.get("DEMO_PASSWORD", DEFAULT_PASSWORD)
    password_hash = hash_password(password)

    from sqlalchemy.orm import Session

    with Session(get_engine(), expire_on_commit=False) as db:
        clinic = db.scalar(select(Clinic).where(Clinic.name == DEMO_CLINIC_NAME))
        if clinic is not None:
            # Idempotent top-up for content added after the demo was first seeded.
            reason = demo_skip_reason(db)
            if reason is not None:
                print(
                    f"Demo Facility already exists ({clinic.id}); sample tests skipped: "
                    f"{reason}. Nothing changed."
                )
                return 0
            added = top_up_demo(db) or 0
            rule_added = bool(top_up_free_text_rule(db))
            db.commit()
            print(
                f"Demo Facility already exists ({clinic.id}); "
                f"sample tests added: {added}; free-text danger-word rule added: "
                f"{'yes' if rule_added else 'no'}. Nothing else changed."
            )
            return 0

        now = datetime.now(UTC)
        clinic = Clinic(
            id=uuid.uuid4(),
            name=DEMO_CLINIC_NAME,
            timezone="Asia/Kolkata",
            supported_languages="en,hi",
            address="1 Example Road, Demo City (synthetic)",
            contact_line="OPD helpdesk: 0000-000000 (synthetic)",
            report_footer="Synthetic demo data. Not for clinical use.",
            kiosk_timeout_seconds=90,
            ai_enabled=False,
        )
        db.add(clinic)
        db.flush()

        users = {}
        for username, full_name, roles, permissions in DEMO_USERS:
            user = User(
                id=uuid.uuid4(),
                clinic_id=clinic.id,
                username=username,
                full_name=full_name,
                password_hash=password_hash,
                roles=roles,
                permissions=permissions,
                department_ids=[],
                is_active=True,
                must_change_password=False,
                password_changed_at=now,
            )
            db.add(user)
            users[username] = user
        db.flush()

        questionnaire = Questionnaire(
            id=uuid.uuid4(), clinic_id=clinic.id, name="General OPD intake (sample)"
        )
        db.add(questionnaire)
        db.flush()
        version = QuestionnaireVersion(
            id=uuid.uuid4(),
            questionnaire_id=questionnaire.id,
            version_no=1,
            status=Q_PUBLISHED,
            definition=GENERAL_OPD_QUESTIONNAIRE,
            is_sample=True,
            created_by_id=users["admin.demo"].id,
            approved_by_id=users["lead.demo"].id,
            approved_at=now,
            published_at=now,
        )
        db.add(version)

        departments = []
        for name, code in (("General Medicine OPD", "GM"), ("Orthopaedics OPD", "OR")):
            dept = Department(
                id=uuid.uuid4(),
                clinic_id=clinic.id,
                name=name,
                code=code,
                questionnaire_id=questionnaire.id,
                is_active=True,
            )
            db.add(dept)
            departments.append(dept)
        db.flush()
        dept_ids = [str(d.id) for d in departments]
        for username in ("nurse.demo", "doctor.demo", "lead.demo", "reception.demo"):
            users[username].department_ids = dept_ids

        db.add(
            PrivacyNotice(
                id=uuid.uuid4(),
                clinic_id=clinic.id,
                version_no=1,
                texts=SAMPLE_PRIVACY_NOTICE,
                is_sample=True,
                published_at=now,
                created_by_id=users["admin.demo"].id,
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
                    created_by_id=users["admin.demo"].id,
                )
            )

        db.flush()
        seed_free_text_rule(db, clinic.id, users["admin.demo"].id)
        seed_sample_tests(db, clinic.id, users["admin.demo"].id, users["lead.demo"].id)

        today = local_today(clinic.timezone)
        codes = []
        for index, (name, year, sex, lang, uhid, mobile) in enumerate(DEMO_PATIENTS, start=1):
            patient = Patient(
                id=uuid.uuid4(),
                clinic_id=clinic.id,
                patient_number=f"P{index:06d}",
                full_name=name,
                normalized_name=" ".join(name.lower().split()),
                birth_year=year,
                sex=sex,
                preferred_language=lang,
                uhid=uhid,
                mobile=mobile,
                created_by_id=users["reception.demo"].id,
            )
            db.add(patient)
            db.flush()
            encounter = Encounter(
                id=uuid.uuid4(),
                clinic_id=clinic.id,
                patient_id=patient.id,
                department_id=departments[0].id,
                visit_date=today,
                token_number=f"GM-{index:03d}",
                status=WAITING_FOR_INTAKE,
                questionnaire_version_id=version.id,
                created_by_id=users["reception.demo"].id,
                row_version=1,
            )
            db.add(encounter)
            db.flush()
            db.add(
                EncounterStatusEvent(
                    id=uuid.uuid4(),
                    encounter_id=encounter.id,
                    from_status=None,
                    to_status=WAITING_FOR_INTAKE,
                    actor_type="staff",
                    actor_user_id=users["reception.demo"].id,
                )
            )
            session = issue_intake_code(db, encounter, settings)
            codes.append((encounter.token_number, name, year, session.code))

        # Counters so the app continues numbering after the seeded rows.
        from app.models import Counter

        db.add(Counter(scope=f"patient_number:{clinic.id}", value=len(DEMO_PATIENTS)))
        db.add(
            Counter(
                scope=f"token:{departments[0].id}:{today.isoformat()}", value=len(DEMO_PATIENTS)
            )
        )
        db.commit()

    shown = "value of DEMO_PASSWORD" if "DEMO_PASSWORD" in os.environ else DEFAULT_PASSWORD
    print(f"Seeded '{DEMO_CLINIC_NAME}'. Demo accounts (password: {shown}):")
    for username, full_name, roles, permissions in DEMO_USERS:
        print(f"  {username:<16} {full_name:<28} {', '.join(roles + permissions)}")
    print("Today's synthetic encounters (token, patient, year of birth, intake code):")
    for token, name, year, code in codes:
        print(f"  {token}  {name:<22} {year}  {code}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
