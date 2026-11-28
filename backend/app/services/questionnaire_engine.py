"""Questionnaire engine: pure functions over a questionnaire definition (no database).

The definition format is documented in `app/services/sample_content.py`.

`answers` arguments map question id -> (answer_state, value), holding only the CURRENT
Original Answer per question (superseded and voided rows excluded).

Nothing here interprets answers clinically: branching only decides which question to ask
next. Safety Rules reuse `condition_matches` but live in `app/services/safety_rules.py`.
"""

import math
import re
import unicodedata
from collections.abc import Mapping
from datetime import date
from typing import Any

from app.models.constants import (
    ANSWERED,
    DONT_KNOW,
    NEEDS_HELP,
    NOT_APPLICABLE,
    PREFER_NOT_TO_ANSWER,
)

LONG_TEXT = "long_text"
SHORT_TEXT = "short_text"
SINGLE_CHOICE = "single_choice"
MULTI_CHOICE = "multi_choice"
YES_NO_UNKNOWN = "yes_no_unknown"
DURATION = "duration"
NUMBER = "number"
DATE = "date"
QUESTION_TYPES = (
    LONG_TEXT,
    SHORT_TEXT,
    SINGLE_CHOICE,
    MULTI_CHOICE,
    YES_NO_UNKNOWN,
    DURATION,
    NUMBER,
    DATE,
)
CHOICE_TYPES = (SINGLE_CHOICE, MULTI_CHOICE)
TEXT_LIMITS = {LONG_TEXT: 4000, SHORT_TEXT: 200}
DURATION_MAX = 1000
EXCLUSIVE_OPTION = "none"

SHOW_IF_OPS = ("equals", "includes", "answered", "is_yes")
FIELDS = (
    "chief_concern",
    "onset_and_duration",
    "change_over_time",
    "medications",
    "allergies",
    "history",
    "associated",
    "other",
)

# States a patient (or staff member) may choose. not_asked / not_reached are set by the system.
PATIENT_STATES = (ANSWERED, DONT_KNOW, NEEDS_HELP, PREFER_NOT_TO_ANSWER, NOT_APPLICABLE)

_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

Answers = Mapping[str, tuple[str, Any]]


# ---------------------------------------------------------------------------
# Definition helpers
# ---------------------------------------------------------------------------


def questions(definition: dict) -> list[dict]:
    items = definition.get("questions") if isinstance(definition, dict) else None
    return [q for q in items if isinstance(q, dict)] if isinstance(items, list) else []


def question_map(definition: dict) -> dict[str, dict]:
    return {q["id"]: q for q in questions(definition) if isinstance(q.get("id"), str)}


def question_ids(definition: dict) -> list[str]:
    return [q["id"] for q in questions(definition) if isinstance(q.get("id"), str)]


def option_values(question: dict) -> list[str]:
    return [o.get("value") for o in question.get("options") or [] if isinstance(o, dict)]


def _missing_languages(texts: Any, languages: list[str]) -> list[str]:
    if not isinstance(texts, dict):
        return list(languages)
    return [
        lang
        for lang in languages
        if not isinstance(texts.get(lang), str) or not texts.get(lang, "").strip()
    ]


