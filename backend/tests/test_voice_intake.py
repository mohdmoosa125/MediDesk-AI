"""Voice input API: session voice block, voice consent, intake recordings (patient and
staff-assisted), voice answers, discard, audio retention, clinician dictation, audit."""

import hashlib
import json
import uuid

import httpx
import pytest
from cryptography.fernet import InvalidToken
from fastapi import HTTPException
from sqlalchemy import select

from app.models import AuditEvent, ConsentRecord, IntakeAnswer
from app.models.voice import VoiceTranscript
from app.providers.stt_base import STTError, STTResult
from app.providers.stt_mock import MOCK_TEXTS
from app.providers.stt_openai_compatible import OpenAICompatibleSTTProvider
from app.services import voice_service
from app.services.clock import utcnow
from tests.conftest import make_settings
from tests.factories import make_facility
from tests.intake_helpers import (
    VOICE_AUDIO,
    accept_consent,
    add_encounter_with_code,
    answer,
    enable_voice,
    make_intake,
    record_voice,
    start,
    start_ok,
    voice_consent,
)

EDITED = "Synthetic headache since Monday, worse in the evening"


@pytest.fixture(autouse=True)
def draft_hooks(monkeypatch):
    calls = {"submitted": [], "changed": []}
    monkeypatch.setattr(
        "app.services.drafts.on_intake_submitted",
        lambda db, encounter, settings: calls["submitted"].append(encounter.id),
    )
    monkeypatch.setattr(
        "app.services.drafts.on_answers_changed",
        lambda db, encounter, settings: calls["changed"].append(encounter.id),
    )
    return calls


@pytest.fixture
def setup(db, facility):
    return make_intake(db, facility)


@pytest.fixture
def voice_setup(db, setup):
    enable_voice(db, setup.facility)
    return setup


def _patient(make_client, setup, consent_voice: bool = True, language: str = "en"):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers, language)
    if consent_voice:
        assert voice_consent(client, headers).status_code == 200
    return client, headers


def _transcripts(db, encounter_id):
    db.expire_all()
    return db.scalars(
        select(VoiceTranscript)
        .where(VoiceTranscript.encounter_id == encounter_id)
        .order_by(VoiceTranscript.created_at)
    ).all()


def _voice_consents(db, encounter_id):
    db.expire_all()
    return db.scalars(
        select(ConsentRecord)
        .where(ConsentRecord.encounter_id == encounter_id, ConsentRecord.scope == "voice")
        .order_by(ConsentRecord.created_at)
    ).all()


def _events(db, clinic_id, action=None):
    db.expire_all()
    query = select(AuditEvent).where(AuditEvent.clinic_id == clinic_id)
    if action:
        query = query.where(AuditEvent.action == action)
    return db.scalars(query).all()


def _current(db, encounter_id, question_id):
    db.expire_all()
    return db.scalars(
        select(IntakeAnswer).where(
            IntakeAnswer.encounter_id == encounter_id,
            IntakeAnswer.question_id == question_id,
            IntakeAnswer.superseded_by_id.is_(None),
            IntakeAnswer.voided_at.is_(None),
        )
    ).all()


def _error(response):
    return response.json()["error"]["code"]


def _voice_answer(client, headers, question_id, text, transcript_id):
    return client.put(
        f"/api/v1/intake/answers/{question_id}",
        json={
            "answer_state": "answered",
            "value": {"text": text},
            "voice_transcript_id": transcript_id,
        },
        headers=headers,
    )


class FakeProvider:
    name = "fake"
    model = "fake-1"

    def __init__(self, text="Synthetic fake transcript", duration_ms=3000, error=None):
        self.text, self.duration_ms, self.error = text, duration_ms, error
        self.calls = 0

    def transcribe(self, audio, content_type, language):
        self.calls += 1
        if self.error:
            raise STTError(self.error)
        return STTResult(text=self.text, duration_ms=self.duration_ms, language=language)


def _use(monkeypatch, provider):
    monkeypatch.setattr(voice_service, "build_provider", lambda settings: provider)


# ---------------------------------------------------------------------------
# Session view and voice consent
# ---------------------------------------------------------------------------


def test_session_view_has_voice_block(make_client, setup, db, db_settings):
    client = make_client()
    headers = start_ok(client, setup)
    view = client.get("/api/v1/intake/session", headers=headers).json()
    assert view["voice"] == {
        "enabled": False,
        "consented": None,
        "retain_audio": False,
        "retain_audio_offered": False,
        "max_seconds": db_settings.voice_max_seconds,
    }
    enable_voice(db, setup.facility)
    assert client.get("/api/v1/intake/session", headers=headers).json()["voice"]["enabled"]
    db_settings.stt_provider = "disabled"
    assert not client.get("/api/v1/intake/session", headers=headers).json()["voice"]["enabled"]


