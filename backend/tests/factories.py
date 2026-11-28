"""Test data builders. Every test makes its own Facility, so tests never share rows
(audit_events is append-only, so tables are never truncated)."""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Clinic, Department, User
from app.models.constants import (
    ALERT_RESPONDER,
    CLINICIAN,
    CLINICIAN_APPROVER,
    FACILITY_ADMIN,
    REGISTRATION_STAFF,
    TECHNICAL_ADMIN,
)

PASSWORD = "Synthetic-Pass-123"
# Hashing is deliberately slow; reuse one hash for every test user.
_PASSWORD_HASH = hash_password(PASSWORD)


@dataclass
class Facility:
    clinic: Clinic
    department: Department
    admin: User
    staff: User
    clinician: User
    approver: User
    tech: User


def make_clinic(db: Session, name: str = "Synthetic Test Hospital") -> Clinic:
    clinic = Clinic(
        id=uuid.uuid4(), name=name, timezone="Asia/Kolkata", supported_languages="en,hi"
    )
    db.add(clinic)
    db.flush()
    return clinic


def make_department(db: Session, clinic: Clinic, name: str = "General Medicine OPD") -> Department:
    dept = Department(id=uuid.uuid4(), clinic_id=clinic.id, name=name, code="GM", is_active=True)
    db.add(dept)
    db.flush()
    return dept


def make_user(
    db: Session,
    clinic: Clinic,
    roles: list[str],
    permissions: list[str] | None = None,
    department_ids: list[str] | None = None,
    must_change_password: bool = False,
) -> User:
    suffix = uuid.uuid4().hex[:10]
    user = User(
        id=uuid.uuid4(),
        clinic_id=clinic.id,
        username=f"{roles[0][:10]}_{suffix}",
        full_name=f"Synthetic {roles[0].replace('_', ' ').title()}",
        password_hash=_PASSWORD_HASH,
        roles=roles,
        permissions=permissions or [],
        department_ids=department_ids or [],
        is_active=True,
        must_change_password=must_change_password,
    )
    db.add(user)
    db.flush()
    return user


def make_facility(db: Session) -> Facility:
    clinic = make_clinic(db)
    dept = make_department(db, clinic)
    dept_ids = [str(dept.id)]
    facility = Facility(
        clinic=clinic,
        department=dept,
        admin=make_user(db, clinic, [FACILITY_ADMIN]),
        staff=make_user(db, clinic, [REGISTRATION_STAFF], [ALERT_RESPONDER], dept_ids),
        clinician=make_user(db, clinic, [CLINICIAN], [ALERT_RESPONDER], dept_ids),
        approver=make_user(
            db, clinic, [CLINICIAN], [CLINICIAN_APPROVER, ALERT_RESPONDER], dept_ids
        ),
        tech=make_user(db, clinic, [TECHNICAL_ADMIN]),
    )
    db.commit()
    return facility
