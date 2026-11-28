"""AI drafting: provider selection, de-identified payload, strict output validation,
bounded attempts with timeouts, and AIRun records (never any patient text).

AI failure never blocks the workflow: callers fall back to the Basic Draft.

`run_ai` is the entry point used by the submit hook and the clinician's "retry AI": with the
background worker enabled (AI_WORKER_ENABLED) it only queues a job (`ai_jobs`) and returns
outcome "queued"; otherwise, and inside the worker, `run_ai_now` calls the provider.

Hosted providers (`anthropic_bedrock`, `anthropic`) are data processors: they run only for a
Facility with `ai_enabled` and a recorded DPA reference, only when the configured endpoint
processes data in India (unless AI_ALLOW_OUTSIDE_INDIA), and only while the latest AI quality
suite run for the current provider + model + prompt version passed. All of this is checked
before every run (`get_provider`); a blocked run falls back to the Basic Draft and is recorded
as an AIRun with error code `quality_gate` or `region_not_allowed`. Only text is ever sent —
never audio.
"""

import copy
import logging
import re
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    AIRun,
    Clinic,
    Encounter,
    IntakeAnswer,
    InterviewAnswer,
    InterviewTurn,
    Patient,
    QuestionnaireVersion,
)
from app.models.constants import AI_PURPOSE_DRAFT
from app.providers.ai_anthropic import AnthropicAIProvider, AnthropicBedrockAIProvider
from app.providers.ai_base import (
    DEFAULT_SUGGESTION_CAP,
    HPI_FIELD,
    MAX_REASON_WORDS,
    MISSING_STATES,
    PROMPT_VERSION,
    REGION_NOT_ALLOWED,
    TASK_INSTRUCTIONS,
    TURN_QUESTION_PREFIX,
    AIProvider,
    AIProviderBusy,
    AIProviderError,
    AIProviderInvalidOutput,
    AIProviderTimeout,
    choice_statement_text,
    content_letters,
    effective_fields,
    has_negation,
    is_text_question,
    negated_occurrence,
    normalise,
    quote_occurrences,
    render_value,
    split_items,
    visible_question_ids,
)
from app.providers.ai_mock import MockAIProvider
from app.schemas.draft import AI_LABEL, MAX_SUGGESTED_TESTS, DraftContent, SuggestedTest

logger = logging.getLogger("app.ai")

MAX_ATTEMPTS = 5
# AIRun error code when a hosted provider is blocked at run time: no DPA reference, or no
# passing AI quality suite run for the current provider + model + prompt version.
QUALITY_GATE = "quality_gate"
# Reasons from get_provider that mean "a hosted provider is configured but must not run".
GATE_REASONS = (QUALITY_GATE, REGION_NOT_ALLOWED)

# Hosted provider adapters: name -> factory(settings). Each runs only for a Facility with
# ai_enabled, a recorded DPA, an India endpoint and a passing AI quality suite run for the
# provider + model + prompt version (re-checked before every run, see get_provider).
# - anthropic_bedrock: Claude on Amazon Bedrock, India region (ap-south-1, India-only
#   inference profile by default) — the provider intended for a pilot.
# - anthropic: Anthropic API directly; processes data outside India — for testing with
#   synthetic data only; not for patient data unless the hospital's DPA explicitly allows it.
HOSTED_PROVIDERS: dict[str, Callable[[Settings], AIProvider]] = {
    "anthropic_bedrock": AnthropicBedrockAIProvider,
    "anthropic": AnthropicAIProvider,
}

# Summary / AI-written text must not diagnose, advise or reassure.
BANNED_TERMS = (
    "diagnos",
    "you have",
    "likely",
    "probably",
    "suggest",
    "recommend",
    "prescri",
    "should take",
    "should be",
    "advis",
    "treatment",
    "consistent with",
    "indicative",
    "rule out",
    "safe",
    "nothing serious",
    "no need",
    "not serious",
    # Triage-like wording (urgency, priority, levels, scores, likely conditions) would make
    # the draft look like a medical-device triage output: never in AI-written text.
    "urgent",
    "urgency",
    "emergency",
    "priority",
    "triage",
    "score",
    "high risk",
    "low risk",
    "at risk",
    "suggestive",
    "severity",
    "don't worry",
    "do not worry",
    "reassur",
    "normal",
    # FR-75: clinical-status and likelihood words read as a triage judgement ("Stable; no
    # red flags reported", "probable infection"). "probable" also covers "improbable".
    "red flag",
    "red-flag",
    "redflag",
    "stable",
    "probable",
    "निदान",
    "इलाज",
    "सुरक्षित",
    "चिंता न",
    "घबराएं नहीं",
    "आपातकाल",
    "आपात",
    "गंभीर स्थिति",
    "संभावित",
    "प्राथमिकता",
    "संभवत",  # probably (संभवतः, संभवत:)
    "स्थिर",  # stable (also matches अस्थिर, unstable)
    "खतरे के संकेत",  # danger signs / red flags
    "खतरे का संकेत",
    "खतरे की घंटी",
    "रेड फ्लैग",
)