def test_voice_consent_needs_intake_consent_and_enabled_voice(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    assert _error(voice_consent(client, headers)) == "voice_disabled"
    enable_voice(db, setup.facility)
    refused = voice_consent(client, headers)
    assert refused.status_code == 409 and _error(refused) == "consent_required"
    accept_consent(client, headers)
    assert voice_consent(client, headers, "maybe").status_code == 422


def test_voice_consent_is_recorded_separately(make_client, voice_setup, db):
    setup = voice_setup
    client, headers = _patient(make_client, setup, consent_voice=False)
    response = voice_consent(client, headers)
    assert response.status_code == 200, response.text
    assert response.json()["voice"]["consented"] is True
    assert response.json()["consent"]["decision"] == "accepted"
    # Same decision again: no new row.
    voice_consent(client, headers)
    db.expire_all()
    rows = db.scalars(
        select(ConsentRecord).where(ConsentRecord.encounter_id == setup.encounter.id)
    ).all()
    assert sorted(r.scope for r in rows) == ["intake", "voice"]
    voice_row = next(r for r in rows if r.scope == "voice")
    assert voice_row.privacy_notice_id == setup.notice.id and voice_row.decision == "accepted"
    events = _events(db, setup.facility.clinic.id, "intake.voice_consent")
    assert len(events) == 1 and events[0].details["decision"] == "accepted"
    assert events[0].actor_type == "patient"


def test_declining_voice_does_not_affect_intake_consent(make_client, voice_setup, db):
    client, headers = _patient(make_client, voice_setup, consent_voice=False)
    declined = voice_consent(client, headers, "declined")
    assert declined.status_code == 200
    assert declined.json()["voice"]["consented"] is False
    assert declined.json()["consent"]["decision"] == "accepted"
    # Typed answers still work; recordings are refused.
    assert answer(client, headers, "q_concern", {"text": EDITED}).status_code == 200
    refused = record_voice(client, headers)
    assert refused.status_code == 409 and _error(refused) == "voice_consent_required"


# ---------------------------------------------------------------------------
# Recording
# ---------------------------------------------------------------------------


def test_record_returns_transcript_and_stores_no_audio(
    make_client, voice_setup, db, db_settings, tmp_path
):
    setup = voice_setup
    db_settings.voice_audio_dir = str(tmp_path)  # retention flag is off: still nothing written
    client, headers = _patient(make_client, setup)

    response = record_voice(client, headers, language="hi")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["text"] == MOCK_TEXTS["hi"]
    assert body["status"] == "completed" and body["duration_ms"] >= 1000
    [row] = _transcripts(db, setup.encounter.id)
    assert str(row.id) == body["transcript_id"]
    assert row.status == "completed" and row.transcript == MOCK_TEXTS["hi"]
    assert row.purpose == "intake_answer" and row.user_id is None
    assert row.question_id == "q_concern" and row.language == "hi"
    assert row.provider == "mock" and row.model == "mock-stt-1"
    assert row.audio_content_type == "audio/webm"
    assert row.audio_bytes == len(VOICE_AUDIO)
    assert row.audio_sha256 == hashlib.sha256(VOICE_AUDIO).hexdigest()
    assert row.audio_path is None and row.latency_ms is not None
    assert list(tmp_path.iterdir()) == []


def test_record_defaults_to_session_language(make_client, voice_setup):
    client, headers = _patient(make_client, voice_setup, language="hi")
    assert record_voice(client, headers).json()["text"] == MOCK_TEXTS["hi"]


def test_recording_needs_token_enabled_voice_and_consent(make_client, setup, db, db_settings):
    client = make_client()
    assert record_voice(client, {}).status_code == 401
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    disabled = record_voice(client, headers)
    assert disabled.status_code == 403 and _error(disabled) == "voice_disabled"
    enable_voice(db, setup.facility)
    no_consent = record_voice(client, headers)
    assert no_consent.status_code == 409 and _error(no_consent) == "voice_consent_required"
    voice_consent(client, headers)
    db_settings.stt_provider = "disabled"
    assert _error(record_voice(client, headers)) == "voice_disabled"
    db_settings.stt_provider = "mock"
    assert record_voice(client, headers).status_code == 200


def test_recording_needs_intake_consent(make_client, voice_setup):
    client = make_client()
    headers = start_ok(client, voice_setup)
    refused = record_voice(client, headers)
    assert refused.status_code == 409 and _error(refused) == "consent_required"


@pytest.mark.parametrize(
    ("kwargs", "status", "code"),
    [
        ({"content_type": "video/webm"}, 415, "unsupported_audio"),
        ({"content_type": "application/octet-stream"}, 415, "unsupported_audio"),
        ({"question_id": "q_urgent"}, 422, "voice_not_allowed"),
        ({"question_id": "q_onset"}, 422, "voice_not_allowed"),
        ({"language": "ta"}, 422, "language_not_available"),
        ({"audio": b"\x01" * 500}, 422, "audio_too_short"),
        ({"audio": b""}, 422, "audio_too_short"),
        ({"audio": b"\x00" * 5000}, 422, "no_speech"),
    ],
)
def test_recording_errors(make_client, voice_setup, kwargs, status, code):
    client, headers = _patient(make_client, voice_setup)
    response = record_voice(client, headers, **kwargs)
    assert response.status_code == status, response.text
    assert _error(response) == code


def test_unknown_question_is_404(make_client, voice_setup):
    client, headers = _patient(make_client, voice_setup)
    assert record_voice(client, headers, question_id="q_nope").status_code == 404


@pytest.mark.parametrize("content_type", ["audio/ogg;codecs=opus", "audio/mp4", "audio/x-wav"])
def test_accepted_audio_types(make_client, voice_setup, content_type):
    client, headers = _patient(make_client, voice_setup)
    assert record_voice(client, headers, content_type=content_type).status_code == 200


def test_too_large_audio_is_413(make_client, voice_setup, db, db_settings):
    db_settings.voice_max_bytes = 2000
    client, headers = _patient(make_client, voice_setup)
    response = record_voice(client, headers, audio=b"\x01" * 3000)
    assert response.status_code == 413 and _error(response) == "audio_too_large"
    # Streamed without Content-Length: refused while reading.
    streamed = client.post(
        "/api/v1/intake/voice/q_concern",
        content=iter([b"\x01" * 1500, b"\x01" * 1500]),
        headers={**headers, "Content-Type": "audio/webm"},
    )
    assert streamed.status_code == 413
    assert _transcripts(db, voice_setup.encounter.id) == []


def test_failed_transcription_is_stored_as_failed(make_client, voice_setup, db):
    client, headers = _patient(make_client, voice_setup)
    response = record_voice(client, headers, audio=b"\x00" * 5000)
    assert response.status_code == 422
    [row] = _transcripts(db, voice_setup.encounter.id)
    assert row.status == "failed" and row.error_code == "no_speech" and row.transcript is None
    [event] = _events(db, voice_setup.facility.clinic.id, "voice.transcribed")
    assert event.details["outcome"] == "no_speech"


@pytest.mark.parametrize(
    ("provider", "status", "code"),
    [
        (FakeProvider(text="Thank you."), 422, "no_speech"),
        (FakeProvider(text="  [Music]  "), 422, "no_speech"),
        (FakeProvider(duration_ms=400), 422, "audio_too_short"),
        (FakeProvider(duration_ms=60_000), 413, "audio_too_large"),
        (FakeProvider(error="timeout"), 502, "stt_failed"),
        (FakeProvider(error="provider_error"), 502, "stt_failed"),
    ],
)
def test_provider_outcomes(make_client, voice_setup, db, monkeypatch, provider, status, code):
    _use(monkeypatch, provider)
    client, headers = _patient(make_client, voice_setup)
    response = record_voice(client, headers)
    assert response.status_code == status and _error(response) == code
    if code == "stt_failed":
        assert response.json()["error"]["message"] == voice_service.STT_FAILED_MESSAGE
    [row] = _transcripts(db, voice_setup.encounter.id)
    assert row.status == "failed" and row.transcript is None


def test_provider_crash_is_stt_failed(make_client, voice_setup, monkeypatch):
    class Broken(FakeProvider):
        def transcribe(self, audio, content_type, language):
            raise RuntimeError("Synthetic patient text in an exception")

    _use(monkeypatch, Broken())
    client, headers = _patient(make_client, voice_setup)
    response = record_voice(client, headers)
    assert response.status_code == 502 and _error(response) == "stt_failed"


def test_openai_compatible_end_to_end_with_mock_transport(
    make_client, voice_setup, db, db_settings, monkeypatch
):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(500, text="boom")
        if len(calls) == 2:
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={"text": "Synthetic sore throat", "duration": 2.5})

    settings = make_settings(stt_provider="openai_compatible", stt_base_url="http://stt.lan")
    provider = OpenAICompatibleSTTProvider(settings, transport=httpx.MockTransport(handler))
    _use(monkeypatch, provider)
    client, headers = _patient(make_client, voice_setup)

    assert _error(record_voice(client, headers)) == "stt_failed"
    assert _error(record_voice(client, headers)) == "stt_failed"
    ok = record_voice(client, headers)
    assert ok.status_code == 200
    assert ok.json()["text"] == "Synthetic sore throat" and ok.json()["duration_ms"] == 2500
    rows = _transcripts(db, voice_setup.encounter.id)
    assert [r.error_code for r in rows] == ["provider_error", "timeout", None]
    assert rows[-1].provider == "openai_compatible"


