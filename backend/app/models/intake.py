"""Questionnaires, privacy notices, consent, intake sessions and Original Answers."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.constants import (
    ANSWER_STATES,
    CONSENT_SCOPES,
    INPUT_MODES,
    INTAKE_CHANNELS,
    INTAKE_SESSION_STATUSES,
    INTERVIEW_STATES,
    QUESTIONNAIRE_STATUSES,
    RESPONDENTS,
    check_in,
)


class Questionnaire(TimestampMixin, Base):
    __tablename__ = "questionnaires"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))


class QuestionnaireVersion(TimestampMixin, Base):
    """Immutable once approved. `definition` holds the questions (see CLAUDE.md)."""

    __tablename__ = "questionnaire_versions"
    __table_args__ = (
        UniqueConstraint("questionnaire_id", "version_no"),
        CheckConstraint(check_in("status", QUESTIONNAIRE_STATUSES), name="status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    questionnaire_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questionnaires.id"))
    version_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    definition: Mapped[dict] = mapped_column(JSONB)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PrivacyNotice(TimestampMixin, Base):
    """Versioned privacy notice; `texts` maps language code to text. Immutable once published."""

    __tablename__ = "privacy_notices"
    __table_args__ = (UniqueConstraint("clinic_id", "version_no"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    texts: Mapped[dict] = mapped_column(JSONB)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class IntakeSession(TimestampMixin, Base):
    """One attempt to collect answers for an Encounter through one channel.

    The Intake Code is single-use: the first device that starts it is bound to it
    (device token hash); other devices are refused until staff reissue a code.
    """

    __tablename__ = "intake_sessions"
    __table_args__ = (
        CheckConstraint(check_in("channel", INTAKE_CHANNELS), name="channel"),
        CheckConstraint(check_in("status", INTAKE_SESSION_STATUSES), name="status"),
        CheckConstraint(check_in("respondent", RESPONDENTS), name="respondent"),
        CheckConstraint(
            "interview_state IS NULL OR " + check_in("interview_state", INTERVIEW_STATES),
            name="interview_state",
        ),
        # Only one issued/active session per encounter.
        Index(
            "uq_intake_sessions_one_live",
            "encounter_id",
            unique=True,
            postgresql_where=text("status IN ('issued', 'active')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"), index=True)
    code: Mapped[str] = mapped_column(String(12), unique=True)
    channel: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(12))
    language: Mapped[str | None] = mapped_column(String(8))
    respondent: Mapped[str] = mapped_column(String(12), default="patient")
    device_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    identity_attempts: Mapped[int] = mapped_column(Integer, default=0)
    staff_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    help_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Questions the patient confirmed on the review screen (critical answers).
    confirmed_question_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # Kiosk AI interview: null while follow-ups may continue, "done" or "stopped" after; the
    # number of AI failures in a row (three stop the follow-ups for this session).
    interview_state: Mapped[str | None] = mapped_column(String(12))
    interview_failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    __table_args__ = (
        CheckConstraint("decision IN ('accepted', 'declined', 'withdrawn')", name="decision"),
        CheckConstraint(check_in("scope", CONSENT_SCOPES), name="scope"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"), index=True)
    intake_session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("intake_sessions.id"))
    privacy_notice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("privacy_notices.id"))
    language: Mapped[str] = mapped_column(String(8))
    decision: Mapped[str] = mapped_column(String(12))
    channel: Mapped[str] = mapped_column(String(16))
    respondent: Mapped[str] = mapped_column(String(12), default="patient")
    staff_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    # Voice consent only: the patient was told the recording would be kept (Facility retention
    # was on when they agreed). Audio is retained only for consents with this set.
    retain_audio: Mapped[bool | None] = mapped_column(Boolean)
    # "intake" (privacy notice) or "voice" (separate consent to record the patient's voice).
    scope: Mapped[str] = mapped_column(String(12), default="intake", server_default="intake")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IntakeAnswer(Base):
    """An Original Answer. Never edited: a correction inserts a new row and marks the old
    one superseded; a wrong-patient answer is voided with a reason."""

    __tablename__ = "intake_answers"
    __table_args__ = (
        CheckConstraint(check_in("answer_state", ANSWER_STATES), name="answer_state"),
        CheckConstraint(check_in("input_mode", INPUT_MODES), name="input_mode"),
        Index(
            "uq_intake_answers_current",
            "encounter_id",
            "question_id",
            unique=True,
            postgresql_where=text("superseded_by_id IS NULL AND voided_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"), index=True)
    intake_session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("intake_sessions.id"))
    question_id: Mapped[str] = mapped_column(String(64))
    answer_state: Mapped[str] = mapped_column(String(24))
    # {"text": "..."} | {"choice": "x"} | {"choices": [...]} | {"amount": 3, "unit": "days"} ...
    value: Mapped[dict | None] = mapped_column(JSONB)
    language: Mapped[str] = mapped_column(String(8))
    channel: Mapped[str] = mapped_column(String(16))
    entered_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("intake_answers.id"))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    void_reason: Mapped[str | None] = mapped_column(String(500))
    correction_reason: Mapped[str | None] = mapped_column(String(500))
    # "typed" or "voice"; a voice answer links the transcript the speaker confirmed.
    input_mode: Mapped[str] = mapped_column(String(8), default="typed", server_default="typed")
    voice_transcript_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("voice_transcripts.id")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
