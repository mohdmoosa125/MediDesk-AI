"""Facility test catalogue: the only tests the AI may suggest (spec-kiosk-ai-interview CAP-6/8).

Entries follow the safety-rule pattern: created as ``placeholder``, approved by a Clinician
Approver who is not the creator (four-eyes), retired instead of deleted. Only approved entries
are offered to the AI (``approved_tests``); placeholder and retired entries never are.
"""

import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import TestCatalogueEntry
from app.models.constants import CATALOGUE_APPROVED, CATALOGUE_PLACEHOLDER

CODE_PATTERN = re.compile(r"[a-z0-9_]{2,40}")
NAME_MIN, NAME_MAX = 2, 80
ACTIVE_STATUSES = (CATALOGUE_PLACEHOLDER, CATALOGUE_APPROVED)
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def clean_name(value: str | None) -> str | None:
    """Trim and collapse runs of spaces; empty becomes None. Other whitespace (tabs, line
    breaks, other control characters) is kept so entry_problems can refuse it."""
    if value is None:
        return None
    cleaned = re.sub(" {2,}", " ", value.strip(" "))
    return cleaned or None


def entry_problems(code: str, name_en: str | None, name_hi: str | None) -> list[str]:
    """Plain-language validation problems for a new entry (empty list = valid)."""
    problems = []
    if not CODE_PATTERN.fullmatch(code or ""):
        problems.append(
            "The code must be 2 to 40 characters: lower-case letters, digits and '_' only."
        )
    if name_en is None or not (NAME_MIN <= len(name_en) <= NAME_MAX):
        problems.append(f"The English name must be {NAME_MIN} to {NAME_MAX} characters.")
    if name_hi is not None and len(name_hi) > NAME_MAX:
        problems.append(f"The Hindi name must be at most {NAME_MAX} characters.")
    if any(_CONTROL.search(n) for n in (name_en, name_hi) if n):
        problems.append("Names must not contain control characters.")
    return problems


def active_code_exists(db: Session, clinic_id: uuid.UUID, code: str) -> bool:
    return (
        db.scalar(
            select(TestCatalogueEntry.id).where(
                TestCatalogueEntry.clinic_id == clinic_id,
                TestCatalogueEntry.code == code,
                TestCatalogueEntry.status.in_(ACTIVE_STATUSES),
            )
        )
        is not None
    )


def approved_tests(db: Session, clinic_id: uuid.UUID) -> list[dict]:
    """Approved entries of one Facility, ordered by name: the list the AI may choose from."""
    rows = db.scalars(
        select(TestCatalogueEntry)
        .where(
            TestCatalogueEntry.clinic_id == clinic_id,
            TestCatalogueEntry.status == CATALOGUE_APPROVED,
        )
        .order_by(TestCatalogueEntry.name_en, TestCatalogueEntry.code)
    ).all()
    return [{"code": r.code, "name_en": r.name_en, "name_hi": r.name_hi} for r in rows]
