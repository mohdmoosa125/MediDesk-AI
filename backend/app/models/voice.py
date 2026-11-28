"""Voice input: speech-to-text transcripts.

A transcript is never saved as an answer by itself: the speaker sees the text, may edit it,
and confirms; only then is an Original Answer (input_mode "voice") or clinician note written.
Audio is deleted after transcription unless the Facility enables retention (then
``audio_path`` points at the stored file and the patient gave voice consent).
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.constants import VOICE_PURPOSES, VOICE_STATUSES, check_in


class VoiceTranscript(Base):
    __tablename__ = "voice_transcripts"
    __table_args__ = (
        CheckConstraint(check_in("purpose", VOICE_PURPOSES), name="purpose"),
        CheckConstraint(check_in("status", VOICE_STATUSES), name="status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"), index=True)
    intake_session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("intake_sessions.id"))
    # Staff member who recorded (staff-assisted entry or clinician dictation); null = patient.
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    purpose: Mapped[str] = mapped_column(String(16))
    question_id: Mapped[str | None] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(8))
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(12))
    transcript: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(String(80))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    audio_bytes: Mapped[int] = mapped_column(Integer, default=0)
    audio_content_type: Mapped[str | None] = mapped_column(String(80))
    audio_sha256: Mapped[str | None] = mapped_column(String(64))
    # Only set when the Facility retains audio; relative to settings.voice_audio_dir.
    audio_path: Mapped[str | None] = mapped_column(String(300))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
