"""Questionnaires and versions: draft, approve, publish.

A version is drafted by a Facility Admin, approved by a clinician with the
clinician_approver permission, then published by a Facility Admin. Publishing retires the
previous published version; encounters keep the version they were bound to.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession, not_found, require_roles
from app.core.errors import api_error
from app.models import Questionnaire, QuestionnaireVersion, SafetyRule, User
from app.models.constants import (
    CLINICIAN,
    CLINICIAN_APPROVER,
    FACILITY_ADMIN,
    Q_APPROVED,
    Q_DRAFT,
    Q_PUBLISHED,
    Q_RETIRED,
    RULE_APPROVED,
)
from app.schemas.intake import QuestionnaireCreate, QuestionnaireVersionCreate
from app.services import audit
from app.services import questionnaire_engine as engine
from app.services.clock import utcnow
from app.services.intake_service import clinic_languages

router = APIRouter(tags=["questionnaires"])

Viewer = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN, CLINICIAN))]
Admin = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN))]
Approver = Annotated[CurrentUser, Depends(require_roles(CLINICIAN, permission=CLINICIAN_APPROVER))]


def _iso(value):
    return value.isoformat() if value else None


def _names(db, user_ids) -> dict:
    ids = {uid for uid in user_ids if uid}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())


def _version_summary(version: QuestionnaireVersion, names: dict) -> dict:
    return {
        "id": str(version.id),
        "version_no": version.version_no,
        "status": version.status,
        "is_sample": version.is_sample,
        "approved_by_name": names.get(version.approved_by_id),
        "approved_at": _iso(version.approved_at),
        "published_at": _iso(version.published_at),
        "created_at": _iso(version.created_at),
        "question_count": len(engine.questions(version.definition or {})),
    }


def _version_detail(db, version: QuestionnaireVersion, questionnaire: Questionnaire) -> dict:
    names = _names(db, [version.approved_by_id, version.created_by_id])
    return {
        **_version_summary(version, names),
        "questionnaire_id": str(questionnaire.id),
        "questionnaire_name": questionnaire.name,
        "created_by_name": names.get(version.created_by_id),
        "definition": version.definition,
    }


def _owned_version(db, version_id: uuid.UUID, clinic_id: uuid.UUID, lock: bool = False):
    query = select(QuestionnaireVersion).where(QuestionnaireVersion.id == version_id)
    if lock:
        query = query.with_for_update()
    version = db.scalar(query)
    if version is None:
        raise not_found()
    questionnaire = db.get(Questionnaire, version.questionnaire_id)
    if questionnaire is None or questionnaire.clinic_id != clinic_id:
        raise not_found()
    return version, questionnaire


@router.get("/questionnaires")
def list_questionnaires(current: Viewer, db: DbSession) -> dict:
    questionnaires = db.scalars(
        select(Questionnaire)
        .where(Questionnaire.clinic_id == current.clinic_id)
        .order_by(Questionnaire.name)
    ).all()
    versions = db.scalars(
        select(QuestionnaireVersion)
        .where(QuestionnaireVersion.questionnaire_id.in_([q.id for q in questionnaires]))
        .order_by(QuestionnaireVersion.version_no.desc())
    ).all()
    names = _names(db, [v.approved_by_id for v in versions])
    by_questionnaire: dict = {}
    for version in versions:
        by_questionnaire.setdefault(version.questionnaire_id, []).append(
            _version_summary(version, names)
        )
    return {
        "items": [
            {"id": str(q.id), "name": q.name, "versions": by_questionnaire.get(q.id, [])}
            for q in questionnaires
        ]
    }


@router.get("/questionnaire-versions/{version_id}")
def get_version(version_id: uuid.UUID, current: Viewer, db: DbSession) -> dict:
    version, questionnaire = _owned_version(db, version_id, current.clinic_id)
    return _version_detail(db, version, questionnaire)


@router.post("/questionnaires", status_code=201)
def create_questionnaire(body: QuestionnaireCreate, current: Admin, db: DbSession) -> dict:
    questionnaire = Questionnaire(id=uuid.uuid4(), clinic_id=current.clinic_id, name=body.name)
    db.add(questionnaire)
    db.flush()
    audit.record(
        db,
        action="questionnaire.create",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="questionnaire",
        target_id=questionnaire.id,
    )
    db.commit()
    return {"id": str(questionnaire.id), "name": questionnaire.name, "versions": []}


@router.post("/questionnaires/{questionnaire_id}/versions", status_code=201)
def create_version(
    questionnaire_id: uuid.UUID,
    body: QuestionnaireVersionCreate,
    current: Admin,
    db: DbSession,
) -> dict:
    questionnaire = db.scalar(
        select(Questionnaire).where(Questionnaire.id == questionnaire_id).with_for_update()
    )
    if questionnaire is None or questionnaire.clinic_id != current.clinic_id:
        raise not_found()
    problems = engine.validate_definition(body.definition, clinic_languages(current.clinic))
    if problems:
        raise api_error(
            422,
            "The questionnaire has problems. Please fix them and try again.",
            "invalid_definition",
            [{"message": p} for p in problems],
        )
    latest = db.scalar(
        select(func.max(QuestionnaireVersion.version_no)).where(
            QuestionnaireVersion.questionnaire_id == questionnaire.id
        )
    )
    version = QuestionnaireVersion(
        id=uuid.uuid4(),
        questionnaire_id=questionnaire.id,
        version_no=(latest or 0) + 1,
        status=Q_DRAFT,
        definition=body.definition,
        is_sample=body.is_sample,
        created_by_id=current.id,
    )
    db.add(version)
    db.flush()
    audit.record(
        db,
        action="questionnaire.version_create",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="questionnaire_version",
        target_id=version.id,
        details={"version_no": version.version_no, "questionnaire_id": str(questionnaire.id)},
    )
    db.commit()
    db.refresh(version)
    return _version_detail(db, version, questionnaire)


@router.post("/questionnaire-versions/{version_id}/approve")
def approve_version(version_id: uuid.UUID, current: Approver, db: DbSession) -> dict:
    version, questionnaire = _owned_version(db, version_id, current.clinic_id, lock=True)
    if version.status != Q_DRAFT:
        raise api_error(409, "Only a draft version can be approved.", "invalid_status")
    if version.created_by_id is not None and version.created_by_id == current.id:
        # Four-eyes: an independent clinician reviews what someone else drafted.
        raise api_error(
            409,
            "You drafted this version. Another Clinician Approver must approve it.",
            "same_person_not_allowed",
        )
    problems = engine.validate_definition(version.definition, clinic_languages(current.clinic))
    if problems:
        raise api_error(
            422,
            "The questionnaire has problems and cannot be approved.",
            "invalid_definition",
            [{"message": p} for p in problems],
        )
    version.status = Q_APPROVED
    version.approved_by_id = current.id
    version.approved_at = utcnow()
    audit.record(
        db,
        action="questionnaire.approve",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="questionnaire_version",
        target_id=version.id,
        details={"version_no": version.version_no},
    )
    db.commit()
    return _version_detail(db, version, questionnaire)


@router.post("/questionnaire-versions/{version_id}/publish")
def publish_version(version_id: uuid.UUID, current: Admin, db: DbSession) -> dict:
    version, questionnaire = _owned_version(db, version_id, current.clinic_id, lock=True)
    # Serialise publishes of the same questionnaire.
    db.scalar(select(Questionnaire).where(Questionnaire.id == questionnaire.id).with_for_update())
    if version.status != Q_APPROVED:
        raise api_error(409, "Only an approved version can be published.", "invalid_status")
    question_ids = set(engine.question_ids(version.definition or {}))
    rules = db.scalars(
        select(SafetyRule).where(
            SafetyRule.clinic_id == current.clinic_id, SafetyRule.status == RULE_APPROVED
        )
    ).all()
    broken = [
        {
            "rule_id": str(r.id),
            "name": r.name,
            "question_id": (r.condition or {}).get("question_id"),
        }
        for r in rules
        if (r.condition or {}).get("question_id") not in question_ids
    ]
    if broken:
        raise api_error(
            409,
            "Approved safety rules refer to questions that are missing from this version.",
            "rules_reference_missing_questions",
            broken,
        )
    previous = db.scalars(
        select(QuestionnaireVersion).where(
            QuestionnaireVersion.questionnaire_id == questionnaire.id,
            QuestionnaireVersion.status == Q_PUBLISHED,
            QuestionnaireVersion.id != version.id,
        )
    ).all()
    for old in previous:
        old.status = Q_RETIRED
    version.status = Q_PUBLISHED
    version.published_at = utcnow()
    audit.record(
        db,
        action="questionnaire.publish",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="questionnaire_version",
        target_id=version.id,
        details={
            "version_no": version.version_no,
            "retired_version_ids": [str(v.id) for v in previous],
        },
    )
    db.commit()
    return _version_detail(db, version, questionnaire)
