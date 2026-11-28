"""Kiosk AI interview: AI-written follow-up questions ("turns") and the patient's answers.

Turns are stored apart from the fixed questionnaire (never as fake question ids). A turn's
question text was checked by the guardrail validator before it was shown. Answers are
append-only like Original Answers: a changed answer is a new row and the old row only gets
``superseded_by_id``. Question and answer text never go to logs or audit details.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.constants import (
    ANSWER_STATES,
    INPUT_MODES,
    TURN_ORIGINS,
    TURN_STATUSES,
    check_in,
)


class InterviewTurn(Base):
    __tablename__ = "interview_turns"
    __table_args__ = (
        UniqueConstraint("intake_session_id", "seq"),
        CheckConstraint(check_in("status", TURN_STATUSES), name="status"),
        CheckConstraint(check_in("origin", TURN_ORIGINS), name="origin"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"), index=True)
    intake_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("intake_sessions.id"), index=True
    )
    seq: Mapped[int] = mapped_column(Integer)
    question_text: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(8))
    # 0 or 2-6 short answer choices (strings); free answers are always allowed.
    choices: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # The same question and choices in the other display language (story 9), validated by the
    # same guardrails: {"language": "en"|"hi", "question": str, "choices": [str]}. Null when the
    # Facility is monolingual or the translation failed validation.
    translation: Mapped[dict | None] = mapped_column(JSONB)
    origin: Mapped[str] = mapped_column(String(16), default="ai")
    status: Mapped[str] = mapped_column(String(12), default="asked")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class InterviewAnswer(Base):
    __tablename__ = "interview_answers"
    __table_args__ = (
        CheckConstraint(check_in("answer_state", ANSWER_STATES), name="answer_state"),
        CheckConstraint(check_in("input_mode", INPUT_MODES), name="input_mode"),
        Index(
            "uq_interview_answers_current",
            "turn_id",
            unique=True,
            postgresql_where=text("superseded_by_id IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    turn_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("interview_turns.id"), index=True)
    answer_state: Mapped[str] = mapped_column(String(24))
    # {"text": "..."} or {"choice": "<one of the turn's choices>"}; null when not answered.
    value: Mapped[dict | None] = mapped_column(JSONB)
    input_mode: Mapped[str] = mapped_column(String(8), default="typed", server_default="typed")
    # Session language when the patient gave this answer (story 9: the patient may switch
    # language mid-chat, so it can differ from the turn's language). Null on older rows.
    language: Mapped[str | None] = mapped_column(String(8))
    voice_transcript_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("voice_transcripts.id")
    )
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("interview_answers.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
