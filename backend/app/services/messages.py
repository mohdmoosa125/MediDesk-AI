"""Care-team messages on an Encounter.

``post_system_message`` is the shared entry point other features use to note events in the
visit's thread (e.g. "Report approved by Dr. X"). Keep its signature stable.
System messages never contain patient answers; they describe what happened, not what was said.

Messages are immutable (no edit/delete). Read position is one row per user per Encounter
(``EncounterMessageRead.last_read_at``); everything created after it by someone else (system
messages included) is unread. Lists and counts cover visits of the last ``WINDOW_DAYS``
Facility-local days.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session

from app.models import Department, Encounter, EncounterMessage, EncounterMessageRead, Patient, User
from app.services.clock import as_utc, local_today

# The visit list and unread badge cover today and the 6 days before (7 Facility-local days).
WINDOW_DAYS = 7
MAX_MESSAGES = 200
MAX_THREADS = 200
PREVIEW_LENGTH = 80


def post_system_message(db: Session, encounter: Encounter, text: str) -> EncounterMessage:
    """Add a system message to the visit thread (committed with the caller's transaction)."""
    message = EncounterMessage(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        author_user_id=None,
        kind="system",
        body=text.strip()[:2000],
        urgent=False,
    )
    db.add(message)
    return message


def post_message(
    db: Session, encounter: Encounter, author: User, body: str, urgent: bool
) -> EncounterMessage:
    """Add a staff message (caller audits and commits). ``body`` is already trimmed."""
    message = EncounterMessage(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        author_user_id=author.id,
        kind="message",
        body=body,
        urgent=urgent,
    )
    db.add(message)
    db.flush()
    db.refresh(message)  # created_at comes from the database
    return message


def window_start(timezone: str) -> date:
    """First visit date included in the unread badge and thread list."""
    return local_today(timezone) - timedelta(days=WINDOW_DAYS - 1)


def _author(user: User | None) -> dict | None:
    if user is None:
        return None
    return {"id": user.id, "full_name": user.full_name, "roles": list(user.roles or [])}


def message_view(message: EncounterMessage, author: User | None) -> dict:
    return {
        "id": message.id,
        "encounter_id": message.encounter_id,
        "kind": message.kind,
        "body": message.body,
        "urgent": message.urgent,
        "author": _author(author),
        "created_at": message.created_at,
    }


def last_read_at(db: Session, encounter_id: uuid.UUID, user_id: uuid.UUID) -> datetime | None:
    return db.scalar(
        select(EncounterMessageRead.last_read_at).where(
            EncounterMessageRead.encounter_id == encounter_id,
            EncounterMessageRead.user_id == user_id,
        )
    )


def list_messages(
    db: Session, encounter: Encounter, user_id: uuid.UUID, after: datetime | None
) -> dict:
    """Oldest first, at most 200. With ``after``: the first 200 created after it (poll
    forward); without: the newest 200 (so a long thread still shows its latest messages)."""
    query = select(EncounterMessage, User).outerjoin(
        User, User.id == EncounterMessage.author_user_id
    )
    query = query.where(EncounterMessage.encounter_id == encounter.id)
    if after is not None:
        query = query.where(EncounterMessage.created_at > as_utc(after))
        rows = db.execute(
            query.order_by(EncounterMessage.created_at, EncounterMessage.id).limit(MAX_MESSAGES)
        ).all()
    else:
        rows = db.execute(
            query.order_by(EncounterMessage.created_at.desc(), EncounterMessage.id.desc()).limit(
                MAX_MESSAGES
            )
        ).all()
        rows.reverse()
    return {
        "items": [message_view(message, author) for message, author in rows],
        "last_read_at": last_read_at(db, encounter.id, user_id),
    }


def mark_read(db: Session, encounter: Encounter, user_id: uuid.UUID) -> datetime:
    """Mark everything in the thread up to now as read (caller commits). The read mark never
    moves backwards. Uses the database clock, the same clock that stamps ``created_at``."""
    now = db.scalar(select(func.clock_timestamp()))
    statement = insert(EncounterMessageRead).values(
        user_id=user_id, encounter_id=encounter.id, last_read_at=now
    )
    statement = statement.on_conflict_do_update(
        index_elements=[EncounterMessageRead.user_id, EncounterMessageRead.encounter_id],
        set_={
            "last_read_at": func.greatest(
                EncounterMessageRead.last_read_at, statement.excluded.last_read_at
            )
        },
    ).returning(EncounterMessageRead.last_read_at)
    return db.scalar(statement)


def _unread_condition(user_id: uuid.UUID):
    """Message is by someone else (or the system) and newer than the user's read mark.
    Needs EncounterMessageRead outer-joined for this user and Encounter."""
    return and_(
        or_(
            EncounterMessage.author_user_id.is_(None),
            EncounterMessage.author_user_id != user_id,
        ),
        or_(
            EncounterMessageRead.last_read_at.is_(None),
            EncounterMessage.created_at > EncounterMessageRead.last_read_at,
        ),
    )


def _created_floor(since: date) -> datetime:
    """Earliest possible ``created_at`` for messages of visits dated ``since`` or later.

    A message is posted on or after its visit's local date (``visit_date`` is the Facility's
    local date at check-in), so UTC midnight one day earlier is a safe lower bound for every
    timezone. Redundant for correctness; it lets PostgreSQL use
    ``ix_encounter_messages_clinic_created`` instead of scanning every message ever posted
    (docs/performance.md I-3)."""
    return datetime.combine(since - timedelta(days=1), datetime.min.time(), tzinfo=UTC)


def _read_join(user_id: uuid.UUID):
    return and_(
        EncounterMessageRead.encounter_id == EncounterMessage.encounter_id,
        EncounterMessageRead.user_id == user_id,
    )


def unread_total(db: Session, clinic_id: uuid.UUID, user_id: uuid.UUID, since: date) -> int:
    return (
        db.scalar(
            select(func.count(EncounterMessage.id))
            .join(Encounter, Encounter.id == EncounterMessage.encounter_id)
            .outerjoin(EncounterMessageRead, _read_join(user_id))
            .where(
                EncounterMessage.clinic_id == clinic_id,
                EncounterMessage.created_at >= _created_floor(since),
                Encounter.clinic_id == clinic_id,
                Encounter.visit_date >= since,
                _unread_condition(user_id),
            )
        )
        or 0
    )


def preview(body: str) -> str:
    text = " ".join(body.split())
    if len(text) <= PREVIEW_LENGTH:
        return text
    return text[: PREVIEW_LENGTH - 1].rstrip() + "…"


def threads(db: Session, clinic_id: uuid.UUID, user_id: uuid.UUID, since: date) -> list[dict]:
    """Visits of the window that have messages, newest message first (fixed number of
    queries regardless of how many threads)."""
    stats = (
        select(
            EncounterMessage.encounter_id.label("encounter_id"),
            func.max(EncounterMessage.created_at).label("last_at"),
            func.count(EncounterMessage.id).filter(_unread_condition(user_id)).label("unread"),
        )
        .join(Encounter, Encounter.id == EncounterMessage.encounter_id)
        .outerjoin(EncounterMessageRead, _read_join(user_id))
        .where(
            EncounterMessage.clinic_id == clinic_id,
            EncounterMessage.created_at >= _created_floor(since),
            Encounter.clinic_id == clinic_id,
            Encounter.visit_date >= since,
        )
        .group_by(EncounterMessage.encounter_id)
        .order_by(func.max(EncounterMessage.created_at).desc())
        .limit(MAX_THREADS)
    )
    stat_rows = db.execute(stats).all()
    if not stat_rows:
        return []
    encounter_ids = [row.encounter_id for row in stat_rows]

    latest = db.execute(
        select(EncounterMessage, User.full_name)
        .outerjoin(User, User.id == EncounterMessage.author_user_id)
        .where(EncounterMessage.encounter_id.in_(encounter_ids))
        .ext(distinct_on(EncounterMessage.encounter_id))
        .order_by(
            EncounterMessage.encounter_id,
            EncounterMessage.created_at.desc(),
            EncounterMessage.id.desc(),
        )
    ).all()
    last_by_encounter = {message.encounter_id: (message, name) for message, name in latest}

    visits = {
        encounter.id: (encounter, patient_name, department_code)
        for encounter, patient_name, department_code in db.execute(
            select(Encounter, Patient.full_name, Department.code)
            .join(Patient, Patient.id == Encounter.patient_id)
            .join(Department, Department.id == Encounter.department_id)
            .where(Encounter.id.in_(encounter_ids), Encounter.clinic_id == clinic_id)
        ).all()
    }

    items = []
    for row in stat_rows:
        visit = visits.get(row.encounter_id)
        last = last_by_encounter.get(row.encounter_id)
        if visit is None or last is None:
            continue
        encounter, patient_name, department_code = visit
        message, author_name = last
        items.append(
            {
                "encounter_id": encounter.id,
                "token_number": encounter.token_number,
                "patient_name": patient_name,
                "department_code": department_code,
                "status": encounter.status,
                "visit_date": encounter.visit_date,
                "unread": row.unread,
                "last_message": {
                    "preview": preview(message.body),
                    "author_name": author_name if message.author_user_id else None,
                    "kind": message.kind,
                    "urgent": message.urgent,
                    "created_at": message.created_at,
                },
            }
        )
    return items