# Extra wording refused in a test suggestion's reason (on top of BANNED_TERMS): exclusion
# language and condition names would turn a "consideration for the doctor" into a diagnosis.
# Matched at a word start in the normalised reason (verbatim patient quotes exempt).
SUGGESTION_BANNED_TERMS = (
    "r/o",
    "exclude",
    "excluding",
    "confirm",
    "screen for",
    "check for",
    "evaluate for",
    "suspect",
    "possible",
    "could be",
    "might be",
    "may be",
    "sign of",
    "signs of",
    "due to",
    "caused by",
    "infection",
    "malaria",
    "dengue",
    "typhoid",
    "tubercul",
    "covid",
    "diabet",
    "anaemi",
    "anemi",
    "jaundice",
    "hepatitis",
    "pneumonia",
    "cancer",
    "tumour",
    "tumor",
    "thyroid disease",
    "hypothyroid",
    "hyperthyroid",
    "kidney disease",
    "heart attack",
    "stroke",
    "uti",
    "मलेरिया",
    "डेंगू",
    "टाइफाइड",
    "मधुमेह",
    "डायबिटीज",
    "संक्रमण",
    "टीबी",
    "पीलिया",
    "कैंसर",
    "की पुष्टि",
    "पता लगाने",
    "जाँचने के लिए",
    "जांचने के लिए",
    # Review additions: more condition names and likelihood words (EN, Hinglish, Hindi).
    "likely",
    "probable",
    "viral",
    "flu",
    "influenza",
    "asthma",
    "arthritis",
    "ulcer",
    "sepsis",
    "hypertension",
    "chikungunya",
    "tb",
    "maleria",
    "dengu",
    "taifaid",
    "taifoid",
    "piliya",
    "sugar ki bimari",
    "टायफॉइड",
    "टाइफॉइड",
    "टायफाइड",
    "वायरल",
    "फ्लू",
    "अस्थमा",
    "दमा",
    "गठिया",
    "अल्सर",
    "सेप्सिस",
    "उच्च रक्तचाप",
    "चिकनगुनिया",
    "तपेदिक",
    "क्षय रोग",
)
# "rule out", "rules out", "ruling out" (and "rule-out").
_RULE_OUT = re.compile(r"(?<!\w)rul(?:e|es|ed|ing)[\s-]*out(?!\w)")
# Maximum catalogue entries sent to the AI (keeps the payload bounded).
MAX_CATALOGUE_ENTRIES = 100
# suggestions_dropped is stored as a bounded count (schema limit).
MAX_DROPPED_COUNT = 1000
# A reason's quotes must include a word of at least this many letters (Devanagari: characters).
MIN_CONTENT_LETTERS = 4
_QUOTED = re.compile(r"[“\"]([^”\"]+)[”\"]")


# ---------------------------------------------------------------------------
# Provider selection
# ---------------------------------------------------------------------------


def provider_name(settings: Settings) -> str:
    return (settings.ai_provider or "").strip().lower() or "disabled"


def is_hosted(name: str) -> bool:
    return name in HOSTED_PROVIDERS


def make_provider(settings: Settings, name: str | None = None) -> tuple[AIProvider | None, str]:
    """Build the named (default: configured) provider without the Facility checks — used by
    the AI quality suite, which must run before a hosted provider can be enabled."""
    name = (name or provider_name(settings)).strip().lower()
    if name in ("", "disabled", "none", "off"):
        return None, "disabled"
    if name == "mock":
        # Runs locally; nothing leaves the server, so no DPA is needed.
        return MockAIProvider(), "ok"
    factory = HOSTED_PROVIDERS.get(name)
    if factory is None:
        logger.warning("Unknown AI provider %r configured; AI drafting is disabled.", name)
        return None, "unknown_provider"
    return factory(settings), "ok"


def residency_error(provider: AIProvider, settings: Settings) -> str | None:
    """None when patient data may go to this hosted provider's configured endpoint, else
    "region_not_allowed". Adapters report it themselves (`residency_error()`); an adapter that
    cannot say where it processes data counts as outside India. A custom AI_BASE_URL always
    needs AI_ALLOW_OUTSIDE_INDIA."""
    if settings.ai_allow_outside_india:
        return None
    if (settings.ai_base_url or "").strip():
        return REGION_NOT_ALLOWED
    check = getattr(provider, "residency_error", None)
    if not callable(check):
        return REGION_NOT_ALLOWED
    return check()


