"""Request bodies for intake, questionnaires, privacy notices, safety rules and alerts.

Responses are plain dicts built in the services/routes (see the API contract)."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --- Patient intake ---------------------------------------------------------


class IntakeStart(_Body):
    code: str = Field(min_length=1, max_length=20)
    birth_year: int = Field(ge=1800, le=2200)
    channel: Literal["kiosk", "patient_phone"]


class StaffStart(_Body):
    encounter_id: str = Field(min_length=1, max_length=64)
    respondent: Literal["patient", "guardian", "companion"]


class LanguageIn(_Body):
    language: str = Field(min_length=2, max_length=8)


class ConsentIn(_Body):
    decision: Literal["accepted", "declined"]
    language: str = Field(min_length=2, max_length=8)


class AnswerIn(_Body):
    answer_state: str = Field(min_length=1, max_length=24)
    value: dict[str, Any] | None = None
    # Set when the confirmed text came from a voice recording (see POST /intake/voice/...).
    voice_transcript_id: uuid.UUID | None = None


class TurnAnswerIn(_Body):
    """Answer to a kiosk AI follow-up turn: {"text": ...} or {"choice": <one of its choices>}.
    ``choice_index`` (optional, story 9): index of the chosen option; ``value.choice`` must
    then be exactly the turn's original-language option at that index."""

    answer_state: str = Field(min_length=1, max_length=24)
    value: dict[str, Any] | None = None
    voice_transcript_id: uuid.UUID | None = None
    # 0..5: a follow-up has at most 6 choices (interview_service.MAX_CHOICES); an index past
    # this turn's own choices is refused by the service with 422 choice_mismatch.
    choice_index: StrictInt | None = Field(default=None, ge=0, le=5)


class ConfirmIn(_Body):
    question_ids: list[str] = Field(min_length=1, max_length=200)


# --- Staff corrections ------------------------------------------------------


class CorrectionIn(_Body):
    answer_state: str = Field(min_length=1, max_length=24)
    value: dict[str, Any] | None = None
    reason: str = Field(min_length=3, max_length=500)


class VoidIn(_Body):
    reason: str = Field(min_length=3, max_length=500)


# --- Questionnaires and privacy notices -------------------------------------


class QuestionnaireCreate(_Body):
    name: str = Field(min_length=1, max_length=200)


class QuestionnaireVersionCreate(_Body):
    definition: Any
    is_sample: bool = False


class PrivacyNoticeCreate(_Body):
    texts: dict[str, str]
    legal_review_confirmed: bool = False


# --- Safety rules and alerts ------------------------------------------------


class SafetyRuleCreate(_Body):
    rule_key: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=3, max_length=200)
    condition: dict[str, Any]
    patient_instruction: dict[str, str]
    staff_instruction: dict[str, str]


class AlertResolve(_Body):
    action_note: str = Field(min_length=3, max_length=1000)


class ManualAlertIn(_Body):
    reason: str = Field(min_length=3, max_length=500)