def test_thirty_recordings_per_session(make_client, voice_setup, db):
    setup = voice_setup
    client, headers = _patient(make_client, setup)
    assert record_voice(client, headers).status_code == 200
    [first] = _transcripts(db, setup.encounter.id)
    for _ in range(29):
        db.add(
            VoiceTranscript(
                id=uuid.uuid4(),
                clinic_id=first.clinic_id,
                encounter_id=first.encounter_id,
                intake_session_id=first.intake_session_id,
                purpose="intake_answer",
                question_id="q_concern",
                language="en",
                provider="mock",
                status="failed",
                error_code="no_speech",
                audio_bytes=1,
            )
        )
    db.commit()
    blocked = record_voice(client, headers)
    assert blocked.status_code == 429 and _error(blocked) == "rate_limited"


# ---------------------------------------------------------------------------
# Voice answers
# ---------------------------------------------------------------------------


def test_voice_answer_saved_with_input_mode_voice(make_client, voice_setup, db, monkeypatch):
    setup = voice_setup
    evaluated = []
    from app.services import safety_rules

    original = safety_rules.evaluate_answer

    def spy(db_, encounter, answer_row, settings, **kwargs):
        evaluated.append(answer_row.input_mode)
        return original(db_, encounter, answer_row, settings, **kwargs)

    monkeypatch.setattr(safety_rules, "evaluate_answer", spy)
    client, headers = _patient(make_client, setup)
    transcript_id = record_voice(client, headers).json()["transcript_id"]

    # The patient edited the transcript before confirming: the edited text is saved.
    response = _voice_answer(client, headers, "q_concern", EDITED, transcript_id)

    assert response.status_code == 200, response.text
    [row] = _current(db, setup.encounter.id, "q_concern")
    assert row.input_mode == "voice" and str(row.voice_transcript_id) == transcript_id
    assert row.value == {"text": EDITED}
    [transcript] = _transcripts(db, setup.encounter.id)
    assert transcript.status == "used" and transcript.used_at is not None
    assert evaluated == ["voice"]
    view = client.get("/api/v1/intake/session", headers=headers).json()
    assert view["answers"]["q_concern"]["input_mode"] == "voice"
    [saved] = _events(db, setup.facility.clinic.id, "intake.answer_saved")
    assert saved.details["input_mode"] == "voice"
    assert saved.details["voice_transcript_id"] == transcript_id


def test_retry_of_same_voice_answer_adds_no_row(make_client, voice_setup, db):
    setup = voice_setup
    client, headers = _patient(make_client, setup)
    transcript_id = record_voice(client, headers).json()["transcript_id"]
    first = _voice_answer(client, headers, "q_concern", EDITED, transcript_id)
    again = _voice_answer(client, headers, "q_concern", EDITED, transcript_id)
    assert again.status_code == 200
    assert again.json()["answer_id"] == first.json()["answer_id"]
    # Further editing of the same recording's text is allowed (new row, same transcript).
    edited = _voice_answer(client, headers, "q_concern", EDITED + " today", transcript_id)
    assert edited.status_code == 200 and edited.json()["answer_id"] != first.json()["answer_id"]
    [row] = _current(db, setup.encounter.id, "q_concern")
    assert str(row.voice_transcript_id) == transcript_id


def test_transcript_reuse_is_refused(make_client, voice_setup, db):
    setup = voice_setup
    client, headers = _patient(make_client, setup)
    transcript_id = record_voice(client, headers).json()["transcript_id"]
    assert _voice_answer(client, headers, "q_concern", EDITED, transcript_id).status_code == 200
    # A typed change replaces it; the old recording cannot be used again.
    assert answer(client, headers, "q_concern", {"text": "Typed instead"}).status_code == 200
    reused = _voice_answer(client, headers, "q_concern", EDITED, transcript_id)
    assert reused.status_code == 409 and _error(reused) == "voice_transcript_unavailable"
    # Nor for another question.
    other = _voice_answer(client, headers, "q_associated", EDITED, transcript_id)
    assert other.status_code == 422 and _error(other) == "invalid_voice_transcript"


