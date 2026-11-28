"""Patient numbering, UHID clash and possible-duplicate checks.

Possible duplicates are only ever shown to staff; records are never merged automatically.
"""

import uuid

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import Counter, Patient

MAX_DUPLICATE_CANDIDATES = 20


def next_counter(db: Session, scope: str) -> int:
    """Next value of a per-scope sequence. The counter row stays locked until the caller's
    transaction ends, so two concurrent requests never receive the same number."""
    db.execute(
        pg_insert(Counter)
        .values(scope=scope, value=0)
        .on_conflict_do_nothing(index_elements=[Counter.scope])
    )
    current = db.execute(
        select(Counter.value).where(Counter.scope == scope).with_for_update()
    ).scalar_one()
    db.execute(update(Counter).where(Counter.scope == scope).values(value=current + 1))
    return current + 1


def next_patient_number(db: Session, clinic_id: uuid.UUID) -> str:
    return f"P{next_counter(db, f'patient_number:{clinic_id}'):06d}"


def uhid_owner(
    db: Session, clinic_id: uuid.UUID, uhid: str, exclude_id: uuid.UUID | None = None
) -> Patient | None:
    """The patient in this Facility already using `uhid` (compared case-insensitively)."""
    query = select(Patient).where(
        Patient.clinic_id == clinic_id, func.upper(Patient.uhid) == uhid.upper()
    )
    if exclude_id is not None:
        query = query.where(Patient.id != exclude_id)
    return db.scalars(query.limit(1)).first()


def duplicate_candidates(
    db: Session,
    clinic_id: uuid.UUID,
    normalized_name: str,
    birth_year: int,
    mobile: str | None,
) -> list[Patient]:
    """Same mobile number, or same normalized name and year of birth."""
    match = (Patient.normalized_name == normalized_name) & (Patient.birth_year == birth_year)
    if mobile:
        match = or_(match, Patient.mobile == mobile)
    return list(
        db.scalars(
            select(Patient)
            .where(Patient.clinic_id == clinic_id, match)
            .order_by(Patient.patient_number)
            .limit(MAX_DUPLICATE_CANDIDATES)
        )
    )
