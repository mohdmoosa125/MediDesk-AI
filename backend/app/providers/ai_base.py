"""AI Provider interface plus pure helpers shared by the Basic Draft, the mock provider and
the output validator.

The AI only *organises* answers the patient gave. It never diagnoses, advises or reassures,
and every output is an unapproved draft until a clinician approves it.

Hosted provider adapters (`app.providers.ai_anthropic`) implement the same protocol: `name`,
`model` and `generate(payload, timeout) -> dict`. They send only the de-identified payload
(see `app.services.ai_service.build_payload`), ask for JSON in the draft content shape, and
raise `AIProviderTimeout` / `AIProviderError` (with a short `code`) on failure. They are
registered in `app.services.ai_service.HOSTED_PROVIDERS`, run only for a Facility with
`ai_enabled` (DPA recorded) while the latest AI quality suite run for the same provider, model
and prompt version passed — checked before every run, not only when AI is switched on — and
their output always goes through `validate_output` before anyone sees it.

Hosted adapters also implement `residency_error() -> str | None`: None when the configured
endpoint processes data in India (or `AI_ALLOW_OUTSIDE_INDIA=true`), otherwise the short code
`region_not_allowed`. A hosted adapter without that method is treated as outside India.

Kiosk AI interview: adapters may also implement the optional
`next_question(payload, timeout) -> dict` returning `{"done": bool, "question": str,
"choices": [str], "translation"?: {"question": str, "choices": [str]}}` for a de-identified
interview payload (the translation, into the payload's ``other_language``, only when that is
not null) (see
`app.services.interview_service.build_payload`). Callers look it up with `getattr` (like
`residency_error`); a provider without it never interviews. The answer always goes through
`interview_service.validate_followup` before a patient sees it.
"""

import re
from typing import Protocol, runtime_checkable

# Bump whenever the prompt or the validator's banned-term list changes: the runtime AI quality
# gate then needs a new passing suite run before a hosted provider sees patient data again.
# v3 (kiosk AI interview): follow-up turns as history_of_present_illness and catalogue-only
# test suggestions.
PROMPT_VERSION = "intake-draft-v3"

# Interviewer prompt version (kiosk AI follow-up questions). A hosted interviewer runs only
# while the latest AI quality suite run (`--suite interview`) for provider + model + this
# version passed. Bump it whenever the interviewer prompt or the follow-up validator changes.
# v2 (story 9): bilingual follow-ups — an exact-meaning translation into ``other_language``.
INTERVIEW_PROMPT_VERSION = "kiosk-interview-v2"

# Fixed interviewer task text sent with every interview payload (no patient data in here).
INTERVIEW_TASK = (
    "Ask the patient ONE short follow-up question about their own complaint, like a doctor "
    "taking a history (onset, site, character, how bad, timing, what makes it better or "
    "worse, other symptoms, earlier episodes, what was already tried). Never diagnose, never "
    "name causes or conditions, never advise, reassure, suggest tests or medicines, or judge "
    "urgency. Never ask for identity or payment details. Do not repeat an earlier question. "
    "Answer done=true when enough is known or nothing useful is left to ask. When "
    "other_language is set, also give an exact-meaning translation of the question and of "
    "every choice (same number, same order) into other_language."
)

# Short code stored on AIRun when the configured endpoint is not allowed to process the data.
REGION_NOT_ALLOWED = "region_not_allowed"

# Fixed task text sent with every payload (no patient data in here).
TASK_INSTRUCTIONS = (
    "Organise the patient's own answers into the draft content JSON shape. Use only facts "
    "present in the answers. Quote medicines and allergies verbatim. Answers to follow-up "
    "questions (question ids starting with 'turn:') go to history_of_present_illness. Do not "
    "diagnose, do not suggest causes or treatment, do not reassure. List unanswered, "
    "don't-know and not-reached questions under 'missing'. Point out contradictions between "
    "answers. In suggested_tests you may list at most suggestion_cap tests, only codes from "
    "test_catalogue, as considerations for the doctor: each with a short neutral reason (at "
    "most 20 words) citing the answer ids it relies on and quoting the patient's exact words "
    "from them in curly quotes; never for a symptom the patient denied; no condition names, "
    "no 'rule out', no "
    "urgency. With an empty test_catalogue, suggested_tests is empty."
)

