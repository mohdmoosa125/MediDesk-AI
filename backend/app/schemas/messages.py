"""Request and response models for care-team messages (staff only; see
docs/design/v2-features.md section 3)."""

import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.schemas.ops import UtcDatetime

MAX_BODY = 2000


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Trimmed first, then 1..2000 characters (422 otherwise).
    body: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_BODY)
    ]
    urgent: bool = False


class MessageAuthor(BaseModel):
    id: uuid.UUID
    full_name: str
    roles: list[str]


class MessageOut(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    kind: Literal["message", "system"]
    body: str
    urgent: bool
    author: MessageAuthor | None
    created_at: UtcDatetime


class MessageList(BaseModel):
    items: list[MessageOut]
    last_read_at: UtcDatetime | None


class ReadMark(BaseModel):
    last_read_at: UtcDatetime


class UnreadCount(BaseModel):
    total: int


class LastMessage(BaseModel):
    preview: str
    author_name: str | None
    kind: Literal["message", "system"]
    urgent: bool
    created_at: UtcDatetime


class Thread(BaseModel):
    encounter_id: uuid.UUID
    token_number: str
    patient_name: str
    department_code: str
    status: str
    visit_date: date
    unread: int
    last_message: LastMessage


class ThreadList(BaseModel):
    items: list[Thread]
