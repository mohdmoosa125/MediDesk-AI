"""Care-team messages about one Encounter (visit). Staff only; patients never see them.

Messages are part of the visit record: they are never edited or deleted. A correction is a
new message. Read position is tracked per user per Encounter.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.constants import MESSAGE_KINDS, check_in


class EncounterMessage(Base):
    __tablename__ = "encounter_messages"
    __table_args__ = (
        CheckConstraint(check_in("kind", MESSAGE_KINDS), name="kind"),
        Index("ix_encounter_messages_encounter_created", "encounter_id", "created_at"),
        Index("ix_encounter_messages_clinic_created", "clinic_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"))
    # Null for system messages (e.g. "Report approved by Dr. X").
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(12), default="message")
    body: Mapped[str] = mapped_column(Text)
    # Marked urgent by the author; shown highlighted. Not a Safety Alert.
    urgent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EncounterMessageRead(Base):
    __tablename__ = "encounter_message_reads"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"), primary_key=True)
    last_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
