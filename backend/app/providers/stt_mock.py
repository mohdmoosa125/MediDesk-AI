"""Deterministic mock speech-to-text provider (offline; nothing leaves the server).

- audio shorter than 1000 bytes -> ``audio_too_short``;
- audio made only of zero bytes (digital silence) -> empty text (the voice service then
  refuses it as ``no_speech``);
- otherwise a fixed sample sentence in the requested language (Hindi for "hi", else English).
"""

from app.providers.stt_base import AUDIO_TOO_SHORT, MOCK, STTError, STTResult

MIN_AUDIO_BYTES = 1000
MOCK_TEXTS = {
    "en": "This is a mock transcript of the recorded answer.",
    "hi": "यह रिकॉर्ड किए गए उत्तर का नमूना पाठ है।",
}
# Deterministic duration estimate: 1 s plus ~16 bytes per millisecond, capped at 30 s
# (so any accepted mock clip is between the 1 s minimum and the default maximum).
_BASE_MS = 1000
_BYTES_PER_MS = 16
_MAX_ESTIMATE_MS = 30_000


class MockSTTProvider:
    name = MOCK
    model: str | None = "mock-stt-1"

    def transcribe(self, audio: bytes, content_type: str, language: str) -> STTResult:
        if len(audio) < MIN_AUDIO_BYTES:
            raise STTError(AUDIO_TOO_SHORT, "The recording is too short.")
        duration_ms = min(_MAX_ESTIMATE_MS, _BASE_MS + len(audio) // _BYTES_PER_MS)
        lang = "hi" if language == "hi" else "en"
        if not audio.strip(b"\x00"):
            return STTResult(text="", duration_ms=duration_ms, language=lang)
        return STTResult(text=MOCK_TEXTS[lang], duration_ms=duration_ms, language=lang)