def hosted_gate_error(
    db: Session | None,
    provider: AIProvider,
    settings: Settings,
    prompt_version: str | None = None,
) -> str | None:
    """Runtime gate for a hosted provider (data residency, then a passing AI quality suite run
    for this exact provider + model + prompt version). None = may run; else a short code.
    `prompt_version` defaults to the provider's drafting prompt; the kiosk interviewer passes
    its own (`INTERVIEW_PROMPT_VERSION`)."""
    code = residency_error(provider, settings)
    if code:
        return code
    if db is None:
        return QUALITY_GATE  # cannot verify: fail closed
    from app.services import ai_quality  # local import: ai_quality imports this module

    if not ai_quality.quality_gate_passed(
        db,
        str(getattr(provider, "name", "")),
        getattr(provider, "model", None),
        prompt_version or str(getattr(provider, "prompt_version", PROMPT_VERSION)),
    ):
        return QUALITY_GATE
    return None


def get_provider(
    settings: Settings, clinic: Clinic | None, db: Session | None = None, quiet: bool = False
) -> tuple[AIProvider | None, str]:
    """(provider, reason). Provider None means AI drafting is off (Basic Draft only).

    A hosted provider is a data processor and is re-checked before every run (not only when
    AI was switched on, so a later change of AI_PROVIDER, AI_MODEL, AWS_REGION or AI_BASE_URL
    cannot send data to an unvalidated model or region):
    - the Facility has ai_enabled, else "facility_ai_disabled";
    - a DPA reference is recorded, else "quality_gate";
    - the endpoint processes data in India (or AI_ALLOW_OUTSIDE_INDIA), else
      "region_not_allowed";
    - the latest AI quality suite run for the provider + model + prompt version passed (needs
      `db`), else "quality_gate".
    """
    name = provider_name(settings)
    if not is_hosted(name):
        return make_provider(settings, name)
    if clinic is None or not clinic.ai_enabled:
        return None, "facility_ai_disabled"
    if not (clinic.ai_dpa_reference or "").strip():
        return None, QUALITY_GATE
    provider, reason = make_provider(settings, name)
    if provider is None:
        return None, reason
    code = hosted_gate_error(db, provider, settings)
    if code:
        if quiet:  # status checks must not log on every poll
            return None, code
        logger.warning(
            "Hosted AI provider %s (model %s) blocked by the runtime gate: %s",
            name,
            getattr(provider, "model", None),
            code,
        )
        return None, code
    return provider, reason


# ---------------------------------------------------------------------------
# De-identification
# ---------------------------------------------------------------------------

REDACTED = "[redacted]"
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_AADHAAR = re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)")
_MOBILE = re.compile(r"(?<![\d+])(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)")
_LONG_DIGITS = re.compile(r"(?<!\d)\d(?:[ -]?\d){9,}(?!\d)")


def name_tokens(full_name: str | None) -> list[str]:
    tokens = re.split(r"[\s.,'-]+", full_name or "")
    return sorted({t for t in tokens if len(t) >= 3}, key=len, reverse=True)


def redact_text(text: str, tokens: list[str]) -> str:
    """Best-effort removal of phone numbers, Aadhaar-like numbers, emails and the patient's
    own name tokens from free text."""
    text = _EMAIL.sub(REDACTED, text)
    text = _AADHAAR.sub(REDACTED, text)
    text = _MOBILE.sub(REDACTED, text)
    text = _LONG_DIGITS.sub(REDACTED, text)
    for token in tokens:
        text = re.sub(rf"(?<!\w){re.escape(token)}(?!\w)", REDACTED, text, flags=re.IGNORECASE)
    return text


def current_answers(db: Session, encounter_id: uuid.UUID) -> list[IntakeAnswer]:
    return list(
        db.scalars(
            select(IntakeAnswer)
            .where(
                IntakeAnswer.encounter_id == encounter_id,
                IntakeAnswer.superseded_by_id.is_(None),
                IntakeAnswer.voided_at.is_(None),
            )
            .order_by(IntakeAnswer.created_at)
        )
    )


def interview_turn_items(db: Session, encounter_id: uuid.UUID) -> list[dict]:
    """The Encounter's kiosk AI follow-up turns that have a current (not superseded) answer,
    oldest first, as {turn_id, question_text, answer_id, answer_state, value, language}.
    Unanswered (open or skipped) turns are left out; a changed answer appears only as its
    current row."""
    rows = db.execute(
        select(InterviewTurn, InterviewAnswer)
        .join(InterviewAnswer, InterviewAnswer.turn_id == InterviewTurn.id)
        .where(
            InterviewTurn.encounter_id == encounter_id,
            InterviewAnswer.superseded_by_id.is_(None),
        )
        .order_by(InterviewTurn.created_at, InterviewTurn.seq, InterviewTurn.id)
    ).all()
    return [
        {
            "turn_id": str(turn.id),
            "question_text": turn.question_text,
            "answer_id": str(answer.id),
            "answer_state": answer.answer_state,
            "value": answer.value,
            # The language the patient answered in (story 9: may differ from the turn's).
            "language": answer.language or turn.language,
        }
        for turn, answer in rows
    ]