def test_voice_answer_checks_transcript(make_client, voice_setup, db):
    setup = voice_setup
    client, headers = _patient(make_client, setup)
    transcript_id = record_voice(client, headers).json()["transcript_id"]

    unknown = _voice_answer(client, headers, "q_concern", EDITED, str(uuid.uuid4()))
    assert unknown.status_code == 422 and _error(unknown) == "invalid_voice_transcript"
    malformed = _voice_answer(client, headers, "q_concern", EDITED, "not-a-uuid")
    assert malformed.status_code == 422
    dont_know = client.put(
        "/api/v1/intake/answers/q_concern",
        json={"answer_state": "dont_know", "value": None, "voice_transcript_id": transcript_id},
        headers=headers,
    )
    assert dont_know.status_code == 422 and _error(dont_know) == "invalid_voice_transcript"

    # Another patient's session cannot use this transcript.
    _encounter, other_session = add_encounter_with_code(db, setup)
    other = make_client()
    started = start(other, other_session.code)
    assert started.status_code == 200, started.text
    other_headers = {"X-Intake-Token": started.json()["intake_token"]}
    accept_consent(other, other_headers)
    foreign = _voice_answer(other, other_headers, "q_concern", EDITED, transcript_id)
    assert foreign.status_code == 422 and _error(foreign) == "invalid_voice_transcript"

    # Discarded and failed transcripts cannot be used.
    assert client.post(
        f"/api/v1/intake/voice-transcripts/{transcript_id}/discard", headers=headers
    ).json() == {"status": "discarded"}
    gone = _voice_answer(client, headers, "q_concern", EDITED, transcript_id)
    assert gone.status_code == 409 and _error(gone) == "voice_transcript_unavailable"
    record_voice(client, headers, audio=b"\x00" * 5000)
    failed = _transcripts(db, setup.encounter.id)[-1]
    assert failed.status == "failed"
    refused = _voice_answer(client, headers, "q_concern", EDITED, str(failed.id))
    assert refused.status_code == 409
    assert _current(db, setup.encounter.id, "q_concern") == []


def test_same_text_by_voice_is_not_a_new_answer(make_client, voice_setup, db):
    setup = voice_setup
    client, headers = _patient(make_client, setup)
    typed = answer(client, headers, "q_concern", {"text": EDITED})
    transcript_id = record_voice(client, headers).json()["transcript_id"]
    same = _voice_answer(client, headers, "q_concern", EDITED, transcript_id)
    assert same.status_code == 200 and same.json()["answer_id"] == typed.json()["answer_id"]
    [row] = _current(db, setup.encounter.id, "q_concern")
    assert row.input_mode == "typed"
    assert _transcripts(db, setup.encounter.id)[0].status == "used"


def test_typed_answers_stay_typed(make_client, voice_setup, db):
    client, headers = _patient(make_client, voice_setup)
    answer(client, headers, "q_concern", {"text": EDITED})
    [row] = _current(db, voice_setup.encounter.id, "q_concern")
    assert row.input_mode == "typed" and row.voice_transcript_id is None


# ---------------------------------------------------------------------------
# Discard, submit, end
# ---------------------------------------------------------------------------


def test_patient_discard(make_client, voice_setup, db):
    setup = voice_setup
    client, headers = _patient(make_client, setup)
    transcript_id = record_voice(client, headers).json()["transcript_id"]
    url = f"/api/v1/intake/voice-transcripts/{transcript_id}/discard"
    assert client.post(url, headers=headers).json() == {"status": "discarded"}
    assert client.post(url, headers=headers).json() == {"status": "discarded"}
    [row] = _transcripts(db, setup.encounter.id)
    assert row.status == "discarded" and row.transcript is None
    [event] = _events(db, setup.facility.clinic.id, "voice.discarded")
    assert event.details["reason"] == "speaker" and event.actor_type == "patient"

    used_id = record_voice(client, headers).json()["transcript_id"]
    _voice_answer(client, headers, "q_concern", EDITED, used_id)
    used = client.post(f"/api/v1/intake/voice-transcripts/{used_id}/discard", headers=headers)
    assert used.status_code == 409 and _error(used) == "cannot_discard"
    missing = client.post(
        f"/api/v1/intake/voice-transcripts/{uuid.uuid4()}/discard", headers=headers
    )
    assert missing.status_code == 404
    assert client.post(url).status_code == 401


def test_other_session_cannot_discard(make_client, voice_setup, db):
    setup = voice_setup
    client, headers = _patient(make_client, setup)
    transcript_id = record_voice(client, headers).json()["transcript_id"]
    # Same encounter, new staff-assisted session (the patient session is cancelled).
    staff = make_client(setup.facility.staff)
    started = staff.post(
        "/api/v1/intake/staff-start",
        json={"encounter_id": str(setup.encounter.id), "respondent": "patient"},
    )
    staff_headers = {"X-Intake-Token": started.json()["intake_token"]}
    response = staff.post(
        f"/api/v1/intake/voice-transcripts/{transcript_id}/discard", headers=staff_headers
    )
    assert response.status_code == 404


def test_submit_discards_unconfirmed_transcripts(make_client, voice_setup, db):
    setup = voice_setup
    client, headers = _patient(make_client, setup)
    used_id = record_voice(client, headers).json()["transcript_id"]
    _voice_answer(client, headers, "q_concern", EDITED, used_id)
    record_voice(client, headers, question_id="q_associated")
    answer(client, headers, "q_meds_any", None, "dont_know")
    answer(client, headers, "q_allergy_any", None, "dont_know")
    submitted = client.post("/api/v1/intake/submit", headers=headers)
    assert submitted.status_code == 200, submitted.text
    rows = {r.question_id: r for r in _transcripts(db, setup.encounter.id)}
    assert rows["q_concern"].status == "used"
    assert rows["q_associated"].status == "discarded" and rows["q_associated"].transcript is None
    [event] = _events(db, setup.facility.clinic.id, "voice.discarded")
    assert event.details["reason"] == "unused"


def test_end_discards_unconfirmed_transcripts(make_client, voice_setup, db):
    client, headers = _patient(make_client, voice_setup)
    record_voice(client, headers)
    assert client.post("/api/v1/intake/end", headers=headers).status_code == 200
    [row] = _transcripts(db, voice_setup.encounter.id)
    assert row.status == "discarded"


# ---------------------------------------------------------------------------
# Audio retention
# ---------------------------------------------------------------------------