def validate_definition(definition: Any, languages: list[str]) -> list[str]:
    """Return plain-language problems with a questionnaire definition (empty = valid)."""
    problems: list[str] = []
    if not isinstance(definition, dict):
        return ["The questionnaire must be a JSON object with 'title' and 'questions'."]

    missing = _missing_languages(definition.get("title"), languages)
    if missing:
        problems.append(f"The title is missing in: {', '.join(missing)}.")

    items = definition.get("questions")
    if not isinstance(items, list) or not items:
        problems.append("The questionnaire needs at least one question.")
        return problems

    seen: dict[str, dict] = {}
    seen_non_screening = False
    for index, question in enumerate(items, start=1):
        where = f"Question {index}"
        if not isinstance(question, dict):
            problems.append(f"{where} must be a JSON object.")
            continue
        qid = question.get("id")
        if not isinstance(qid, str) or not _ID_PATTERN.match(qid):
            problems.append(
                f"{where} needs an id of lower-case letters, digits and '_' "
                "(starting with a letter, at most 64 characters)."
            )
            qid = None
        elif qid in RESERVED_QUESTION_IDS:
            problems.append(
                f"{where}: the id '{qid}' is reserved for safety rules on any free-text answer."
            )
            qid = None
        elif qid in seen:
            problems.append(f"{where}: the id '{qid}' is used more than once.")
        else:
            where = f"Question '{qid}'"

        qtype = question.get("type")
        if qtype not in QUESTION_TYPES:
            problems.append(f"{where} has an unsupported type '{qtype}'.")

        missing = _missing_languages(question.get("text"), languages)
        if missing:
            problems.append(f"{where}: the question text is missing in: {', '.join(missing)}.")
        if question.get("help") is not None:
            missing = _missing_languages(question.get("help"), languages)
            if missing:
                problems.append(f"{where}: the help text is missing in: {', '.join(missing)}.")

        for flag in ("required", "critical", "screening"):
            if flag in question and not isinstance(question[flag], bool):
                problems.append(f"{where}: '{flag}' must be true or false.")

        field = question.get("field")
        if field is not None and field not in FIELDS:
            problems.append(f"{where} has an unknown report field '{field}'.")

        if qtype in CHOICE_TYPES:
            options = question.get("options")
            if not isinstance(options, list) or not options:
                problems.append(f"{where} needs at least one option.")
            else:
                values: set[str] = set()
                for o_index, option in enumerate(options, start=1):
                    value = option.get("value") if isinstance(option, dict) else None
                    if not isinstance(value, str) or not value.strip():
                        problems.append(f"{where}: option {o_index} needs a value.")
                        continue
                    if value in values:
                        problems.append(f"{where}: the option '{value}' is listed twice.")
                    values.add(value)
                    missing = _missing_languages(option.get("label"), languages)
                    if missing:
                        problems.append(
                            f"{where}: the label of option '{value}' is missing in: "
                            f"{', '.join(missing)}."
                        )
        if qtype == DURATION:
            units = question.get("units")
            if (
                not isinstance(units, list)
                or not units
                or not all(isinstance(u, str) and u for u in units)
            ):
                problems.append(f"{where} needs a list of units (for example days, weeks).")

        show_if = question.get("show_if")
        if show_if is not None:
            problems.extend(_show_if_problems(where, show_if, seen))

        screening = question.get("screening") is True
        if screening and seen_non_screening:
            problems.append(
                f"{where} is an urgent-symptom screening question and must come before "
                "all other questions."
            )
        if not screening:
            seen_non_screening = True

        if qid and qid not in seen:
            seen[qid] = question
    return problems


def _show_if_problems(where: str, show_if: Any, earlier: dict[str, dict]) -> list[str]:
    if not isinstance(show_if, dict):
        return [f"{where}: 'show_if' must be an object or null."]
    problems = []
    ref = show_if.get("question_id")
    op = show_if.get("op")
    if op not in SHOW_IF_OPS:
        problems.append(f"{where}: 'show_if' has an unsupported operation '{op}'.")
    if ref not in earlier:
        problems.append(f"{where}: 'show_if' must refer to an earlier question (got '{ref}').")
        return problems
    ref_type = earlier[ref].get("type")
    if op == "is_yes" and ref_type != YES_NO_UNKNOWN:
        problems.append(f"{where}: 'is_yes' needs a yes/no question.")
    if op == "includes" and ref_type not in CHOICE_TYPES:
        problems.append(f"{where}: 'includes' needs a choice question.")
    if op in ("equals", "includes") and show_if.get("value") is None:
        problems.append(f"{where}: 'show_if' needs a value for '{op}'.")
    if op in ("equals", "includes") and ref_type in CHOICE_TYPES + (YES_NO_UNKNOWN,):
        allowed = ["yes", "no"] if ref_type == YES_NO_UNKNOWN else option_values(earlier[ref])
        if show_if.get("value") is not None and show_if.get("value") not in allowed:
            problems.append(
                f"{where}: 'show_if' value '{show_if.get('value')}' is not an option of '{ref}'."
            )
    return problems


