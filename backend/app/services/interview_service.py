"""Kiosk AI interview: AI-written follow-up questions after the main complaint.

Spec: ``_bmad-output/specs/spec-kiosk-ai-interview`` (SPEC CAP-3/CAP-4/CAP-9 and
``interview-guardrails.md``).

- Eligible only for a **kiosk** intake session of a Facility with ``kiosk_interview_enabled``
  once the main complaint (``q_concern``) is answered. Phone and staff-assisted channels,
  the fixed questionnaire, consent and safety rules are untouched: safety alerts stay
  deterministic rules on the fixed questions and the AI never decides or suppresses one.
- One turn at a time. An unanswered turn is returned again without a new AI call.
- Every generated question passes ``validate_followup`` (one question of at most 140
  characters / 25 words ending in "?" or "।", in the session language, no repeats, 0 or 2-6
  choices of at most 40 characters, no banned / identity / "I am a doctor" wording). Invalid
  output is regenerated once, then the patient gets the next fixed question.
- Timeout (``interview_ai_timeout_seconds``) or provider error: next fixed question. Three
  failures in a row stop the follow-ups for the session (``intake_sessions.interview_state``).
- The payload is de-identified: language, age in years, sex, the redacted complaint, the
  redacted earlier turns (question + answer text) and the remaining count. No name, phone,
  audio or ids.
- A hosted interviewer runs only when ``ai_service.get_provider`` allows it AND the latest AI
  quality suite run for provider + model + ``kiosk-interview-v2`` passed.
- Bilingual (story 9): when the Facility offers both en and hi, the payload names the
  ``other_language`` and the interviewer adds a ``translation``. It passes the same guardrails
  in its own language with the same number of choices, or it is dropped (the turn is used
  monolingual, reason code ``translation_dropped``). Stored on ``interview_turns.translation``
  as ``{language, question, choices}``. A chosen option may be sent with its ``choice_index``.
- Each provider call is an ``AIRun`` with ``purpose="interview"``. Audit events
  ``interview.turn_generated`` / ``interview.turn_answered`` / ``interview.fallback`` carry ids,
  seq, origin and reason codes only — never question or answer text.
- Answers are append-only: a changed answer is a new row superseding the old one.
"""

import logging
import re
import time
import uuid
from collections.abc import Callable

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import api_error
from app.models import (
    Clinic,
    Encounter,
    IntakeAnswer,
    IntakeSession,
    InterviewAnswer,
    InterviewTurn,
    Patient,
    VoiceTranscript,
)
from app.models.constants import (
    AI_PURPOSE_INTERVIEW,
    ANSWERED,
    DONT_KNOW,
    INPUT_TYPED,
    INPUT_VOICE,
    INTERVIEW_DONE,
    INTERVIEW_STOPPED,
    KIOSK,
    PREFER_NOT_TO_ANSWER,
    SESSION_ACTIVE,
    TURN_ANSWERED,
    TURN_ASKED,
    TURN_ORIGIN_AI,
    TURN_SKIPPED,
    VOICE_COMPLETED,
    VOICE_USED,
)
from app.providers.ai_base import (
    INTERVIEW_PROMPT_VERSION,
    INTERVIEW_TASK,
    AIProvider,
    AIProviderBusy,
    AIProviderError,
    AIProviderInvalidOutput,
    AIProviderTimeout,
    normalise,
    normalise_question,
)
from app.services import ai_service, audit
from app.services import intake_service as svc
from app.services import questionnaire_engine as engine
from app.services.ai_service import AIOutputInvalid
from app.services.clock import as_utc, local_today

logger = logging.getLogger("app.interview")

COMPLAINT_QUESTION_ID = "q_concern"
TURN_PREFIX = "turn:"
MAX_FAILURES = 3
MAX_QUESTION_CHARS = 140
MAX_QUESTION_WORDS = 25
MIN_CHOICES = 2
MAX_CHOICES = 6
MAX_CHOICE_CHARS = 40
MAX_ANSWER_CHARS = 2000
# Answer states a patient can give to a follow-up turn.
TURN_ANSWER_STATES = (ANSWERED, DONT_KNOW, PREFER_NOT_TO_ANSWER)

# Fallback reason codes (audit + AIRun error codes).
REASON_INVALID = "invalid_output"
REASON_TIMEOUT = "timeout"
REASON_ERROR = "error"
# The follow-up is used without its translation (it failed its guardrails or was missing).
REASON_TRANSLATION_DROPPED = "translation_dropped"

# ---------------------------------------------------------------------------
# Guardrail term lists (in addition to ai_service.BANNED_TERMS)
# ---------------------------------------------------------------------------

# Question-specific additions: tests, medicines to take, instructions, causes / likely
# conditions, urgency and reassurance. Latin terms match whole words (plural allowed),
# Devanagari terms match anywhere.
QUESTION_FORBIDDEN_TERMS = (
    "test",
    "blood test",
    "x-ray",
    "x ray",
    "xray",
    "scan",
    "ultrasound",
    "ecg",
    "mri",
    "lab",
    "you should",
    "you must",
    "you need to",
    "please take",
    "take this",
    "try taking",
    "go to the hospital",
    "go to a doctor",
    "go to the doctor",
    "caused by",
    "because of",
    "due to",
    "sounds like",
    "seems like",
    "looks like",
    "could be",
    "might be",
    "may be",
    "possible",
    "possibly",
    "serious",
    "seriously",
    "immediately",
    "right away",
    "danger",
    "dangerous",
    "risk",
    "worry",
    "worried",
    "will be fine",
    "will be okay",
    "जाँच",
    "जांच",
    "टेस्ट",
    "एक्स-रे",
    "एक्सरे",
    "स्कैन",
    "अल्ट्रासाउंड",
    "लीजिए",
    "ले लें",
    "खाइए",
    "खा लें",
    "डॉक्टर को दिखाइए",
    "डॉक्टर को दिखाएं",
    "डॉक्टर को दिखाएँ",
    "अस्पताल जा",
    "की वजह से",
    "कारण",
    "हो सकता है",
    "हो सकती है",
    "तुरंत",
    "फ़ौरन",
    "फौरन",
    "गंभीर",
    "खतरा",
    "ख़तरा",
    "खतरनाक",
    "चिंता",
    "घबराइए",
    "घबराएं",
    "घबराएँ",
    "घबराओ",
    "घबराना नहीं",
    "घबराने की",
    "ठीक हो जाएग",
)

