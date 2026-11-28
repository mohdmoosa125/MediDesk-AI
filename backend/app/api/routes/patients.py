"""Patient registration, search, profile, duplicate warning."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession, get_owned, require_roles
from app.core.errors import api_error
from app.models import Clinic, Department, Encounter, IntakeReport, Patient
from app.models.constants import CLINICIAN, FACILITY_ADMIN, REGISTRATION_STAFF
from app.schemas.ops import (
    Page,
    PatientCreate,
    PatientOut,
    PatientSearch,
    PatientSearchItem,
    PatientUpdate,
    normalize_name,
)
from app.services import audit
from app.services.patients import duplicate_candidates, next_patient_number, uhid_owner

router = APIRouter(prefix="/patients", tags=["patients"])

Registrar = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN, REGISTRATION_STAFF))]
Viewer = Annotated[
    CurrentUser, Depends(require_roles(FACILITY_ADMIN, REGISTRATION_STAFF, CLINICIAN))
]


def _uhid_in_use(owner: Patient) -> HTTPException:
    return api_error(
        409,
        "This UHID is already registered to another patient in this Facility.",
        "uhid_in_use",
        [{"id": str(owner.id), "patient_number": owner.patient_number}],
    )


def _check_language(clinic: Clinic, language: str) -> None:
    allowed = [x for x in clinic.supported_languages.split(",") if x]
    if language not in allowed:
        message = "Choose one of this Facility's languages: " + ", ".join(allowed) + "."
        raise api_error(
            422, message, details=[{"field": "body.preferred_language", "message": message}]
        )


def patient_out(db, patient: Patient) -> dict:
    rows = db.execute(
        select(Encounter, Department.name, IntakeReport.status, IntakeReport.id)
        .join(Department, Department.id == Encounter.department_id)
        .outerjoin(IntakeReport, IntakeReport.encounter_id == Encounter.id)
        .where(Encounter.patient_id == patient.id, Encounter.clinic_id == patient.clinic_id)
        .order_by(Encounter.visit_date.desc(), Encounter.created_at.desc())
    ).all()
    return {
        "id": patient.id,
        "patient_number": patient.patient_number,
        "full_name": patient.full_name,
        "birth_year": patient.birth_year,
        "sex": patient.sex,
        "preferred_language": patient.preferred_language,
        "uhid": patient.uhid,
        "mobile": patient.mobile,
        "created_at": patient.created_at,
        "updated_at": patient.updated_at,
        "encounters": [
            {
                "id": encounter.id,
                "visit_date": encounter.visit_date,
                "department_name": department_name,
                "token_number": encounter.token_number,
                "status": encounter.status,
                "report_status": report_status,
                "report_id": report_id,
            }
            for encounter, department_name, report_status, report_id in rows
        ],
    }


@router.post("/search", response_model=Page[PatientSearchItem])
def search_patients(body: PatientSearch, current: Viewer, db: DbSession) -> dict:
    criteria = [
        name
        for name in ("query", "uhid", "patient_number", "mobile")
        if getattr(body, name) is not None
    ]
    if not criteria:
        raise api_error(
            422, "Enter at least 3 letters of the name, a UHID, patient number or mobile number."
        )
    filters = [Patient.clinic_id == current.clinic_id]
    if body.query is not None:
        filters.append(Patient.normalized_name.contains(body.query, autoescape=True))
    if body.uhid is not None:
        filters.append(func.upper(Patient.uhid) == body.uhid.upper())
    if body.patient_number is not None:
        filters.append(Patient.patient_number == body.patient_number)
    if body.mobile is not None:
        filters.append(Patient.mobile == body.mobile)

    total = db.scalar(select(func.count()).select_from(Patient).where(*filters))
    last_visit = (
        select(func.max(Encounter.visit_date))
        .where(Encounter.patient_id == Patient.id)
        .correlate(Patient)
        .scalar_subquery()
    )
    rows = db.execute(
        select(Patient, last_visit)
        .where(*filters)
        .order_by(Patient.normalized_name, Patient.patient_number)
        .offset((body.page - 1) * body.page_size)
        .limit(body.page_size)
    ).all()
    # Search terms are never recorded; only which kinds of criteria were used.
    audit.record(
        db,
        action="patient.search",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="patient",
        details={"result_count": total, "criteria": criteria},
    )
    db.commit()
    return {
        "items": [
            {
                "id": p.id,
                "patient_number": p.patient_number,
                "full_name": p.full_name,
                "birth_year": p.birth_year,
                "sex": p.sex,
                "uhid": p.uhid,
                "mobile_last4": p.mobile[-4:] if p.mobile else None,
                "last_visit_date": last_visit_date,
            }
            for p, last_visit_date in rows
        ],
        "total": total,
        "page": body.page,
        "page_size": body.page_size,
    }


@router.post("", status_code=201, response_model=PatientOut)
def create_patient(body: PatientCreate, current: Registrar, db: DbSession) -> dict:
    _check_language(current.clinic, body.preferred_language)
    if body.uhid:
        owner = uhid_owner(db, current.clinic_id, body.uhid)
        if owner is not None:
            raise _uhid_in_use(owner)
    normalized = normalize_name(body.full_name)
    candidates = duplicate_candidates(
        db, current.clinic_id, normalized, body.birth_year, body.mobile
    )
    if candidates and not body.confirm_not_duplicate:
        raise api_error(
            409,
            "A patient with the same mobile number, or the same name and year of birth, "
            "is already registered. Check whether this is the same person.",
            "possible_duplicate",
            [
                {
                    "id": str(c.id),
                    "patient_number": c.patient_number,
                    "full_name": c.full_name,
                    "birth_year": c.birth_year,
                    "uhid": c.uhid,
                }
                for c in candidates
            ],
        )

    patient = Patient(
        id=uuid.uuid4(),
        clinic_id=current.clinic_id,
        patient_number=next_patient_number(db, current.clinic_id),
        full_name=body.full_name,
        normalized_name=normalized,
        birth_year=body.birth_year,
        sex=body.sex,
        preferred_language=body.preferred_language,
        uhid=body.uhid,
        mobile=body.mobile,
        created_by_id=current.id,
    )
    db.add(patient)
    audit.record(
        db,
        action="patient.create",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="patient",
        target_id=patient.id,
    )
    if candidates:
        audit.record(
            db,
            action="patient.duplicate_override",
            clinic_id=current.clinic_id,
            actor_user_id=current.id,
            target_type="patient",
            target_id=patient.id,
            details={"candidate_count": len(candidates)},
        )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Another registration changed these records. Please try again.",
        ) from None
    return patient_out(db, patient)


@router.get("/{patient_id}", response_model=PatientOut)
def get_patient(patient_id: uuid.UUID, current: Viewer, db: DbSession) -> dict:
    patient = get_owned(db, Patient, patient_id, current.clinic_id)
    audit.record(
        db,
        action="patient.view",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="patient",
        target_id=patient.id,
    )
    db.commit()
    return patient_out(db, patient)


@router.patch("/{patient_id}", response_model=PatientOut)
def update_patient(
    patient_id: uuid.UUID, body: PatientUpdate, current: Registrar, db: DbSession
) -> dict:
    patient = get_owned(db, Patient, patient_id, current.clinic_id)
    provided = body.model_fields_set
    changes: dict = {}
    for field in ("full_name", "birth_year", "sex", "preferred_language"):
        value = getattr(body, field)
        if value is not None and value != getattr(patient, field):
            changes[field] = value
    for field in ("uhid", "mobile"):
        value = getattr(body, field)
        if field in provided and value != getattr(patient, field):
            changes[field] = value

    if "preferred_language" in changes:
        _check_language(current.clinic, changes["preferred_language"])
    if changes.get("uhid"):
        owner = uhid_owner(db, current.clinic_id, changes["uhid"], exclude_id=patient.id)
        if owner is not None:
            raise _uhid_in_use(owner)

    if changes:
        for field, value in changes.items():
            setattr(patient, field, value)
        if "full_name" in changes:
            patient.normalized_name = normalize_name(patient.full_name)
        audit.record(
            db,
            action="patient.update",
            clinic_id=current.clinic_id,
            actor_user_id=current.id,
            target_type="patient",
            target_id=patient.id,
            details={"changed": sorted(changes)},
        )
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Another change was saved at the same time. Please reload and try again.",
            ) from None
    return patient_out(db, patient)