# ---------------------------------------------------------------------------
# Conditions, branching and navigation
# ---------------------------------------------------------------------------


def _primary(value: Any) -> Any:
    if not isinstance(value, dict):
        return None
    for key in ("choice", "text", "amount", "date"):
        if key in value:
            return value[key]
    return None


# Free-text phrase matching (safety rules `mentions_any`). Mirrored exactly by the frontend
# fallback in features/intake/rules.ts; shared test vectors: tests/data/free_text_vectors.json.
RESERVED_QUESTION_IDS = ("free_text",)  # rule id meaning "every free-text answer"
_APOSTROPHES = frozenset("\u0027\u2019")
_NUKTA = "\u093c"
_CHANDRABINDU, _ANUSVARA = "\u0901", "\u0902"
PREFIX_MARK = "*"
PREFIX_MIN_CHARS = 3


def normalise_free_text(text: str) -> str:
    """Unicode NFC (splits precomposed nukta letters U+0958-U+095F into letter + U+093C),
    case folding, NFC again; then per character: format characters (category Cf, e.g.
    U+200B-U+200D, U+FEFF), the nukta U+093C and apostrophes (U+0027, U+2019) are deleted;
    chandrabindu U+0901 becomes anusvara U+0902; punctuation (P*), symbols (S*), separators
    (Z*) and control characters (Cc) become a space; spaces are collapsed. Python uses
    str.casefold(); the TypeScript mirror lower-cases and folds ß / final sigma (exotic
    case-folding differences are accepted: the server decides)."""
    folded = unicodedata.normalize("NFC", unicodedata.normalize("NFC", str(text)).casefold())
    out: list[str] = []
    for ch in folded:
        if ch in _APOSTROPHES or ch == _NUKTA:
            continue
        if ch == _CHANDRABINDU:
            out.append(_ANUSVARA)
            continue
        category = unicodedata.category(ch)
        if category == "Cf":
            continue
        if category[0] in "PSZ" or category == "Cc":
            out.append(" ")
        else:
            out.append(ch)
    return " ".join(token for token in "".join(out).split(" ") if token)


def parse_phrase(phrase: str) -> tuple[list[str], bool]:
    """Tokens of one rule phrase and whether its last token is a prefix ("faint*" matches
    "fainted", "fainting"). Only a trailing "*" counts."""
    raw = str(phrase).strip()
    prefix = raw.endswith(PREFIX_MARK)
    if prefix:
        raw = raw[: -len(PREFIX_MARK)]
    tokens = [t for t in normalise_free_text(raw).split(" ") if t]
    return tokens, prefix and bool(tokens)


def _phrase_at(tokens: list[str], start: int, wanted: list[str], prefix: bool) -> bool:
    last = len(wanted) - 1
    for offset, word in enumerate(wanted):
        token = tokens[start + offset]
        if offset == last and prefix:
            if not token.startswith(word):
                return False
        elif token != word:
            return False
    return True


def text_mentions_any(text: str | None, phrases: Any) -> bool:
    """True when one of `phrases` appears in `text` as a whole-token sequence ("pain" never
    matches inside "painting"; "faint*" matches "fainted"). Pure and deterministic; never
    suppressed by negation: "no chest pain" still mentions "chest pain" (a missed danger sign
    is worse than an extra alert, and staff resolve alerts)."""
    if not text or not isinstance(phrases, list | tuple):
        return False
    tokens = [t for t in normalise_free_text(text).split(" ") if t]
    if not tokens:
        return False
    for phrase in phrases:
        if not isinstance(phrase, str):
            continue
        wanted, prefix = parse_phrase(phrase)
        if not wanted:
            continue
        for start in range(len(tokens) - len(wanted) + 1):
            if _phrase_at(tokens, start, wanted, prefix):
                return True
    return False


