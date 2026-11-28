"""Build submitted encounters with Original Answers directly in the database (no intake API)."""

import copy
import secrets
import uuid
from datetime import timedelta

from sqlalchemy.orm import Session

from app.models import (
    Encounter,
    IntakeAnswer,
    IntakeSession,
    Patient,
    Questionnaire,
    QuestionnaireVersion,
)
from app.models.constants import INTAKE_SUBMITTED
from app.services.clock import local_today, utcnow
from app.services.sample_content import GENERAL_OPD_QUESTIONNAIRE

PATIENT_NAME = "Ramesh Kumar Sharma"
PATIENT_BIRTH_YEAR = 1961
PATIENT_UHID = "UHX-77Q1"
PATIENT_MOBILE = "9812345670"

# A complete, plausible synthetic intake (General OPD sample questionnaire).
DEFAULT_ANSWERS: dict = {
    "q_urgent": {"choices": ["none"]},
    "q_concern": {"text": "Headache and mild fever since Monday"},
    "q_onset": {"amount": 3, "unit": "days"},
    "q_change": {"choice": "worse"},
    "q_associated": ("dont_know", None),
    "q_history_any": {"choice": "no"},
    "q_meds_any": {"choice": "yes"},
    "q_meds": {"text": "Metformin 500mg, Amlodipine 5 mg and Pantop 40"},
    "q_allergy_any": {"choice": "yes"},
    "q_allergy": {"text": "Penicillin - rash, sulfa drugs"},
    "q_visits": ("not_reached", None),
    "q_other": ("not_reached", None),
}


def make_questionnaire_version(
    db: Session, clinic, definition: dict | None = None
) -> QuestionnaireVersion:
    questionnaire = Questionnaire(id=uuid.uuid4(), clinic_id=clinic.id, name="General OPD")
    db.add(questionnaire)
    db.flush()
    version = QuestionnaireVersion(
        id=uuid.uuid4(),
        questionnaire_id=questionnaire.id,
        version_no=1,
        status="published",
        definition=copy.deepcopy(definition or GENERAL_OPD_QUESTIONNAIRE),
        is_sample=True,
        published_at=utcnow(),
    )
    db.add(version)
    db.flush()
    return version


def make_patient(
    db: Session,
    clinic,
    *,
    full_name: str = PATIENT_NAME,
    birth_year: int = PATIENT_BIRTH_YEAR,
    uhid: str | None = None,
    mobile: str | None = PATIENT_MOBILE,
) -> Patient:
    patient = Patient(
        id=uuid.uuid4(),
        clinic_id=clinic.id,
        patient_number=f"P{secrets.randbelow(900000) + 100000}",
        full_name=full_name,
        normalized_name=" ".join(full_name.lower().split()),
        birth_year=birth_year,
        sex="male",
        preferred_language="hi",
        uhid=uhid or f"UH-{secrets.token_hex(4).upper()}",
        mobile=mobile,
    )
    db.add(patient)
    db.flush()
    return patient


def make_submitted_encounter(
    db: Session,
    facility,
    answers: dict | None = None,
    *,
    patient: Patient | None = None,
    department=None,
    version: QuestionnaireVersion | None = None,
    status: str = INTAKE_SUBMITTED,
    language: str = "en",
) -> Encounter:
    """Encounter + submitted IntakeSession + current IntakeAnswers. `answers` maps
    question_id -> value dict (answered) or (answer_state, value)."""
    clinic = facility.clinic
    department = department or facility.department
    version = version or make_questionnaire_version(db, clinic)
    patient = patient or make_patient(db, clinic)
    now = utcnow()
    encounter = Encounter(
        id=uuid.uuid4(),
        clinic_id=clinic.id,
        patient_id=patient.id,
        department_id=department.id,
        visit_date=local_today(clinic.timezone),
        token_number=f"{department.code}-{secrets.token_hex(3).upper()}",
        status=status,
        questionnaire_version_id=version.id,
        row_version=1,
    )
    db.add(encounter)
    db.flush()
    session = IntakeSession(
        id=uuid.uuid4(),
        clinic_id=clinic.id,
        encounter_id=encounter.id,
        code=secrets.token_hex(5).upper(),
        channel="kiosk",
        status="submitted",
        language=language,
        respondent="patient",
        expires_at=now + timedelta(hours=2),
        started_at=now,
        submitted_at=now,
        confirmed_question_ids=[],
    )
    db.add(session)
    db.flush()
    for qid, spec in (DEFAULT_ANSWERS if answers is None else answers).items():
        state, value = spec if isinstance(spec, tuple) else ("answered", spec)
        db.add(
            IntakeAnswer(
                id=uuid.uuid4(),
                clinic_id=clinic.id,
                encounter_id=encounter.id,
                intake_session_id=session.id,
                question_id=qid,
                answer_state=state,
                value=copy.deepcopy(value),
                language=language,
                channel="kiosk",
            )
        )
    db.commit()
    return encounter


def answer_id(db: Session, encounter: Encounter, question_id: str) -> str:
    from sqlalchemy import select

    return str(
        db.scalar(
            select(IntakeAnswer.id).where(
                IntakeAnswer.encounter_id == encounter.id,
                IntakeAnswer.question_id == question_id,
                IntakeAnswer.superseded_by_id.is_(None),
                IntakeAnswer.voided_at.is_(None),
            )
        )
    )