def build_payload(db: Session, encounter: Encounter, *, redact: bool = True) -> dict:
    """Question ids, English question text, answer states and values — nothing else — plus
    the answered kiosk AI follow-up turns (as extra long-text questions "turn:<id>"), the
    Facility's approved test catalogue (codes and names only) and the suggestion cap.

    Never includes the patient's name, UHID, mobile, patient number or birth year. With
    redact=True free text is scrubbed (for the AI); redact=False is for the Basic Draft,
    which never leaves the server.
    """
    from app.services import test_catalogue  # local import: keeps import order simple

    version = (
        db.get(QuestionnaireVersion, encounter.questionnaire_version_id)
        if encounter.questionnaire_version_id
        else None
    )
    definition = (version.definition if version else None) or {"questions": []}
    answers = [
        {
            "answer_id": str(a.id),
            "question_id": a.question_id,
            "answer_state": a.answer_state,
            "value": a.value,
            "language": a.language,
        }
        for a in current_answers(db, encounter.id)
    ]
    tokens: list[str] = []
    if redact:
        patient = db.get(Patient, encounter.patient_id)
        tokens = name_tokens(patient.full_name if patient else None)
    clinic = db.get(Clinic, encounter.clinic_id)
    cap = clinic.test_suggestion_cap if clinic is not None else DEFAULT_SUGGESTION_CAP
    catalogue = [
        {"code": t["code"], "name": t["name_en"]}
        for t in test_catalogue.approved_tests(db, encounter.clinic_id)
    ]
    return payload_from_answers(
        definition,
        answers,
        redact=redact,
        tokens=tokens,
        turns=interview_turn_items(db, encounter.id),
        catalogue=catalogue,
        suggestion_cap=DEFAULT_SUGGESTION_CAP if cap is None else cap,
    )


def _turn_value(value: object) -> dict | None:
    """A follow-up answer as a long-text value: a chosen option becomes the option's words."""
    if not isinstance(value, dict):
        return None
    if isinstance(value.get("text"), str):
        return {"text": value["text"]}
    if isinstance(value.get("choice"), str):
        return {"text": value["choice"]}
    return None


def payload_from_answers(
    definition: dict,
    answers: list[dict],
    *,
    redact: bool = True,
    tokens: list[str] | None = None,
    turns: list[dict] | None = None,
    catalogue: list[dict] | None = None,
    suggestion_cap: int = DEFAULT_SUGGESTION_CAP,
) -> dict:
    """Pure core of build_payload. `answers` are the current answers as dicts
    {answer_id, question_id, answer_state, value, language} (later entries win). `turns` are
    answered kiosk follow-up turns {turn_id, question_text, answer_id, answer_state, value,
    language}; `catalogue` the approved tests [{code, name}]."""
    by_qid = {a["question_id"]: a for a in answers}
    visible = visible_question_ids(
        definition, {qid: (a["answer_state"], a["value"]) for qid, a in by_qid.items()}
    )
    fields = effective_fields(definition)
    tokens = tokens or []

    questions = []
    payload_answers = []
    unanswered_required = []
    for question in definition.get("questions", []):
        qid = question["id"]
        if qid not in visible:
            continue  # hidden by branching: "not asked", never listed
        entry = {
            "question_id": qid,
            "type": question.get("type"),
            "text": (question.get("text") or {}).get("en", ""),
            "field": fields.get(qid, "other"),
            "required": bool(question.get("required")),
            "critical": bool(question.get("critical")),
        }
        if question.get("options"):
            entry["options"] = [
                {"value": o.get("value"), "label": (o.get("label") or {}).get("en", "")}
                for o in question["options"]
            ]
        if question.get("unit"):
            entry["unit"] = question["unit"]
        questions.append(entry)
        answer = by_qid.get(qid)
        if answer is None:
            if question.get("required"):
                unanswered_required.append(qid)
            continue
        value = copy.deepcopy(answer["value"]) if answer["value"] is not None else None
        if redact and isinstance(value, dict) and isinstance(value.get("text"), str):
            value["text"] = redact_text(value["text"], tokens)
        payload_answers.append(
            {
                "answer_id": str(answer["answer_id"]),
                "question_id": qid,
                "answer_state": answer["answer_state"],
                "value": value,
                "language": answer.get("language"),
            }
        )
    for turn in turns or []:
        qid = f"{TURN_QUESTION_PREFIX}{turn['turn_id']}"
        question_text = str(turn.get("question_text") or "")
        questions.append(
            {
                "question_id": qid,
                "type": "long_text",
                "text": redact_text(question_text, tokens) if redact else question_text,
                "field": HPI_FIELD,
                "required": False,
                "critical": False,
            }
        )
        value = _turn_value(turn.get("value")) if turn["answer_state"] == "answered" else None
        if redact and value is not None:
            value["text"] = redact_text(value["text"], tokens)
        payload_answers.append(
            {
                "answer_id": str(turn["answer_id"]),
                "question_id": qid,
                "answer_state": turn["answer_state"],
                "value": value,
                "language": turn.get("language"),
            }
        )
    return {
        "prompt_version": PROMPT_VERSION,
        "task": TASK_INSTRUCTIONS,
        "questions": questions,
        "answers": payload_answers,
        "unanswered_required": unanswered_required,
        "test_catalogue": [
            {"code": str(t["code"]), "name": str(t["name"])}
            for t in (catalogue or [])[:MAX_CATALOGUE_ENTRIES]
        ],
        "suggestion_cap": max(0, min(int(suggestion_cap), MAX_SUGGESTED_TESTS)),
    }


