"""Facility profile and settings, departments."""

import uuid
from typing import Annotated
from zoneinfo import available_timezones

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import AppSettings, CurrentUser, DbSession, Staff, get_owned, require_roles
from app.core.config import Settings
from app.core.errors import api_error
from app.models import Clinic, Department, Questionnaire
from app.models.constants import FACILITY_ADMIN
from app.schemas.ops import (
    AIToggle,
    DepartmentCreate,
    DepartmentList,
    DepartmentOut,
    DepartmentUpdate,
    FacilityOut,
    FacilityUpdate,
)
from app.services import ai_quality, ai_service, audit, interview_status
from app.services.clock import utcnow
from app.services.encounters import latest_published_versions

router = APIRouter(tags=["facility"])

Admin = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN))]


def facility_out(clinic: Clinic, settings: Settings, db: Session | None = None) -> dict:
    out = {
        "id": clinic.id,
        "name": clinic.name,
        "timezone": clinic.timezone,
        "supported_languages": [x for x in clinic.supported_languages.split(",") if x],
        "address": clinic.address,
        "contact_line": clinic.contact_line,
        "report_footer": clinic.report_footer,
        "kiosk_timeout_seconds": clinic.kiosk_timeout_seconds,
        "ai_enabled": clinic.ai_enabled,
        "ai_dpa_reference": clinic.ai_dpa_reference,
        "ai_dpa_recorded_at": clinic.ai_dpa_recorded_at,
        "demo_mode": settings.demo_mode,
        "ai_provider": settings.ai_provider,
        "public_base_url": settings.public_base_url or None,
        "voice_enabled": clinic.voice_enabled,
        "voice_retain_audio": clinic.voice_retain_audio,
        "stt_provider": (settings.stt_provider or "disabled").strip().lower() or "disabled",
        "voice_audio_dir_configured": bool((settings.voice_audio_dir or "").strip()),
        "mfa_required": clinic.mfa_required,
        "kiosk_interview_enabled": clinic.kiosk_interview_enabled,
        "interview_followup_cap": clinic.interview_followup_cap,
    }
    if db is not None:
        out["kiosk_interview_status"] = interview_status.kiosk_interview_status(
            db, clinic, settings
        )
    return out


def _invalid(field: str, message: str) -> HTTPException:
    return api_error(422, message, details=[{"field": f"body.{field}", "message": message}])


@router.get("/facility", response_model=FacilityOut)
def get_facility(current: Staff, db: DbSession, settings: AppSettings) -> dict:
    return facility_out(current.clinic, settings, db)


@router.patch("/facility", response_model=FacilityOut)
def update_facility(
    body: FacilityUpdate, current: Admin, db: DbSession, settings: AppSettings
) -> dict:
    clinic = current.clinic
    provided = body.model_fields_set
    if body.timezone is not None and body.timezone not in available_timezones():
        raise _invalid("timezone", "Choose a valid time zone, e.g. Asia/Kolkata.")
    for field in (
        "name",
        "kiosk_timeout_seconds",
        "timezone",
        "voice_enabled",
        "voice_retain_audio",
        "mfa_required",
        "kiosk_interview_enabled",
        "interview_followup_cap",
    ):
        if field in provided and getattr(body, field) is None:
            raise _invalid(field, "This field cannot be empty.")

    # Voice: retention needs a server folder and voice switched on; switching voice off
    # also switches retention off.
    voice_enabled = body.voice_enabled if "voice_enabled" in provided else clinic.voice_enabled
    retain = body.voice_retain_audio if "voice_retain_audio" in provided else None
    if retain is None and not voice_enabled and clinic.voice_retain_audio:
        retain = False
    if retain:
        if not (settings.voice_audio_dir or "").strip():
            raise api_error(
                422,
                "Audio cannot be kept: the server has no folder for recordings "
                "(VOICE_AUDIO_DIR). Recordings are deleted after transcription.",
                "retention_unavailable",
                details=[{"field": "body.voice_retain_audio", "message": "Not available."}],
            )
        if not voice_enabled:
            raise api_error(
                422,
                "Turn on voice answers before choosing to keep recordings.",
                "voice_not_enabled",
                details=[{"field": "body.voice_retain_audio", "message": "Voice is off."}],
            )

    changed = []
    for field in ("name", "address", "contact_line", "report_footer", "kiosk_timeout_seconds"):
        if field in provided and getattr(body, field) != getattr(clinic, field):
            setattr(clinic, field, getattr(body, field))
            changed.append(field)
    if body.timezone is not None and body.timezone != clinic.timezone:
        clinic.timezone = body.timezone
        changed.append("timezone")
    if body.supported_languages is not None:
        languages = ",".join(body.supported_languages)
        if languages != clinic.supported_languages:
            clinic.supported_languages = languages
            changed.append("supported_languages")
    if voice_enabled != clinic.voice_enabled:
        clinic.voice_enabled = voice_enabled
        changed.append("voice_enabled")
    if retain is not None and retain != clinic.voice_retain_audio:
        clinic.voice_retain_audio = retain
        changed.append("voice_retain_audio")
    if "mfa_required" in provided and body.mfa_required != clinic.mfa_required:
        clinic.mfa_required = body.mfa_required
        changed.append("mfa_required")
    for field in ("kiosk_interview_enabled", "interview_followup_cap"):
        if field in provided and getattr(body, field) != getattr(clinic, field):
            setattr(clinic, field, getattr(body, field))
            changed.append(field)

    if changed:
        audit.record(
            db,
            action="facility.update",
            clinic_id=clinic.id,
            actor_user_id=current.id,
            target_type="clinic",
            target_id=clinic.id,
            details={"changed": changed},
        )
        db.commit()
    return facility_out(clinic, settings, db)