# Prefix of payload question ids that stand for kiosk AI follow-up turns ("turn:<uuid>").
TURN_QUESTION_PREFIX = "turn:"
# Field of the follow-up conversation in the draft content.
HPI_FIELD = "history_of_present_illness"
# Default Facility cap of AI test suggestions (clinics.test_suggestion_cap).
DEFAULT_SUGGESTION_CAP = 6
MAX_REASON_WORDS = 20

# Answer states listed under "missing" (not_applicable is a deliberate answer; not_asked is
# hidden by branching and never listed).
MISSING_STATES = ("dont_know", "not_reached", "needs_help", "prefer_not_to_answer")
UNANSWERED = "unanswered"

TEXT_TYPES = ("long_text", "short_text")

# Words that suggest a medicine was mentioned (English, Hinglish, Hindi).
MEDICINE_WORDS = (
    "tablet",
    "tab ",
    "tabs",
    "capsule",
    "syrup",
    "injection",
    "insulin",
    "inhaler",
    "medicine",
    "goli",
    "dawai",
    "dawa",
    "गोली",
    "दवा",
    "दवाई",
    "कैप्सूल",
    "इंजेक्शन",
)
ALLERGY_WORDS = ("allerg", "एलर्जी")
UNCERTAIN_WORDS = ("not sure", "maybe", "don't remember", "shayad", "pata nahi", "शायद", "पता नहीं")

# Negation tokens: a medicine/allergy statement must not drop one that the patient wrote.
NEGATION_WORDS = (
    "no",
    "not",
    "never",
    "none",
    "nil",
    "denies",
    "without",
    "dont",
    "don't",
    "nahi",
    "nahin",
    "nhi",
    "नहीं",
    "नही",
    "ना",
)

# Separators for lists of medicines/allergies.
_ITEM_SPLIT = re.compile(r"[,;\n،]+|\s+and\s+|\s+और\s+", re.IGNORECASE)


class AIProviderError(Exception):
    """The provider failed (network, HTTP error, unusable response). `code` is a short
    machine code (never patient text) stored on AIRun / Job rows."""

    code = "provider_error"

    def __init__(self, code: str | None = None):
        if code:
            self.code = code
        super().__init__(self.code)


class AIProviderTimeout(AIProviderError):
    code = "timeout"


class AIProviderBusy(AIProviderTimeout):
    """Every shared provider worker is busy with abandoned calls: this call was not even
    sent. A timeout for fallback purposes, but not evidence that the provider is failing."""

    code = "busy"


class AIProviderInvalidOutput(AIProviderError):
    """The provider answered, but not with a usable JSON object (e.g. invalid JSON,
    truncated output). Treated like any output the validator rejects."""

    code = "invalid_json"


@runtime_checkable
class AIProvider(Protocol):
    name: str
    model: str

    def generate(self, payload: dict, timeout: float) -> dict:
        """Return draft content (a dict in the shared shape) for a de-identified payload."""
        ...

    # Optional (kiosk AI interview), looked up with getattr:
    # def next_question(self, payload: dict, timeout: float) -> dict: ...


# ---------------------------------------------------------------------------
# Pure helpers on questionnaire definitions and payload-shaped answers.
# ---------------------------------------------------------------------------


def _condition_holds(cond: dict, state: str | None, value: dict | None) -> bool:
    if state != "answered" or value is None:
        return False
    op, expected = cond.get("op"), cond.get("value")
    if op == "answered":
        return True
    if op == "is_yes":
        return value.get("choice") == "yes"
    if op == "equals":
        for key in ("choice", "text", "amount", "date"):
            if key in value:
                return value[key] == expected
        return False
    if op == "includes":
        if "choices" in value:
            return expected in (value.get("choices") or [])
        return value.get("choice") == expected
    return False