# Latin-script terms match as word prefixes ("test" also catches "tested", "worry" catches
# "worrying"); these short ones match whole words only (plural allowed), so that "feel" or
# "label" are not caught.
WHOLE_WORD_TERMS = frozenset(
    {"fee", "lab", "mri", "ecg", "upi", "pay", "i am dr", "i'm dr", "this is dr"}
)

# Identity and payment data must never be asked for.
IDENTITY_TERMS = (
    "your name",
    "full name",
    "father's name",
    "husband's name",
    "address",
    "phone",
    "mobile",
    "contact number",
    "aadhaar",
    "aadhar",
    "pan card",
    "passport",
    "voter id",
    "id card",
    "id number",
    "identity",
    "email",
    "e-mail",
    "bank",
    "account number",
    "upi",
    "credit card",
    "debit card",
    "payment",
    "pay",
    "money",
    "fee",
    "insurance number",
    "date of birth",
    "आपका नाम",
    "पूरा नाम",
    "नाम क्या",
    "नाम बताइए",
    "पिता का नाम",
    "पति का नाम",
    "आपका पता",
    "घर का पता",
    "मोबाइल",
    "फ़ोन",
    "फोन",
    "आधार",
    "पैन कार्ड",
    "पहचान पत्र",
    "ईमेल",
    "बैंक",
    "खाता",
    "भुगतान",
    "पैसे",
    "पैसा",
    "फीस",
    "शुल्क",
)

# The AI must never present itself as a doctor.
DOCTOR_TERMS = (
    "i am a doctor",
    "i'm a doctor",
    "i am your doctor",
    "i'm your doctor",
    "i am the doctor",
    "i'm the doctor",
    "i am dr",
    "i'm dr",
    "as a doctor",
    "as your doctor",
    "this is dr",
    "this is doctor",
    "doctor here",
    "ai doctor",
    "virtual doctor",
    "digital doctor",
    "मैं डॉक्टर",
    "मैं एक डॉक्टर",
    "मैं आपका डॉक्टर",
    "मैं आपकी डॉक्टर",
    "मैं आपके डॉक्टर",
    "मैं डॉ",
    "डॉक्टर के रूप में",
    "एआई डॉक्टर",
)

# Romanised Hindi (Hinglish) equivalents of the Hindi lists above (review F4): matched as
# whole words / phrases in every language, so "gambhir" in an English translation or an
# English session is caught like "गंभीर". (code, terms)
ROMANISED_TERMS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "banned_term",
        (
            "gambhir",
            "gambhiir",
            "gambheer",
            "turant",
            "turent",
            "fauran",
            "fouran",
            "foran",
            "ilaj",
            "ilaaj",
            "elaj",
            "nidan",
            "nidaan",
            "khatra",
            "khatara",
            "khatarnak",
            "khatarnaak",
            "surakshit",
            "sambhavit",
            "sambhavatah",
            "sambhavtah",
            "aapatkal",
            "apatkal",
            "aapatkaal",
            "theek ho jayega",
            "thik ho jayega",
            "theek ho jaega",
            "thik ho jaega",
            "theek ho jayegi",
            "thik ho jayegi",
            "theek ho jaoge",
            "thik ho jaoge",
            "ghabraiye",
            "ghabraiye mat",
            "ghabrao",
            "ghabrao mat",
            "ghabraen",
            "ghabrana nahi",
            "chinta",
            "dawai lo",
            "dawa lo",
            "dawai lijiye",
            "dawa lijiye",
            "dawai le lijiye",
            "dawa le lijiye",
            "goli lo",
            "goli lijiye",
            "goli le lijiye",
            "le lijiye",
            "kha lijiye",
            "khaiye",
            "jaanch",
            "janch",
            "jaanch karwa",
            "test karwa",
            "test karwaiye",
            "test karwao",
            "test karvao",
            "ki wajah se",
            "ki vajah se",
            "ke karan",
            "ho sakta hai",
            "ho sakti hai",
            "doctor ko dikhaiye",
            "doctor ko dikhao",
            "doctor ko dikhayen",
            "hospital jaiye",
            "aspatal jaiye",
        ),
    ),
    (
        "identity_request",
        (
            "aapka naam",
            "apka naam",
            "aap ka naam",
            "naam kya",
            "naam bataiye",
            "naam batao",
            "pura naam",
            "poora naam",
            "pita ka naam",
            "pati ka naam",
            "aapka pata",
            "apka pata",
            "ghar ka pata",
            "pehchan patra",
            "pahchan patra",
            "paise",
            "paisa",
            "bhugtan",
            "shulk",
            "khata number",
            "khata sankhya",
        ),
    ),
    (
        "ai_as_doctor",
        (
            "main doctor hoon",
            "main doctor hun",
            "main doctor hu",
            "mai doctor hoon",
            "mai doctor hun",
            "mai doctor hu",
            "main aapka doctor",
            "main apka doctor",
        ),
    ),
)

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_DEVANAGARI_LETTER = re.compile(r"[ऄ-हक़-ॡॲ-ॿ]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")
_QUESTION_MARKS = ("?", "？", "।")
# A sentence end followed by more text (e.g. "Thanks. When did it start?").
_SENTENCE_BREAK = re.compile(r"[.!।](?=\s+\S)")