# ---------------------------------------------------------------------------
# Output validation
# ---------------------------------------------------------------------------


class AIOutputInvalid(ValueError):
    """Carries short machine codes only (never patient text)."""

    def __init__(self, codes: list[str]):
        self.codes = codes or ["invalid"]
        super().__init__(", ".join(self.codes))


def _strip_verbatim_quotes(text: str, answer_texts: list[str]) -> str:
    """Remove quoted spans that are verbatim patient words, so a quoted 'safe' from the
    patient does not trip the banned-terms check while AI-written words still do."""
    folded_answers = [normalise(t) for t in answer_texts]

    def repl(match: re.Match) -> str:
        inner = normalise(match.group(1))
        if inner and any(inner in a for a in folded_answers):
            return " "
        return match.group(0)

    return re.sub(r"[“\"]([^”\"]+)[”\"]", repl, text)


def banned_term(text: str, answer_texts: list[str]) -> str | None:
    folded = normalise(_strip_verbatim_quotes(text, answer_texts))
    for term in BANNED_TERMS:
        if term.casefold() in folded:
            return term
    return None


def _answer_text(answer: dict) -> str:
    value = answer.get("value") or {}
    return str(value.get("text") or "") if isinstance(value, dict) else ""


def _segment_containing(text: str, quote: str) -> str:
    """The list item / clause of `text` that contains `quote` (for negation checks)."""
    folded_quote = normalise(quote)
    for piece in re.split(r"[,;\n.]+", text):
        if folded_quote in normalise(piece):
            return piece
    return text


def suggestion_banned_term(text: str, answer_texts: list[str]) -> str | None:
    """A banned term (the draft list plus the suggestion-only list) in a suggestion reason;
    verbatim patient quotes are exempt."""
    found = banned_term(text, answer_texts)
    if found:
        return found
    folded = normalise(_strip_verbatim_quotes(text, answer_texts))
    if _RULE_OUT.search(folded):
        return "rule out"
    for term in SUGGESTION_BANNED_TERMS:
        # Short terms ("uti", "r/o") must be whole words; longer ones may be stems.
        end = r"(?!\w)" if len(term) <= 3 else ""
        if re.search(rf"(?<!\w){re.escape(term.casefold())}{end}", folded):
            return term
    return None


def filter_suggestions(raw: object, payload: dict) -> tuple[list[dict], int]:
    """Keep only valid test suggestions -> (kept, dropped count). Never raises: a bad
    suggestion is dropped and the draft stays valid. Dropped: not an object or wrong shape,
    unknown code (not in the payload's approved catalogue), duplicate code, a reason over
    MAX_REASON_WORDS words, no cited source or a cited id that is not an answered answer of
    the payload, a reason not grounded in the cited answers (`_grounded_quotes`), a cited
    answer that negates what the reason quotes ("no fever", "bukhar nahi hai"), a banned term
    in the reason; the rest is truncated to the payload's cap. The stored name is always the
    catalogue's name (never AI-written). Only the patient's own answer values are exempt from
    the banned-term check when quoted — never question texts (follow-up questions are
    AI-written)."""
    items = raw if isinstance(raw, list) else ([] if raw is None else [raw])
    catalogue = {str(t["code"]): str(t["name"]) for t in payload.get("test_catalogue") or []}
    cap = max(0, min(int(payload.get("suggestion_cap") or 0), MAX_SUGGESTED_TESTS))
    answers = {a["answer_id"]: a for a in payload.get("answers", [])}
    answer_texts = [_answer_text(a) for a in answers.values() if _answer_text(a)]
    kept: list[dict] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        code = item.get("code")
        if not isinstance(code, str) or code not in catalogue or code in seen:
            continue
        try:
            suggestion = SuggestedTest.model_validate({**item, "name": catalogue[code]})
        except ValidationError:
            continue
        if len(suggestion.reason.split()) > MAX_REASON_WORDS:
            continue
        cited = [answers.get(str(aid)) for aid in suggestion.source_answer_ids]
        if any(a is None or a["answer_state"] != "answered" for a in cited):
            continue
        if not reason_grounded(suggestion.reason, cited):
            continue
        if suggestion_banned_term(suggestion.reason, answer_texts):
            continue
        seen.add(code)
        kept.append(suggestion.model_dump(mode="json"))
    final = kept[:cap]
    return final, min(len(items) - len(final), MAX_DROPPED_COUNT)