@router.post("/facility/ai", response_model=FacilityOut)
def toggle_ai(body: AIToggle, current: Admin, db: DbSession, settings: AppSettings) -> dict:
    clinic = current.clinic
    reference = (body.dpa_reference or "").strip()
    if body.enabled:
        if not reference:
            raise _invalid(
                "dpa_reference",
                "Record the data processing agreement reference before turning AI on.",
            )
        name = ai_service.provider_name(settings)
        if ai_service.is_hosted(name):
            # A hosted provider must process data in India (unless AI_ALLOW_OUTSIDE_INDIA)
            # and needs a passing AI quality suite run for this exact provider + model (and
            # current prompt version) before it may see patient data. The same gate is
            # checked again before every AI run (ai_service.get_provider).
            provider, _reason = ai_service.make_provider(settings, name)
            model = getattr(provider, "model", None)
            if provider is not None and ai_service.residency_error(provider, settings):
                raise api_error(
                    409,
                    "The configured AI provider would process patient data outside India. "
                    "Use the India region and profile, or ask the technical administrator.",
                    "region_not_allowed",
                    details=[{"provider": name, "model": model}],
                )
            if not ai_quality.quality_gate_passed(db, name, model):
                raise api_error(
                    409,
                    "Run the AI quality suite for this provider and model, and make sure it "
                    "passes, before turning AI on.",
                    "quality_suite_required",
                    details=[{"provider": name, "model": model}],
                )
        clinic.ai_dpa_reference = reference
        clinic.ai_dpa_recorded_at = utcnow()
    clinic.ai_enabled = body.enabled
    audit.record(
        db,
        action="facility.ai_toggle",
        clinic_id=clinic.id,
        actor_user_id=current.id,
        target_type="clinic",
        target_id=clinic.id,
        details={"enabled": body.enabled},
    )
    db.commit()
    return facility_out(clinic, settings, db)


def department_items(db, departments: list[Department]) -> list[dict]:
    published = latest_published_versions(db, [d.questionnaire_id for d in departments])
    return [
        {
            "id": d.id,
            "name": d.name,
            "code": d.code,
            "is_active": d.is_active,
            "questionnaire_id": d.questionnaire_id,
            "published_version_id": published.get(d.questionnaire_id),
        }
        for d in departments
    ]


def _name_taken(db, clinic_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None) -> bool:
    query = select(Department.id).where(
        Department.clinic_id == clinic_id, func.lower(Department.name) == name.lower()
    )
    if exclude_id is not None:
        query = query.where(Department.id != exclude_id)
    return db.scalar(query) is not None


def _name_conflict() -> HTTPException:
    return HTTPException(status_code=409, detail="A department with this name already exists.")


@router.get("/departments", response_model=DepartmentList)
def list_departments(current: Staff, db: DbSession) -> dict:
    departments = list(
        db.scalars(
            select(Department)
            .where(Department.clinic_id == current.clinic_id)
            .order_by(func.lower(Department.name))
        )
    )
    return {"items": department_items(db, departments)}


@router.post("/departments", status_code=201, response_model=DepartmentOut)
def create_department(body: DepartmentCreate, current: Admin, db: DbSession) -> dict:
    if _name_taken(db, current.clinic_id, body.name):
        raise _name_conflict()
    department = Department(
        id=uuid.uuid4(),
        clinic_id=current.clinic_id,
        name=body.name,
        code=body.code,
        is_active=True,
    )
    db.add(department)
    audit.record(
        db,
        action="department.create",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="department",
        target_id=department.id,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _name_conflict() from None
    return department_items(db, [department])[0]


@router.patch("/departments/{department_id}", response_model=DepartmentOut)
def update_department(
    department_id: uuid.UUID, body: DepartmentUpdate, current: Admin, db: DbSession
) -> dict:
    department = get_owned(db, Department, department_id, current.clinic_id)
    provided = body.model_fields_set
    changed = []
    if body.name is not None and body.name != department.name:
        if _name_taken(db, current.clinic_id, body.name, exclude_id=department.id):
            raise _name_conflict()
        department.name = body.name
        changed.append("name")
    if body.is_active is not None and body.is_active != department.is_active:
        department.is_active = body.is_active
        changed.append("is_active")
    if "questionnaire_id" in provided and body.questionnaire_id != department.questionnaire_id:
        if body.questionnaire_id is not None:
            questionnaire = db.get(Questionnaire, body.questionnaire_id)
            if questionnaire is None or questionnaire.clinic_id != current.clinic_id:
                raise _invalid("questionnaire_id", "Choose a questionnaire from this Facility.")
        department.questionnaire_id = body.questionnaire_id
        changed.append("questionnaire_id")
    if changed:
        audit.record(
            db,
            action="department.update",
            clinic_id=current.clinic_id,
            actor_user_id=current.id,
            target_type="department",
            target_id=department.id,
            details={"changed": changed},
        )
        db.commit()
    return department_items(db, [department])[0]