def test_retention_writes_audio_when_enabled_configured_and_consented(
    make_client, setup, db, db_settings, tmp_path
):
    enable_voice(db, setup.facility, retain_audio=True)
    db_settings.voice_audio_dir = str(tmp_path)
    client, headers = _patient(make_client, setup)
    assert client.get("/api/v1/intake/session", headers=headers).json()["voice"]["retain_audio"]

    transcript_id = record_voice(client, headers).json()["transcript_id"]

    [row] = _transcripts(db, setup.encounter.id)
    month = utcnow().strftime("%Y-%m")
    expected = f"{setup.facility.clinic.id}/{month}/{transcript_id}.webm.enc"
    assert row.audio_path == expected
    # D-7: stored encrypted; only the server's key turns it back into the recording.
    stored = (tmp_path / expected).read_bytes()
    assert stored != VOICE_AUDIO and VOICE_AUDIO not in stored
    assert voice_service.decrypt_audio(stored, db_settings) == VOICE_AUDIO
    assert voice_service.read_retained_audio(db_settings, row) == VOICE_AUDIO
    [event] = _events(db, setup.facility.clinic.id, "voice.transcribed")
    assert event.details["audio_retained"] is True
    [consent] = _voice_consents(db, setup.encounter.id)
    assert consent.retain_audio is True

    # Discarding deletes the retained file.
    client.post(f"/api/v1/intake/voice-transcripts/{transcript_id}/discard", headers=headers)
    assert not (tmp_path / expected).exists()
    assert _transcripts(db, setup.encounter.id)[0].audio_path is None


def test_declining_voice_later_deletes_retained_audio(
    make_client, setup, db, db_settings, tmp_path
):
    enable_voice(db, setup.facility, retain_audio=True)
    db_settings.voice_audio_dir = str(tmp_path)
    client, headers = _patient(make_client, setup)
    used_id = record_voice(client, headers).json()["transcript_id"]
    _voice_answer(client, headers, "q_concern", EDITED, used_id)
    pending_id = record_voice(client, headers, question_id="q_associated").json()["transcript_id"]
    assert len(list(tmp_path.rglob("*.webm.enc"))) == 2

    assert voice_consent(client, headers, "declined").status_code == 200

    assert list(tmp_path.rglob("*.enc")) == []
    rows = {str(r.id): r for r in _transcripts(db, setup.encounter.id)}
    assert rows[used_id].status == "used" and rows[used_id].audio_path is None
    assert rows[pending_id].status == "discarded"
    [event] = [
        e
        for e in _events(db, setup.facility.clinic.id, "intake.voice_consent")
        if e.details["decision"] == "declined"
    ]
    assert event.details["audio_deleted"] == 1
    # The confirmed answer itself is kept.
    assert _current(db, setup.encounter.id, "q_concern")[0].value == {"text": EDITED}


def test_retention_flag_without_directory_writes_nothing(make_client, setup, db, db_settings):
    enable_voice(db, setup.facility, retain_audio=True)
    db_settings.voice_audio_dir = ""
    client, headers = _patient(make_client, setup)
    assert not client.get("/api/v1/intake/session", headers=headers).json()["voice"]["retain_audio"]
    assert record_voice(client, headers).status_code == 200
    assert _transcripts(db, setup.encounter.id)[0].audio_path is None


def test_failed_transcription_is_never_retained(make_client, setup, db, db_settings, tmp_path):
    enable_voice(db, setup.facility, retain_audio=True)
    db_settings.voice_audio_dir = str(tmp_path)
    client, headers = _patient(make_client, setup)
    record_voice(client, headers, audio=b"\x00" * 5000)
    assert list(tmp_path.rglob("*")) == []


def test_consent_given_while_not_retaining_is_never_retained(
    make_client, setup, db, db_settings, tmp_path
):
    """D-6 (clinical-safety S-20): the patient accepts voice while recordings are not kept;
    the admin then turns retention on; later recordings are still not kept."""
    enable_voice(db, setup.facility, retain_audio=False)
    db_settings.voice_audio_dir = str(tmp_path)
    client, headers = _patient(make_client, setup)
    [consent] = _voice_consents(db, setup.encounter.id)
    assert consent.decision == "accepted" and consent.retain_audio is False

    setup.facility.clinic.voice_retain_audio = True
    db.commit()
    assert record_voice(client, headers).status_code == 200

    assert _transcripts(db, setup.encounter.id)[0].audio_path is None
    assert list(tmp_path.rglob("*")) == []
    [event] = _events(db, setup.facility.clinic.id, "voice.transcribed")
    assert event.details["audio_retained"] is False


def test_retention_switched_off_after_consent_stops_retaining(
    make_client, setup, db, db_settings, tmp_path
):
    enable_voice(db, setup.facility, retain_audio=True)
    db_settings.voice_audio_dir = str(tmp_path)
    client, headers = _patient(make_client, setup)
    assert _voice_consents(db, setup.encounter.id)[0].retain_audio is True

    setup.facility.clinic.voice_retain_audio = False
    db.commit()
    assert record_voice(client, headers).status_code == 200
    assert _transcripts(db, setup.encounter.id)[0].audio_path is None
    assert list(tmp_path.rglob("*")) == []


def test_consent_records_what_the_patient_was_told(make_client, setup, db, db_settings, tmp_path):
    """retain_audio on the voice consent = Facility retains audio AND a folder is set (the
    session view shows the same flag before the patient decides)."""
    enable_voice(db, setup.facility, retain_audio=True)
    db_settings.voice_audio_dir = ""
    client, headers = _patient(make_client, setup)
    assert _voice_consents(db, setup.encounter.id)[0].retain_audio is False

    # Re-accepting after the disclosure changed records a new consent with the new flag.
    db_settings.voice_audio_dir = str(tmp_path)
    view = client.get("/api/v1/intake/session", headers=headers).json()["voice"]
    # Their existing consent said "deleted"; the new disclosure would say "kept".
    assert view["retain_audio"] is False and view["retain_audio_offered"] is True
    assert voice_consent(client, headers).status_code == 200
    consents = _voice_consents(db, setup.encounter.id)
    assert [c.retain_audio for c in consents] == [False, True]
    # Re-sending the same decision with the same disclosure adds nothing.
    assert voice_consent(client, headers).status_code == 200
    assert len(_voice_consents(db, setup.encounter.id)) == 2
    assert record_voice(client, headers).status_code == 200
    assert _transcripts(db, setup.encounter.id)[0].audio_path is not None

    assert voice_consent(client, headers, "declined").status_code == 200
    declined = _voice_consents(db, setup.encounter.id)[-1]
    assert declined.decision == "declined" and declined.retain_audio is False
    events = _events(db, setup.facility.clinic.id, "intake.voice_consent")
    assert sorted(e.details["retain_audio"] for e in events) == [False, False, True]


# ---------------------------------------------------------------------------
# Retained audio: encryption and deletion after VOICE_RETAIN_HOURS (D-7)
# ---------------------------------------------------------------------------


