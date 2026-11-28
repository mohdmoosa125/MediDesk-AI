"""Intake Draft / Report content (shared with the frontend — keep the shape exact).

Statement:
    {"id", "text", "quote"|null, "source_answer_ids": [uuid], "source_question_ids": [str],
     "origin": "patient"|"ai"|"clinician", "marked_incorrect": false}

SuggestedTest (kiosk AI interview, CAP-6):
    {"code", "name", "reason", "source_answer_ids": [uuid]} — only codes from the Facility's
    approved test catalogue, offered for the doctor's consideration (never an order).

Every model forbids extra fields, so an AI output with unexpected keys is rejected. Content
stored before the kiosk interview change has no ``history_of_present_illness``,
``suggested_tests`` or ``suggestions_dropped``; they default to empty / 0.
"""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AI_LABEL = "AI-generated draft — requires clinician review"
BASIC_LABEL = "AI summary unavailable — answers shown as given"

FIELD_NAMES = (
    "chief_concern",
    "history_of_present_illness",
    "onset_and_duration",
    "change_over_time",
    "medications",
    "allergies",
    "history",
    "associated",
    "other",
)
SINGLE_FIELDS = ("chief_concern", "onset_and_duration", "change_over_time")
# history_of_present_illness: the kiosk AI follow-up conversation (statements citing the
# follow-up turns' answer ids).
LIST_FIELDS = (
    "history_of_present_illness",
    "medications",
    "allergies",
    "history",
    "associated",
    "other",
)

MAX_TEXT = 4000
MAX_ITEMS = 200
# Hard ceiling of stored test suggestions (the Facility cap `test_suggestion_cap` is 0-10).
MAX_SUGGESTED_TESTS = 10


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Statement(_Strict):
    id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    quote: str | None = Field(default=None, max_length=MAX_TEXT)
    source_answer_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    source_question_ids: list[str] = Field(default_factory=list, max_length=50)
    origin: Literal["patient", "ai", "clinician"]
    marked_incorrect: bool = False


class DraftFields(_Strict):
    chief_concern: Statement | None = None
    onset_and_duration: Statement | None = None
    change_over_time: Statement | None = None
    history_of_present_illness: list[Statement] = Field(default_factory=list, max_length=MAX_ITEMS)
    medications: list[Statement] = Field(default_factory=list, max_length=MAX_ITEMS)
    allergies: list[Statement] = Field(default_factory=list, max_length=MAX_ITEMS)
    history: list[Statement] = Field(default_factory=list, max_length=MAX_ITEMS)
    associated: list[Statement] = Field(default_factory=list, max_length=MAX_ITEMS)
    other: list[Statement] = Field(default_factory=list, max_length=MAX_ITEMS)

    def statements(self) -> list[tuple[str, Statement]]:
        """(field name, statement) pairs in display order."""
        out: list[tuple[str, Statement]] = []
        for name in SINGLE_FIELDS:
            value = getattr(self, name)
            if value is not None:
                out.append((name, value))
        for name in LIST_FIELDS:
            out.extend((name, item) for item in getattr(self, name))
        return out


class MissingItem(_Strict):
    question_id: str = Field(min_length=1, max_length=64)
    question_text: str = Field(max_length=MAX_TEXT)
    answer_state: str = Field(min_length=1, max_length=24)


class Note(_Strict):
    description: str = Field(min_length=1, max_length=MAX_TEXT)
    question_ids: list[str] = Field(default_factory=list, max_length=50)


class Summary(_Strict):
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    origin: Literal["ai", "clinician"]


class SuggestedTest(_Strict):
    """A test from the Facility's approved catalogue that the AI offers for the doctor's
    consideration (never an order). `name` is the catalogue's name, not AI-written text."""

    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=400)
    source_answer_ids: list[uuid.UUID] = Field(min_length=1, max_length=20)


class DraftContent(_Strict):
    draft_kind: Literal["ai", "basic"]
    label: str = Field(max_length=200)
    fields: DraftFields
    missing: list[MissingItem] = Field(default_factory=list, max_length=MAX_ITEMS)
    contradictions: list[Note] = Field(default_factory=list, max_length=MAX_ITEMS)
    uncertain: list[Note] = Field(default_factory=list, max_length=MAX_ITEMS)
    summary: Summary | None = None
    # AI only, validated against the Facility's approved catalogue; the Basic Draft never
    # suggests tests.
    suggested_tests: list[SuggestedTest] = Field(
        default_factory=list, max_length=MAX_SUGGESTED_TESTS
    )
    # How many AI suggestions validation dropped (a count only, never their text).
    suggestions_dropped: int = Field(default=0, ge=0, le=1000)
    clinician_note: str = Field(default="", max_length=10000)
    clinician_assessment: str = Field(default="", max_length=10000)

    def to_json(self) -> dict:
        return self.model_dump(mode="json")
