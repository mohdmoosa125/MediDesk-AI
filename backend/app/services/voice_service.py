"""Voice input (speech-to-text) for intake answers and clinician dictation.

Rules (docs/design/v2-features.md section 1):
- voice is an input method, never an answer by itself: the speaker sees the transcript, may
  edit it and confirms; only confirmed text is saved (``input_mode="voice"``);
- the Facility must enable voice and a provider must be configured; patient recordings need
  the separate voice consent (scope "voice");
- audio is never written anywhere unless the speaker accepted voice consent while the
  Facility retained audio (``ConsentRecord.retain_audio`` — the consent text said recordings
  are kept) AND the Facility still retains audio AND ``VOICE_AUDIO_DIR`` is set (clinician
  dictation is never retained);
- retained audio is encrypted at rest (Fernet; key derived from ``MFA_ENCRYPTION_KEY`` with a
  voice-only context, previous keys still decrypt) and deleted ``VOICE_RETAIN_HOURS`` after
  recording by ``run_housekeeping`` (AI worker every 10 minutes, or
  ``python -m scripts.voice_cleanup``);
- empty / whitespace transcripts are refused (``no_speech``) - protects against ASR
  hallucination on silence;
- audio and transcript text never go to logs or audit details.
"""

import base64
import hashlib
import logging
import time
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from fastapi import HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_owned, not_found
from app.core.config import Settings
from app.core.errors import api_error
from app.models import Clinic, ConsentRecord, Encounter, IntakeAnswer, IntakeSession
from app.models.constants import (
    ANSWERED,
    CONSENT_VOICE,
    SESSION_ACTIVE,
    VOICE_COMPLETED,
    VOICE_DISCARDED,
    VOICE_FAILED,
    VOICE_PURPOSE_CLINICIAN_NOTE,
    VOICE_PURPOSE_INTAKE,
    VOICE_PURPOSE_STAFF_ENTRY,
    VOICE_USED,
)
from app.models.voice import VoiceTranscript
from app.providers import stt_base
from app.providers.stt_base import (
    AUDIO_TOO_SHORT,
    DISABLED,
    NO_SPEECH,
    PROVIDER_ERROR,
    STTError,
    STTProvider,
)
from app.services import audit, mfa
from app.services import intake_service as svc
from app.services import questionnaire_engine as engine
from app.services.clock import utcnow

logger = logging.getLogger("app.voice")

# Accepted audio types (parameters such as ";codecs=opus" are allowed) -> file extension.
ACCEPTED_AUDIO = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/aac": "aac",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
}
VOICE_QUESTION_TYPES = (engine.SHORT_TEXT, engine.LONG_TEXT)
MAX_RECORDINGS_PER_SESSION = 30
# Clinician dictation: recordings per clinician per visit.
MAX_RECORDINGS_PER_ENCOUNTER_USER = 30
STAFF_PURPOSES = (VOICE_PURPOSE_CLINICIAN_NOTE,)
# Provider-reported duration may exceed VOICE_MAX_SECONDS by this much (encoder padding).
DURATION_GRACE_MS = 2000
AUDIO_TOO_LONG = "audio_too_long"  # stored error code; answered as 413 audio_too_large
# Clips the provider reports as shorter than this are refused (audio_too_short).
MIN_DURATION_MS = 1000

# Whisper-style models invent these on silence or noise. A transcript that is only one of
# them (ignoring case, punctuation, brackets and spaces) counts as no speech. Keep this list
# small: every entry is something a patient would hardly give as a whole answer.
SILENCE_HALLUCINATIONS = (
    "thank you",
    "thank you.",
    "thanks for watching!",
    "thank you for watching",
    "you",
    "[Music]",
    "...",
    "धन्यवाद",
    "शुक्रिया",
)


def _normalise_for_silence(text: str) -> str:
    # Keep letters, digits and combining marks (Devanagari vowel signs, virama).
    kept = "".join(
        ch if ch.isalnum() or unicodedata.category(ch).startswith("M") else " " for ch in text
    )
    return " ".join(kept.casefold().split())