def _retained(make_client, setup, db, db_settings, tmp_path, count=1):
    enable_voice(db, setup.facility, retain_audio=True)
    db_settings.voice_audio_dir = str(tmp_path)
    client, headers = _patient(make_client, setup)
    ids = []
    for question_id in ("q_concern", "q_associated")[:count]:
        response = record_voice(client, headers, question_id=question_id)
        assert response.status_code == 200, response.text
        ids.append(response.json()["transcript_id"])
    return client, headers, ids


def _age(db, transcript_id, hours):
    from datetime import timedelta

    row = db.get(VoiceTranscript, uuid.UUID(transcript_id))
    row.created_at = utcnow() - timedelta(hours=hours)
    db.commit()


def test_audio_key_is_separate_from_mfa_and_supports_rotation():
    from app.services import mfa

    old = make_settings(mfa_encryption_key="old-key-" + "a" * 40)
    new = make_settings(mfa_encryption_key="new-key-" + "b" * 40)
    rotating = make_settings(
        mfa_encryption_key="new-key-" + "b" * 40,
        mfa_encryption_key_previous="old-key-" + "a" * 40,
    )
    token = voice_service.encrypt_audio(VOICE_AUDIO, old)
    assert voice_service.decrypt_audio(token, rotating) == VOICE_AUDIO
    with pytest.raises(ValueError):
        voice_service.decrypt_audio(token, new)
    # A context prefix keeps the audio key different from the TOTP-secret key.
    with pytest.raises(InvalidToken):
        mfa._fernet(old).decrypt(token)


def test_production_never_falls_back_to_a_development_key():
    # model_copy skips validation (a real production config without the key never starts).
    settings = make_settings().model_copy(update={"app_env": "production"})
    with pytest.raises(RuntimeError):
        voice_service.encrypt_audio(VOICE_AUDIO, settings)


def test_retained_audio_is_deleted_after_retain_hours(
    make_client, setup, db, db_settings, tmp_path
):
    db_settings.voice_retain_hours = 72
    client, headers, [old_id, fresh_id] = _retained(
        make_client, setup, db, db_settings, tmp_path, count=2
    )
    # The old recording was confirmed as an answer: its audio is still deleted.
    assert _voice_answer(client, headers, "q_concern", EDITED, old_id).status_code == 200
    _age(db, old_id, 73)
    _age(db, fresh_id, 71)
    rows = {str(r.id): r for r in _transcripts(db, setup.encounter.id)}
    old_file = tmp_path / rows[old_id].audio_path
    fresh_file = tmp_path / rows[fresh_id].audio_path

    assert voice_service.purge_retained_audio(db, db_settings) >= 1
    db.commit()

    rows = {str(r.id): r for r in _transcripts(db, setup.encounter.id)}
    assert rows[old_id].audio_path is None and not old_file.exists()
    assert rows[old_id].status == "used"  # the confirmed answer is untouched
    assert rows[fresh_id].audio_path is not None and fresh_file.exists()
    [event] = _events(db, setup.facility.clinic.id, "voice.audio_deleted")
    assert event.actor_type == "system"
    assert event.details == {
        "reason": "retention_expired",
        "retain_hours": 72,
        "count": 1,
        "transcript_ids": [old_id],
    }
    assert _current(db, setup.encounter.id, "q_concern")[0].value == {"text": EDITED}


def test_purge_without_audio_dir_keeps_the_path(make_client, setup, db, db_settings, tmp_path):
    _client, _headers, [transcript_id] = _retained(make_client, setup, db, db_settings, tmp_path)
    _age(db, transcript_id, 100)
    unset = db_settings.model_copy(update={"voice_audio_dir": ""})
    assert voice_service.purge_retained_audio(db, unset) == 0
    db.commit()
    # Not forgotten: the next run with the folder configured deletes it.
    assert _transcripts(db, setup.encounter.id)[0].audio_path is not None
    assert voice_service.purge_retained_audio(db, db_settings) >= 1
    db.commit()
    assert _transcripts(db, setup.encounter.id)[0].audio_path is None


def test_housekeeping_runs_both_cleanups(make_client, setup, db, db_settings, tmp_path):
    client, headers, [kept_id, stale_id] = _retained(
        make_client, setup, db, db_settings, tmp_path, count=2
    )
    assert _voice_answer(client, headers, "q_concern", EDITED, kept_id).status_code == 200
    _age(db, stale_id, 25)  # unconfirmed for > 24 h: discarded (audio goes with it)
    _age(db, kept_id, 80)  # confirmed, > 72 h: only the audio is deleted
    result = voice_service.run_housekeeping(db, db_settings)
    db.commit()
    assert result.stale_discarded >= 1 and result.audio_deleted >= 1
    rows = {str(r.id): r for r in _transcripts(db, setup.encounter.id)}
    assert rows[stale_id].status == "discarded" and rows[stale_id].audio_path is None
    assert rows[kept_id].status == "used" and rows[kept_id].audio_path is None
    assert list(tmp_path.rglob("*.enc")) == []


def test_voice_cleanup_script(make_client, setup, db, db_engine, db_settings, tmp_path):
    from sqlalchemy.orm import sessionmaker

    from scripts import voice_cleanup

    _client, _headers, [transcript_id] = _retained(make_client, setup, db, db_settings, tmp_path)
    _age(db, transcript_id, 30)
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)

    result = voice_cleanup.cleanup(factory, db_settings)

    assert result.stale_discarded >= 1
    [row] = _transcripts(db, setup.encounter.id)
    assert row.status == "discarded" and row.audio_path is None
    assert list(tmp_path.rglob("*.enc")) == []
    # Nothing left: a second run does nothing for this Facility.
    voice_cleanup.cleanup(factory, db_settings)
    assert len(_events(db, setup.facility.clinic.id, "voice.discarded")) == 1


# ---------------------------------------------------------------------------
# Staff-assisted intake
# ---------------------------------------------------------------------------


