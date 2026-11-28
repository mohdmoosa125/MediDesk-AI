"""Import every model here so Alembic sees the full metadata."""

from app.models.clinic import Clinic
from app.models.intake import (
    ConsentRecord,
    IntakeAnswer,
    IntakeSession,
    PrivacyNotice,
    Questionnaire,
    QuestionnaireVersion,
)
from app.models.interview import InterviewAnswer, InterviewTurn
from app.models.job import AIQualityRun, Heartbeat, Job
from app.models.kiosk_sheet import PrintedSheet, TestCatalogueEntry
from app.models.message import EncounterMessage, EncounterMessageRead
from app.models.patient import Encounter, EncounterStatusEvent, Patient
from app.models.report import AIRun, ClinicalReview, IntakeDraft, IntakeReport, ReportVersion
from app.models.safety import AuditEvent, SafetyAlert, SafetyRule
from app.models.user import Counter, Department, User, UserSession, WebAuthnCredential
from app.models.voice import VoiceTranscript

__all__ = [
    "AIQualityRun",
    "AIRun",
    "PrintedSheet",
    "TestCatalogueEntry",
    "EncounterMessage",
    "EncounterMessageRead",
    "Heartbeat",
    "Job",
    "VoiceTranscript",
    "WebAuthnCredential",
    "AuditEvent",
    "Clinic",
    "ClinicalReview",
    "ConsentRecord",
    "Counter",
    "Department",
    "Encounter",
    "EncounterStatusEvent",
    "IntakeAnswer",
    "IntakeDraft",
    "IntakeReport",
    "IntakeSession",
    "InterviewAnswer",
    "InterviewTurn",
    "Patient",
    "PrivacyNotice",
    "Questionnaire",
    "QuestionnaireVersion",
    "ReportVersion",
    "SafetyAlert",
    "SafetyRule",
    "User",
    "UserSession",
]
