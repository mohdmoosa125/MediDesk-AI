"""Speech-to-text providers (mock, disabled, openai_compatible via httpx.MockTransport - no
real network), the provider factory and the no-speech filter."""

import logging

import httpx
import pytest

from app.providers.stt_base import (
    DisabledSTTProvider,
    STTError,
    STTProvider,
    build_provider,
    provider_name,
)
from app.providers.stt_mock import MOCK_TEXTS, MockSTTProvider
from app.providers.stt_openai_compatible import (
    OpenAICompatibleSTTProvider,
    transcription_url,
)
from app.services.voice_service import audio_type, is_no_speech
from tests.conftest import make_settings

AUDIO = b"\x1aE\xdf\xa3" + b"\x01" * 4000  # synthetic bytes, not real audio


# --- mock --------------------------------------------------------------------


def test_mock_is_deterministic_per_language():
    provider = MockSTTProvider()
    assert isinstance(provider, STTProvider)
    en = provider.transcribe(AUDIO, "audio/webm", "en")
    hi = provider.transcribe(AUDIO, "audio/webm", "hi")
    assert en.text == "This is a mock transcript of the recorded answer."
    assert hi.text == "यह रिकॉर्ड किए गए उत्तर का नमूना पाठ है।"
    assert provider.transcribe(AUDIO, "audio/webm", "en") == en
    assert en.duration_ms is not None and 1000 <= en.duration_ms <= 30_000
    assert provider.transcribe(AUDIO, "audio/ogg", "xx").text == MOCK_TEXTS["en"]


def test_mock_refuses_short_audio_and_returns_empty_text_for_silence():
    provider = MockSTTProvider()
    with pytest.raises(STTError) as caught:
        provider.transcribe(b"\x01" * 999, "audio/webm", "en")
    assert caught.value.code == "audio_too_short"
    assert provider.transcribe(b"\x00" * 5000, "audio/webm", "en").text == ""


def test_disabled_provider_raises():
    with pytest.raises(STTError) as caught:
        DisabledSTTProvider().transcribe(AUDIO, "audio/webm", "en")
    assert caught.value.code == "provider_error"


def test_unknown_error_code_becomes_provider_error():
    assert STTError("weird").code == "provider_error"


# --- factory -----------------------------------------------------------------


def test_factory_picks_provider_from_settings(caplog):
    assert build_provider(make_settings(stt_provider="mock")).name == "mock"
    assert build_provider(make_settings(stt_provider="disabled")).name == "disabled"
    openai = build_provider(
        make_settings(stt_provider="openai_compatible", stt_base_url="http://stt.lan:8000")
    )
    assert openai.name == "openai_compatible"
    with caplog.at_level(logging.WARNING, logger="app.stt"):
        unknown = build_provider(make_settings(stt_provider="whisper-cloud"))
        no_url = build_provider(make_settings(stt_provider="openai_compatible"))
    assert unknown.name == "disabled" and no_url.name == "disabled"
    assert "Unknown STT_PROVIDER" in caplog.text and "STT_BASE_URL" in caplog.text
    assert provider_name(make_settings(stt_provider="whisper-cloud")) == "disabled"


# --- openai_compatible -------------------------------------------------------


def _provider(handler, **overrides) -> OpenAICompatibleSTTProvider:
    values = {
        "stt_provider": "openai_compatible",
        "stt_base_url": "http://stt.lan:8000/",
        "stt_model": "Systran/faster-whisper-small",
    }
    values.update(overrides)
    return OpenAICompatibleSTTProvider(
        make_settings(**values), transport=httpx.MockTransport(handler)
    )


def test_transcription_url():
    assert transcription_url("http://a:1") == "http://a:1/v1/audio/transcriptions"
    assert transcription_url("http://a:1/v1/") == "http://a:1/v1/audio/transcriptions"


