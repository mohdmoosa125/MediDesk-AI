"""Audit Event search and export (Facility Admin; Technical Admin sees auth./system. only)."""

import csv
import io
import json
import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import Select, func, or_, select

from app.api.deps import CurrentUser, DbSession, require_roles
from app.models import AuditEvent, User
from app.models.constants import FACILITY_ADMIN, TECHNICAL_ADMIN
from app.services import audit
from app.services.clock import as_utc, local_today

router = APIRouter(tags=["audit_events"])

Auditor = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN, TECHNICAL_ADMIN))]
EXPORT_LIMIT = 10000
TECHNICAL_PREFIXES = ("auth.", "system.")


def _filtered(
    current: CurrentUser,
    date_from: date | None,
    date_to: date | None,
    actor_user_id: uuid.UUID | None,
    action: str | None,
    target_type: str | None,
) -> Select:
    query = select(AuditEvent, User.full_name).outerjoin(User, User.id == AuditEvent.actor_user_id)
    query = query.where(AuditEvent.clinic_id == current.clinic_id)
    if not current.has_role(FACILITY_ADMIN):
        # Technical Admin: sign-in and system events only.
        query = query.where(
            or_(*(AuditEvent.action.startswith(p, autoescape=True) for p in TECHNICAL_PREFIXES))
        )
    tz = ZoneInfo(current.clinic.timezone or "Asia/Kolkata")
    if date_from is not None:
        query = query.where(AuditEvent.created_at >= datetime.combine(date_from, time.min, tz))
    if date_to is not None:
        end = datetime.combine(date_to + timedelta(days=1), time.min, tz)
        query = query.where(AuditEvent.created_at < end)
    if actor_user_id is not None:
        query = query.where(AuditEvent.actor_user_id == actor_user_id)
    if action:
        action = action.strip()
        if action.endswith("*") or action.endswith("."):
            query = query.where(AuditEvent.action.startswith(action.rstrip("*"), autoescape=True))
        else:
            query = query.where(AuditEvent.action == action)
    if target_type:
        query = query.where(AuditEvent.target_type == target_type.strip())
    return query


def _item(event: AuditEvent, actor_name: str | None) -> dict:
    return {
        "id": str(event.id),
        "created_at": as_utc(event.created_at).isoformat(),
        "actor_type": event.actor_type,
        "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
        "actor_name": actor_name,
        "action": event.action,
        "target_type": event.target_type,
        "target_id": event.target_id,
        "details": event.details or {},
    }


class _Filters:
    def __init__(
        self,
        date_from: date | None = None,
        date_to: date | None = None,
        actor_user_id: uuid.UUID | None = None,
        action: Annotated[str | None, Query(max_length=64)] = None,
        target_type: Annotated[str | None, Query(max_length=40)] = None,
    ):
        self.date_from = date_from
        self.date_to = date_to
        self.actor_user_id = actor_user_id
        self.action = action
        self.target_type = target_type

    def query(self, current: CurrentUser) -> Select:
        return _filtered(
            current,
            self.date_from,
            self.date_to,
            self.actor_user_id,
            self.action,
            self.target_type,
        )

    def names(self) -> list[str]:
        return [k for k, v in vars(self).items() if v is not None]


Filters = Annotated[_Filters, Depends()]


@router.get("/audit-events")
def list_audit_events(
    current: Auditor,
    db: DbSession,
    filters: Filters,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict:
    query = filters.query(current)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(
        query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [_item(event, name) for event, name in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def _cell(value) -> str:
    """CSV cell safe from spreadsheet formula injection."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


@router.get("/audit-events/export")
def export_audit_events(current: Auditor, db: DbSession, filters: Filters) -> Response:
    rows = db.execute(
        filters.query(current)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(EXPORT_LIMIT)
    ).all()
    out = io.StringIO()
    writer = csv.writer(out)
    columns = [
        "id",
        "created_at",
        "actor_type",
        "actor_user_id",
        "actor_name",
        "action",
        "target_type",
        "target_id",
        "details",
    ]
    writer.writerow(columns)
    for event, name in rows:
        item = _item(event, name)
        item["details"] = json.dumps(item["details"], ensure_ascii=False, sort_keys=True)
        writer.writerow([_cell(item[c]) for c in columns])
    audit.record(
        db,
        action="audit.export",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="audit_events",
        details={"row_count": len(rows), "filters": filters.names()},
    )
    db.commit()
    filename = f"audit-events-{local_today(current.clinic.timezone or 'Asia/Kolkata')}.csv"
    return Response(
        content=out.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
