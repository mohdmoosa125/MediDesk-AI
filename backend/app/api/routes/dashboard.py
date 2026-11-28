"""Today's counts."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession, require_roles
from app.models import Encounter, SafetyAlert
from app.models.constants import (
    ALERT_RESOLVED,
    CLINICIAN,
    ENCOUNTER_STATUSES,
    FACILITY_ADMIN,
    REGISTRATION_STAFF,
)
from app.schemas.ops import DashboardToday
from app.services.clock import local_today
from app.services.presence import responders_online

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

Viewer = Annotated[
    CurrentUser, Depends(require_roles(FACILITY_ADMIN, REGISTRATION_STAFF, CLINICIAN))
]


@router.get("/today", response_model=DashboardToday)
def today(current: Viewer, db: DbSession, department_id: uuid.UUID | None = None) -> dict:
    timezone = current.clinic.timezone
    visit_date = local_today(timezone)
    filters = [Encounter.clinic_id == current.clinic_id, Encounter.visit_date == visit_date]
    if department_id is not None:
        filters.append(Encounter.department_id == department_id)
    by_status = dict(
        db.execute(
            select(Encounter.status, func.count()).where(*filters).group_by(Encounter.status)
        ).all()
    )
    counts = {status: by_status.get(status, 0) for status in ENCOUNTER_STATUSES}
    counts["encounters"] = sum(by_status.values())

    # Unresolved alerts need attention whichever day the visit started.
    alerts = (
        select(func.count())
        .select_from(SafetyAlert)
        .join(Encounter, Encounter.id == SafetyAlert.encounter_id)
        .where(SafetyAlert.clinic_id == current.clinic_id, SafetyAlert.status != ALERT_RESOLVED)
    )
    if department_id is not None:
        alerts = alerts.where(Encounter.department_id == department_id)
    counts["open_alerts"] = db.scalar(alerts)

    return {
        "date": visit_date,
        "timezone": timezone,
        "counts": counts,
        "responders_online": responders_online(db, current.clinic_id),
    }
