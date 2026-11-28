"""Request bodies for review, report versions, approval and decisions."""

import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.draft import DraftContent


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VersionCreate(_Request):
    base_version_id: uuid.UUID
    content: DraftContent


class UseDraft(_Request):
    draft_id: uuid.UUID


class ApproveRequest(_Request):
    version_id: uuid.UUID
    # The clinician confirmed the patient's identity in the room (must be true).
    identity_confirmed: bool = False
    # The clinician checked medicines, allergies and the missing / contradictory items against
    # the patient's original answers (must be true).
    content_checked: bool = False
    # The clinician saw the visit's unresolved Safety Alerts (required when there are any).
    alerts_acknowledged: bool = False
    # Two-step code for approvers with TOTP whose last check is older than
    # APPROVAL_MFA_MINUTES.
    mfa_code: str | None = Field(default=None, max_length=32)


class ReasonRequest(_Request):
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Please give a reason (at least 3 characters).")
        return value
