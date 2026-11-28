"""Intake Drafts, review, Report Versions, approve/reject, PDF."""

import secrets
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import AppSettings, CurrentUser, DbSession, get_owned, require_roles
from app.models import (
    Clinic,
    Department,
    Encounter,
    Patient,
    QuestionnaireVersion,
    User,
)
from app.models.constants import CLINICIAN, FACILITY_ADMIN, REGISTRATION_STAFF
from app.schemas.report import ApproveRequest, ReasonRequest, UseDraft, VersionCreate
from app.services import audit, patient_sheet, report_service
from app.services.report_pdf import build_report_pdf

router = APIRouter(tags=["reports"])

Clinician = Annotated[CurrentUser, Depends(require_roles(CLINICIAN))]
PdfReader = Annotated[
    CurrentUser, Depends(require_roles(CLINICIAN, REGISTRATION_STAFF, FACILITY_ADMIN))
]


@router.get("/reviews")
def list_reviews(
    current: Clinician,
    db: DbSession,
    department_id: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict:
    return report_service.review_queue(db, current, department_id, page, page_size)


@router.get("/encounters/{encounter_id}/review")
def get_review(encounter_id: uuid.UUID, current: Clinician, db: DbSession) -> dict:
    return report_service.open_review(db, current, encounter_id)


@router.post("/reports/{report_id}/versions")
def create_version(
    report_id: uuid.UUID, body: VersionCreate, current: Clinician, db: DbSession
) -> dict:
    return report_service.create_version(db, current, report_id, body)


@router.post("/reports/{report_id}/use-draft")
def use_draft(report_id: uuid.UUID, body: UseDraft, current: Clinician, db: DbSession) -> dict:
    return report_service.use_draft(db, current, report_id, body)


@router.post("/encounters/{encounter_id}/drafts/retry")
def retry_draft(
    encounter_id: uuid.UUID, current: Clinician, db: DbSession, settings: AppSettings
) -> dict:
    return report_service.retry_ai(db, current, encounter_id, settings)


@router.post("/reports/{report_id}/approve")
def approve(
    report_id: uuid.UUID,
    body: ApproveRequest,
    current: Clinician,
    db: DbSession,
    settings: AppSettings,
) -> dict:
    return report_service.approve(db, current, report_id, body, settings)


@router.post("/reports/{report_id}/reject")
def reject(report_id: uuid.UUID, body: ReasonRequest, current: Clinician, db: DbSession) -> dict:
    return report_service.reject(db, current, report_id, body)


@router.post("/reports/{report_id}/follow-up")
def follow_up(report_id: uuid.UUID, body: ReasonRequest, current: Clinician, db: DbSession) -> dict:
    return report_service.follow_up(db, current, report_id, body)


@router.get("/reports/{report_id}/verify")
def verify_report(
    report_id: uuid.UUID,
    current: PdfReader,
    db: DbSession,
    fingerprint: Annotated[str, Query(min_length=1, max_length=80)],
) -> dict:
    """Check a printed 'Approval fingerprint' against this report's approvals."""
    return report_service.verify_fingerprint(db, current, report_id, fingerprint)


@router.post("/encounters/{encounter_id}/sheet/reprint")
def reprint_sheet(
    encounter_id: uuid.UUID, current: PdfReader, db: DbSession, settings: AppSettings
) -> Response:
    """Reprint the patient sheet that was printed last (same version, marked Reprint)."""
    encounter = get_owned(db, Encounter, encounter_id, current.clinic_id)
    pdf = patient_sheet.reprint(db, encounter, current.id, settings)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="patient-sheet.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/reports/{report_id}/pdf")
def report_pdf(
    report_id: uuid.UUID,
    current: PdfReader,
    db: DbSession,
    settings: AppSettings,
    download: Annotated[int, Query(ge=0, le=1)] = 0,
) -> Response:
    report, version = report_service.approved_report(db, current, report_id)
    encounter = db.get(Encounter, report.encounter_id)
    patient = db.get(Patient, encounter.patient_id)
    department = db.get(Department, encounter.department_id)
    clinic = db.get(Clinic, current.clinic_id)
    qv = (
        db.get(QuestionnaireVersion, encounter.questionnaire_version_id)
        if encounter.questionnaire_version_id
        else None
    )
    review = report_service.approval_review(db, report, version.id)
    approver = db.get(User, review.clinician_id) if review else None
    approval_fingerprint = (
        report_service.fingerprint(report_service.review_sha256(review, version))
        if review
        else None
    )
    pdf = build_report_pdf(
        content=version.content,
        clinic=clinic,
        patient=patient,
        encounter=encounter,
        department_name=department.name if department else "",
        report_version_no=version.version_no,
        questionnaire_version=qv,
        approved_by=approver.full_name if approver else None,
        approved_at=review.created_at if review else None,
        settings=settings,
        approval_fingerprint=approval_fingerprint,
    )
    audit.record(
        db,
        action="report.pdf_download",
        clinic_id=current.clinic_id,
        actor_user_id=current.id,
        target_type="report",
        target_id=report.id,
        details={"version_no": version.version_no, "download": bool(download)},
    )
    db.commit()
    filename = f"intake-report-{secrets.token_hex(4)}.pdf"
    disposition = "attachment" if download else "inline"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
