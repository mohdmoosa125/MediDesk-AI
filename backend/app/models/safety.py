"""Safety Rules, Safety Alerts and the append-only Audit Log."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.constants import (
    ACTOR_TYPES,
    ALERT_KINDS,
    ALERT_STATUSES,
    RULE_STATUSES,
    check_in,
)


class SafetyRule(TimestampMixin, Base):
    """Deterministic rule on saved answers. Never produced or evaluated by the AI.

    condition: {"question_id": "q_urgent", "op": "includes"|"equals"|"is_yes", "value": ...}
    patient_instruction / staff_instruction: {"en": "...", "hi": "..."}
    """

    __tablename__ = "safety_rules"
    __table_args__ = (CheckConstraint(check_in("status", RULE_STATUSES), name="status"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    rule_key: Mapped[str] = mapped_column(String(64))  # stable across versions
    version_no: Mapped[int] = mapped_column(Integer, default=1)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16))
    condition: Mapped[dict] = mapped_column(JSONB)
    patient_instruction: Mapped[dict] = mapped_column(JSONB)
    staff_instruction: Mapped[dict] = mapped_column(JSONB)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class SafetyAlert(TimestampMixin, Base):
    __tablename__ = "safety_alerts"
    __table_args__ = (
        CheckConstraint(check_in("status", ALERT_STATUSES), name="status"),
        CheckConstraint(check_in("kind", ALERT_KINDS), name="kind"),
        # The same rule firing again on the same encounter does not open a duplicate alert.
        Index(
            "uq_safety_alerts_open_rule",
            "encounter_id",
            "rule_id",
            unique=True,
            postgresql_where=text("rule_id IS NOT NULL AND status <> 'resolved'"),
        ),
        Index("ix_safety_alerts_open", "clinic_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"))
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    rule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("safety_rules.id"))
    trigger_answer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("intake_answers.id"))
    # Set instead of trigger_answer_id when a free-text rule matched a kiosk follow-up answer.
    trigger_interview_answer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("interview_answers.id")
    )
    reason: Mapped[str | None] = mapped_column(String(500))  # manual alerts
    status: Mapped[str] = mapped_column(String(16))
    escalation_level: Mapped[int] = mapped_column(Integer, default=0)
    last_escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raised_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    acknowledged_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attended_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    attended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    action_note: Mapped[str | None] = mapped_column(String(1000))


class AuditEvent(Base):
    """Append-only. A database trigger refuses UPDATE and DELETE (migration 0002).

    metadata never holds passwords, tokens, keys, answers or report text.
    """

    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint(check_in("actor_type", ACTOR_TYPES), name="actor_type"),
        Index("ix_audit_events_clinic_time", "clinic_id", "created_at"),
        # Sign-in lockout and unlock lookups (action + recent time window).
        Index("ix_audit_events_action_time", "action", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clinics.id"))
    actor_type: Mapped[str] = mapped_column(String(12))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(64))  # e.g. "auth.sign_in", "report.approve"
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
