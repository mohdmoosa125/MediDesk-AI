"""Encounter Status transitions (the only place they are allowed or refused)."""

import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Encounter, EncounterStatusEvent
from app.models.constants import (
    AWAITING_REVIEW,
    CANCELLED,
    INTAKE_IN_PROGRESS,
    INTAKE_SUBMITTED,
    MANUAL_INTAKE,
    NEEDS_STAFF_ASSISTANCE,
    REVIEW_IN_PROGRESS,
    REVIEWED,
    WAITING_FOR_INTAKE,
)

ALLOWED: dict[str | None, set[str]] = {
    None: {WAITING_FOR_INTAKE},
    WAITING_FOR_INTAKE: {INTAKE_IN_PROGRESS, NEEDS_STAFF_ASSISTANCE, MANUAL_INTAKE, CANCELLED},
    INTAKE_IN_PROGRESS: {
        INTAKE_SUBMITTED,
        NEEDS_STAFF_ASSISTANCE,
        MANUAL_INTAKE,
        WAITING_FOR_INTAKE,  # session expired or reissued
        CANCELLED,
    },
    NEEDS_STAFF_ASSISTANCE: {INTAKE_IN_PROGRESS, MANUAL_INTAKE, WAITING_FOR_INTAKE, CANCELLED},
    MANUAL_INTAKE: {WAITING_FOR_INTAKE, CANCELLED},
    INTAKE_SUBMITTED: {AWAITING_REVIEW, CANCELLED},
    AWAITING_REVIEW: {REVIEW_IN_PROGRESS, NEEDS_STAFF_ASSISTANCE, CANCELLED},
    REVIEW_IN_PROGRESS: {REVIEWED, AWAITING_REVIEW, NEEDS_STAFF_ASSISTANCE, CANCELLED},
    # Re-review after a source answer changed.
    REVIEWED: {AWAITING_REVIEW},
    CANCELLED: set(),
}


def can_transition(from_status: str | None, to_status: str) -> bool:
    return to_status in ALLOWED.get(from_status, set())


def change_status(
    db: Session,
    encounter: Encounter,
    to_status: str,
    *,
    actor_type: str,
    actor_user_id: uuid.UUID | None = None,
    reason: str | None = None,
) -> EncounterStatusEvent:
    """Apply a transition or raise 409. Caller commits."""
    if encounter.status == to_status:
        raise HTTPException(status_code=409, detail="The visit already has this status.")
    if not can_transition(encounter.status, to_status):
        raise HTTPException(
            status_code=409,
            detail=f"A visit cannot move from '{encounter.status}' to '{to_status}'.",
        )
    event = EncounterStatusEvent(
        id=uuid.uuid4(),
        encounter_id=encounter.id,
        from_status=encounter.status,
        to_status=to_status,
        actor_type=actor_type,
        actor_user_id=actor_user_id,
        reason=reason,
    )
    encounter.status = to_status
    encounter.row_version = (encounter.row_version or 0) + 1
    db.add(event)
    return event
