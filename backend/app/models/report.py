"""Intake Drafts, Intake Reports, Report Versions and Clinician Reviews."""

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
    AI_PURPOSES,
    DRAFT_KINDS,
    REPORT_STATUSES,
    REVIEW_DECISIONS,
    check_in,
)


class IntakeDraft(Base):
    """A validated AI Draft or a Basic Draft (no AI). Content shape: see CLAUDE.md."""

    __tablename__ = "intake_drafts"
    __table_args__ = (CheckConstraint(check_in("kind", DRAFT_KINDS), name="kind"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    content: Mapped[dict] = mapped_column(JSONB)
    provider: Mapped[str | None] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(80))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AIRun(Base):
    """One AI attempt (success or failure). Never stores prompts or patient text."""

    __tablename__ = "ai_runs"
    __table_args__ = (CheckConstraint(check_in("purpose", AI_PURPOSES), name="purpose"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(80))
    # ok | timeout | error | invalid_output | disabled
    outcome: Mapped[str] = mapped_column(String(24))
    error_code: Mapped[str | None] = mapped_column(String(80))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    # "draft" (report drafting) or "interview" (kiosk follow-up question).
    purpose: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IntakeReport(TimestampMixin, Base):
    __tablename__ = "intake_reports"
    __table_args__ = (
        UniqueConstraint("encounter_id"),
        CheckConstraint(check_in("status", REPORT_STATUSES), name="status"),
        # Review queue: reports that need re-review (docs/performance.md I-2).
        Index(
            "ix_intake_reports_needs_rereview",
            "encounter_id",
            postgresql_where=text("status = 'needs_rereview'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"))
    status: Mapped[str] = mapped_column(String(16))
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("report_versions.id", use_alter=True, name="fk_intake_reports_current_version")
    )
    approved_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("report_versions.id", use_alter=True, name="fk_intake_reports_approved_version")
    )
    # Set when a Clinician first opens the review; an AI draft never replaces it afterwards.
    opened_by_clinician_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReportVersion(Base):
    """Immutable snapshot. Each statement in `content` records its origin (patient/ai/clinician)."""

    __tablename__ = "report_versions"
    __table_args__ = (UniqueConstraint("report_id", "version_no"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("intake_reports.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict] = mapped_column(JSONB)
    source_draft_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("intake_drafts.id"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClinicalReview(Base):
    __tablename__ = "clinical_reviews"
    __table_args__ = (CheckConstraint(check_in("decision", REVIEW_DECISIONS), name="decision"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("intake_reports.id"), index=True)
    report_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("report_versions.id"))
    clinician_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str | None] = mapped_column(String(1000))
    identity_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    # Tamper evidence: SHA-256 of the canonical JSON of the approved version content.
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    # The approver confirmed they saw the visit's unresolved Safety Alerts.
    alerts_acknowledged: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    # The approver confirmed checking medicines, allergies and the missing / contradictory
    # items against the original answers (required for approval since migration 0004).
    content_checked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # The approver passed two-step verification for this approval.
    mfa_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