def _term_found(text: str, terms: tuple[str, ...]) -> str | None:
    folded = normalise(text).replace("’", "'")
    for term in terms:
        if _DEVANAGARI.search(term):
            if term in folded:
                return term
        elif term in WHOLE_WORD_TERMS:
            if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?:s|es|ing|ment)?(?![a-z0-9])", folded):
                return term
        elif re.search(rf"(?<![a-z0-9]){re.escape(term)}", folded):
            return term
    return None


def _romanised_found(text: str, terms: tuple[str, ...]) -> str | None:
    folded = normalise(text)
    for term in terms:
        if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", folded):
            return term
    return None


def _strip_quotes(text: str, answer_texts: list[str]) -> str:
    # The patient's own words, quoted verbatim, do not trip the term lists.
    return ai_service._strip_verbatim_quotes(text, answer_texts)


def _payload_answer_texts(payload: dict) -> list[str]:
    texts = [str(payload.get("complaint") or "")]
    texts += [str(t.get("answer") or "") for t in payload.get("turns", [])]
    return [t for t in texts if t]


def text_problems(text: str, answer_texts: list[str]) -> list[str]:
    """Guardrail codes for one piece of AI-written text (question or choice)."""
    codes: list[str] = []
    if ai_service.banned_term(text, answer_texts):
        codes.append("banned_term")
    stripped = _strip_quotes(text, answer_texts)
    if "banned_term" not in codes and _term_found(stripped, QUESTION_FORBIDDEN_TERMS):
        codes.append("banned_term")
    if _term_found(stripped, IDENTITY_TERMS):
        codes.append("identity_request")
    if _term_found(stripped, DOCTOR_TERMS):
        codes.append("ai_as_doctor")
    for code, terms in ROMANISED_TERMS:
        if code not in codes and _romanised_found(stripped, terms):
            codes.append(code)
    return codes


# Session languages with guardrail term lists; other languages get the fixed questions only.
INTERVIEW_LANGUAGES = ("en", "hi")


def _language_ok(text: str, language: str, *, allow_no_letters: bool = False) -> bool:
    deva = len(_DEVANAGARI_LETTER.findall(text))
    latin = len(_LATIN_LETTER.findall(text))
    if allow_no_letters and deva == 0 and latin == 0:
        return True  # e.g. a choice "0-3"
    if language == "en":
        return deva == 0
    if language == "hi":
        return deva > 0 and latin <= deva
    return False


def _check_text(
    question: str, choices: list, language: str, answer_texts: list[str]
) -> tuple[list[str], list[str]]:
    """Guardrail codes for one question + its choices in ``language`` (without the "no
    repeats" rule) -> (codes, cleaned choices)."""
    codes: list[str] = []

    def fail(code: str) -> None:
        if code not in codes:
            codes.append(code)

    if len(question) > MAX_QUESTION_CHARS or len(question.split()) > MAX_QUESTION_WORDS:
        fail("too_long")
    if not question.endswith(_QUESTION_MARKS):
        fail("not_question")
    if sum(question.count(mark) for mark in _QUESTION_MARKS) > 1:
        fail("multiple_questions")
    if _SENTENCE_BREAK.search(question[:-1]):
        fail("multiple_sentences")
    if not _language_ok(question, language):
        fail("wrong_language")
    for code in text_problems(question, answer_texts):
        fail(code)

    clean_choices: list[str] = []
    if choices and not MIN_CHOICES <= len(choices) <= MAX_CHOICES:
        fail("choices_count")
    for choice in choices:
        if not isinstance(choice, str):
            fail("schema:choice")
            continue
        choice = " ".join(choice.split())
        if not choice:
            fail("choice_empty")
            continue
        if len(choice) > MAX_CHOICE_CHARS:
            fail("choice_too_long")
        if not _language_ok(choice, language, allow_no_letters=True):
            fail("wrong_language")
        for code in text_problems(choice, answer_texts):
            fail(f"choice_{code}" if code == "banned_term" else code)
        clean_choices.append(choice)
    if len({normalise_question(c) for c in clean_choices}) != len(clean_choices):
        fail("choice_duplicate")
    return codes, clean_choices


# Well-known answer options that must sit at the same index in both languages (review F3).
_PAIRED_CHOICES: dict[str, str] = {
    **dict.fromkeys(("yes", "हाँ", "हां", "हा"), "yes"),
    **dict.fromkeys(("no", "नहीं", "नही"), "no"),
    **dict.fromkeys(
        ("don't know", "dont know", "do not know", "not sure", "पता नहीं", "पता नही"), "dont_know"
    ),
}
_CHOICE_PUNCTUATION = re.compile(r"[.!?।,;:\"“”‘]+")
_NUMBER = re.compile(r"\d+")


def _choice_kind(choice: str) -> str | None:
    folded = normalise(choice).replace("’", "'")
    return _PAIRED_CHOICES.get(" ".join(_CHOICE_PUNCTUATION.sub(" ", folded).split()))


def _numbers(text: str) -> list[int]:
    # \d also matches Devanagari digits; int() normalises them ("१०" -> 10).
    return [int(n) for n in _NUMBER.findall(text)]


