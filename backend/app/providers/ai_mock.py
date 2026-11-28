"""Deterministic mock AI Provider (no network, nothing leaves the server).

It builds the draft content from the de-identified payload only: patient text is quoted
verbatim, medicines and allergies are split into one statement each, missing answers stay
missing, and simple contradictions are surfaced. The summary only restates the patient's own
words — no diagnosis, no advice, no reassurance.

It is also the deterministic kiosk interviewer (`next_question`): a fixed bank of
history-taking follow-ups in English and Hindi, asked in order, skipping any already asked,
and `{"done": true}` when the bank or the remaining cap is exhausted. With an
``other_language`` in the payload it adds the bank's paired text as ``translation``.

Test suggestions (CAP-6) come from a fixed keyword → catalogue-code map over the patient's
answered text (e.g. fever / bukhar / बुखार → cbc, malaria_test, dengue_ns1). Only codes present
in the payload's `test_catalogue` are used, at most `suggestion_cap`; the reason only quotes
the patient's word.
"""

from app.providers.ai_base import (
    ALLERGY_WORDS,
    DEFAULT_SUGGESTION_CAP,
    INTERVIEW_PROMPT_VERSION,
    MEDICINE_WORDS,
    PROMPT_VERSION,
    UNCERTAIN_WORDS,
    contains_word,
    is_text_question,
    negated_occurrence,
    normalise_question,
    organise,
    quote_occurrences,
    render_value,
)
from app.schemas.draft import AI_LABEL

# Keyword (English, Hinglish, Hindi) → catalogue codes, in order. Deterministic; synthetic.
TEST_KEYWORDS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("fever", "bukhar", "bukhaar", "बुखार", "ज्वर"),
        ("cbc", "malaria_test", "dengue_ns1"),
    ),
    (
        ("sugar", "thirst", "pyaas", "शुगर", "प्यास"),
        ("blood_sugar_random", "hba1c"),
    ),
    (
        ("urine burning", "burning urine", "burning while passing urine", "peshab mein jalan"),
        ("urine_routine",),
    ),
    (("पेशाब में जलन", "पेशाब करते समय जलन"), ("urine_routine",)),
)

# Follow-up bank: (topic, {language: (question, choices)}). Every entry must pass
# interview_service.validate_followup (no banned, identity or "doctor" wording; e.g. "Is there
# ..." instead of "Do you have ...", which the banned-term list refuses).
FOLLOWUP_BANK: tuple[tuple[str, dict[str, tuple[str, tuple[str, ...]]]], ...] = (
    (
        "onset",
        {
            "en": (
                "When did this problem start?",
                ("Today", "1–3 days ago", "About a week ago", "More than a week ago"),
            ),
            "hi": (
                "यह परेशानी कब शुरू हुई?",
                ("आज", "1–3 दिन पहले", "लगभग एक हफ़्ता पहले", "एक हफ़्ते से ज़्यादा पहले"),
            ),
        },
    ),
    (
        "site",
        {
            "en": ("Where exactly do you feel it?", ()),
            "hi": ("आपको यह किस जगह महसूस होता है?", ()),
        },
    ),
    (
        "character",
        {
            "en": (
                "How does it feel, for example sharp, dull or burning?",
                ("Sharp", "Dull", "Burning", "Cramping"),
            ),
            "hi": (
                "यह कैसा महसूस होता है, जैसे चुभन, हल्का दर्द या जलन?",
                ("चुभन", "हल्का दर्द", "जलन", "ऐंठन"),
            ),
        },
    ),
    (
        "how_bad",
        {
            "en": ("How bad is it from 0 (none) to 10 (worst)?", ()),
            "hi": ("0 (बिल्कुल नहीं) से 10 (सबसे ज़्यादा) तक यह कितना ज़्यादा है?", ()),
        },
    ),
    (
        "timing",
        {
            "en": (
                "Is it there all the time, or does it come and go?",
                ("All the time", "Comes and goes"),
            ),
            "hi": ("क्या यह हर समय रहता है या आता-जाता है?", ("हर समय", "आता-जाता है")),
        },
    ),
    (
        "better_worse",
        {
            "en": ("Does anything make it better or worse?", ()),
            "hi": ("क्या किसी चीज़ से यह कम या ज़्यादा होता है?", ()),
        },
    ),
    (
        "associated",
        {
            "en": ("Are there any other problems along with it, such as fever or vomiting?", ()),
            "hi": ("क्या इसके साथ कोई और परेशानी है, जैसे बुखार या उल्टी?", ()),
        },
    ),
    (
        "previous",
        {
            "en": ("Has this happened to you before?", ("Yes", "No")),
            "hi": ("क्या यह पहले भी कभी हुआ है?", ("हाँ", "नहीं")),
        },
    ),
    (
        "tried",
        {
            "en": ("What have you already tried for it, such as a medicine or home remedy?", ()),
            "hi": ("आपने इसके लिए पहले से क्या आज़माया है, जैसे कोई दवा या घरेलू उपाय?", ()),
        },
    ),
)