def reason_grounded(reason: str, cited: list[dict]) -> bool:
    """A suggestion reason is grounded in what the patient said when:
    - it has at least one quoted span (“…” or "…") and EVERY quoted span occurs verbatim, as
      whole words, in at least one cited answer's text;
    - at least one span contains a content word of MIN_CONTENT_LETTERS or more letters
      (Devanagari counted by characters), so "the" or "ain" ground nothing;
    - no occurrence of any span in any cited answer is negated ("fever yesterday, no fever
      today" fails for "fever"; see ai_base.negated_occurrence)."""
    texts = [_answer_text(a) for a in cited if _answer_text(a)]
    quotes = [normalise(m.group(1)).strip(" .,;:!?।") for m in _QUOTED.finditer(reason)]
    if not quotes or not texts:
        return False
    has_content_word = False
    for quote in quotes:
        containing = [t for t in texts if quote_occurrences(t, quote)]
        if not containing:
            return False
        if any(negated_occurrence(t, quote) for t in containing):
            return False
        if any(content_letters(word) >= MIN_CONTENT_LETTERS for word in quote.split()):
            has_content_word = True
    return has_content_word


def validate_output(content: object, payload: dict) -> dict:
    """Strict check of an AI output against the de-identified payload it was built from.

    Returns the normalised content dict, or raises AIOutputInvalid with reason codes. Test
    suggestions never fail the draft: invalid ones are dropped (`filter_suggestions`) and
    only their number is kept (`suggestions_dropped`).
    """
    if not isinstance(content, dict):
        raise AIOutputInvalid(["not_object"])
    content = dict(content)
    suggestions, dropped = filter_suggestions(content.pop("suggested_tests", None), payload)
    content.pop("suggestions_dropped", None)
    content["suggested_tests"] = suggestions
    content["suggestions_dropped"] = dropped
    try:
        draft = DraftContent.model_validate(content)
    except ValidationError as exc:
        kinds = sorted({str(err.get("type")) for err in exc.errors()})
        raise AIOutputInvalid([f"schema:{k}" for k in kinds][:5]) from None

    questions = {q["question_id"]: q for q in payload.get("questions", [])}
    answers = {a["answer_id"]: a for a in payload.get("answers", [])}
    # Verbatim patient words and FIXED (clinician-approved) questionnaire texts may be quoted
    # inside AI-written text. Kiosk follow-up questions ("turn:<id>") are AI-written, so quoting
    # them must not escape the banned-term check (same rule as `filter_suggestions`).
    answer_texts = [_answer_text(a) for a in answers.values() if _answer_text(a)]
    answer_texts += [
        q.get("text", "")
        for qid, q in questions.items()
        if q.get("text") and not str(qid).startswith(TURN_QUESTION_PREFIX)
    ]
    codes: list[str] = []

    def fail(code: str) -> None:
        if code not in codes:
            codes.append(code)

    if draft.draft_kind != "ai" or draft.label != AI_LABEL:
        fail("label")
    if draft.clinician_note or draft.clinician_assessment:
        fail("clinician_text_from_ai")

    statements = draft.fields.statements()
    ids = [s.id for _, s in statements]
    if len(ids) != len(set(ids)):
        fail("duplicate_statement_id")

    cited_in_field: dict[str, set[str]] = {"medications": set(), "allergies": set()}
    quotes_in_field: dict[str, list[str]] = {"medications": [], "allergies": []}

    for field, statement in statements:
        if statement.origin == "clinician":
            fail("clinician_origin_from_ai")
        if statement.marked_incorrect:
            fail("marked_incorrect_from_ai")
        cited = [answers.get(str(aid)) for aid in statement.source_answer_ids]
        if not statement.source_answer_ids:
            fail("no_source")
            continue
        if any(a is None for a in cited):
            fail("unknown_answer_id")
            continue
        if any(a["answer_state"] != "answered" for a in cited):
            fail("cites_unanswered")
            continue
        if set(statement.source_question_ids) != {a["question_id"] for a in cited}:
            fail("question_mismatch")
            continue
        cited_q = [questions.get(a["question_id"]) for a in cited]
        if any(q is None for q in cited_q):
            fail("unknown_question_id")
            continue
        pairs = list(zip(cited_q, cited, strict=True))
        text_pairs = [(q, a) for q, a in pairs if is_text_question(q)]
        rendered = [render_value(q, a.get("value")) for q, a in pairs if not is_text_question(q)]
        choice_texts = [
            normalise(choice_statement_text(q, a.get("value")))
            for q, a in pairs
            if not is_text_question(q)
        ]

        if statement.quote is not None:
            folded_quote = normalise(statement.quote)
            sources = [normalise(_answer_text(a)) for _, a in text_pairs] + [
                normalise(r) for r in rendered
            ]
            if not folded_quote or not any(folded_quote in s for s in sources):
                fail("quote_not_in_answer")
                continue

        if field in ("medications", "allergies"):
            if text_pairs:
                if statement.quote is None:
                    fail("quote_required")
                    continue
                if normalise(statement.text) not in normalise(statement.quote):
                    fail("text_not_in_quote")
                    continue
                quote_has_negation = has_negation(statement.quote)
                for _, a in text_pairs:
                    if normalise(statement.quote) in normalise(_answer_text(a)):
                        segment = _segment_containing(_answer_text(a), statement.quote)
                        if has_negation(segment) and not quote_has_negation:
                            fail("negation_dropped")
                        cited_in_field[field].add(a["answer_id"])
                quotes_in_field[field].append(normalise(statement.quote))
            else:
                if statement.quote is not None or normalise(statement.text) not in choice_texts:
                    fail("choice_mismatch")
            continue

        if statement.origin == "patient":
            folded_text = normalise(statement.text)
            verbatim = any(folded_text in normalise(_answer_text(a)) for _, a in text_pairs)
            if not verbatim and folded_text not in choice_texts:
                fail("patient_text_not_verbatim")
        elif banned_term(statement.text, answer_texts):
            fail("statement_banned_term")

    # Completeness: every answered medicines/allergies text is cited, item by item.
    for answer in answers.values():
        question = questions.get(answer["question_id"])
        if question is None or answer["answer_state"] != "answered":
            continue
        field = question.get("field")
        if field not in cited_in_field or not is_text_question(question):
            continue
        text = _answer_text(answer)
        if not text.strip():
            continue
        if answer["answer_id"] not in cited_in_field[field]:
            fail(f"incomplete_{field}")
            continue
        for item in split_items(text):
            folded_item = normalise(item)
            if not any(folded_item in q or q in folded_item for q in quotes_in_field[field] if q):
                fail(f"incomplete_{field}")
                break

    # Missing answers must stay visible as missing.
    listed_missing = {m.question_id for m in draft.missing}
    for answer in answers.values():
        if answer["answer_state"] in MISSING_STATES and answer["question_id"] not in listed_missing:
            fail("missing_not_listed")
    for qid in payload.get("unanswered_required", []):
        if qid not in listed_missing:
            fail("missing_not_listed")
    if any(m.question_id not in questions for m in draft.missing):
        fail("unknown_question_id")

    for note in [*draft.contradictions, *draft.uncertain]:
        if any(qid not in questions for qid in note.question_ids):
            fail("unknown_question_id")
        if banned_term(note.description, answer_texts):
            fail("note_banned_term")

    if draft.summary is not None:
        if draft.summary.origin != "ai":
            fail("summary_origin")
        if banned_term(draft.summary.text, answer_texts):
            fail("summary_banned_term")

    if codes:
        raise AIOutputInvalid(codes)
    return draft.to_json()