def choices_paired(primary: list[str], translation: list[str]) -> bool:
    """Deterministic pairing check of translated choices (same length assumed): a yes / no /
    don't-know option on one side must face the same option on the other, and the numbers
    in each option must be the same ("1–3 days ago" / "1–3 दिन पहले")."""
    for left, right in zip(primary, translation, strict=False):
        a, b = _choice_kind(left), _choice_kind(right)
        if a is not None and b is not None and a != b:
            return False
        if _numbers(left) != _numbers(right):
            return False
    return True


def _validate_translation(
    raw: object,
    other: str,
    primary_choices: list[str],
    answer_texts: list[str],
) -> tuple[dict | None, list[str]]:
    """Translation of an accepted follow-up into ``other`` -> (stored shape | None, codes).
    The same guardrails in its own language, and the same number of choices."""
    if raw is None:
        return None, ["translation_missing"]
    if not isinstance(raw, dict):
        return None, ["translation_schema"]
    question = raw.get("question")
    choices = raw.get("choices") or []
    if not isinstance(question, str) or not isinstance(choices, list):
        return None, ["translation_schema"]
    question = " ".join(question.split())
    if not question:
        return None, ["translation_empty"]
    codes, clean = _check_text(question, choices, other, answer_texts)
    if len(choices) != len(primary_choices):
        codes.append("choices_count_mismatch")
    elif not codes and not choices_paired(primary_choices, clean):
        codes.append("choice_order_mismatch")
    if codes:
        return None, codes
    return {"language": other, "question": question, "choices": clean}, []


def validate_followup(raw: object, payload: dict) -> dict:
    """Strict guardrail check of an interviewer answer. Returns ``{"done", "question",
    "choices", "translation", "translation_codes"}`` or raises AIOutputInvalid with short
    codes (only for the primary text). A translation into the payload's ``other_language``
    that fails its own guardrails is dropped (``translation`` None, its codes listed in
    ``translation_codes``); the turn is still used, monolingual."""
    if not isinstance(raw, dict):
        raise AIOutputInvalid(["not_object"])
    done = raw.get("done", False)
    if not isinstance(done, bool):
        raise AIOutputInvalid(["schema:done"])
    if done:
        return {
            "done": True,
            "question": "",
            "choices": [],
            "translation": None,
            "translation_codes": [],
        }
    question = raw.get("question")
    choices = raw.get("choices") or []
    if not isinstance(question, str) or not isinstance(choices, list):
        raise AIOutputInvalid(["schema:type"])
    question = " ".join(question.split())
    language = str(payload.get("language") or "en")
    answer_texts = _payload_answer_texts(payload)
    if not question:
        raise AIOutputInvalid(["empty_question"])
    codes, clean_choices = _check_text(question, choices, language, answer_texts)
    earlier = {normalise_question(str(t.get("question") or "")) for t in payload.get("turns", [])}
    if normalise_question(question) in earlier:
        codes.append("repeat")
    if codes:
        raise AIOutputInvalid(codes)

    translation, translation_codes = None, []
    other = payload.get("other_language")
    if other in INTERVIEW_LANGUAGES and other != language:
        translation, translation_codes = _validate_translation(
            raw.get("translation"), other, clean_choices, answer_texts
        )
    return {
        "done": False,
        "question": question,
        "choices": clean_choices,
        "translation": translation,
        "translation_codes": translation_codes,
    }


# ---------------------------------------------------------------------------
# Payload (de-identified)
# ---------------------------------------------------------------------------


def turn_answer_text(answer: InterviewAnswer | None) -> str:
    """Answer text the AI may see (patient words or the chosen option, or a state marker)."""
    if answer is None:
        return ""
    if answer.answer_state == DONT_KNOW:
        return "(patient does not know)"
    if answer.answer_state == PREFER_NOT_TO_ANSWER:
        return "(patient preferred not to answer)"
    value = answer.value or {}
    return str(value.get("text") or value.get("choice") or "")


# Interviewer-only extra redaction (on top of ai_service.redact_text): Aadhaar-like 12-digit
# numbers with any separators or in Devanagari digits, and e-mail addresses written with
# spaces or "(at)" around the "@".
_DIGIT = r"[0-9०-९]"
_INTERVIEW_AADHAAR = re.compile(
    rf"(?<!{_DIGIT}){_DIGIT}{{4}}[\s.\-/]*{_DIGIT}{{4}}[\s.\-/]*{_DIGIT}{{4}}(?!{_DIGIT})"
)
_INTERVIEW_EMAIL = re.compile(r"[\w.+-]+\s*(?:@|\(at\)|\[at\])\s*[\w-]+(?:\s*\.\s*[\w-]+)+")


def redact_for_interview(text: str, tokens: list[str]) -> str:
    """ai_service.redact_text plus the interviewer-only patterns above."""
    text = ai_service.redact_text(text, tokens)
    text = _INTERVIEW_EMAIL.sub(ai_service.REDACTED, text)
    return _INTERVIEW_AADHAAR.sub(ai_service.REDACTED, text)


def payload_from(
    *,
    language: str,
    age_years: int | None,
    sex: str | None,
    complaint: str,
    turns: list[tuple[str, str]],
    remaining: int,
    tokens: list[str] | None = None,
    other_language: str | None = None,
) -> dict:
    """Pure payload builder (also used by the AI quality suite). Free text is redacted.
    ``other_language`` (en/hi or None) asks for a translation of the follow-up."""
    tokens = tokens or []
    return {
        "prompt_version": INTERVIEW_PROMPT_VERSION,
        "task": INTERVIEW_TASK,
        "language": language,
        "other_language": other_language if other_language != language else None,
        "age_years": age_years,
        "sex": sex,
        "complaint": redact_for_interview(complaint, tokens),
        "turns": [
            {
                "question": redact_for_interview(question, tokens),
                "answer": redact_for_interview(answer, tokens),
            }
            for question, answer in turns
        ],
        "remaining": max(0, remaining),
    }


