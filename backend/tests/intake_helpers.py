"""Build intake-ready encounters directly in the database (independent of the encounters API).

make_intake(db, facility) creates: a Questionnaire with a published sample version
(GENERAL_OPD_QUESTIONNAIRE), a published Privacy Notice, the placeholder Safety Rules,
a Patient, an Encounter (waiting_for_intake) and an issued Intake Code.
"""

import copy
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    Encounter,
    EncounterStatusEvent,
    IntakeSession,
    Patient,
    PrivacyNotice,
    Questionnaire,
    QuestionnaireVersion,
    SafetyRule,
)
from app.models.constants import Q_PUBLISHED, RULE_PLACEHOLDER, WAITING_FOR_INTAKE
from app.services.clock import local_today, utcnow
from app.services.intake_codes import issue_intake_code
from app.services.sample_content import (
    GENERAL_OPD_QUESTIONNAIRE,
    PLACEHOLDER_PATIENT_INSTRUCTION,
    PLACEHOLDER_SAFETY_RULES,
    PLACEHOLDER_STAFF_INSTRUCTION,
    SAMPLE_PRIVACY_NOTICE,
)
from tests.conftest import make_settings
from tests.factories import Facility

ADULT_BIRTH_YEAR = 1980
PATIENT_NAME = "Synthetic Asha Verma"


@dataclass
class IntakeSetup:
    facility: Facility
    questionnaire: Questionnaire
    version: QuestionnaireVersion
    notice: PrivacyNotice | None
    rules: list[SafetyRule]
    patient: Patient
    encounter: Encounter
    session: IntakeSession
    code: str
    extra: dict = field(default_factory=dict)


def make_questionnaire(
    db: Session, facility: Facility, definition: dict | None = None
) -> tuple[Questionnaire, QuestionnaireVersion]:
    questionnaire = Questionnaire(
        id=uuid.uuid4(), clinic_id=facility.clinic.id, name="General OPD (sample)"
    )
    db.add(questionnaire)
    db.flush()
    version = QuestionnaireVersion(
        id=uuid.uuid4(),
        questionnaire_id=questionnaire.id,
        version_no=1,
        status=Q_PUBLISHED,
        definition=copy.deepcopy(definition or GENERAL_OPD_QUESTIONNAIRE),
        is_sample=True,
        published_at=utcnow(),
    )
    db.add(version)
    facility.department.questionnaire_id = questionnaire.id
    db.flush()
    return questionnaire, version


def make_notice(db: Session, facility: Facility) -> PrivacyNotice:
    notice = PrivacyNotice(
        id=uuid.uuid4(),
        clinic_id=facility.clinic.id,
        version_no=1,
        texts=dict(SAMPLE_PRIVACY_NOTICE),
        is_sample=True,
        published_at=utcnow(),
    )
    db.add(notice)
    db.flush()
    return notice


def make_placeholder_rules(db: Session, facility: Facility) -> list[SafetyRule]:
    rules = []
    for spec in PLACEHOLDER_SAFETY_RULES:
        rule = SafetyRule(
            id=uuid.uuid4(),
            clinic_id=facility.clinic.id,
            rule_key=spec["rule_key"],
            version_no=1,
            name=spec["name"],
            status=RULE_PLACEHOLDER,
            condition=dict(spec["condition"]),
            patient_instruction=dict(PLACEHOLDER_PATIENT_INSTRUCTION),
            staff_instruction=dict(PLACEHOLDER_STAFF_INSTRUCTION),
        )
        db.add(rule)
        rules.append(rule)
    db.flush()
    return rules


def make_patient(
    db: Session, facility: Facility, birth_year: int = ADULT_BIRTH_YEAR, name: str = PATIENT_NAME
) -> Patient:
    suffix = secrets.token_hex(3)
    patient = Patient(
        id=uuid.uuid4(),
        clinic_id=facility.clinic.id,
        patient_number=f"P{suffix}",
        full_name=name,
        normalized_name=name.lower(),
        birth_year=birth_year,
        sex="female",
        preferred_language="hi",
    )
    db.add(patient)
    db.flush()
    return patient