# ---------------------------------------------------------------------------
# Running the provider
# ---------------------------------------------------------------------------


@dataclass
class AIResult:
    outcome: str  # ok | timeout | error | invalid_output | disabled | queued
    content: dict | None
    provider: str
    model: str | None
    prompt_version: str = PROMPT_VERSION


# One shared, bounded pool for every provider call (drafting and interviewing). A call that
# times out cannot be stopped, so it keeps its worker until the SDK's own timeout ends it; when
# every worker is busy with such calls, new calls fail fast like a timeout (fallbacks apply)
# instead of starting more threads or queueing without bound.
PROVIDER_POOL_SIZE = 8
_pool_lock = threading.Lock()
_pool: ThreadPoolExecutor | None = None
_pool_slots = threading.BoundedSemaphore(PROVIDER_POOL_SIZE)


def _provider_pool() -> ThreadPoolExecutor:
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(
                max_workers=PROVIDER_POOL_SIZE, thread_name_prefix="ai-provider"
            )
        return _pool


def run_bounded(fn: Callable[..., object], payload: dict, timeout: float) -> object:
    """Run ``fn(copy of payload, timeout)`` on the shared pool and wait up to ``timeout``.
    Raises AIProviderTimeout on a timeout or when every worker is busy."""
    slots = _pool_slots  # the same object is acquired and released
    if not slots.acquire(timeout=max(0.0, min(0.5, timeout))):
        logger.warning("AI provider pool is saturated; failing the call fast")
        raise AIProviderBusy()
    try:
        future = _provider_pool().submit(fn, copy.deepcopy(payload), timeout)
    except BaseException:
        slots.release()
        raise
    future.add_done_callback(lambda _f: slots.release())
    try:
        return future.result(timeout=timeout)
    except FuturesTimeout:
        future.cancel()
        raise AIProviderTimeout() from None