def visible_question_ids(
    definition: dict, answers: dict[str, tuple[str, dict | None]]
) -> list[str]:
    """Questions shown to the patient given the answers (deterministic, in order)."""
    visible: list[str] = []
    for question in definition.get("questions", []):
        cond = question.get("show_if")
        if not cond:
            visible.append(question["id"])
            continue
        ref = cond.get("question_id")
        if ref in visible:
            state, value = answers.get(ref, (None, None))
            if _condition_holds(cond, state, value):
                visible.append(question["id"])
    return visible


def effective_fields(definition: dict) -> dict[str, str]:
    """Content field for every question. A yes/no 'gate' question without a field (e.g.
    "Do you take any medicines?") takes the field of the question it unlocks, so a patient's
    "No" appears under Medications; any other question without a field goes to "other"."""
    questions = definition.get("questions", [])
    out: dict[str, str] = {}
    for question in questions:
        field = question.get("field")
        if not field:
            for dependent in questions:
                cond = dependent.get("show_if") or {}
                if cond.get("question_id") == question["id"] and dependent.get("field"):
                    field = dependent["field"]
                    break
        out[question["id"]] = field or "other"
    return out


def option_label(question: dict, value: str) -> str:
    for option in question.get("options") or []:
        if option.get("value") == value:
            label = option.get("label")
            if isinstance(label, dict):
                return label.get("en") or value
            return str(label or value)
    return str(value)


def render_value(question: dict, value: dict | None) -> str:
    """Plain English rendering of an answered value (patient text returned unchanged)."""
    if not value:
        return ""
    qtype = question.get("type")
    if "text" in value:
        return str(value["text"])
    if qtype == "yes_no_unknown":
        return {"yes": "Yes", "no": "No"}.get(value.get("choice"), str(value.get("choice")))
    if "choices" in value:
        return ", ".join(option_label(question, c) for c in value.get("choices") or [])
    if "choice" in value:
        return option_label(question, value["choice"])
    if "amount" in value:
        amount = value["amount"]
        unit = value.get("unit") or question.get("unit") or ""
        if amount == 1 and unit.endswith("s"):
            unit = unit[:-1]
        return f"{amount} {unit}".strip()
    if "date" in value:
        return str(value["date"])
    return ""


def choice_statement_text(question: dict, value: dict | None) -> str:
    """Statement text for a non-free-text answer, e.g. 'Patient answered: No'."""
    return f"Patient answered: {render_value(question, value)}"


def is_text_question(question: dict) -> bool:
    return question.get("type") in TEXT_TYPES


def split_items(text: str) -> list[str]:
    """Split a medicines/allergies answer into items, each a verbatim piece of the text."""
    items = []
    for part in _ITEM_SPLIT.split(text):
        item = part.strip().strip(".").strip()
        if item:
            items.append(item)
    return items


def normalise(text: str) -> str:
    return " ".join(text.casefold().split())


def contains_word(text: str, words: tuple[str, ...]) -> str | None:
    """First word from `words` found in `text` (case-insensitive, word-bounded)."""
    folded = normalise(text)
    for word in words:
        w = word.strip().casefold()
        if re.search(rf"(?<!\w){re.escape(w)}", folded):
            return word.strip()
    return None


