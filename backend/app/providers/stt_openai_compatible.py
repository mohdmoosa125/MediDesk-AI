"""Speech-to-text through any OpenAI-compatible transcription endpoint.

``POST {STT_BASE_URL}/v1/audio/transcriptions`` as multipart form data: ``file``, ``model``,
``language``, ``response_format=json``, ``temperature=0``; bearer ``STT_API_KEY`` when set.
Works with self-hosted faster-whisper servers on the hospital LAN.

Never logs audio, transcript text or response bodies. HTTP errors and timeouts become
``STTError`` codes ("timeout" / "provider_error").
"""

import logging

import httpx

from app.core.config import Settings
from app.providers.stt_base import OPENAI_COMPATIBLE, PROVIDER_ERROR, TIMEOUT, STTError, STTResult

logger = logging.getLogger("app.stt")

DEFAULT_MODEL = "whisper-1"
_EXTENSIONS = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/aac": "aac",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
}


def transcription_url(base_url: str) -> str:
    base = base_url.strip().rstrip("/")
    if base.endswith("/v1"):
        base = base[: -len("/v1")]
    return f"{base}/v1/audio/transcriptions"


class OpenAICompatibleSTTProvider:
    name = OPENAI_COMPATIBLE

    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model: str | None = settings.stt_model.strip() or DEFAULT_MODEL
        self.url = transcription_url(settings.stt_base_url)
        self.timeout = settings.stt_timeout_seconds
        self._api_key = settings.stt_api_key.get_secret_value()
        self._client = client
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def transcribe(self, audio: bytes, content_type: str, language: str) -> STTResult:
        filename = f"recording.{_EXTENSIONS.get(content_type, 'bin')}"
        files = {"file": (filename, audio, content_type)}
        data = {
            "model": self.model or DEFAULT_MODEL,
            "language": language,
            "response_format": "json",
            "temperature": "0",
        }
        try:
            if self._client is not None:
                response = self._client.post(
                    self.url, files=files, data=data, headers=self._headers(), timeout=self.timeout
                )
            else:
                with httpx.Client(transport=self._transport, timeout=self.timeout) as client:
                    response = client.post(
                        self.url, files=files, data=data, headers=self._headers()
                    )
        except httpx.TimeoutException as exc:
            logger.warning("Speech-to-text request timed out")
            raise STTError(TIMEOUT, "Speech-to-text timed out.") from exc
        except httpx.HTTPError as exc:
            logger.warning("Speech-to-text request failed: %s", type(exc).__name__)
            raise STTError(PROVIDER_ERROR) from exc

        if response.status_code >= 400:
            logger.warning("Speech-to-text server answered HTTP %s", response.status_code)
            raise STTError(PROVIDER_ERROR)
        try:
            body = response.json()
        except ValueError as exc:
            logger.warning("Speech-to-text server returned a non-JSON response")
            raise STTError(PROVIDER_ERROR) from exc
        if not isinstance(body, dict) or not isinstance(body.get("text"), str):
            logger.warning("Speech-to-text response has no text field")
            raise STTError(PROVIDER_ERROR)

        duration_ms = None
        duration = body.get("duration")
        if isinstance(duration, int | float) and not isinstance(duration, bool) and duration >= 0:
            duration_ms = int(round(duration * 1000))
        detected = body.get("language")
        return STTResult(
            text=body["text"],
            duration_ms=duration_ms,
            language=detected[:8] if isinstance(detected, str) and detected else None,
        )
