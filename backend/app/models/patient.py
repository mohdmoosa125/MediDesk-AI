"""Patients and encounters (one OPD visit each)."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.constants import ACTOR_TYPES, ENCOUNTER_STATUSES, check_in


class Patient(TimestampMixin, Base):
    __tablename__ = "patients"
    __table_args__ = (
        UniqueConstraint("clinic_id", "patient_number"),
        UniqueConstraint("clinic_id", "uhid"),
        CheckConstraint("birth_year BETWEEN 1900 AND 2100", name="birth_year_range"),
        CheckConstraint(check_in("sex", ("female", "male", "other", "undisclosed")), name="sex"),
        Index("ix_patients_clinic_name", "clinic_id", "normalized_name"),
        Index("ix_patients_clinic_mobile", "clinic_id", "mobile"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    patient_number: Mapped[str] = mapped_column(String(20))  # e.g. "P000123"
    full_name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200))  # lower-case, single spaces
    birth_year: Mapped[int] = mapped_column(Integer)
    sex: Mapped[str] = mapped_column(String(12))
    preferred_language: Mapped[str] = mapped_column(String(8), default="hi")
    uhid: Mapped[str | None] = mapped_column(String(40))
    mobile: Mapped[str | None] = mapped_column(String(15))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class Encounter(TimestampMixin, Base):
    __tablename__ = "encounters"
    __table_args__ = (
        CheckConstraint(check_in("status", ENCOUNTER_STATUSES), name="status"),
        UniqueConstraint("department_id", "visit_date", "token_number"),
        Index("ix_encounters_queue", "clinic_id", "visit_date", "department_id", "status"),
        Index("ix_encounters_clinic_status", "clinic_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id"), index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"))
    visit_date: Mapped[date] = mapped_column(Date)  # Facility-local date
    token_number: Mapped[str] = mapped_column(String(20))  # e.g. "GM-014"
    status: Mapped[str] = mapped_column(String(32))
    questionnaire_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("questionnaire_versions.id")
    )
    assigned_clinician_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    # Optimistic concurrency for status changes and edits.
    row_version: Mapped[int] = mapped_column(Integer, default=1)


class EncounterStatusEvent(Base):
    """Every Encounter Status change, with actor and time (append-only)."""

    __tablename__ = "encounter_status_events"
    __table_args__ = (CheckConstraint(check_in("actor_type", ACTOR_TYPES), name="actor_type"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str] = mapped_column(String(32))
    actor_type: Mapped[str] = mapped_column(String(12))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