class MockAIProvider:
    name = "mock"
    model = "mock-organiser-1"
    prompt_version = PROMPT_VERSION
    interview_prompt_version = INTERVIEW_PROMPT_VERSION

    def next_question(self, payload: dict, timeout: float) -> dict:
        """Next follow-up from the fixed bank (session language), skipping topics already
        asked in either language; done when nothing is left or the cap is used up."""
        if int(payload.get("remaining") or 0) <= 0:
            return {"done": True, "question": "", "choices": []}
        language = "hi" if payload.get("language") == "hi" else "en"
        asked = {normalise_question(t.get("question", "")) for t in payload.get("turns", [])}
        for _topic, texts in FOLLOWUP_BANK:
            if any(normalise_question(q) in asked for q, _choices in texts.values()):
                continue
            question, choices = texts[language]
            out: dict = {"done": False, "question": question, "choices": list(choices)}
            other = payload.get("other_language")
            if other in texts and other != language:
                # Bilingual kiosk (story 9): the bank's paired text, same choices in order.
                other_question, other_choices = texts[other]
                out["translation"] = {"question": other_question, "choices": list(other_choices)}
            return out
        return {"done": True, "question": "", "choices": []}

    def generate(self, payload: dict, timeout: float) -> dict:
        organised = organise(payload, split_lists=True)
        questions = {q["question_id"]: q for q in payload.get("questions", [])}
        answers = [a for a in payload.get("answers", []) if a["question_id"] in questions]
        return {
            "draft_kind": "ai",
            "label": AI_LABEL,
            "fields": organised["fields"],
            "missing": organised["missing"],
            "contradictions": _contradictions(questions, answers),
            "uncertain": _uncertain(questions, answers),
            "summary": _summary(questions, answers),
            "suggested_tests": _suggested_tests(payload, questions, answers),
            "clinician_note": "",
            "clinician_assessment": "",
        }


def _text_answers(questions: dict, answers: list[dict]) -> list[tuple[dict, dict, str]]:
    out = []
    for answer in answers:
        question = questions[answer["question_id"]]
        if answer["answer_state"] == "answered" and is_text_question(question):
            text = str((answer.get("value") or {}).get("text") or "")
            if text:
                out.append((question, answer, text))
    return out


def _suggested_tests(payload: dict, questions: dict, answers: list[dict]) -> list[dict]:
    """Catalogue-only suggestions from the keyword map, citing the answer that matched."""
    catalogue = {t["code"]: t["name"] for t in payload.get("test_catalogue") or []}
    cap = int(payload.get("suggestion_cap", DEFAULT_SUGGESTION_CAP) or 0)
    out: list[dict] = []
    for _question, answer, text in _text_answers(questions, answers):
        for keywords, codes in TEST_KEYWORDS:
            word = contains_word(text, keywords)
            # Only whole-word mentions, and never when any mention is negated ("no fever",
            # "bukhar nahi hai", "fever yesterday, no fever today").
            if not word or not quote_occurrences(text, word) or negated_occurrence(text, word):
                continue
            for code in codes:
                if code in catalogue and all(s["code"] != code for s in out):
                    out.append(
                        {
                            "code": code,
                            "name": catalogue[code],
                            "reason": f"Patient mentioned “{word}”.",
                            "source_answer_ids": [answer["answer_id"]],
                        }
                    )
    return out[: max(0, cap)]


def _contradictions(questions: dict, answers: list[dict]) -> list[dict]:
    """A 'No' to a medicines/allergies question while another answer mentions one."""
    notes = []
    checks = (
        ("medications", MEDICINE_WORDS, "a medicine"),
        ("allergies", ALLERGY_WORDS, "an allergy"),
    )
    for answer in answers:
        question = questions[answer["question_id"]]
        if question.get("type") != "yes_no_unknown" or answer["answer_state"] != "answered":
            continue
        if (answer.get("value") or {}).get("choice") != "no":
            continue
        for field, words, what in checks:
            if question.get("field") != field:
                continue
            for other_q, _other_a, text in _text_answers(questions, answers):
                word = contains_word(text, words)
                if word:
                    notes.append(
                        {
                            "description": (
                                f"Answered “No” to “{question.get('text', '')}” but another "
                                f"answer mentions {what} (“{word}”)."
                            ),
                            "question_ids": [question["question_id"], other_q["question_id"]],
                        }
                    )
                    break
    return notes


def _uncertain(questions: dict, answers: list[dict]) -> list[dict]:
    notes = []
    for question, _answer, text in _text_answers(questions, answers):
        if contains_word(text, UNCERTAIN_WORDS):
            notes.append(
                {
                    "description": (
                        "Patient expressed uncertainty in the answer to "
                        f"“{question.get('text', '')}”."
                    ),
                    "question_ids": [question["question_id"]],
                }
            )
    return notes


def _summary(questions: dict, answers: list[dict]) -> dict:
    concern = duration = None
    for answer in answers:
        question = questions[answer["question_id"]]
        if answer["answer_state"] != "answered":
            continue
        if question.get("field") == "chief_concern" and concern is None:
            concern = render_value(question, answer.get("value"))
        elif question.get("field") == "onset_and_duration" and duration is None:
            duration = render_value(question, answer.get("value"))
    if concern and duration:
        text = f"Patient reports “{concern}” for {duration}."
    elif concern:
        text = f"Patient reports “{concern}”. Duration not given."
    else:
        text = "Main concern not given by the patient."
    return {"text": text, "origin": "ai"}
