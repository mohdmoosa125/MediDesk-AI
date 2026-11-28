"""Request bodies for voice input. Audio itself is sent as the raw request body
(``Content-Type: audio/...``), never as JSON or multipart."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class VoiceConsentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accepted", "declined"]
