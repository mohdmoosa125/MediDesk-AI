"""Clinic: the tenant boundary, called "Facility" in the product (a hospital or clinic).
Every clinical record belongs to exactly one clinic."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class Clinic(TimestampMixin, Base):
    __tablename__ = "clinics"
    __table_args__ = (
        CheckConstraint("interview_followup_cap BETWEEN 1 AND 15", name="interview_followup_cap"),
        CheckConstraint("test_suggestion_cap BETWEEN 0 AND 10", name="test_suggestion_cap"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # IANA time zone used for display; timestamps are stored in UTC.
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    # Comma-separated language codes, e.g. "en,hi".
    supported_languages: Mapped[str] = mapped_column(String(64), nullable=False, default="en,hi")
    address: Mapped[str | None] = mapped_column(String(300))
    contact_line: Mapped[str | None] = mapped_column(String(200))
    report_footer: Mapped[str | None] = mapped_column(String(300))
    kiosk_timeout_seconds: Mapped[int] = mapped_column(Integer, default=90, server_default="90")
    # AI drafting is off until a Facility Admin records the data processing agreement approval.
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    ai_dpa_reference: Mapped[str | None] = mapped_column(String(200))
    ai_dpa_recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Voice answers (microphone). Off until a Facility Admin turns them on.
    voice_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Keep the audio after transcription (needs its own consent line and a retention policy).
    voice_retain_audio: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Approving clinicians and admins must use two-step sign-in (TOTP) when true.
    mfa_required: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Kiosk AI interview: AI-written follow-up questions after the main complaint (kiosk
    # channel only), at most `interview_followup_cap` per intake session.
    kiosk_interview_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    interview_followup_cap: Mapped[int] = mapped_column(Integer, default=8, server_default="8")
    # At most this many AI test suggestions on the printed kiosk sheet (0 = none).
    test_suggestion_cap: Mapped[int] = mapped_column(Integer, default=6, server_default="6")