def test_staff_assisted_recording_records_staff_user(make_client, voice_setup, db):
    setup = voice_setup
    staff = make_client(setup.facility.staff)
    started = staff.post(
        "/api/v1/intake/staff-start",
        json={"encounter_id": str(setup.encounter.id), "respondent": "patient"},
    )
    headers = {"X-Intake-Token": started.json()["intake_token"]}
    accept_consent(staff, headers)
    assert voice_consent(staff, headers).status_code == 200
    transcript_id = record_voice(staff, headers).json()["transcript_id"]
    assert _voice_answer(staff, headers, "q_concern", EDITED, transcript_id).status_code == 200

    [row] = _transcripts(db, setup.encounter.id)
    assert row.user_id == setup.facility.staff.id and row.purpose == "staff_entry"
    [event] = _events(db, setup.facility.clinic.id, "voice.transcribed")
    assert event.actor_type == "staff" and event.actor_user_id == setup.facility.staff.id
    [answer_row] = _current(db, setup.encounter.id, "q_concern")
    assert answer_row.input_mode == "voice"
    assert answer_row.entered_by_staff_id == setup.facility.staff.id
    voice_consent_row = db.scalars(
        select(ConsentRecord).where(
            ConsentRecord.encounter_id == setup.encounter.id, ConsentRecord.scope == "voice"
        )
    ).one()
    assert voice_consent_row.staff_user_id == setup.facility.staff.id
    # The staff member can also discard their own transcripts through the staff endpoint.
    second = record_voice(staff, headers, question_id="q_associated").json()["transcript_id"]
    assert staff.post(f"/api/v1/voice-transcripts/{second}/discard").json() == {
        "status": "discarded"
    }


# ---------------------------------------------------------------------------
# Clinician dictation
# ---------------------------------------------------------------------------


def _dictate(
    client,
    encounter_id,
    audio=VOICE_AUDIO,
    query="purpose=clinician_note&language=en",
    content_type="audio/webm",
):
    return client.post(
        f"/api/v1/encounters/{encounter_id}/voice?{query}",
        content=audio,
        headers={"Content-Type": content_type},
    )


def test_clinician_dictation(make_client, voice_setup, db, db_settings, tmp_path):
    setup = voice_setup
    setup.facility.clinic.voice_retain_audio = True
    db.commit()
    db_settings.voice_audio_dir = str(tmp_path)
    clinician = make_client(setup.facility.clinician)

    response = _dictate(clinician, setup.encounter.id)

    assert response.status_code == 200, response.text
    assert response.json()["text"] == MOCK_TEXTS["en"]
    [row] = _transcripts(db, setup.encounter.id)
    assert row.purpose == "clinician_note" and row.user_id == setup.facility.clinician.id
    assert row.intake_session_id is None and row.question_id is None
    # The clinician's dictation is never retained, and needs no patient consent.
    assert row.audio_path is None and list(tmp_path.rglob("*")) == []
    default = _dictate(clinician, setup.encounter.id, query="")
    assert default.status_code == 200


def test_clinician_dictation_errors(make_client, setup, db):
    clinician = make_client(setup.facility.clinician)
    disabled = _dictate(clinician, setup.encounter.id)
    assert disabled.status_code == 403 and _error(disabled) == "voice_disabled"
    enable_voice(db, setup.facility)
    assert _dictate(make_client(setup.facility.staff), setup.encounter.id).status_code == 403
    assert _dictate(make_client(setup.facility.admin), setup.encounter.id).status_code == 403
    assert _dictate(make_client(), setup.encounter.id).status_code == 401
    bad_purpose = _dictate(clinician, setup.encounter.id, query="purpose=intake_answer")
    assert bad_purpose.status_code == 422 and _error(bad_purpose) == "invalid_purpose"
    bad_language = _dictate(clinician, setup.encounter.id, query="language=ta")
    assert _error(bad_language) == "language_not_available"
    assert _error(_dictate(clinician, setup.encounter.id, content_type="text/plain")) == (
        "unsupported_audio"
    )
    assert _dictate(clinician, uuid.uuid4()).status_code == 404


def test_clinician_dictation_is_facility_scoped(make_client, voice_setup, db):
    other = make_facility(db)
    other.clinic.voice_enabled = True
    db.commit()
    response = _dictate(make_client(other.clinician), voice_setup.encounter.id)
    assert response.status_code == 404
    assert _transcripts(db, voice_setup.encounter.id) == []


def test_staff_discard_own_transcripts_only(make_client, voice_setup, db):
    setup = voice_setup
    clinician = make_client(setup.facility.clinician)
    transcript_id = _dictate(clinician, setup.encounter.id).json()["transcript_id"]
    url = f"/api/v1/voice-transcripts/{transcript_id}/discard"
    assert make_client(setup.facility.approver).post(url).status_code == 404
    other = make_facility(db)
    assert make_client(other.clinician).post(url).status_code == 404
    assert make_client().post(url).status_code == 401
    assert clinician.post(url).json() == {"status": "discarded"}
    [row] = _transcripts(db, setup.encounter.id)
    assert row.status == "discarded" and row.transcript is None


def test_use_clinician_transcript_helper(make_client, voice_setup, db):
    from app.api.deps import CurrentUser

    setup = voice_setup
    clinician = make_client(setup.facility.clinician)
    transcript_id = uuid.UUID(_dictate(clinician, setup.encounter.id).json()["transcript_id"])
    current = CurrentUser(user=setup.facility.clinician, session=None, clinic=setup.facility.clinic)
    other = CurrentUser(user=setup.facility.approver, session=None, clinic=setup.facility.clinic)
    with pytest.raises(HTTPException) as caught:
        voice_service.use_clinician_transcript(db, other, setup.encounter.id, transcript_id)
    assert caught.value.status_code == 422
    db.rollback()
    used = voice_service.use_clinician_transcript(db, current, setup.encounter.id, transcript_id)
    db.commit()
    assert used.status == "used"
    with pytest.raises(HTTPException) as caught:
        voice_service.use_clinician_transcript(db, current, setup.encounter.id, transcript_id)
    assert caught.value.status_code == 409
    db.rollback()


# ---------------------------------------------------------------------------
# Audit and privacy
# ---------------------------------------------------------------------------


def test_audit_never_contains_transcript_or_answer_text(make_client, voice_setup, db):
    setup = voice_setup
    client, headers = _patient(make_client, setup)
    transcript_id = record_voice(client, headers).json()["transcript_id"]
    _voice_answer(client, headers, "q_concern", EDITED, transcript_id)
    hindi_id = record_voice(client, headers, "q_associated", language="hi").json()["transcript_id"]
    client.post(f"/api/v1/intake/voice-transcripts/{hindi_id}/discard", headers=headers)
    _dictate(make_client(setup.facility.clinician), setup.encounter.id)

    events = _events(db, setup.facility.clinic.id)
    transcribed = [e for e in events if e.action == "voice.transcribed"]
    assert len(transcribed) == 3
    assert set(transcribed[0].details) >= {
        "purpose",
        "question_id",
        "provider",
        "duration_ms",
        "audio_bytes",
        "outcome",
    }
    assert {e.details["purpose"] for e in transcribed} == {"intake_answer", "clinician_note"}
    dumped = json.dumps([e.details for e in events], ensure_ascii=False)
    for secret in (MOCK_TEXTS["en"], MOCK_TEXTS["hi"], EDITED):
        assert secret not in dumped