_SILENCE_SET = {_normalise_for_silence(t) for t in SILENCE_HALLUCINATIONS} | {""}


def is_no_speech(text: str) -> bool:
    """Empty, whitespace/punctuation only, or a known silence hallucination."""
    return _normalise_for_silence(text) in _SILENCE_SET


STT_FAILED_MESSAGE = (
    "We could not turn the recording into text. Please try again or type your answer."
)
_ERRORS = {
    NO_SPEECH: (
        422,
        "We could not hear any words in the recording. Please try again or type your answer.",
        "no_speech",
    ),
    AUDIO_TOO_SHORT: (
        422,
        "The recording is too short. Please try again or type your answer.",
        "audio_too_short",
    ),
    AUDIO_TOO_LONG: (
        413,
        "The recording is too long. Please keep it shorter or type your answer.",
        "audio_too_large",
    ),
}


def build_provider(settings: Settings) -> STTProvider:
    """Speech-to-text provider for the settings (tests monkeypatch this)."""
    return stt_base.build_provider(settings)


# ---------------------------------------------------------------------------
# Request checks
# ---------------------------------------------------------------------------


def _voice_disabled() -> HTTPException:
    return api_error(403, "Voice answers are not available here.", "voice_disabled")


def _too_large() -> HTTPException:
    return api_error(
        413,
        "The recording is too long. Please keep it shorter or type your answer.",
        "audio_too_large",
    )


def require_voice(clinic: Clinic, settings: Settings) -> None:
    if not svc.voice_available(clinic, settings):
        raise _voice_disabled()


def audio_type(raw: str | None) -> str:
    """Base media type of a Content-Type header, if it is an accepted audio type (else 415)."""
    base = (raw or "").split(";", 1)[0].strip().lower()
    if base not in ACCEPTED_AUDIO:
        raise api_error(
            415,
            "This recording format is not supported. Please type your answer.",
            "unsupported_audio",
        )
    return base


def _language(clinic: Clinic, requested: str | None, default: str | None) -> str:
    languages = svc.clinic_languages(clinic)
    language = (requested or default or "").strip().lower()
    if not language:
        language = "en" if "en" in languages else (languages[0] if languages else "en")
    if language not in languages:
        raise api_error(422, "This language is not available here.", "language_not_available")
    return language


