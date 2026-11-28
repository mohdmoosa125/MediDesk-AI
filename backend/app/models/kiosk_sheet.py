"""Kiosk interview outputs: the Facility test catalogue (tests the AI may suggest) and the
record of every printed patient sheet (spec-kiosk-ai-interview, stories 3 and 5).

Catalogue entries follow the safety-rule pattern: created as ``placeholder``, approved by a
Clinician Approver who is not the creator, retired instead of deleted. Only approved entries are
offered to the AI. A printed sheet records which report version was printed and its content
fingerprint; the sheet token (kiosk only) is stored as a hash and works once.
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
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.constants import CATALOGUE_STATUSES, SHEET_PRINTERS, check_in


class TestCatalogueEntry(Base):
    __tablename__ = "test_catalogue_entries"
    __test__ = False  # not a pytest test class
    __table_args__ = (
        CheckConstraint(check_in("status", CATALOGUE_STATUSES), name="status"),
        # One active (placeholder or approved) entry per code and Facility.
        Index(
            "uq_test_catalogue_active_code",
            "clinic_id",
            "code",
            unique=True,
            postgresql_where=text("status IN ('placeholder', 'approved')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    name_en: Mapped[str] = mapped_column(String(80))
    name_hi: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(12), default="placeholder")
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PrintedSheet(Base):
    __tablename__ = "printed_sheets"
    __table_args__ = (CheckConstraint(check_in("printed_by_kind", SHEET_PRINTERS), name="kind"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id"), index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encounters.id"), index=True)
    # Null while a kiosk sheet token is issued but not yet used.
    report_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("report_versions.id"))
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    printed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    printed_by_kind: Mapped[str] = mapped_column(String(8), default="kiosk")
    printed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    is_reprint: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    sheet_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    token_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
