"""AI quality suite runs (FR-33). Facility Admins and Technical Admins can list runs and start
a run against the configured AI provider. Runs use synthetic cases only and store only case
ids, check names and error codes. See docs/design/v2-features.md section 6."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import AppSettings, CurrentUser, DbSession, require_roles
from app.core.errors import api_error
from app.models import AIQualityRun, User
from app.models.constants import FACILITY_ADMIN, TECHNICAL_ADMIN
from app.services import ai_quality, ai_service, audit

router = APIRouter(tags=["ai-quality"])

QualityAdmin = Annotated[CurrentUser, Depends(require_roles(FACILITY_ADMIN, TECHNICAL_ADMIN))]


class CaseResultOut(BaseModel):
    case_id: str
    passed: bool
    failed_checks: list[str]
    error_codes: list[str] = []


class QualityRunOut(BaseModel):
    id: uuid.UUID
    provider: str
    model: str | None
    prompt_version: str | None
    cases_total: int
    cases_passed: int
    passed: bool
    results: list[CaseResultOut]
    run_by_name: str | None
    started_at: datetime
    finished_at: datetime


class QualityRunList(BaseModel):
    items: list[QualityRunOut]
    total: int
    page: int
    page_size: int


def _run_out(run: AIQualityRun, names: dict[uuid.UUID, str]) -> dict:
    return {
        "id": run.id,
        "provider": run.provider,
        "model": run.model,
        "prompt_version": run.prompt_version,
        "cases_total": run.cases_total,
        "cases_passed": run.cases_passed,
        "passed": run.passed,
        "results": run.results or [],
        "run_by_name": names.get(run.run_by_id) if run.run_by_id else None,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
    }


def _names(db, current: CurrentUser, runs: list[AIQualityRun]) -> dict[uuid.UUID, str]:
    """Names of runners from the caller's own Facility only."""
    ids = {r.run_by_id for r in runs if r.run_by_id}
    if not ids:
        return {}
    rows = db.execute(
        select(User.id, User.full_name).where(User.id.in_(ids), User.clinic_id == current.clinic_id)
    )
    return dict(rows.all())


@router.get("/ai-quality/runs", response_model=QualityRunList)
def list_runs(
    current: QualityAdmin,
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict:
    total = db.scalar(select(func.count()).select_from(AIQualityRun)) or 0
    runs = list(
        db.scalars(
            select(AIQualityRun)
            .order_by(AIQualityRun.finished_at.desc(), AIQualityRun.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    names = _names(db, current, runs)
    return {
        "items": [_run_out(r, names) for r in runs],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/ai-quality/runs", status_code=201, response_model=QualityRunOut)
def start_run(current: QualityAdmin, db: DbSession, settings: AppSettings) -> dict:
    run = ai_quality.run_configured(db, settings, run_by_id=current.id)
    if run is None:
        raise api_error(
            409,
            "No AI provider is configured on the server (AI_PROVIDER); there is nothing to test.",
            "provider_disabled",
            details=[{"provider": ai_service.provider_name(settings)}],
        )
    audit.record(
        db,
        action="ai.quality_run",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="ai_quality_run",
        target_id=run.id,
        details={
            "provider": run.provider,
            "model": run.model,
            "passed": run.passed,
            "cases_total": run.cases_total,
            "cases_passed": run.cases_passed,
        },
    )
    db.commit()
    return _run_out(run, {current.id: current.user.full_name})