async def read_audio(request: Request, max_bytes: int) -> bytes:
    """Read the raw request body, refusing (413) as soon as it exceeds ``max_bytes``."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > max_bytes:
        raise _too_large()
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise _too_large()
        chunks.append(chunk)
    return b"".join(chunks)


@dataclass
class Recording:
    """Everything needed to transcribe and store one recording (checks already passed)."""

    clinic_id: uuid.UUID
    encounter_id: uuid.UUID
    intake_session_id: uuid.UUID | None
    user_id: uuid.UUID | None
    purpose: str
    question_id: str | None
    language: str
    content_type: str
    retain: bool
    actor_type: str
    actor_user_id: uuid.UUID | None


def prepare_intake_recording(
    db: Session,
    session: IntakeSession,
    question_id: str,
    language: str | None,
    content_type: str | None,
    settings: Settings,
) -> Recording:
    """Check a patient / staff-assisted recording before reading the audio. Commits (keeps
    last_activity_at and releases the session row lock before the slow transcription)."""
    clinic = db.get(Clinic, session.clinic_id)
    require_voice(clinic, settings)
    svc.require_consent(db, session)
    consent = svc.voice_consent(db, session)
    if consent is None or consent.decision != "accepted":
        raise api_error(
            409,
            "Please agree to voice recording first, or type your answer.",
            "voice_consent_required",
        )
    encounter = db.get(Encounter, session.encounter_id)
    if question_id.startswith("turn:"):
        # Kiosk AI interview follow-up ("turn:<uuid>"): free text, so voice is allowed.
        from app.services import interview_service  # interview_service imports this module

        interview_service.require_recordable_turn(db, session, question_id)
    else:
        definition = svc.encounter_version(db, encounter).definition
        question = engine.question_map(definition).get(question_id)
        if question is None:
            raise HTTPException(status_code=404, detail="This question is not part of the form.")
        if question.get("type") not in VOICE_QUESTION_TYPES:
            raise api_error(422, "This question cannot be answered by voice.", "voice_not_allowed")
    lang = _language(clinic, language, session.language)
    ctype = audio_type(content_type)
    used = db.scalar(
        select(func.count())
        .select_from(VoiceTranscript)
        .where(VoiceTranscript.intake_session_id == session.id)
    )
    if (used or 0) >= MAX_RECORDINGS_PER_SESSION:
        raise api_error(
            429,
            "Too many recordings for this form. Please type your answer.",
            "rate_limited",
        )
    actor_type, actor_id = svc.actor_for(session)
    recording = Recording(
        clinic_id=session.clinic_id,
        encounter_id=session.encounter_id,
        intake_session_id=session.id,
        user_id=session.staff_user_id,
        purpose=VOICE_PURPOSE_STAFF_ENTRY if session.staff_user_id else VOICE_PURPOSE_INTAKE,
        question_id=question_id,
        language=lang,
        content_type=ctype,
        # Kept only if the patient was told so when agreeing (consent.retain_audio) and the
        # Facility still retains audio with a folder configured.
        retain=consent.retain_audio is True and svc.retention_possible(clinic, settings),
        actor_type=actor_type,
        actor_user_id=actor_id,
    )
    db.commit()
    return recording


def prepare_staff_recording(
    db: Session,
    current: CurrentUser,
    encounter_id: uuid.UUID,
    purpose: str,
    language: str | None,
    content_type: str | None,
    settings: Settings,
) -> Recording:
    """Check a clinician dictation before reading the audio (no patient consent needed: it is
    the clinician's own voice; the audio is never retained)."""
    encounter = get_owned(db, Encounter, encounter_id, current.clinic_id)
    require_voice(current.clinic, settings)
    if purpose not in STAFF_PURPOSES:
        raise api_error(422, "Unknown recording purpose.", "invalid_purpose")
    lang = _language(current.clinic, language, None)
    ctype = audio_type(content_type)
    used = db.scalar(
        select(func.count())
        .select_from(VoiceTranscript)
        .where(
            VoiceTranscript.encounter_id == encounter.id,
            VoiceTranscript.user_id == current.id,
            VoiceTranscript.purpose == purpose,
        )
    )
    if (used or 0) >= MAX_RECORDINGS_PER_ENCOUNTER_USER:
        raise api_error(
            429, "Too many recordings for this visit. Please type the note.", "rate_limited"
        )
    recording = Recording(
        clinic_id=current.clinic_id,
        encounter_id=encounter.id,
        intake_session_id=None,
        user_id=current.id,
        purpose=purpose,
        question_id=None,
        language=lang,
        content_type=ctype,
        retain=False,
        actor_type="staff",
        actor_user_id=current.id,
    )
    db.commit()
    return recording


# ---------------------------------------------------------------------------
# Transcription
# ---------------------------------------------------------------------------


def _audio_root(settings: Settings) -> Path:
    return Path(settings.voice_audio_dir.strip())


# Retained audio files: encrypted, with this suffix after the audio extension.
ENCRYPTED_SUFFIX = ".enc"
# Context prefix so the audio key differs from the TOTP-secret key derived from the same
# MFA_ENCRYPTION_KEY material (a leak of one never decrypts the other).
_AUDIO_KEY_CONTEXT = "medidesk-voice-audio-v1:"


def _audio_key(material: str) -> Fernet:
    digest = hashlib.sha256((_AUDIO_KEY_CONTEXT + material).encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _audio_fernet(settings: Settings) -> MultiFernet:
    """Same key material and fallback rules as the TOTP-secret encryption (services/mfa):
    MFA_ENCRYPTION_KEY (required in production), outside production SESSION_SECRET or a fixed
    development constant; MFA_ENCRYPTION_KEY_PREVIOUS keys still decrypt (rotation)."""
    material = settings.mfa_encryption_key.get_secret_value()
    if not material:
        if settings.is_production:
            # Settings validation already refuses this; never fall back in production.
            raise RuntimeError("MFA_ENCRYPTION_KEY is required in production")
        material = settings.session_secret.get_secret_value() or mfa._DEV_KEY_MATERIAL
    previous = [
        item.strip()
        for item in settings.mfa_encryption_key_previous.get_secret_value().split(",")
        if item.strip()
    ]
    return MultiFernet([_audio_key(material), *(_audio_key(p) for p in previous)])


def encrypt_audio(audio: bytes, settings: Settings) -> bytes:
    return _audio_fernet(settings).encrypt(audio)


def decrypt_audio(token: bytes, settings: Settings) -> bytes:
    """Plain audio of a retained file. Raises ValueError when the key does not match."""
    try:
        return _audio_fernet(settings).decrypt(token)
    except InvalidToken:
        raise ValueError("retained audio cannot be decrypted (key mismatch?)") from None


def read_retained_audio(settings: Settings, transcript: VoiceTranscript) -> bytes | None:
    """Decrypted retained audio of a transcript (None when nothing is retained). For a
    clinician/QA playback feature and tests; never logged."""
    if not transcript.audio_path or not settings.voice_audio_dir.strip():
        return None
    root = _audio_root(settings).resolve()
    target = (root / transcript.audio_path).resolve()
    if not target.is_relative_to(root):
        return None
    try:
        token = target.read_bytes()
    except OSError:
        return None
    return decrypt_audio(token, settings)


def _store_audio(
    settings: Settings, recording: Recording, transcript_id: uuid.UUID, audio: bytes
) -> str | None:
    """Write retained audio, encrypted, to <dir>/<clinic_id>/<YYYY-MM>/<transcript_id>.<ext>.enc;
    returns the path relative to VOICE_AUDIO_DIR, or None when writing failed (logged without
    details). Plain audio never touches the disk."""
    relative = (
        Path(str(recording.clinic_id))
        / utcnow().strftime("%Y-%m")
        / f"{transcript_id}.{ACCEPTED_AUDIO[recording.content_type]}{ENCRYPTED_SUFFIX}"
    )
    target = _audio_root(settings) / relative
    try:
        token = encrypt_audio(audio, settings)
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "xb") as handle:
            handle.write(token)
    except (OSError, RuntimeError) as exc:
        logger.warning("Could not store retained voice audio (%s)", type(exc).__name__)
        return None
    return relative.as_posix()


def _delete_audio(settings: Settings, transcript: VoiceTranscript) -> bool:
    """Delete a retained audio file (only inside VOICE_AUDIO_DIR). True when one was removed.
    If it cannot be deleted (directory no longer configured, I/O error) ``audio_path`` is kept
    so the file is not forgotten, and a warning is logged."""
    if not transcript.audio_path:
        return False
    if not settings.voice_audio_dir.strip():
        logger.warning("Retained voice audio not deleted: VOICE_AUDIO_DIR is not set")
        return False
    root = _audio_root(settings).resolve()
    target = (root / transcript.audio_path).resolve()
    if not target.is_relative_to(root):
        logger.warning("Retained voice audio path outside VOICE_AUDIO_DIR; not deleted")
        return False
    try:
        target.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Could not delete retained voice audio (%s)", type(exc).__name__)
        return False
    transcript.audio_path = None
    return True


def transcribe(db: Session, recording: Recording, audio: bytes, settings: Settings) -> dict:
    """Transcribe, store the VoiceTranscript (completed or failed), audit, and answer
    ``{transcript_id, text, duration_ms, status}`` or raise the matching API error."""
    if not audio:
        status, message, code = _ERRORS[AUDIO_TOO_SHORT]
        raise api_error(status, message, code)
    provider = build_provider(settings)
    if provider.name == DISABLED:
        raise _voice_disabled()

    started = time.monotonic()
    result = None
    error_code: str | None = None
    try:
        result = provider.transcribe(audio, recording.content_type, recording.language)
    except STTError as exc:
        error_code = exc.code
    except Exception as exc:  # a provider bug must not leak details or crash the request
        logger.error("Speech-to-text provider failed unexpectedly (%s)", type(exc).__name__)
        error_code = PROVIDER_ERROR
    latency_ms = int((time.monotonic() - started) * 1000)

    text = (result.text or "").strip() if result is not None else ""
    duration_ms = result.duration_ms if result is not None else None
    if error_code is None and is_no_speech(text):
        error_code = NO_SPEECH
    if error_code is None and duration_ms is not None and duration_ms < MIN_DURATION_MS:
        error_code = AUDIO_TOO_SHORT
    if (
        error_code is None
        and duration_ms is not None
        and duration_ms > settings.voice_max_seconds * 1000 + DURATION_GRACE_MS
    ):
        error_code = AUDIO_TOO_LONG

    transcript = VoiceTranscript(
        id=uuid.uuid4(),
        clinic_id=recording.clinic_id,
        encounter_id=recording.encounter_id,
        intake_session_id=recording.intake_session_id,
        user_id=recording.user_id,
        purpose=recording.purpose,
        question_id=recording.question_id,
        language=recording.language,
        provider=provider.name[:40],
        model=(provider.model or None) and str(provider.model)[:80],
        status=VOICE_FAILED if error_code else VOICE_COMPLETED,
        transcript=None if error_code else text,
        error_code=error_code,
        duration_ms=duration_ms,
        audio_bytes=len(audio),
        audio_content_type=recording.content_type,
        audio_sha256=hashlib.sha256(audio).hexdigest(),
        latency_ms=latency_ms,
    )
    db.add(transcript)
    db.flush()
    stored_path = None
    if error_code is None and recording.retain:
        stored_path = _store_audio(settings, recording, transcript.id, audio)
        transcript.audio_path = stored_path
    audit.record(
        db,
        action="voice.transcribed",
        clinic_id=recording.clinic_id,
        actor_type=recording.actor_type,
        actor_user_id=recording.actor_user_id,
        target_type="voice_transcript",
        target_id=transcript.id,
        details={
            "purpose": recording.purpose,
            "question_id": recording.question_id,
            "encounter_id": str(recording.encounter_id),
            "provider": provider.name,
            "duration_ms": duration_ms,
            "audio_bytes": len(audio),
            "outcome": error_code or VOICE_COMPLETED,
            "audio_retained": stored_path is not None,
        },
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        if stored_path:
            _delete_audio(settings, transcript)
        raise
    if error_code:
        if error_code in _ERRORS:
            status, message, code = _ERRORS[error_code]
            raise api_error(status, message, code)
        raise api_error(502, STT_FAILED_MESSAGE, "stt_failed")
    return {
        "transcript_id": str(transcript.id),
        "text": text,
        "duration_ms": duration_ms,
        "status": VOICE_COMPLETED,
    }


# ---------------------------------------------------------------------------
# Consent, discard, use
# ---------------------------------------------------------------------------


def record_voice_consent(
    db: Session, session: IntakeSession, decision: str, settings: Settings
) -> dict:
    """Separate consent to record the patient's voice (ConsentRecord scope "voice").
    Declining discards unconfirmed transcripts and deletes any retained audio of the session."""
    clinic = db.get(Clinic, session.clinic_id)
    require_voice(clinic, settings)
    svc.require_consent(db, session)
    notice = svc.latest_notice(db, session.clinic_id)
    if notice is None:
        raise api_error(
            409,
            "No privacy notice has been published. Please ask staff for help.",
            "no_privacy_notice",
        )
    existing = svc.voice_consent(db, session)
    # What the consent step told the patient: recordings are kept only while the Facility
    # retains audio and a folder is configured (the session view shows the same flag).
    retain = decision == "accepted" and svc.retention_possible(clinic, settings)
    if (
        existing is None
        or existing.decision != decision
        or (decision == "accepted" and existing.retain_audio is not retain)
    ):
        actor_type, actor_id = svc.actor_for(session)
        db.add(
            ConsentRecord(
                id=uuid.uuid4(),
                clinic_id=session.clinic_id,
                encounter_id=session.encounter_id,
                intake_session_id=session.id,
                privacy_notice_id=notice.id,
                language=session.language or "en",
                decision=decision,
                channel=session.channel,
                respondent=session.respondent,
                staff_user_id=session.staff_user_id,
                scope=CONSENT_VOICE,
                retain_audio=retain,
            )
        )
        audio_deleted = 0
        if decision == "declined":
            for transcript in _session_transcripts(db, session.id):
                if transcript.status == VOICE_COMPLETED:
                    discard(db, transcript, actor_type, actor_id, settings, "consent_declined")
                elif _delete_audio(settings, transcript):
                    audio_deleted += 1
        audit.record(
            db,
            action="intake.voice_consent",
            clinic_id=session.clinic_id,
            actor_type=actor_type,
            actor_user_id=actor_id,
            target_type="encounter",
            target_id=session.encounter_id,
            details={
                "decision": decision,
                "notice_version": notice.version_no,
                "channel": session.channel,
                "respondent": session.respondent,
                "retain_audio": retain,
                "audio_deleted": audio_deleted,
            },
        )
    db.commit()
    return svc.build_session_view(db, session, settings)


def _session_transcripts(db: Session, session_id: uuid.UUID) -> list[VoiceTranscript]:
    return list(
        db.scalars(
            select(VoiceTranscript)
            .where(VoiceTranscript.intake_session_id == session_id)
            .with_for_update()
        ).all()
    )


def discard(
    db: Session,
    transcript: VoiceTranscript,
    actor_type: str,
    actor_user_id: uuid.UUID | None,
    settings: Settings,
    reason: str = "speaker",
) -> None:
    """Throw away an unconfirmed transcript: text cleared, retained audio deleted."""
    if transcript.status == VOICE_DISCARDED:
        return
    if transcript.status != VOICE_COMPLETED:
        raise api_error(
            409, "This recording has already been used and cannot be discarded.", "cannot_discard"
        )
    transcript.status = VOICE_DISCARDED
    transcript.transcript = None
    _delete_audio(settings, transcript)
    audit.record(
        db,
        action="voice.discarded",
        clinic_id=transcript.clinic_id,
        actor_type=actor_type,
        actor_user_id=actor_user_id,
        target_type="voice_transcript",
        target_id=transcript.id,
        details={
            "purpose": transcript.purpose,
            "question_id": transcript.question_id,
            "reason": reason,
        },
    )


def discard_for_patient(
    db: Session, session: IntakeSession, transcript_id: uuid.UUID, settings: Settings
) -> dict:
    transcript = db.scalar(
        select(VoiceTranscript).where(VoiceTranscript.id == transcript_id).with_for_update()
    )
    if transcript is None or transcript.intake_session_id != session.id:
        raise not_found()
    actor_type, actor_id = svc.actor_for(session)
    discard(db, transcript, actor_type, actor_id, settings)
    db.commit()
    return {"status": VOICE_DISCARDED}


def discard_for_staff(
    db: Session, current: CurrentUser, transcript_id: uuid.UUID, settings: Settings
) -> dict:
    transcript = db.scalar(
        select(VoiceTranscript).where(VoiceTranscript.id == transcript_id).with_for_update()
    )
    if (
        transcript is None
        or transcript.clinic_id != current.clinic_id
        or transcript.user_id != current.id
    ):
        raise not_found()
    discard(db, transcript, "staff", current.id, settings)
    db.commit()
    return {"status": VOICE_DISCARDED}


def discard_unused(db: Session, session: IntakeSession, settings: Settings) -> int:
    """Discard transcripts the speaker never confirmed (on submit / end of the session)."""
    actor_type, actor_id = svc.actor_for(session)
    count = 0
    for transcript in _session_transcripts(db, session.id):
        if transcript.status == VOICE_COMPLETED:
            discard(db, transcript, actor_type, actor_id, settings, "unused")
            count += 1
    return count


def discard_unconfirmed_of_session(
    db: Session, session: IntakeSession, settings: Settings, reason: str
) -> int:
    """System discard of a closing session's unconfirmed transcripts (idle / code expiry)."""
    count = 0
    for transcript in _session_transcripts(db, session.id):
        if transcript.status == VOICE_COMPLETED:
            discard(db, transcript, "system", None, settings, reason)
            count += 1
    return count


def expire_idle_sessions(db: Session, settings: Settings, limit: int = 200) -> int:
    """Close active intake sessions whose code expired or that were idle past their limit, even
    if the device never calls again (patient walked away): the visit goes back to "waiting for
    intake" on the queue and unconfirmed transcripts are discarded now instead of after 24 h.
    Same outcome as the check on the next request. Caller commits."""
    now = utcnow()
    shortest_idle = timedelta(
        minutes=min(settings.phone_idle_minutes, svc.STAFF_ASSISTED_IDLE_MINUTES)
    )
    candidates = db.scalars(
        select(IntakeSession)
        .where(
            IntakeSession.status == SESSION_ACTIVE,
            (IntakeSession.expires_at <= now)
            | (IntakeSession.last_activity_at <= now - shortest_idle),
        )
        .order_by(IntakeSession.last_activity_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    closed = 0
    for session in candidates:
        reason = svc.expiry_reason(session, settings, now)
        if reason is None:  # e.g. a staff-assisted session idle 10-29 minutes
            continue
        svc.close_expired(db, session, settings, reason)
        closed += 1
    return closed


# Unconfirmed transcripts (e.g. of intake sessions that timed out) are cleared after this.
STALE_TRANSCRIPT_HOURS = 24


def discard_stale(
    db: Session, settings: Settings, max_age_hours: int = STALE_TRANSCRIPT_HOURS, limit: int = 200
) -> int:
    """Discard transcripts nobody confirmed within `max_age_hours` (text cleared, any retained
    audio deleted). Domain research: audio/text of abandoned sessions must not linger."""
    cutoff = utcnow() - timedelta(hours=max_age_hours)
    stale = db.scalars(
        select(VoiceTranscript)
        .where(VoiceTranscript.status == VOICE_COMPLETED, VoiceTranscript.created_at < cutoff)
        .order_by(VoiceTranscript.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    for transcript in stale:
        discard(db, transcript, "system", None, settings, "expired")
    return len(stale)


def purge_retained_audio(
    db: Session, settings: Settings, max_age_hours: int | None = None, limit: int = 500
) -> int:
    """Delete retained audio older than ``VOICE_RETAIN_HOURS`` (default 72 h), whatever the
    transcript's status: the file is removed and ``audio_path`` cleared. One audit event
    ``voice.audio_deleted`` per Facility with counts and transcript ids only. Caller commits."""
    hours = settings.voice_retain_hours if max_age_hours is None else max_age_hours
    cutoff = utcnow() - timedelta(hours=max(0, int(hours)))
    expired = db.scalars(
        select(VoiceTranscript)
        .where(VoiceTranscript.audio_path.is_not(None), VoiceTranscript.created_at < cutoff)
        .order_by(VoiceTranscript.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    if not expired:
        return 0
    if not settings.voice_audio_dir.strip():
        logger.warning(
            "%d retained voice recording(s) are due for deletion but VOICE_AUDIO_DIR is not "
            "set; they were not deleted",
            len(expired),
        )
        return 0
    deleted: dict[uuid.UUID, list[str]] = {}
    for transcript in expired:
        if _delete_audio(settings, transcript):
            deleted.setdefault(transcript.clinic_id, []).append(str(transcript.id))
    for clinic_id, ids in deleted.items():
        audit.record(
            db,
            action="voice.audio_deleted",
            clinic_id=clinic_id,
            actor_type="system",
            target_type="voice_transcript",
            details={
                "reason": "retention_expired",
                "retain_hours": int(hours),
                "count": len(ids),
                "transcript_ids": ids,
            },
        )
    return sum(len(ids) for ids in deleted.values())


@dataclass
class HousekeepingResult:
    stale_discarded: int = 0
    audio_deleted: int = 0
    sessions_expired: int = 0
    sign_in_sessions_pruned: int = 0
    sheet_tokens_purged: int = 0


def run_housekeeping(db: Session, settings: Settings) -> HousekeepingResult:
    """Intake/voice cleanups: close idle or expired intake sessions (their unconfirmed
    transcripts are discarded), discard any other unconfirmed transcripts older than 24 h, and
    delete retained audio older than VOICE_RETAIN_HOURS; also prunes staff sign-in sessions
    that ended over 30 days ago (``session_cleanup``). Called by the AI worker every 10
    minutes and by ``python -m scripts.voice_cleanup`` (installs with the worker disabled).
    Caller commits."""
    from app.services import session_cleanup

    return HousekeepingResult(
        sign_in_sessions_pruned=session_cleanup.prune_ended_sessions(db),
        sheet_tokens_purged=session_cleanup.purge_unused_sheet_tokens(db),
        sessions_expired=expire_idle_sessions(db, settings),
        stale_discarded=discard_stale(db, settings),
        audio_deleted=purge_retained_audio(db, settings),
    )


def transcript_for_answer(
    db: Session,
    session: IntakeSession,
    question_id: str,
    transcript_id: uuid.UUID,
    answer_state: str,
    previous: IntakeAnswer | None,
) -> VoiceTranscript:
    """The transcript a voice answer is based on. It must belong to this session and question
    and be waiting for confirmation; the transcript of the current answer may be re-sent
    (retry, or further edits of the same recording)."""
    transcript = db.scalar(
        select(VoiceTranscript).where(VoiceTranscript.id == transcript_id).with_for_update()
    )
    if (
        transcript is None
        or transcript.intake_session_id != session.id
        or transcript.question_id != question_id
        or answer_state != ANSWERED
    ):
        raise api_error(
            422,
            "This recording does not belong to this question.",
            "invalid_voice_transcript",
        )
    if (
        transcript.status == VOICE_USED
        and previous is not None
        and previous.voice_transcript_id == transcript.id
    ):
        return transcript
    if transcript.status != VOICE_COMPLETED:
        raise api_error(
            409,
            "This recording can no longer be used. Please record again or type your answer.",
            "voice_transcript_unavailable",
        )
    return transcript


def mark_used(transcript: VoiceTranscript) -> None:
    if transcript.status == VOICE_COMPLETED:
        transcript.status = VOICE_USED
        transcript.used_at = utcnow()


def use_clinician_transcript(
    db: Session, current: CurrentUser, encounter_id: uuid.UUID, transcript_id: uuid.UUID
) -> VoiceTranscript:
    """For the clinician-note save path: the caller's own completed dictation for this visit,
    marked used (the caller commits). 422 when it does not fit, 409 when already used."""
    transcript = db.scalar(
        select(VoiceTranscript).where(VoiceTranscript.id == transcript_id).with_for_update()
    )
    if (
        transcript is None
        or transcript.clinic_id != current.clinic_id
        or transcript.user_id != current.id
        or transcript.encounter_id != encounter_id
        or transcript.purpose != VOICE_PURPOSE_CLINICIAN_NOTE
    ):
        raise api_error(
            422, "This recording does not belong to this visit.", "invalid_voice_transcript"
        )
    if transcript.status != VOICE_COMPLETED:
        raise api_error(
            409, "This recording can no longer be used.", "voice_transcript_unavailable"
        )
    mark_used(transcript)
    return transcript