def make_encounter(
    db: Session,
    facility: Facility,
    version: QuestionnaireVersion,
    patient: Patient,
    status: str = WAITING_FOR_INTAKE,
) -> Encounter:
    encounter = Encounter(
        id=uuid.uuid4(),
        clinic_id=facility.clinic.id,
        patient_id=patient.id,
        department_id=facility.department.id,
        visit_date=local_today(facility.clinic.timezone),
        token_number=f"GM-{secrets.token_hex(3)}",
        status=status,
        questionnaire_version_id=version.id,
        row_version=1,
    )
    db.add(encounter)
    db.flush()
    db.add(
        EncounterStatusEvent(
            id=uuid.uuid4(),
            encounter_id=encounter.id,
            from_status=None,
            to_status=status,
            actor_type="system",
        )
    )
    db.flush()
    return encounter


def make_intake(
    db: Session,
    facility: Facility,
    *,
    birth_year: int = ADULT_BIRTH_YEAR,
    with_notice: bool = True,
    with_rules: bool = True,
    settings: Settings | None = None,
) -> IntakeSetup:
    questionnaire, version = make_questionnaire(db, facility)
    notice = make_notice(db, facility) if with_notice else None
    rules = make_placeholder_rules(db, facility) if with_rules else []
    patient = make_patient(db, facility, birth_year)
    encounter = make_encounter(db, facility, version, patient)
    session = issue_intake_code(db, encounter, settings or make_settings())
    db.commit()
    return IntakeSetup(
        facility=facility,
        questionnaire=questionnaire,
        version=version,
        notice=notice,
        rules=rules,
        patient=patient,
        encounter=encounter,
        session=session,
        code=session.code,
    )


def add_encounter_with_code(
    db: Session, setup: IntakeSetup, birth_year: int = ADULT_BIRTH_YEAR
) -> tuple[Encounter, IntakeSession]:
    """Another patient + encounter in the same Facility, reusing the questionnaire."""
    patient = make_patient(db, setup.facility, birth_year, name="Synthetic Ravi Kumar")
    encounter = make_encounter(db, setup.facility, setup.version, patient)
    session = issue_intake_code(db, encounter, make_settings())
    db.commit()
    return encounter, session


def expire_code(db: Session, session: IntakeSession) -> None:
    session.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def start(client, code: str, birth_year: int = ADULT_BIRTH_YEAR, channel: str = "kiosk"):
    return client.post(
        "/api/v1/intake/start", json={"code": code, "birth_year": birth_year, "channel": channel}
    )


def start_ok(client, setup: IntakeSetup, channel: str = "kiosk") -> dict:
    response = start(client, setup.code, setup.patient.birth_year, channel)
    assert response.status_code == 200, response.text
    token = response.json()["intake_token"]
    return {"X-Intake-Token": token}


def accept_consent(client, headers: dict, language: str = "en") -> dict:
    response = client.post(
        "/api/v1/intake/consent",
        json={"decision": "accepted", "language": language},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def answer(client, headers: dict, question_id: str, value=None, state: str = "answered"):
    return client.put(
        f"/api/v1/intake/answers/{question_id}",
        json={"answer_state": state, "value": value},
        headers=headers,
    )


# ---------------------------------------------------------------------------
# Voice helpers
# ---------------------------------------------------------------------------

# Synthetic bytes (not real audio); the mock provider only looks at the length.
VOICE_AUDIO = b"\x1aE\xdf\xa3" + bytes(range(1, 256)) * 20


def enable_voice(db: Session, facility: Facility, *, retain_audio: bool = False) -> None:
    facility.clinic.voice_enabled = True
    facility.clinic.voice_retain_audio = retain_audio
    db.commit()


def voice_consent(client, headers: dict, decision: str = "accepted"):
    return client.post("/api/v1/intake/voice-consent", json={"decision": decision}, headers=headers)


def record_voice(
    client,
    headers: dict,
    question_id: str = "q_concern",
    audio: bytes = VOICE_AUDIO,
    content_type: str = "audio/webm;codecs=opus",
    language: str | None = None,
):
    url = f"/api/v1/intake/voice/{question_id}"
    if language:
        url += f"?language={language}"
    return client.post(url, content=audio, headers={**headers, "Content-Type": content_type})