def test_staff_screens_show_intake_consent_not_a_later_voice_decline(make_client, voice_setup, db):
    """Regression: the encounter detail and review read the latest *intake* consent only."""
    client, headers = _patient(make_client, voice_setup, consent_voice=False)
    assert voice_consent(client, headers, "declined").status_code == 200
    staff = make_client(voice_setup.facility.staff)
    detail = staff.get(f"/api/v1/encounters/{voice_setup.encounter.id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["consent"]["decision"] == "accepted"


def test_stale_unconfirmed_transcripts_are_discarded(make_client, voice_setup, db, db_settings):
    """Transcripts of abandoned sessions are cleared after 24 h (text gone, audited)."""
    from datetime import timedelta

    client, headers = _patient(make_client, voice_setup)
    recorded = record_voice(client, headers)
    assert recorded.status_code == 200
    transcript = db.get(VoiceTranscript, uuid.UUID(recorded.json()["transcript_id"]))
    transcript.created_at = utcnow() - timedelta(hours=25)
    db.commit()

    assert voice_service.discard_stale(db, db_settings) >= 1
    db.commit()
    db.refresh(transcript)
    assert transcript.status == "discarded" and transcript.transcript is None
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "voice.discarded", AuditEvent.target_id == str(transcript.id)
        )
    )
    assert event is not None and event.details["reason"] == "expired"


def test_fresh_unconfirmed_transcripts_are_kept(make_client, voice_setup, db, db_settings):
    client, headers = _patient(make_client, voice_setup)
    recorded = record_voice(client, headers)
    transcript = db.get(VoiceTranscript, uuid.UUID(recorded.json()["transcript_id"]))
    voice_service.discard_stale(db, db_settings)
    db.commit()
    db.refresh(transcript)
    assert transcript.status == "completed"


# ---------------------------------------------------------------------------
# Idle / expired intake sessions are closed by housekeeping
# ---------------------------------------------------------------------------


def _session_of(db, transcript_id):
    from app.models import IntakeSession

    db.expire_all()
    transcript = db.get(VoiceTranscript, uuid.UUID(transcript_id))
    return transcript, db.get(IntakeSession, transcript.intake_session_id)


def _idle(db, session, minutes):
    from datetime import timedelta

    session.last_activity_at = utcnow() - timedelta(minutes=minutes)
    db.commit()


def test_housekeeping_closes_idle_patient_session(make_client, voice_setup, db, db_settings):
    """A patient who walks away: the visit goes back to "waiting for intake" and the
    unconfirmed transcript is discarded at the next sweep, not after 24 h."""
    from app.models import Encounter

    client, headers = _patient(make_client, voice_setup)
    transcript_id = record_voice(client, headers).json()["transcript_id"]
    _transcript, session = _session_of(db, transcript_id)
    _idle(db, session, db_settings.phone_idle_minutes + 1)

    result = voice_service.run_housekeeping(db, db_settings)
    db.commit()

    assert result.sessions_expired >= 1
    transcript, session = _session_of(db, transcript_id)
    assert session.status == "expired" and session.device_token_hash is None
    assert transcript.status == "discarded" and transcript.transcript is None
    assert db.get(Encounter, voice_setup.encounter.id).status == "waiting_for_intake"
    [expired] = [
        e
        for e in _events(db, voice_setup.facility.clinic.id, "intake.expired")
        if e.target_id == str(session.id)
    ]
    assert expired.details["reason"] == "kiosk_idle"  # start_ok uses the kiosk channel
    discarded = [
        e
        for e in _events(db, voice_setup.facility.clinic.id, "voice.discarded")
        if e.target_id == transcript_id
    ]
    assert [e.details["reason"] for e in discarded] == ["session_expired"]
    assert discarded[0].actor_type == "system"
    # The device's next request is refused like any expired session.
    assert client.get("/api/v1/intake/session", headers=headers).status_code == 401


def test_housekeeping_keeps_active_sessions(make_client, voice_setup, db, db_settings):
    client, headers = _patient(make_client, voice_setup)
    transcript_id = record_voice(client, headers).json()["transcript_id"]
    voice_service.expire_idle_sessions(db, db_settings)
    db.commit()
    transcript, session = _session_of(db, transcript_id)
    assert session.status == "active" and transcript.status == "completed"
    assert client.get("/api/v1/intake/session", headers=headers).status_code == 200


def test_staff_assisted_sessions_use_their_longer_idle_limit(
    make_client, voice_setup, db, db_settings
):
    from app.models import IntakeSession

    staff = make_client(voice_setup.facility.staff)
    started = staff.post(
        "/api/v1/intake/staff-start",
        json={"encounter_id": str(voice_setup.encounter.id), "respondent": "patient"},
    )
    headers = {"X-Intake-Token": started.json()["intake_token"]}
    accept_consent(staff, headers)
    db.expire_all()
    session = db.scalars(
        select(IntakeSession).where(
            IntakeSession.encounter_id == voice_setup.encounter.id,
            IntakeSession.status == "active",
        )
    ).one()
    _idle(db, session, 15)  # past the phone limit, within the 30-minute staff limit
    voice_service.expire_idle_sessions(db, db_settings)
    db.commit()
    db.refresh(session)
    assert session.status == "active"

    _idle(db, session, 31)
    voice_service.expire_idle_sessions(db, db_settings)
    db.commit()
    db.refresh(session)
    assert session.status == "expired"


def test_expiry_on_next_request_also_discards_transcripts(
    make_client, voice_setup, db, db_settings
):
    client, headers = _patient(make_client, voice_setup)
    transcript_id = record_voice(client, headers).json()["transcript_id"]
    _transcript, session = _session_of(db, transcript_id)
    _idle(db, session, db_settings.phone_idle_minutes + 1)

    response = client.get("/api/v1/intake/session", headers=headers)

    assert response.status_code == 401
    transcript, session = _session_of(db, transcript_id)
    assert session.status == "expired"
    assert transcript.status == "discarded" and transcript.transcript is None