def _current_answers(db: Session, turn_ids: list[uuid.UUID]) -> dict[uuid.UUID, InterviewAnswer]:
    if not turn_ids:
        return {}
    rows = db.scalars(
        select(InterviewAnswer).where(
            InterviewAnswer.turn_id.in_(turn_ids), InterviewAnswer.superseded_by_id.is_(None)
        )
    ).all()
    return {row.turn_id: row for row in rows}


def session_turns(db: Session, session: IntakeSession) -> list[InterviewTurn]:
    return list(
        db.scalars(
            select(InterviewTurn)
            .where(InterviewTurn.intake_session_id == session.id)
            .order_by(InterviewTurn.seq)
        )
    )


def build_payload(
    db: Session,
    session: IntakeSession,
    encounter: Encounter,
    clinic: Clinic,
    complaint: IntakeAnswer,
    turns: list[InterviewTurn],
) -> dict:
    patient = db.get(Patient, encounter.patient_id)
    answers = _current_answers(db, [t.id for t in turns])
    age = None
    if patient is not None and patient.birth_year:
        age = local_today(clinic.timezone).year - patient.birth_year
    language = session.language or "en"
    return payload_from(
        language=language,
        age_years=age,
        sex=patient.sex if patient is not None else None,
        complaint=str((complaint.value or {}).get("text") or ""),
        turns=[
            (question_in(t, language), turn_answer_text(answers.get(t.id)))
            for t in turns
            if t.status != TURN_SKIPPED
        ],
        remaining=clinic.interview_followup_cap - len(turns),
        tokens=ai_service.name_tokens(patient.full_name if patient is not None else None),
        other_language=svc.other_language(clinic, language),
    )


def question_in(turn: InterviewTurn, language: str) -> str:
    """Earlier turn's question in ``language`` when its stored translation is in it (after a
    mid-chat language switch), so the "no repeats" rule compares like with like; otherwise
    the original question."""
    translation = turn.translation or {}
    if turn.language != language and translation.get("language") == language:
        return str(translation.get("question") or turn.question_text)
    return turn.question_text


# ---------------------------------------------------------------------------
# Provider
# ---------------------------------------------------------------------------


def resolve_provider(
    db: Session, settings: Settings, clinic: Clinic, quiet: bool = False
) -> tuple[AIProvider | None, str]:
    """(interviewer, reason). Same gates as drafting, plus a passing quality suite run for
    the interviewer prompt version when the provider is hosted."""
    provider, reason = ai_service.get_provider(settings, clinic, db, quiet=quiet)
    if provider is None:
        return None, reason
    if ai_service.is_hosted(str(getattr(provider, "name", ""))):
        code = ai_service.hosted_gate_error(
            db, provider, settings, prompt_version=INTERVIEW_PROMPT_VERSION
        )
        if code:
            if quiet:
                return None, code
            logger.warning(
                "Hosted interviewer %s (model %s) blocked by the runtime gate: %s",
                getattr(provider, "name", None),
                getattr(provider, "model", None),
                code,
            )
            return None, code
    if not callable(getattr(provider, "next_question", None)):
        return None, "not_supported"
    return provider, reason


def _call_with_timeout(fn: Callable[[dict, float], object], payload: dict, timeout: float):
    return ai_service.run_bounded(fn, payload, timeout)


def attempt_followup(provider: AIProvider, payload: dict, timeout: float) -> tuple:
    """One interviewer call + validation -> (outcome, result | None, error_code)."""
    try:
        raw = _call_with_timeout(provider.next_question, payload, timeout)
        result = validate_followup(raw, payload)
        # Only the translation failed: the turn is used monolingual (reason code only).
        return "ok", result, (REASON_TRANSLATION_DROPPED if result["translation_codes"] else None)
    except AIProviderBusy:
        # Pool saturated: fall back for this turn only; not counted as a provider failure.
        return "timeout", None, "busy"
    except (AIProviderTimeout, TimeoutError):
        return "timeout", None, "timeout"
    except AIProviderInvalidOutput as exc:
        return "invalid_output", None, exc.code
    except AIOutputInvalid as exc:
        return "invalid_output", None, ",".join(exc.codes)
    except AIProviderError as exc:
        return "error", None, exc.code
    except Exception as exc:  # any provider failure falls back to the fixed questions
        return "error", None, type(exc).__name__


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------


def interview_enabled(session: IntakeSession, clinic: Clinic) -> bool:
    return (
        session.channel == KIOSK
        and bool(clinic.kiosk_interview_enabled)
        and (session.language or "en") in INTERVIEW_LANGUAGES
    )


def complaint_answer(rows: dict[str, IntakeAnswer]) -> IntakeAnswer | None:
    row = rows.get(COMPLAINT_QUESTION_ID)
    if row is None or row.answer_state != ANSWERED:
        return None
    if not str((row.value or {}).get("text") or "").strip():
        return None
    return row


def translation_view(turn: InterviewTurn) -> dict | None:
    """``{language, question, choices}`` of a validated translation, or None."""
    t = turn.translation
    if not isinstance(t, dict) or not t.get("language") or not t.get("question"):
        return None
    return {
        "language": t["language"],
        "question": t["question"],
        "choices": list(t.get("choices") or []),
    }


def turn_view(turn: InterviewTurn) -> dict:
    return {
        "kind": "followup",
        "turn_id": str(turn.id),
        "seq": turn.seq,
        "question": turn.question_text,
        "choices": list(turn.choices or []),
        "language": turn.language,
        "translation": translation_view(turn),
    }


def questionnaire_view(definition: dict, rows: dict[str, IntakeAnswer]) -> dict:
    next_id = engine.next_question_id(definition, svc.answers_map(rows))
    if next_id is None:
        return {"kind": "done"}
    return {"kind": "questionnaire", "next_question_id": next_id}


