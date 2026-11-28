"""Facility test catalogue (tests the AI may suggest; spec-kiosk-ai-interview story 3).

Same pattern as Safety Rules: entries are created as placeholders, approved by a Clinician
Approver who did not create them, and retired instead of deleted.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession, not_found, require_roles
from app.core.errors import api_error
from app.models import TestCatalogueEntry, User
from app.models.constants import (
    CATALOGUE_APPROVED,
    CATALOGUE_PLACEHOLDER,
    CATALOGUE_RETIRED,
    CATALOGUE_STATUSES,
    CLINICIAN,
    CLINICIAN_APPROVER,
    FACILITY_ADMIN,
)
from app.services import audit
from app.services import test_catalogue as catalogue
from app.services.clock import utcnow

router = APIRouter(tags=["test-catalogue"])

Editor = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN, CLINICIAN))]
Approver = Annotated[CurrentUser, Depends(require_roles(CLINICIAN, permission=CLINICIAN_APPROVER))]

PLACEHOLDER_LABEL = "Placeholder — not clinically validated"
SAMPLE_LABEL = "Sample — not clinically validated"


class CatalogueEntryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Lengths are checked by the service so the messages are plain language.
    code: str = Field(max_length=200)
    name_en: str = Field(max_length=500)
    name_hi: str | None = Field(default=None, max_length=500)


def _iso(value):
    return value.isoformat() if value else None


def _names(db, ids) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())


def _label(entry: TestCatalogueEntry) -> str | None:
    if entry.is_sample:
        return SAMPLE_LABEL
    if entry.status == CATALOGUE_PLACEHOLDER:
        return PLACEHOLDER_LABEL
    return None


def _out(entry: TestCatalogueEntry, names: dict) -> dict:
    return {
        "id": str(entry.id),
        "code": entry.code,
        "name_en": entry.name_en,
        "name_hi": entry.name_hi,
        "status": entry.status,
        "is_placeholder": entry.status == CATALOGUE_PLACEHOLDER,
        "is_sample": entry.is_sample,
        "label": _label(entry),
        "created_by_id": str(entry.created_by_id) if entry.created_by_id else None,
        "created_by_name": names.get(entry.created_by_id),
        "approved_by_name": names.get(entry.approved_by_id),
        "approved_at": _iso(entry.approved_at),
        "retired_at": _iso(entry.retired_at),
        "created_at": _iso(entry.created_at),
    }


def _owned(db, entry_id: uuid.UUID, clinic_id: uuid.UUID, lock: bool = False):
    query = select(TestCatalogueEntry).where(TestCatalogueEntry.id == entry_id)
    if lock:
        query = query.with_for_update()
    entry = db.scalar(query)
    if entry is None or entry.clinic_id != clinic_id:
        raise not_found()
    return entry


def _audit(db, current: CurrentUser, action: str, entry: TestCatalogueEntry) -> None:
    audit.record(
        db,
        action=action,
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="test_catalogue_entry",
        target_id=entry.id,
        details={"entry_id": str(entry.id), "code": entry.code},
    )


@router.get("/test-catalogue")
def list_entries(current: Editor, db: DbSession, status: str | None = None) -> dict:
    query = select(TestCatalogueEntry).where(TestCatalogueEntry.clinic_id == current.clinic_id)
    if status is not None:
        if status not in CATALOGUE_STATUSES:
            raise api_error(
                422, "Status must be placeholder, approved or retired.", "invalid_status_filter"
            )
        query = query.where(TestCatalogueEntry.status == status)
    order = case(
        (TestCatalogueEntry.status == CATALOGUE_PLACEHOLDER, 0),
        (TestCatalogueEntry.status == CATALOGUE_APPROVED, 1),
        else_=2,
    )
    entries = db.scalars(
        query.order_by(order, TestCatalogueEntry.name_en, TestCatalogueEntry.created_at)
    ).all()
    names = _names(db, [i for e in entries for i in (e.created_by_id, e.approved_by_id)])
    return {"items": [_out(e, names) for e in entries], "total": len(entries)}


@router.get("/test-catalogue/{entry_id}")
def get_entry(entry_id: uuid.UUID, current: Editor, db: DbSession) -> dict:
    entry = _owned(db, entry_id, current.clinic_id)
    return _out(entry, _names(db, [entry.created_by_id, entry.approved_by_id]))


@router.post("/test-catalogue", status_code=201)
def create_entry(body: CatalogueEntryCreate, current: Editor, db: DbSession) -> dict:
    code = body.code
    name_en = catalogue.clean_name(body.name_en)
    name_hi = catalogue.clean_name(body.name_hi)
    problems = catalogue.entry_problems(code, name_en, name_hi)
    if problems:
        raise api_error(
            422,
            problems[0] if len(problems) == 1 else "The test entry has problems.",
            "invalid_entry",
            [{"message": p} for p in problems],
        )
    duplicate = api_error(
        409,
        "A test with this code already exists. Retire it first to replace it.",
        "duplicate_code",
    )
    if catalogue.active_code_exists(db, current.clinic_id, code):
        raise duplicate
    entry = TestCatalogueEntry(
        id=uuid.uuid4(),
        clinic_id=current.clinic_id,
        code=code,
        name_en=name_en,
        name_hi=name_hi,
        status=CATALOGUE_PLACEHOLDER,
        is_sample=False,
        created_by_id=current.id,
    )
    db.add(entry)
    try:
        db.flush()
    except IntegrityError as exc:
        # Only the active-code index means "the same code added at the same moment elsewhere".
        if "uq_test_catalogue_active_code" not in str(exc.orig):
            raise
        db.rollback()
        raise duplicate from None
    _audit(db, current, "test_catalogue.create", entry)
    db.commit()
    db.refresh(entry)
    return _out(entry, {current.id: current.user.full_name})


@router.post("/test-catalogue/{entry_id}/approve")
def approve_entry(entry_id: uuid.UUID, current: Approver, db: DbSession) -> dict:
    entry = _owned(db, entry_id, current.clinic_id, lock=True)
    if entry.status != CATALOGUE_PLACEHOLDER:
        raise api_error(
            409, "Only an entry waiting for approval can be approved.", "invalid_status"
        )
    # Four-eyes: another Clinician Approver checks what someone else added. With an unknown
    # creator independence cannot be shown, so approval is refused.
    if entry.created_by_id is None:
        raise api_error(
            409,
            "Who added this test is not recorded. Retire it and add it again to approve it.",
            "same_person_not_allowed",
        )
    if entry.created_by_id == current.id:
        raise api_error(
            409,
            "You added this test. Another Clinician Approver must approve it.",
            "same_person_not_allowed",
        )
    entry.status = CATALOGUE_APPROVED
    entry.approved_by_id = current.id
    entry.approved_at = utcnow()
    _audit(db, current, "test_catalogue.approve", entry)
    db.commit()
    return _out(entry, _names(db, [entry.created_by_id, entry.approved_by_id]))


@router.post("/test-catalogue/{entry_id}/retire")
def retire_entry(entry_id: uuid.UUID, current: Editor, db: DbSession) -> dict:
    entry = _owned(db, entry_id, current.clinic_id, lock=True)
    if entry.status == CATALOGUE_RETIRED:
        raise api_error(409, "This test is already retired.", "invalid_status")
    entry.status = CATALOGUE_RETIRED
    entry.retired_at = utcnow()
    _audit(db, current, "test_catalogue.retire", entry)
    db.commit()
    return _out(entry, _names(db, [entry.created_by_id, entry.approved_by_id]))
