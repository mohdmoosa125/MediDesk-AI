"""scripts/setup_facility.py: a real (non-demo) Facility starts locked down until a
clinician approves its content, and closing a demo Facility only deactivates accounts."""

import uuid

from sqlalchemy import select

from app.core.security import verify_password
from app.models import (
    Clinic,
    Department,
    PrivacyNotice,
    QuestionnaireVersion,
    SafetyRule,
    User,
    UserSession,
)
from app.models.constants import FACILITY_ADMIN, Q_DRAFT, REGISTRATION_STAFF, RULE_PLACEHOLDER
from scripts import setup_facility
from tests.factories import make_facility, make_user


def _unique(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"


def test_creates_facility_with_admin_and_unapproved_content(db, make_client):
    name, username = _unique("Real Hospital "), _unique("admin")
    password = setup_facility.create_facility(db, name, username, "First Admin")
    db.commit()

    clinic = db.scalar(select(Clinic).where(Clinic.name == name))
    admin = db.scalar(select(User).where(User.username == username))
    assert admin.clinic_id == clinic.id and admin.roles == [FACILITY_ADMIN]
    assert admin.must_change_password is True
    assert verify_password(password, admin.password_hash)

    dept = db.scalar(select(Department).where(Department.clinic_id == clinic.id))
    version = db.scalar(
        select(QuestionnaireVersion).where(
            QuestionnaireVersion.questionnaire_id == dept.questionnaire_id
        )
    )
    assert version.status == Q_DRAFT  # needs clinician approval + publish
    rules = db.scalars(select(SafetyRule).where(SafetyRule.clinic_id == clinic.id)).all()
    assert rules and all(r.status == RULE_PLACEHOLDER for r in rules)
    assert db.scalar(select(PrivacyNotice).where(PrivacyNotice.clinic_id == clinic.id))

    # The temporary password signs in but must be changed before anything else.
    client = make_client()
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    assert client.get("/api/v1/patients/x").status_code == 403


def test_registration_blocked_until_questionnaire_published(db, make_client):
    name, username = _unique("Real Hospital "), _unique("admin")
    setup_facility.create_facility(db, name, username, "First Admin")
    db.commit()
    clinic = db.scalar(select(Clinic).where(Clinic.name == name))
    dept = db.scalar(select(Department).where(Department.clinic_id == clinic.id))
    staff = make_user(db, clinic, [REGISTRATION_STAFF], department_ids=[str(dept.id)])
    db.commit()

    client = make_client(staff)
    patient = client.post(
        "/api/v1/patients",
        json={"full_name": "Synthetic Person", "birth_year": 1990, "sex": "female"},
    )
    assert patient.status_code == 201, patient.text
    visit = client.post(
        "/api/v1/encounters",
        json={"patient_id": patient.json()["id"], "department_id": str(dept.id)},
    )
    assert visit.status_code == 409
    assert visit.json()["error"]["code"] == "no_published_questionnaire"


def test_close_demo_deactivates_accounts_and_sessions(db, monkeypatch):
    demo_name = _unique("Demo Facility ")
    demo = make_facility(db)
    demo.clinic.name = demo_name
    db.commit()
    monkeypatch.setattr(setup_facility, "DEMO_CLINIC_NAME", demo_name)
    from datetime import timedelta

    from app.services.clock import utcnow

    now = utcnow()
    db.add(
        UserSession(
            token_hash=uuid.uuid4().hex,
            user_id=demo.staff.id,
            created_at=now,
            last_seen_at=now,
            authenticated_at=now,
            expires_at=now + timedelta(hours=1),
        )
    )
    db.commit()

    closed = setup_facility.close_demo(db)
    db.commit()

    users = db.scalars(select(User).where(User.clinic_id == demo.clinic.id)).all()
    assert closed == len(users) and all(not u.is_active for u in users)
    sessions = db.scalars(select(UserSession).where(UserSession.user_id == demo.staff.id)).all()
    assert sessions and all(s.revoked_at is not None for s in sessions)
    assert db.get(Clinic, demo.clinic.id) is not None  # nothing deleted
