"""Demo quick access: one-click sign-in as a demo account and a synthetic kiosk visit.

Available only with DEMO_MODE=true and DEMO_QUICK_ACCESS=true (default off) outside production,
only inside the demo Facility (DEMO_CLINIC_NAME), and by default only for requests from this
computer (DEMO_QUICK_ACCESS_LOOPBACK_ONLY). Otherwise every endpoint answers 404, as if it did
not exist. Everything it creates is synthetic and audited.
"""

import secrets
import threading
import time
import uuid
from collections import deque
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AppSettings, CurrentUser, DbSession
from app.api.routes.auth import _set_cookie, me_payload
from app.core.config import Settings
from app.core.errors import api_error
from app.core.security import hash_token, new_token
from app.models import Clinic, Department, Patient, User, UserSession
from app.models.constants import REGISTRATION_STAFF
from app.schemas.ops import normalize_name
from app.services import audit, mfa
from app.services.clock import local_today, utcnow
from app.services.encounters import create_encounter, latest_published_versions
from app.services.patients import next_patient_number

router = APIRouter(prefix="/demo", tags=["demo"])

# Year of birth the kiosk asks for on a demo visit (shown on the button).
DEMO_VISIT_BIRTH_YEAR = 1985


class DemoSignIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)


LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
# Synthetic kiosk visits allowed per window (per process), so the open endpoint cannot flood
# the demo database.
KIOSK_VISIT_LIMIT = 30
KIOSK_VISIT_WINDOW_SECONDS = 600
_kiosk_visit_times: deque[float] = deque()
_kiosk_visit_lock = threading.Lock()


def _enabled(settings: Settings) -> bool:
    return settings.demo_mode and settings.demo_quick_access and not settings.is_production


def _from_this_computer(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in LOOPBACK_HOSTS


def _demo_clinic(db, settings: Settings, request: Request) -> Clinic:
    if not _enabled(settings):
        raise HTTPException(status_code=404, detail="Not found.")
    if settings.demo_quick_access_loopback_only and not _from_this_computer(request):
        raise HTTPException(status_code=404, detail="Not found.")
    clinic = db.scalar(
        select(Clinic)
        .where(Clinic.name == settings.demo_clinic_name)
        .order_by(Clinic.created_at)
        .limit(1)
    )
    if clinic is None:
        raise HTTPException(status_code=404, detail="Not found.")
    return clinic


def _take_kiosk_visit_slot() -> None:
    now = time.monotonic()
    with _kiosk_visit_lock:
        while _kiosk_visit_times and now - _kiosk_visit_times[0] > KIOSK_VISIT_WINDOW_SECONDS:
            _kiosk_visit_times.popleft()
        if len(_kiosk_visit_times) >= KIOSK_VISIT_LIMIT:
            raise api_error(429, "Too many demo visits. Please wait a few minutes.", "rate_limited")
        _kiosk_visit_times.append(now)


def _demo_users(db, clinic: Clinic) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(User.clinic_id == clinic.id, User.is_active.is_(True))
            .order_by(User.username)
        )
    )


@router.get("/accounts")
def accounts(request: Request, db: DbSession, settings: AppSettings) -> dict:
    """Demo accounts that can be opened with one click (no password)."""
    clinic = _demo_clinic(db, settings, request)
    return {
        "facility": clinic.name,
        "visit_birth_year": DEMO_VISIT_BIRTH_YEAR,
        "items": [
            {
                "username": user.username,
                "full_name": user.full_name,
                "roles": user.roles or [],
                "permissions": user.permissions or [],
            }
            for user in _demo_users(db, clinic)
            # Accounts with two-step sign-in keep their normal sign-in.
            if not mfa.is_enabled(user)
        ],
    }


@router.post("/sign-in")
def sign_in(
    body: DemoSignIn, request: Request, response: Response, db: DbSession, settings: AppSettings
) -> dict:
    clinic = _demo_clinic(db, settings, request)
    username = mfa.normalize_username(body.username)
    user = db.scalar(
        select(User).where(
            func.lower(User.username) == username,
            User.clinic_id == clinic.id,
            User.is_active.is_(True),
        )
    )
    if user is None:
        raise HTTPException(status_code=404, detail="Not found.")
    if mfa.is_enabled(user):
        raise api_error(
            409,
            "This demo account uses two-step sign-in. Use the normal sign-in form.",
            "mfa_enabled",
        )
    now = utcnow()
    token = new_token()
    absolute = timedelta(hours=settings.session_absolute_hours)
    session = UserSession(
        id=uuid.uuid4(),
        token_hash=hash_token(token),
        user_id=user.id,
        created_at=now,
        last_seen_at=now,
        authenticated_at=now,
        expires_at=now + absolute,
        alert_station=False,
        mfa_pending=False,
    )
    db.add(session)
    audit.record(
        db,
        action="auth.sign_in",
        clinic_id=user.clinic_id,
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        details={"alert_station": False, "mfa_pending": False, "demo_quick_access": True},
    )
    db.commit()
    _set_cookie(response, settings, token, int(absolute.total_seconds()))
    return me_payload(CurrentUser(user=user, session=session, clinic=clinic))


@router.post("/kiosk-visit", status_code=201)
def kiosk_visit(request: Request, db: DbSession, settings: AppSettings) -> dict:
    """A synthetic patient + visit with a fresh Intake Code, as reception would create it."""
    clinic = _demo_clinic(db, settings, request)
    _take_kiosk_visit_slot()
    users = _demo_users(db, clinic)
    registrar = next(
        (u for u in users if u.username == "reception.demo"),
        next((u for u in users if REGISTRATION_STAFF in (u.roles or [])), None),
    )
    departments = list(
        db.scalars(
            select(Department)
            .where(
                Department.clinic_id == clinic.id,
                Department.is_active.is_(True),
                Department.questionnaire_id.is_not(None),
            )
            .order_by(Department.code)
        )
    )
    versions = latest_published_versions(db, [d.questionnaire_id for d in departments])
    department = next((d for d in departments if d.questionnaire_id in versions), None)
    if registrar is None or department is None:
        raise api_error(
            409,
            "The demo Facility is not set up. Run: uv run python -m scripts.seed_demo",
            "demo_not_ready",
        )

    full_name = f"Demo Patient {secrets.token_hex(2).upper()}"
    patient = Patient(
        id=uuid.uuid4(),
        clinic_id=clinic.id,
        patient_number=next_patient_number(db, clinic.id),
        full_name=full_name,
        normalized_name=normalize_name(full_name),
        birth_year=DEMO_VISIT_BIRTH_YEAR,
        sex="female",
        preferred_language="en",
        created_by_id=registrar.id,
    )
    db.add(patient)
    db.flush()
    encounter, session = create_encounter(
        db,
        settings=settings,
        patient=patient,
        department=department,
        questionnaire_version_id=versions[department.questionnaire_id],
        visit_date=local_today(clinic.timezone),
        actor_user_id=registrar.id,
        assigned_clinician_id=None,
        token_number=None,
    )
    audit.record(
        db,
        action="encounter.create",
        clinic_id=clinic.id,
        actor_user_id=registrar.id,
        target_type="encounter",
        target_id=encounter.id,
        details={
            "department_id": str(department.id),
            "manual_token": False,
            "intake_session_id": str(session.id),
            "demo_quick_access": True,
        },
    )
    code = session.code
    token_number = encounter.token_number
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Please try again.") from None
    return {
        "code": code,
        "birth_year": DEMO_VISIT_BIRTH_YEAR,
        "token_number": token_number,
    }