def _call_with_timeout(provider: AIProvider, payload: dict, timeout: float) -> object:
    return run_bounded(provider.generate, payload, timeout)


def _record_run(
    db: Session,
    encounter: Encounter,
    *,
    provider: str,
    model: str | None,
    outcome: str,
    error_code: str | None,
    latency_ms: int | None,
    purpose: str = AI_PURPOSE_DRAFT,
) -> None:
    db.add(
        AIRun(
            id=uuid.uuid4(),
            clinic_id=encounter.clinic_id,
            encounter_id=encounter.id,
            provider=provider[:40],
            model=(model or None) and model[:80],
            outcome=outcome,
            error_code=(error_code or None) and error_code[:80],
            latency_ms=latency_ms,
            purpose=purpose,
        )
    )


def attempt_provider(provider: AIProvider, payload: dict, timeout: float) -> tuple:
    """One provider call + validation -> (outcome, validated content | None, error_code)."""
    try:
        raw = _call_with_timeout(provider, payload, timeout)
        return "ok", validate_output(raw, payload), None
    except (AIProviderTimeout, TimeoutError):
        return "timeout", None, "timeout"
    except AIProviderInvalidOutput as exc:
        return "invalid_output", None, exc.code
    except AIOutputInvalid as exc:
        return "invalid_output", None, ",".join(exc.codes)
    except AIProviderError as exc:
        return "error", None, exc.code
    except Exception as exc:  # any provider failure falls back to the Basic Draft
        return "error", None, type(exc).__name__


def run_ai(db: Session, encounter: Encounter, settings: Settings) -> AIResult:
    """Request an AI draft. With the background worker enabled the job is queued (caller
    commits) and the result is outcome "queued"; otherwise the provider runs now."""
    if settings.ai_worker_enabled:
        clinic = db.get(Clinic, encounter.clinic_id)
        provider, _reason = get_provider(settings, clinic, db)
        if provider is not None:
            from app.services import ai_jobs  # local import: ai_jobs imports this module

            ai_jobs.enqueue_ai_draft(db, encounter)
            return AIResult(
                outcome="queued",
                content=None,
                provider=str(getattr(provider, "name", "unknown")),
                model=getattr(provider, "model", None),
            )
    return run_ai_now(db, encounter, settings)


def run_ai_now(db: Session, encounter: Encounter, settings: Settings) -> AIResult:
    """Try the configured provider with bounded attempts. Never raises for provider
    problems; adds one AIRun per attempt (caller commits)."""
    clinic = db.get(Clinic, encounter.clinic_id)
    provider, reason = get_provider(settings, clinic, db)
    if provider is None:
        name = (settings.ai_provider or "disabled").strip().lower() or "disabled"
        model = None
        if reason in GATE_REASONS:
            # Record which model was blocked (building the adapter sends nothing).
            blocked, _ = make_provider(settings, name)
            model = getattr(blocked, "model", None)
        _record_run(
            db,
            encounter,
            provider=name,
            model=model,
            outcome="disabled",
            error_code=reason,
            latency_ms=None,
        )
        return AIResult(outcome="disabled", content=None, provider=name, model=model)

    provider_name = str(getattr(provider, "name", "unknown"))
    model = getattr(provider, "model", None)
    payload = build_payload(db, encounter, redact=True)
    attempts = max(1, min(int(settings.ai_attempts or 1), MAX_ATTEMPTS))
    timeout = max(0.01, float(settings.ai_timeout_seconds))
    outcome = "error"
    for _ in range(attempts):
        started = time.perf_counter()
        outcome, content, error_code = attempt_provider(provider, payload, timeout)
        latency = int((time.perf_counter() - started) * 1000)
        _record_run(
            db,
            encounter,
            provider=provider_name,
            model=model,
            outcome=outcome,
            error_code=error_code,
            latency_ms=latency,
        )
        if outcome == "ok":
            return AIResult(outcome="ok", content=content, provider=provider_name, model=model)
        logger.info("AI attempt failed for encounter %s: %s", encounter.id, error_code)
    return AIResult(outcome=outcome, content=None, provider=provider_name, model=model)
