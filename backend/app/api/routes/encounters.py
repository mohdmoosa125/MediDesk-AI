"""Encounters, OPD queue, status, intake codes, staff-assisted intake start."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AppSettings, CurrentUser, DbSession, not_found, require_roles
from app.core.errors import api_error
from app.models import Department, Encounter, Patient
from app.models.constants import (
    CANCELLED,
    CLINICIAN,
    ENCOUNTER_STATUSES,
    FACILITY_ADMIN,
    INTAKE_IN_PROGRESS,
    MANUAL_INTAKE,
    NEEDS_STAFF_ASSISTANCE,
    REGISTRATION_STAFF,
    WAITING_FOR_INTAKE,
)
from app.schemas.ops import (
    EncounterAssign,
    EncounterCreate,
    EncounterDetail,
    Page,
    QueueItem,
    StatusChange,
)
from app.services import audit
from app.services.clock import local_today
from app.services.encounter_status import change_status
from app.services.encounters import (
    active_clinician,
    create_encounter,
    encounter_detail,
    latest_published_versions,
    queue_items,
    token_in_use,
)
from app.services.intake_codes import cancel_live_sessions, issue_intake_code

router = APIRouter(prefix="/encounters", tags=["encounters"])

Registrar = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN, REGISTRATION_STAFF))]
Viewer = Annotated[
    CurrentUser, Depends(require_roles(FACILITY_ADMIN, REGISTRATION_STAFF, CLINICIAN))
]

# A fresh Intake Code may be issued only while the patient has not submitted.
REISSUE_STATUSES = (WAITING_FOR_INTAKE, NEEDS_STAFF_ASSISTANCE, INTAKE_IN_PROGRESS)


def _invalid(field: str, message: str) -> HTTPException:
    return api_error(422, message, details=[{"field": f"body.{field}", "message": message}])


def _locked(db, encounter_id: uuid.UUID, clinic_id: uuid.UUID) -> Encounter:
    """Load the encounter with a row lock so concurrent changes are applied one at a time."""
    encounter = db.get(Encounter, encounter_id, with_for_update=True, populate_existing=True)
    if encounter is None or encounter.clinic_id != clinic_id:
        raise not_found()
    return encounter


def _clinician_or_422(db, clinic_id: uuid.UUID, user_id: uuid.UUID | None) -> uuid.UUID | None:
    if user_id is None:
        return None
    if active_clinician(db, clinic_id, user_id) is None:
        raise _invalid("assigned_clinician_id", "Choose an active clinician of this Facility.")
    return user_id


@router.post("", status_code=201, response_model=EncounterDetail)
def create(body: EncounterCreate, current: Registrar, db: DbSession, settings: AppSettings) -> dict:
    patient = db.get(Patient, body.patient_id)
    if patient is None or patient.clinic_id != current.clinic_id:
        raise _invalid("patient_id", "Choose a patient registered in this Facility.")
    department = db.get(Department, body.department_id)
    if department is None or department.clinic_id != current.clinic_id:
        raise _invalid("department_id", "Choose a department of this Facility.")
    if not department.is_active:
        raise api_error(409, "This department is not active.", "department_inactive")
    clinician_id = _clinician_or_422(db, current.clinic_id, body.assigned_clinician_id)
    version_id = latest_published_versions(db, [department.questionnaire_id]).get(
        department.questionnaire_id
    )
    if version_id is None:
        raise api_error(
            409,
            "This department has no published questionnaire yet. Ask the Facility Admin.",
            "no_published_questionnaire",
        )

    encounter, session = create_encounter(
        db,
        settings=settings,
        patient=patient,
        department=department,
        questionnaire_version_id=version_id,
        visit_date=local_today(current.clinic.timezone),
        actor_user_id=current.id,
        assigned_clinician_id=clinician_id,
        token_number=body.token_number,
    )
    audit.record(
        db,
        action="encounter.create",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="encounter",
        target_id=encounter.id,
        details={
            "department_id": str(department.id),
            "manual_token": body.token_number is not None,
            "intake_session_id": str(session.id),
        },
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise token_in_use() from None
    return encounter_detail(db, encounter)


@router.get("", response_model=Page[QueueItem])
def queue(
    current: Viewer,
    db: DbSession,
    visit_date: date | None = None,
    department_id: uuid.UUID | None = None,
    status: Annotated[str | None, Query(max_length=400)] = None,
    assigned_clinician_id: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict:
    filters = [
        Encounter.clinic_id == current.clinic_id,
        Encounter.visit_date == (visit_date or local_today(current.clinic.timezone)),
    ]
    if department_id is not None:
        filters.append(Encounter.department_id == department_id)
    if assigned_clinician_id is not None:
        filters.append(Encounter.assigned_clinician_id == assigned_clinician_id)
    if status:
        statuses = [s.strip() for s in status.split(",") if s.strip()]
        unknown = [s for s in statuses if s not in ENCOUNTER_STATUSES]
        if unknown or not statuses:
            raise api_error(
                422,
                "Unknown visit status.",
                details=[{"field": "query.status", "message": "Unknown visit status."}],
            )
        filters.append(Encounter.status.in_(statuses))

    total = db.scalar(select(func.count()).select_from(Encounter).where(*filters))
    encounters = list(
        db.scalars(
            select(Encounter)
            .where(*filters)
            .order_by(Encounter.token_number, Encounter.created_at)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return {
        "items": queue_items(db, encounters),
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/{encounter_id}", response_model=EncounterDetail)
def detail(encounter_id: uuid.UUID, current: Viewer, db: DbSession) -> dict:
    encounter = db.get(Encounter, encounter_id)
    if encounter is None or encounter.clinic_id != current.clinic_id:
        raise not_found()
    audit.record(
        db,
        action="encounter.view",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="encounter",
        target_id=encounter.id,
    )
    db.commit()
    return encounter_detail(db, encounter)


@router.post("/{encounter_id}/status", response_model=EncounterDetail)
def set_status(encounter_id: uuid.UUID, body: StatusChange, current: Viewer, db: DbSession) -> dict:
    if body.to_status == CANCELLED and (not body.reason or len(body.reason) < 3):
        raise _invalid("reason", "Give a reason (at least 3 characters) to cancel a visit.")
    encounter = _locked(db, encounter_id, current.clinic_id)
    if body.row_version != encounter.row_version:
        raise api_error(
            409,
            "This visit was changed by someone else. Please reload and try again.",
            "stale",
        )
    from_status = encounter.status
    change_status(
        db,
        encounter,
        body.to_status,
        actor_type="staff",
        actor_user_id=current.id,
        reason=body.reason,
    )
    if body.to_status in (CANCELLED, MANUAL_INTAKE):
        # No device should keep answering for a cancelled or paper-intake visit.
        cancel_live_sessions(db, encounter.id)
    audit.record(
        db,
        action="encounter.status",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="encounter",
        target_id=encounter.id,
        details={
            "from_status": from_status,
            "to_status": body.to_status,
            "reason_given": body.reason is not None,
        },
    )
    db.commit()
    return encounter_detail(db, encounter)


@router.post("/{encounter_id}/intake-code", response_model=EncounterDetail)
def reissue_code(
    encounter_id: uuid.UUID, current: Registrar, db: DbSession, settings: AppSettings
) -> dict:
    encounter = _locked(db, encounter_id, current.clinic_id)
    if encounter.status not in REISSUE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail="A new code can only be issued before the patient has submitted the form.",
        )
    if encounter.status == INTAKE_IN_PROGRESS:
        change_status(
            db,
            encounter,
            WAITING_FOR_INTAKE,
            actor_type="staff",
            actor_user_id=current.id,
            reason="New intake code issued",
        )
    session = issue_intake_code(db, encounter, settings)
    audit.record(
        db,
        action="intake.code_issued",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="encounter",
        target_id=encounter.id,
        details={"intake_session_id": str(session.id)},
    )
    db.commit()
    return encounter_detail(db, encounter)


@router.patch("/{encounter_id}", response_model=EncounterDetail)
def assign(encounter_id: uuid.UUID, body: EncounterAssign, current: Viewer, db: DbSession) -> dict:
    encounter = _locked(db, encounter_id, current.clinic_id)
    clinician_id = _clinician_or_422(db, current.clinic_id, body.assigned_clinician_id)
    if clinician_id != encounter.assigned_clinician_id:
        encounter.assigned_clinician_id = clinician_id
        encounter.row_version = (encounter.row_version or 0) + 1
        audit.record(
            db,
            action="encounter.assign",
            clinic_id=current.clinic_id,
            actor_user_id=current.id,
            target_type="encounter",
            target_id=encounter.id,
            details={"assigned_clinician_id": str(clinician_id) if clinician_id else None},
        )
    db.commit()
    return encounter_detail(db, encounter)