def condition_matches(condition: dict, answer_state: str | None, value: Any) -> bool:
    """Deterministic test of one condition against one saved answer.

    equals       -> the answer's main value equals `value`
    includes     -> multi_choice choices contain `value` (single_choice: choice equals `value`)
    answered     -> answer_state is "answered"
    is_yes       -> yes_no_unknown choice is "yes"
    mentions_any -> the answer's text contains one of the phrases in `value` (whole tokens)
    """
    if answer_state != ANSWERED or not isinstance(condition, dict):
        return False
    op = condition.get("op")
    expected = condition.get("value")
    if op == "answered":
        return True
    if not isinstance(value, dict):
        return False
    if op == "is_yes":
        return value.get("choice") == "yes"
    if op == "includes":
        if isinstance(value.get("choices"), list):
            return expected in value["choices"]
        return "choice" in value and value.get("choice") == expected
    if op == "equals":
        return _primary(value) == expected
    if op == "mentions_any":
        text = value.get("text")
        return isinstance(text, str) and text_mentions_any(text, expected)
    return False


def visible_question_ids(definition: dict, answers: Answers) -> list[str]:
    """Questions shown for these answers, in definition order. A question whose `show_if`
    refers to a hidden question is hidden too."""
    visible: list[str] = []
    shown: set[str] = set()
    for question in questions(definition):
        qid = question.get("id")
        show_if = question.get("show_if")
        if show_if:
            ref = show_if.get("question_id")
            if ref not in shown:
                continue
            state, value = answers.get(ref, (None, None))
            if not condition_matches(show_if, state, value):
                continue
        visible.append(qid)
        shown.add(qid)
    return visible


def next_question_id(
    definition: dict, answers: Answers, current_id: str | None = None
) -> str | None:
    """With `current_id`: the next visible question after it (definition order).
    Without: the first visible question that has no answer yet. None = nothing left."""
    visible = visible_question_ids(definition, answers)
    if current_id is None:
        return next((qid for qid in visible if qid not in answers), None)
    order = question_ids(definition)
    if current_id not in order:
        return next((qid for qid in visible if qid not in answers), None)
    position = order.index(current_id)
    visible_set = set(visible)
    return next((qid for qid in order[position + 1 :] if qid in visible_set), None)


def critical_question_ids(definition: dict, visible: list[str]) -> list[str]:
    qmap = question_map(definition)
    return [qid for qid in visible if qmap.get(qid, {}).get("critical") is True]


# ---------------------------------------------------------------------------
# Answer validation
# ---------------------------------------------------------------------------


def _expect_keys(value: dict, keys: set[str]) -> None:
    if set(value) != keys:
        raise ValueError("The answer is not in the expected format.")