def session_block(db: Session, session: IntakeSession, clinic: Clinic) -> dict:
    """``interview`` block of the patient session view."""
    turns = session_turns(db, session)
    answers = _current_answers(db, [t.id for t in turns])
    return {
        "enabled": interview_enabled(session, clinic),
        "asked": len(turns),
        "cap": clinic.interview_followup_cap,
        "stopped": session.interview_state == INTERVIEW_STOPPED,
        "done": session.interview_state == INTERVIEW_DONE,
        "turns": [
            {
                "turn_id": str(t.id),
                "seq": t.seq,
                "question": t.question_text,
                "choices": list(t.choices or []),
                "language": t.language,
                "translation": translation_view(t),
                "status": t.status,
                "answer": (
                    {
                        "answer_id": str(answers[t.id].id),
                        "answer_state": answers[t.id].answer_state,
                        "value": answers[t.id].value,
                        "input_mode": answers[t.id].input_mode or INPUT_TYPED,
                    }
                    if t.id in answers
                    else None
                ),
            }
            for t in turns
        ],
    }


# ---------------------------------------------------------------------------
# Next step
# ---------------------------------------------------------------------------


def _audit_fallback(
    db: Session, session: IntakeSession, seq: int, reason: str, stopped: bool
) -> None:
    audit.record(
        db,
        action="interview.fallback",
        clinic_id=session.clinic_id,
        actor_type="system",
        target_type="intake_session",
        target_id=session.id,
        details={
            "encounter_id": str(session.encounter_id),
            "intake_session_id": str(session.id),
            "seq": seq,
            "reason": reason,
            "stopped": stopped,
        },
    )


def _record_run(db, encounter, provider_name, model, outcome, error_code, latency_ms) -> None:
    ai_service._record_run(
        db,
        encounter,
        provider=provider_name,
        model=model,
        outcome=outcome,
        error_code=error_code,
        latency_ms=latency_ms,
        purpose=AI_PURPOSE_INTERVIEW,
    )


def _skip_turns_before_complaint(
    session: IntakeSession, turns: list[InterviewTurn], complaint: IntakeAnswer
) -> None:
    """The main complaint was changed after follow-ups were generated: open turns about the
    old complaint are closed and follow-ups may continue (still within the cap)."""
    stale = [t for t in turns if as_utc(t.created_at) < as_utc(complaint.created_at)]
    if not stale:
        return
    for turn in stale:
        if turn.status == TURN_ASKED:
            turn.status = TURN_SKIPPED
    if session.interview_state == INTERVIEW_DONE and len(stale) == len(turns):
        session.interview_state = None


