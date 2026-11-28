"""Privacy Notice versions. Published versions are immutable; a change is a new version."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession, Staff, not_found, require_roles
from app.core.errors import api_error
from app.models import Clinic, PrivacyNotice, User
from app.models.constants import FACILITY_ADMIN
from app.schemas.intake import PrivacyNoticeCreate
from app.services import audit
from app.services.clock import utcnow
from app.services.intake_service import clinic_languages, latest_notice

router = APIRouter(tags=["privacy_notices"])

Admin = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN))]

MAX_NOTICE_LENGTH = 20000


def _notice_out(notice: PrivacyNotice, names: dict) -> dict:
    return {
        "id": str(notice.id),
        "version_no": notice.version_no,
        "texts": notice.texts,
        "is_sample": notice.is_sample,
        "published_at": notice.published_at.isoformat() if notice.published_at else None,
        "created_at": notice.created_at.isoformat() if notice.created_at else None,
        "created_by_name": names.get(notice.created_by_id),
    }


def _names(db, ids) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())


@router.get("/privacy-notices")
def list_notices(current: Admin, db: DbSession) -> dict:
    notices = db.scalars(
        select(PrivacyNotice)
        .where(PrivacyNotice.clinic_id == current.clinic_id)
        .order_by(PrivacyNotice.version_no.desc())
    ).all()
    names = _names(db, [n.created_by_id for n in notices])
    return {"items": [_notice_out(n, names) for n in notices]}


@router.get("/privacy-notices/current")
def current_notice(current: Staff, db: DbSession) -> dict:
    notice = latest_notice(db, current.clinic_id)
    if notice is None:
        raise not_found()
    return _notice_out(notice, _names(db, [notice.created_by_id]))


@router.post("/privacy-notices", status_code=201)
def publish_notice(body: PrivacyNoticeCreate, current: Admin, db: DbSession) -> dict:
    if body.legal_review_confirmed is not True:
        raise api_error(
            422,
            "Confirm that the hospital's legal or privacy team reviewed this text.",
            "legal_review_required",
        )
    languages = clinic_languages(current.clinic)
    missing = [lang for lang in languages if not (body.texts.get(lang) or "").strip()]
    if missing:
        raise api_error(
            422,
            f"The notice text is missing in: {', '.join(missing)}.",
            "missing_languages",
            [{"language": lang} for lang in missing],
        )
    unknown = [lang for lang in body.texts if lang not in languages]
    if unknown:
        raise api_error(
            422, f"These languages are not used here: {', '.join(unknown)}.", "unknown_languages"
        )
    if any(len(text) > MAX_NOTICE_LENGTH for text in body.texts.values()):
        raise api_error(422, f"Keep each text under {MAX_NOTICE_LENGTH} characters.")
    # Serialise version numbers per Facility.
    db.scalar(select(Clinic).where(Clinic.id == current.clinic_id).with_for_update())
    latest = db.scalar(
        select(func.max(PrivacyNotice.version_no)).where(
            PrivacyNotice.clinic_id == current.clinic_id
        )
    )
    now = utcnow()
    notice = PrivacyNotice(
        id=uuid.uuid4(),
        clinic_id=current.clinic_id,
        version_no=(latest or 0) + 1,
        texts={lang: body.texts[lang].strip() for lang in languages},
        is_sample=False,
        published_at=now,
        created_by_id=current.id,
    )
    db.add(notice)
    db.flush()
    audit.record(
        db,
        action="privacy_notice.publish",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="privacy_notice",
        target_id=notice.id,
        details={"version_no": notice.version_no, "legal_review_confirmed": True},
    )
    db.commit()
    db.refresh(notice)
    return _notice_out(notice, _names(db, [current.id]))
