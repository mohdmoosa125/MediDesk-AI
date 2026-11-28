"""Voice input (speech-to-text): patient / staff-assisted intake recordings and clinician
dictation. See docs/design/v2-features.md section 1.

Audio arrives as the raw request body (``Content-Type: audio/...``); it is read with a size cap
and never logged. Transcription runs in the thread pool so a slow provider does not block the
event loop.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from starlette.concurrency import run_in_threadpool

from app.api.deps import AppSettings, CurrentUser, DbSession, Staff, require_roles
from app.api.routes.intake import PatientSession
from app.models.constants import CLINICIAN, VOICE_PURPOSE_CLINICIAN_NOTE
from app.schemas.voice import VoiceConsentIn
from app.services import voice_service

router = APIRouter(tags=["voice"])

Clinician = Annotated[CurrentUser, Depends(require_roles(CLINICIAN))]
LanguageParam = Annotated[str | None, Query(min_length=2, max_length=8)]


# ---------------------------------------------------------------------------
# Patient (X-Intake-Token)
# ---------------------------------------------------------------------------


@router.post("/intake/voice-consent")
def record_voice_consent(
    body: VoiceConsentIn, session: PatientSession, db: DbSession, settings: AppSettings
) -> dict:
    return voice_service.record_voice_consent(db, session, body.decision, settings)


@router.post("/intake/voice/{question_id}")
async def record_intake_voice(
    question_id: str,
    request: Request,
    session: PatientSession,
    db: DbSession,
    settings: AppSettings,
    language: LanguageParam = None,
) -> dict:
    recording = await run_in_threadpool(
        voice_service.prepare_intake_recording,
        db,
        session,
        question_id,
        language,
        request.headers.get("content-type"),
        settings,
    )
    audio = await voice_service.read_audio(request, settings.voice_max_bytes)
    return await run_in_threadpool(voice_service.transcribe, db, recording, audio, settings)


@router.post("/intake/voice-transcripts/{transcript_id}/discard")
def discard_intake_transcript(
    transcript_id: uuid.UUID, session: PatientSession, db: DbSession, settings: AppSettings
) -> dict:
    return voice_service.discard_for_patient(db, session, transcript_id, settings)


# ---------------------------------------------------------------------------
# Staff
# ---------------------------------------------------------------------------


@router.post("/encounters/{encounter_id}/voice")
async def record_clinician_voice(
    encounter_id: uuid.UUID,
    request: Request,
    current: Clinician,
    db: DbSession,
    settings: AppSettings,
    purpose: Annotated[str, Query(max_length=32)] = VOICE_PURPOSE_CLINICIAN_NOTE,
    language: LanguageParam = None,
) -> dict:
    recording = await run_in_threadpool(
        voice_service.prepare_staff_recording,
        db,
        current,
        encounter_id,
        purpose,
        language,
        request.headers.get("content-type"),
        settings,
    )
    audio = await voice_service.read_audio(request, settings.voice_max_bytes)
    return await run_in_threadpool(voice_service.transcribe, db, recording, audio, settings)


@router.post("/voice-transcripts/{transcript_id}/discard")
def discard_staff_transcript(
    transcript_id: uuid.UUID, current: Staff, db: DbSession, settings: AppSettings
) -> dict:
    return voice_service.discard_for_staff(db, current, transcript_id, settings)
