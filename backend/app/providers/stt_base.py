"""Speech-to-text (STT) provider interface and factory.

Voice is an *input method*: a provider only turns a short recording into text. The speaker
always sees the text, may edit it and confirms; only confirmed text becomes an Original Answer
or a clinician note. Providers must never log audio or transcript text.

Providers (``STT_PROVIDER``):
- ``mock``: deterministic and offline (demo, tests);
- ``disabled``: voice input switched off;
- ``openai_compatible``: any server exposing ``POST /v1/audio/transcriptions`` (e.g. a
  self-hosted faster-whisper server on the hospital LAN). Needs ``STT_BASE_URL``.
Unknown names (or ``openai_compatible`` without a base URL) fall back to ``disabled`` and a
warning is logged.
"""

import logging
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from app.core.config import Settings

logger = logging.getLogger("app.stt")

MOCK = "mock"
DISABLED = "disabled"
OPENAI_COMPATIBLE = "openai_compatible"

# STTError codes.
TIMEOUT = "timeout"
PROVIDER_ERROR = "provider_error"
NO_SPEECH = "no_speech"
AUDIO_TOO_SHORT = "audio_too_short"
STT_ERROR_CODES = (TIMEOUT, PROVIDER_ERROR, NO_SPEECH, AUDIO_TOO_SHORT)


@dataclass
class STTResult:
    text: str
    duration_ms: int | None = None
    language: str | None = None


class STTError(Exception):
    """Transcription failed. ``code`` is one of STT_ERROR_CODES; the message never contains
    audio, transcript text or provider response bodies."""

    def __init__(self, code: str, message: str = "Speech-to-text failed.") -> None:
        super().__init__(message)
        self.code = code if code in STT_ERROR_CODES else PROVIDER_ERROR


@runtime_checkable
class STTProvider(Protocol):
    name: str
    model: str | None

    def transcribe(self, audio: bytes, content_type: str, language: str) -> STTResult:
        """Transcribe ``audio`` (``content_type`` without parameters, e.g. "audio/webm")."""
        ...


class DisabledSTTProvider:
    """Voice input is switched off. Never called: the voice service refuses first."""

    name = DISABLED
    model: str | None = None

    def transcribe(self, audio: bytes, content_type: str, language: str) -> STTResult:
        raise STTError(PROVIDER_ERROR, "Speech-to-text is disabled.")


def provider_name(settings: Settings) -> str:
    """Effective provider name for the settings (cheap; builds nothing)."""
    name = (settings.stt_provider or "").strip().lower()
    if name == MOCK:
        return MOCK
    if name == OPENAI_COMPATIBLE and settings.stt_base_url.strip():
        return OPENAI_COMPATIBLE
    return DISABLED


def build_provider(settings: Settings, **kwargs) -> STTProvider:
    """Provider for the settings. ``kwargs`` (``client`` / ``transport``) are passed to the
    openai_compatible provider so tests can inject ``httpx.MockTransport``."""
    configured = (settings.stt_provider or "").strip().lower()
    name = provider_name(settings)
    if name == MOCK:
        from app.providers.stt_mock import MockSTTProvider

        return MockSTTProvider()
    if name == OPENAI_COMPATIBLE:
        from app.providers.stt_openai_compatible import OpenAICompatibleSTTProvider

        return OpenAICompatibleSTTProvider(settings, **kwargs)
    if configured == OPENAI_COMPATIBLE:
        logger.warning("STT_PROVIDER openai_compatible needs STT_BASE_URL; voice disabled")
    elif configured != DISABLED:
        logger.warning("Unknown STT_PROVIDER %r; voice disabled", configured[:40])
    return DisabledSTTProvider()