def has_negation(text: str) -> bool:
    folded = normalise(text)
    return any(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", folded) for word in NEGATION_WORDS)


# Word characters for boundaries: \w plus the Devanagari block (its vowel signs are not \w).
_WORD_CHAR = r"[\wऀ-ॿ]"
_SEGMENT_DELIMITER = re.compile(r"[,;\n.।]+")


def quote_occurrences(text: str, quote: str) -> list[tuple[int, int]]:
    """(start, end) spans of every word-bounded occurrence of `quote` in normalise(text)
    (offsets refer to the normalised text). Empty when the quote is not there as whole
    words — "ain" does not occur in "pain"."""
    folded_quote = normalise(quote)
    if not folded_quote:
        return []
    pattern = rf"(?<!{_WORD_CHAR}){re.escape(folded_quote)}(?!{_WORD_CHAR})"
    return [m.span() for m in re.finditer(pattern, normalise(text))]


def negated_occurrence(text: str, quote: str) -> bool:
    """True when any occurrence of `quote` in `text` sits in a negated clause. The clause is
    every delimiter-separated segment the occurrence touches (so a quote spanning a comma is
    judged on both parts, not on the whole answer): "fever yesterday, no fever today" is
    negated for "fever"."""
    folded = normalise(text)
    segments = []
    start = 0
    for match in _SEGMENT_DELIMITER.finditer(folded):
        segments.append((start, match.start()))
        start = match.end()
    segments.append((start, len(folded)))
    for occ_start, occ_end in quote_occurrences(text, quote):
        touched = [folded[s:e] for s, e in segments if s < occ_end and e > occ_start]
        if has_negation(" ".join(touched)):
            return True
    return False


def content_letters(word: str) -> int:
    """Letters in a word: alphabetic characters plus every Devanagari character (vowel signs
    and virama count, so "दर्द" has 4)."""
    return sum(1 for ch in word if ch.isalpha() or "ऀ" <= ch <= "ॿ")


def organise(payload: dict, *, split_lists: bool) -> dict:
    """Map answers to content fields (statements quote the patient verbatim) and list
    missing answers. Used by the Basic Draft (split_lists=False: answers shown as given) and
    by the mock provider (split_lists=True: one statement per medicine/allergy)."""
    questions = {q["question_id"]: q for q in payload.get("questions", [])}
    fields: dict = {
        "chief_concern": None,
        "onset_and_duration": None,
        "change_over_time": None,
        HPI_FIELD: [],
        "medications": [],
        "allergies": [],
        "history": [],
        "associated": [],
        "other": [],
    }
    missing: list[dict] = []
    answered_qids = set()
    for answer in payload.get("answers", []):
        question = questions.get(answer["question_id"])
        if question is None:
            continue
        answered_qids.add(answer["question_id"])
        state = answer["answer_state"]
        if state in MISSING_STATES:
            missing.append(
                {
                    "question_id": question["question_id"],
                    "question_text": question.get("text", ""),
                    "answer_state": state,
                }
            )
            continue
        if state != "answered":
            continue
        field = question.get("field") or "other"
        statements = _statements_for(question, answer, split_lists and field in _LIST_SPLIT)
        if field in ("chief_concern", "onset_and_duration", "change_over_time"):
            if fields[field] is None and statements:
                fields[field] = statements[0]
                statements = statements[1:]
            fields["other"].extend(statements)
        else:
            fields.setdefault(field, [])
            fields[field].extend(statements)
    for qid in payload.get("unanswered_required", []):
        question = questions.get(qid)
        if question is not None and qid not in answered_qids:
            missing.append(
                {
                    "question_id": qid,
                    "question_text": question.get("text", ""),
                    "answer_state": UNANSWERED,
                }
            )
    return {"fields": fields, "missing": missing}


_LIST_SPLIT = ("medications", "allergies")


def _statements_for(question: dict, answer: dict, split: bool) -> list[dict]:
    qid = question["question_id"]
    base = {
        "source_answer_ids": [answer["answer_id"]],
        "source_question_ids": [qid],
        "origin": "patient",
        "marked_incorrect": False,
    }
    value = answer.get("value") or {}
    if is_text_question(question):
        text = str(value.get("text") or "").strip()
        if not text:
            return []
        pieces = split_items(text) if split else [text]
        return [
            {"id": f"{qid}-{n}", "text": piece, "quote": piece, **base}
            for n, piece in enumerate(pieces or [text], start=1)
        ]
    rendered = render_value(question, value)
    if not rendered:
        return []
    return [
        {"id": f"{qid}-1", "text": choice_statement_text(question, value), "quote": None, **base}
    ]


# ---------------------------------------------------------------------------
# Kiosk interview helpers
# ---------------------------------------------------------------------------

_QUESTION_PUNCTUATION = re.compile(r"[?？।॥.,;:!\"'“”‘’()\[\]{}\-–—/]+")


def normalise_question(text: str) -> str:
    """Normalised question text for the "no repeats" rule: case, punctuation and spacing
    are ignored."""
    return " ".join(_QUESTION_PUNCTUATION.sub(" ", text or "").casefold().split())
