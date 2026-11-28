"""Care-team messages per Encounter (see docs/design/v2-features.md section 3).

Staff only (Facility Admin, Registration Staff, Clinician; not Technical Admin). Visibility
mirrors the encounter detail / OPD queue: Facility-wide; another Facility's visit is 404.
Message bodies are never logged or put in audit details.
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, DbSession, get_owned, require_roles
from app.models import Encounter
from app.models.constants import CLINICIAN, FACILITY_ADMIN, REGISTRATION_STAFF
from app.schemas.messages import (
    MessageCreate,
    MessageList,
    MessageOut,
    ReadMark,
    ThreadList,
    UnreadCount,
)
from app.services import audit
from app.services import messages as message_service

router = APIRouter(tags=["messages"])

Member = Annotated[
    CurrentUser, Depends(require_roles(FACILITY_ADMIN, REGISTRATION_STAFF, CLINICIAN))
]


@router.get("/encounters/{encounter_id}/messages", response_model=MessageList)
def list_messages(
    encounter_id: uuid.UUID, current: Member, db: DbSession, after: datetime | None = None
) -> dict:
    encounter = get_owned(db, Encounter, encounter_id, current.clinic_id)
    return message_service.list_messages(db, encounter, current.id, after)


@router.post("/encounters/{encounter_id}/messages", status_code=201, response_model=MessageOut)
def post_message(
    encounter_id: uuid.UUID, body: MessageCreate, current: Member, db: DbSession
) -> dict:
    encounter = get_owned(db, Encounter, encounter_id, current.clinic_id)
    message = message_service.post_message(db, encounter, current.user, body.body, body.urgent)
    audit.record(
        db,
        action="message.post",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="encounter",
        target_id=encounter.id,
        details={"urgent": body.urgent, "length": len(body.body)},
    )
    db.commit()
    return message_service.message_view(message, current.user)


@router.post("/encounters/{encounter_id}/messages/read", response_model=ReadMark)
def mark_read(encounter_id: uuid.UUID, current: Member, db: DbSession) -> dict:
    encounter = get_owned(db, Encounter, encounter_id, current.clinic_id)
    last_read = message_service.mark_read(db, encounter, current.id)
    db.commit()
    return {"last_read_at": last_read}


@router.get("/messages/unread", response_model=UnreadCount)
def unread(current: Member, db: DbSession) -> dict:
    since = message_service.window_start(current.clinic.timezone)
    return {"total": message_service.unread_total(db, current.clinic_id, current.id, since)}


@router.get("/messages/threads", response_model=ThreadList)
def threads(current: Member, db: DbSession) -> dict:
    since = message_service.window_start(current.clinic.timezone)
    return {"items": message_service.threads(db, current.clinic_id, current.id, since)}