def validate_answer(question: dict, answer_state: str, value: Any) -> dict | None:
    """Return the normalised value to store, or raise ValueError with a plain message."""
    if answer_state not in PATIENT_STATES:
        raise ValueError("This answer type is not allowed.")
    if answer_state == NOT_APPLICABLE and question.get("required", False):
        raise ValueError("This question needs an answer; 'Not applicable' cannot be used.")
    if answer_state != ANSWERED:
        if value is not None:
            raise ValueError("Leave the answer empty when choosing this option.")
        return None
    if not isinstance(value, dict):
        raise ValueError("Please give an answer.")

    qtype = question.get("type")
    if qtype in TEXT_LIMITS:
        _expect_keys(value, {"text"})
        text = value["text"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Please write an answer.")
        text = text.strip()
        limit = TEXT_LIMITS[qtype]
        if len(text) > limit:
            raise ValueError(f"Please keep the answer under {limit} characters.")
        return {"text": text}

    if qtype == SINGLE_CHOICE:
        _expect_keys(value, {"choice"})
        if value["choice"] not in option_values(question):
            raise ValueError("Please choose one of the options.")
        return {"choice": value["choice"]}

    if qtype == MULTI_CHOICE:
        _expect_keys(value, {"choices"})
        choices = value["choices"]
        if not isinstance(choices, list) or not choices:
            raise ValueError("Please choose at least one option.")
        allowed = option_values(question)
        unique: list[str] = []
        for choice in choices:
            if not isinstance(choice, str) or choice not in allowed:
                raise ValueError("Please choose from the options shown.")
            if choice not in unique:
                unique.append(choice)
        if EXCLUSIVE_OPTION in unique and len(unique) > 1:
            raise ValueError("'None of these' cannot be chosen together with other options.")
        return {"choices": unique}

    if qtype == YES_NO_UNKNOWN:
        _expect_keys(value, {"choice"})
        if value["choice"] not in ("yes", "no"):
            raise ValueError("Please answer yes or no, or choose 'Don't know'.")
        return {"choice": value["choice"]}

    if qtype == DURATION:
        _expect_keys(value, {"amount", "unit"})
        amount, unit = value["amount"], value["unit"]
        if isinstance(amount, bool) or not isinstance(amount, int):
            raise ValueError("Please enter a whole number.")
        if not 0 <= amount <= DURATION_MAX:
            raise ValueError(f"Please enter a number from 0 to {DURATION_MAX}.")
        if unit not in (question.get("units") or []):
            raise ValueError("Please choose a unit (for example days or weeks).")
        return {"amount": amount, "unit": unit}

    if qtype == NUMBER:
        _expect_keys(value, {"amount"})
        amount = value["amount"]
        if (
            isinstance(amount, bool)
            or not isinstance(amount, int | float)
            or not math.isfinite(amount)
        ):
            raise ValueError("Please enter a number.")
        low, high = question.get("min"), question.get("max")
        if isinstance(low, int | float) and amount < low:
            raise ValueError(f"Please enter a number of at least {low}.")
        if isinstance(high, int | float) and amount > high:
            raise ValueError(f"Please enter a number of at most {high}.")
        return {"amount": amount}

    if qtype == DATE:
        _expect_keys(value, {"date"})
        raw = value["date"]
        if not isinstance(raw, str) or not _DATE_PATTERN.match(raw):
            raise ValueError("Please enter a date as YYYY-MM-DD.")
        try:
            date.fromisoformat(raw)
        except ValueError as exc:
            raise ValueError("Please enter a real date.") from exc
        return {"date": raw}

    raise ValueError("This question cannot be answered.")


# ---------------------------------------------------------------------------
# Display (staff-facing, e.g. alert cards)
# ---------------------------------------------------------------------------

_STATE_LABELS = {
    DONT_KNOW: "Don't know",
    NEEDS_HELP: "Needs help",
    PREFER_NOT_TO_ANSWER: "Prefer not to say",
    NOT_APPLICABLE: "Not applicable",
    "not_asked": "Not asked",
    "not_reached": "Not reached",
}


def answer_display(question: dict | None, answer_state: str, value: Any, lang: str = "en") -> str:
    """Short human-readable rendering of an answer (labels, not codes)."""
    if answer_state != ANSWERED:
        return _STATE_LABELS.get(answer_state, answer_state)
    if not isinstance(value, dict):
        return ""
    labels = {}
    for option in (question or {}).get("options") or []:
        if isinstance(option, dict):
            label = option.get("label") or {}
            labels[option.get("value")] = label.get(lang) or label.get("en") or option.get("value")
    if "choices" in value:
        return ", ".join(str(labels.get(c, c)) for c in value["choices"])
    if "choice" in value:
        if (question or {}).get("type") == YES_NO_UNKNOWN:
            return {"yes": "Yes", "no": "No"}.get(value["choice"], str(value["choice"]))
        return str(labels.get(value["choice"], value["choice"]))
    if "unit" in value:
        return f"{value.get('amount')} {value.get('unit')}"
    primary = _primary(value)
    return "" if primary is None else str(primary)