def test_openai_compatible_sends_multipart_and_parses_json():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["content_type"] = request.headers["content-type"]
        seen["body"] = request.read()
        return httpx.Response(200, json={"text": " Synthetic cough ", "duration": 4.25})

    provider = _provider(handler, stt_api_key="synthetic-key-123")
    result = provider.transcribe(AUDIO, "audio/webm", "hi")

    assert result.text == " Synthetic cough "
    assert result.duration_ms == 4250
    assert seen["url"] == "http://stt.lan:8000/v1/audio/transcriptions"
    assert seen["auth"] == "Bearer synthetic-key-123"
    assert seen["content_type"].startswith("multipart/form-data")
    body = seen["body"]
    for part in (
        b'name="file"; filename="recording.webm"',
        b"Content-Type: audio/webm",
        b'name="model"',
        b"Systran/faster-whisper-small",
        b'name="language"',
        b'name="response_format"',
        b"json",
        b'name="temperature"',
    ):
        assert part in body
    assert AUDIO in body


def test_openai_compatible_without_key_sends_no_authorization_and_default_model():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = request.read()
        return httpx.Response(200, json={"text": "ok"})

    provider = _provider(handler, stt_model="")
    assert provider.transcribe(AUDIO, "audio/mpeg", "en").duration_ms is None
    assert seen["auth"] is None
    assert b"whisper-1" in seen["body"]
    assert b'filename="recording.mp3"' in seen["body"]


def test_openai_compatible_accepts_injected_client():
    client = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"text": "x"}))
    )
    provider = OpenAICompatibleSTTProvider(
        make_settings(stt_provider="openai_compatible", stt_base_url="http://s"), client=client
    )
    assert provider.transcribe(AUDIO, "audio/wav", "en").text == "x"


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx.Response(500, text="internal secret detail"), "provider_error"),
        (httpx.Response(401, json={"error": "bad key"}), "provider_error"),
        (httpx.Response(200, text="not json"), "provider_error"),
        (httpx.Response(200, json={"segments": []}), "provider_error"),
        (httpx.Response(200, json=["text"]), "provider_error"),
    ],
)
def test_openai_compatible_maps_bad_responses(response, code, caplog):
    provider = _provider(lambda request: response)
    with caplog.at_level(logging.WARNING, logger="app.stt"), pytest.raises(STTError) as caught:
        provider.transcribe(AUDIO, "audio/webm", "en")
    assert caught.value.code == code
    assert "secret detail" not in caplog.text and "bad key" not in caplog.text


def test_openai_compatible_timeout_and_network_errors():
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    def refused(request):
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(STTError) as caught:
        _provider(timeout).transcribe(AUDIO, "audio/webm", "en")
    assert caught.value.code == "timeout"
    with pytest.raises(STTError) as caught:
        _provider(refused).transcribe(AUDIO, "audio/webm", "en")
    assert caught.value.code == "provider_error"


def test_openai_compatible_uses_configured_timeout():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["timeout"] = request.extensions.get("timeout")
        return httpx.Response(200, json={"text": "x"})

    _provider(handler, stt_timeout_seconds=7.5).transcribe(AUDIO, "audio/webm", "en")
    assert seen["timeout"]["read"] == 7.5


# --- helpers -----------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "...",
        "Thank you.",
        "thank you",
        "Thanks for watching!",
        "[Music]",
        "धन्यवाद",
        "You",
    ],
)
def test_silence_hallucinations_count_as_no_speech(text):
    assert is_no_speech(text)


@pytest.mark.parametrize(
    "text", ["Thank you, the pain is in my chest", "No", "सिर दर्द", "Music makes my headache worse"]
)
def test_real_answers_are_not_no_speech(text):
    assert not is_no_speech(text)


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("audio/webm", "audio/webm"),
        ("audio/webm;codecs=opus", "audio/webm"),
        ("Audio/OGG; codecs=opus", "audio/ogg"),
        ("audio/x-wav", "audio/x-wav"),
        ("audio/mp4", "audio/mp4"),
    ],
)
def test_audio_type_accepts_parameters(header, expected):
    assert audio_type(header) == expected


@pytest.mark.parametrize(
    "header", [None, "", "video/webm", "application/octet-stream", "audio/flac"]
)
def test_audio_type_refuses_others(header):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as caught:
        audio_type(header)
    assert caught.value.status_code == 415