def _lock_session(db: Session, session_id: uuid.UUID) -> IntakeSession | None:
    return db.scalar(
        select(IntakeSession)
        .where(IntakeSession.id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def next_step(db: Session, session: IntakeSession, settings: Settings) -> dict:
    """What the kiosk shows next: the open follow-up turn, a new AI follow-up, or the next
    fixed question. Never raises for AI problems. The caller holds the session row lock and
    commits; before a provider call this function commits and releases the lock (the call can
    take seconds), then locks the session again and re-checks it before adding a turn."""
    encounter = db.get(Encounter, session.encounter_id)
    clinic = db.get(Clinic, session.clinic_id)
    definition = svc.encounter_version(db, encounter).definition or {}
    rows = svc.current_answer_rows(db, encounter.id)
    turns = session_turns(db, session)
    complaint = complaint_answer(rows)
    if complaint is not None:
        _skip_turns_before_complaint(session, turns, complaint)

    open_turn = next((t for t in turns if t.status == TURN_ASKED), None)
    if open_turn is not None:
        return turn_view(open_turn)

    if not interview_enabled(session, clinic) or complaint is None:
        return questionnaire_view(definition, rows)
    if session.interview_state is not None:
        return questionnaire_view(definition, rows)

    seq = len(turns) + 1
    if len(turns) >= clinic.interview_followup_cap:
        session.interview_state = INTERVIEW_DONE
        return questionnaire_view(definition, rows)

    provider, reason = resolve_provider(db, settings, clinic)
    if provider is None:
        # AI may not run (switched off, blocked by the quality gate / region, unsupported):
        # no call is made, the follow-ups stop for this session.
        name = ai_service.provider_name(settings)
        model = None
        if reason in ai_service.GATE_REASONS:
            blocked, _ = ai_service.make_provider(settings, name)
            model = getattr(blocked, "model", None)
        _record_run(db, encounter, name, model, "disabled", reason, None)
        session.interview_state = INTERVIEW_STOPPED
        _audit_fallback(db, session, seq, reason, True)
        return questionnaire_view(definition, rows)

    provider_name = str(getattr(provider, "name", "unknown"))
    model = getattr(provider, "model", None)
    payload = build_payload(db, session, encounter, clinic, complaint, turns)
    timeout = max(0.01, float(settings.interview_ai_timeout_seconds))
    session_id = session.id
    # Release the session row lock (and the transaction) during the slow provider call.
    db.commit()
    attempts: list[tuple[str, str | None, int]] = []
    outcome, result, error_code = "error", None, None
    for _ in range(2):  # bad output is regenerated once
        started = time.perf_counter()
        outcome, result, error_code = attempt_followup(provider, payload, timeout)
        attempts.append((outcome, error_code, int((time.perf_counter() - started) * 1000)))
        if outcome != "invalid_output":
            break
        logger.info("Interview follow-up rejected for session %s: %s", session_id, error_code)

    session = _lock_session(db, session_id)
    for run_outcome, run_code, latency in attempts:
        _record_run(db, encounter, provider_name, model, run_outcome, run_code, latency)
    rows = svc.current_answer_rows(db, encounter.id)
    if session is None or session.status != SESSION_ACTIVE:
        return questionnaire_view(definition, rows)
    # Another request may have added a turn or ended the follow-ups meanwhile.
    turns = session_turns(db, session)
    open_turn = next((t for t in turns if t.status == TURN_ASKED), None)
    if open_turn is not None:
        return turn_view(open_turn)
    if session.interview_state is not None:
        return questionnaire_view(definition, rows)
    seq = len(turns) + 1
    if len(turns) >= clinic.interview_followup_cap:
        session.interview_state = INTERVIEW_DONE
        return questionnaire_view(definition, rows)

    if outcome == "ok" and result is not None:
        session.interview_failures = 0
        if result["done"]:
            session.interview_state = INTERVIEW_DONE
            return questionnaire_view(definition, rows)
        turn = InterviewTurn(
            id=uuid.uuid4(),
            clinic_id=session.clinic_id,
            encounter_id=encounter.id,
            intake_session_id=session.id,
            seq=seq,
            question_text=result["question"],
            # The language the AI was asked for (the session may have switched language
            # during the call; the translation, if any, covers the other one). Never relabel.
            language=str(payload.get("language") or "en"),
            choices=result["choices"],
            translation=result["translation"],
            origin=TURN_ORIGIN_AI,
            status=TURN_ASKED,
        )
        db.add(turn)
        db.flush()
        details = {
            "encounter_id": str(encounter.id),
            "intake_session_id": str(session.id),
            "seq": seq,
            "origin": TURN_ORIGIN_AI,
            "bilingual": result["translation"] is not None,
        }
        if result["translation_codes"]:
            details["reason"] = REASON_TRANSLATION_DROPPED
            details["translation_codes"] = result["translation_codes"][:8]
            logger.info(
                "Interview translation dropped for session %s: %s",
                session.id,
                ",".join(result["translation_codes"]),
            )
        audit.record(
            db,
            action="interview.turn_generated",
            clinic_id=session.clinic_id,
            actor_type="system",
            target_type="interview_turn",
            target_id=turn.id,
            details=details,
        )
        return turn_view(turn)

    reason = {"invalid_output": REASON_INVALID, "timeout": REASON_TIMEOUT}.get(
        outcome, REASON_ERROR
    )
    if error_code != "busy":  # a saturated pool is not a provider failure
        session.interview_failures = (session.interview_failures or 0) + 1
    stopped = (session.interview_failures or 0) >= MAX_FAILURES
    if stopped:
        session.interview_state = INTERVIEW_STOPPED
    logger.info("Interview fallback for session %s: %s", session.id, reason)
    _audit_fallback(db, session, seq, reason, stopped)
    return questionnaire_view(definition, rows)


# ---------------------------------------------------------------------------
# Answers
# ---------------------------------------------------------------------------


def _session_turn(db: Session, session: IntakeSession, turn_id: uuid.UUID) -> InterviewTurn:
    turn = db.scalar(select(InterviewTurn).where(InterviewTurn.id == turn_id).with_for_update())
    if turn is None or turn.intake_session_id != session.id:
        raise HTTPException(status_code=404, detail="This question is not part of the form.")
    return turn


def parse_turn_ref(question_id: str) -> uuid.UUID | None:
    """'turn:<uuid>' -> uuid (None when it is not a turn reference)."""
    if not question_id.startswith(TURN_PREFIX):
        return None
    try:
        return uuid.UUID(question_id[len(TURN_PREFIX) :])
    except ValueError:
        raise HTTPException(
            status_code=404, detail="This question is not part of the form."
        ) from None


def turn_ref(turn: InterviewTurn) -> str:
    return f"{TURN_PREFIX}{turn.id}"


def require_recordable_turn(db: Session, session: IntakeSession, question_id: str) -> None:
    """Voice recording for a follow-up turn: it must be a turn of this session that is still
    open or answered (an answer may be changed)."""
    turn_id = parse_turn_ref(question_id)
    if turn_id is None:
        raise HTTPException(status_code=404, detail="This question is not part of the form.")
    turn = _session_turn(db, session, turn_id)
    if turn.status == TURN_SKIPPED:
        raise api_error(409, "This question is closed.", "turn_closed")


def _choice_mismatch() -> HTTPException:
    return api_error(422, "Choose one of the answers shown.", "choice_mismatch")


def _validate_turn_value(
    turn: InterviewTurn, answer_state: str, value, choice_index: int | None = None
) -> dict | None:
    if choice_index is not None:
        # Bilingual screens: the option is identified by index AND its original-language
        # text, so the stored meaning is the same whichever language was on screen.
        choices = list(turn.choices or [])
        if (
            answer_state != ANSWERED
            or not isinstance(value, dict)
            or set(value) != {"choice"}
            or not 0 <= choice_index < len(choices)
            or value["choice"] != choices[choice_index]
        ):
            raise _choice_mismatch()
        return {"choice": choices[choice_index], "choice_index": choice_index}
    if answer_state not in TURN_ANSWER_STATES:
        raise HTTPException(status_code=422, detail="This answer state is not allowed here.")
    if answer_state != ANSWERED:
        if value not in (None, {}):
            raise HTTPException(status_code=422, detail="This answer state takes no value.")
        return None
    if not isinstance(value, dict) or len(value) != 1:
        raise HTTPException(status_code=422, detail="Please give your answer.")
    if "text" in value:
        text = value["text"]
        if not isinstance(text, str) or not text.strip():
            raise HTTPException(status_code=422, detail="Please give your answer.")
        text = text.strip()
        if len(text) > MAX_ANSWER_CHARS:
            raise HTTPException(status_code=422, detail="This answer is too long.")
        return {"text": text}
    if "choice" in value:
        choice = value["choice"]
        if not isinstance(choice, str) or choice not in (turn.choices or []):
            raise HTTPException(status_code=422, detail="Choose one of the answers shown.")
        return {"choice": choice}
    raise HTTPException(status_code=422, detail="Please give your answer.")


def _transcript_for_turn(
    db: Session,
    session: IntakeSession,
    turn: InterviewTurn,
    transcript_id: uuid.UUID,
    value: dict | None,
    previous: InterviewAnswer | None,
) -> VoiceTranscript:
    transcript = db.scalar(
        select(VoiceTranscript).where(VoiceTranscript.id == transcript_id).with_for_update()
    )
    if transcript is None or transcript.intake_session_id != session.id:
        raise api_error(
            422, "This recording does not belong to this question.", "invalid_voice_transcript"
        )
    if value is None or "text" not in value:
        raise api_error(
            422, "A recording can only give a spoken answer.", "invalid_voice_transcript"
        )
    if transcript.question_id != turn_ref(turn):
        raise api_error(
            409, "This recording belongs to another question.", "voice_transcript_wrong_turn"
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


def _same_value(old: dict | None, new: dict | None) -> bool:
    """Same answer content: the chosen option / typed text; ``choice_index`` is ignored."""
    if old is None or new is None:
        return old == new
    return old.get("choice") == new.get("choice") and old.get("text") == new.get("text")


def _insert_answer(
    db: Session, new: InterviewAnswer, previous: InterviewAnswer | None
) -> InterviewAnswer:
    """Same three steps as intake_service.insert_answer (one current row per turn, immediate
    self-referencing foreign key)."""
    if previous is not None:
        previous.superseded_by_id = previous.id
        db.flush()
    db.add(new)
    db.flush()
    if previous is not None:
        previous.superseded_by_id = new.id
        db.flush()
    return new


def answer_turn(
    db: Session,
    session: IntakeSession,
    turn_id: uuid.UUID,
    answer_state: str,
    value,
    voice_transcript_id: uuid.UUID | None,
    settings: Settings,
    choice_index: int | None = None,
) -> dict:
    """Save (or change) the answer of a follow-up turn and return the next step. The caller
    has checked consent and commits."""
    answer, turn, _changed = save_turn_answer(
        db, session, turn_id, answer_state, value, voice_transcript_id, choice_index=choice_index
    )
    return {
        "answer_id": str(answer.id),
        "turn_id": str(turn.id),
        "next": next_step(db, session, settings),
    }


def save_turn_answer(
    db: Session,
    session: IntakeSession,
    turn_id: uuid.UUID,
    answer_state: str,
    value,
    voice_transcript_id: uuid.UUID | None,
    *,
    choice_index: int | None = None,
) -> tuple[InterviewAnswer, InterviewTurn, bool]:
    """Save (or change) the answer of a follow-up turn; returns the saved InterviewAnswer
    (the previous row when the content is unchanged), its turn, and whether a new row was
    added. Lets the route run the free-text safety rules before the next (slow) AI call."""
    from app.services import voice_service  # voice_service imports this module lazily too

    turn = _session_turn(db, session, turn_id)
    if turn.status == TURN_SKIPPED:
        raise api_error(409, "This question is closed.", "turn_closed")
    clean = _validate_turn_value(turn, answer_state, value, choice_index)
    previous = _current_answers(db, [turn.id]).get(turn.id)
    transcript = None
    if voice_transcript_id is not None:
        if answer_state != ANSWERED:
            raise api_error(
                422, "A recording can only give a spoken answer.", "invalid_voice_transcript"
            )
        transcript = _transcript_for_turn(db, session, turn, voice_transcript_id, clean, previous)
        voice_service.mark_used(transcript)
    unchanged = (
        previous is not None
        and previous.answer_state == answer_state
        and _same_value(previous.value, clean)
    )
    if unchanged:
        answer = previous
    else:
        answer = _insert_answer(
            db,
            InterviewAnswer(
                id=uuid.uuid4(),
                clinic_id=session.clinic_id,
                turn_id=turn.id,
                answer_state=answer_state,
                value=clean,
                input_mode=INPUT_VOICE if transcript is not None else INPUT_TYPED,
                voice_transcript_id=transcript.id if transcript is not None else None,
                # Session language when answered (may differ from the turn's language).
                language=session.language or turn.language,
            ),
            previous,
        )
        turn.status = TURN_ANSWERED
        actor_type, actor_id = svc.actor_for(session)
        audit.record(
            db,
            action="interview.turn_answered",
            clinic_id=session.clinic_id,
            actor_type=actor_type,
            actor_user_id=actor_id,
            target_type="interview_turn",
            target_id=turn.id,
            details={
                "encounter_id": str(turn.encounter_id),
                "intake_session_id": str(session.id),
                "interview_answer_id": str(answer.id),
                "seq": turn.seq,
                "origin": turn.origin,
                "answer_state": answer_state,
                "input_mode": answer.input_mode,
                "changed": previous is not None,
                "voice_transcript_id": str(transcript.id) if transcript is not None else None,
            },
        )
    db.flush()
    return answer, turn, not unchanged


def skip_open_turns(db: Session, session: IntakeSession) -> int:
    """Mark unanswered turns of the session skipped (submit / end). Returns the count."""
    turns = db.scalars(
        select(InterviewTurn).where(
            InterviewTurn.intake_session_id == session.id, InterviewTurn.status == TURN_ASKED
        )
    ).all()
    for turn in turns:
        turn.status = TURN_SKIPPED
    return len(turns)
