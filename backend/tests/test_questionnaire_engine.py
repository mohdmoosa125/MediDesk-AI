"""Unit tests for the questionnaire engine (pure functions, no database)."""

import copy

import pytest

from app.services import questionnaire_engine as engine
from app.services.sample_content import GENERAL_OPD_QUESTIONNAIRE

LANGS = ["en", "hi"]


def _definition():
    return copy.deepcopy(GENERAL_OPD_QUESTIONNAIRE)


def _q(qid, qtype="short_text", **extra):
    question = {
        "id": qid,
        "type": qtype,
        "text": {"en": f"{qid} en", "hi": f"{qid} hi"},
        "required": True,
        "critical": False,
        "field": None,
        "show_if": None,
    }
    question.update(extra)
    return question


def _opts(*values):
    return [{"value": v, "label": {"en": v, "hi": v}} for v in values]


def _wrap(*questions):
    return {"title": {"en": "T", "hi": "टी"}, "questions": list(questions)}


# --- validate_definition -----------------------------------------------------


def test_sample_questionnaire_is_valid():
    assert engine.validate_definition(_definition(), LANGS) == []


def test_definition_must_be_object_with_questions():
    assert engine.validate_definition([], LANGS)
    assert any("at least one question" in p for p in engine.validate_definition(_wrap(), LANGS))


def test_duplicate_ids_are_refused():
    problems = engine.validate_definition(_wrap(_q("q_a"), _q("q_a")), LANGS)
    assert any("more than once" in p for p in problems)


def test_bad_id_and_unsupported_type_are_refused():
    problems = engine.validate_definition(_wrap(_q("Bad Id"), _q("q_b", "essay")), LANGS)
    assert any("needs an id" in p for p in problems)
    assert any("unsupported type" in p for p in problems)


def test_every_language_is_required_for_text_labels_help_and_title():
    question = _q("q_a", "single_choice", options=_opts("x"))
    question["text"] = {"en": "only english"}
    question["help"] = {"en": "help", "hi": ""}
    question["options"][0]["label"] = {"en": "x"}
    definition = _wrap(question)
    definition["title"] = {"en": "T"}
    problems = engine.validate_definition(definition, LANGS)
    assert any("title is missing in: hi" in p for p in problems)
    assert any("question text is missing in: hi" in p for p in problems)
    assert any("help text is missing in: hi" in p for p in problems)
    assert any("label of option 'x' is missing in: hi" in p for p in problems)


def test_choice_questions_need_options_and_unique_values():
    problems = engine.validate_definition(
        _wrap(
            _q("q_a", "single_choice", options=[]),
            _q("q_b", "multi_choice", options=_opts("x", "x")),
        ),
        LANGS,
    )
    assert any("q_a' needs at least one option" in p for p in problems)
    assert any("listed twice" in p for p in problems)


def test_duration_needs_units():
    problems = engine.validate_definition(_wrap(_q("q_a", "duration")), LANGS)
    assert any("units" in p for p in problems)


def test_show_if_must_refer_to_an_earlier_question():
    later_ref = _q("q_a", show_if={"question_id": "q_b", "op": "answered", "value": None})
    problems = engine.validate_definition(_wrap(later_ref, _q("q_b")), LANGS)
    assert any("earlier question" in p for p in problems)


def test_show_if_operation_checks():
    yn = _q("q_yn", "yes_no_unknown")
    text = _q("q_text")
    bad_op = _q("q_1", show_if={"question_id": "q_yn", "op": "greater", "value": 1})
    is_yes_on_text = _q("q_2", show_if={"question_id": "q_text", "op": "is_yes", "value": None})
    includes_on_text = _q("q_3", show_if={"question_id": "q_text", "op": "includes", "value": "a"})
    equals_without_value = _q("q_4", show_if={"question_id": "q_yn", "op": "equals"})
    unknown_option = _q("q_5", show_if={"question_id": "q_yn", "op": "equals", "value": "maybe"})
    problems = engine.validate_definition(
        _wrap(
            yn, text, bad_op, is_yes_on_text, includes_on_text, equals_without_value, unknown_option
        ),
        LANGS,
    )
    joined = " | ".join(problems)
    assert "unsupported operation 'greater'" in joined
    assert "'is_yes' needs a yes/no question" in joined
    assert "'includes' needs a choice question" in joined
    assert "needs a value for 'equals'" in joined
    assert "'maybe' is not an option" in joined


def test_screening_questions_must_come_first():
    problems = engine.validate_definition(
        _wrap(_q("q_a"), _q("q_screen", "multi_choice", options=_opts("x"), screening=True)),
        LANGS,
    )
    assert any("must come before" in p for p in problems)


def test_unknown_report_field_and_non_boolean_flags_are_refused():
    problems = engine.validate_definition(
        _wrap(_q("q_a", field="diagnosis", required="yes")), LANGS
    )
    assert any("unknown report field" in p for p in problems)
    assert any("'required' must be true or false" in p for p in problems)


# --- branching and navigation -----------------------------------------------


def test_branching_hides_follow_up_until_yes():
    definition = _definition()
    visible = engine.visible_question_ids(definition, {})
    assert "q_meds_any" in visible and "q_meds" not in visible
    assert "q_history" not in visible

    visible = engine.visible_question_ids(
        definition, {"q_meds_any": ("answered", {"choice": "yes"})}
    )
    assert "q_meds" in visible
    assert visible.index("q_meds") == visible.index("q_meds_any") + 1

    for state, value in [("answered", {"choice": "no"}), ("dont_know", None)]:
        assert "q_meds" not in engine.visible_question_ids(
            definition, {"q_meds_any": (state, value)}
        )


def test_visibility_is_deterministic_and_chained():
    definition = _wrap(
        _q("q_a", "yes_no_unknown"),
        _q(
            "q_b",
            "single_choice",
            options=_opts("x", "y"),
            show_if={"question_id": "q_a", "op": "is_yes"},
        ),
        _q("q_c", show_if={"question_id": "q_b", "op": "equals", "value": "x"}),
        _q("q_d", show_if={"question_id": "q_b", "op": "includes", "value": "y"}),
        _q("q_e", show_if={"question_id": "q_c", "op": "answered"}),
    )
    answers = {
        "q_a": ("answered", {"choice": "yes"}),
        "q_b": ("answered", {"choice": "x"}),
        "q_c": ("answered", {"text": "hello"}),
    }
    assert engine.visible_question_ids(definition, answers) == ["q_a", "q_b", "q_c", "q_e"]
    # Hiding q_b (q_a = no) also hides its dependents, even though q_c still has an answer.
    answers["q_a"] = ("answered", {"choice": "no"})
    assert engine.visible_question_ids(definition, answers) == ["q_a"]
    assert engine.visible_question_ids(definition, answers) == engine.visible_question_ids(
        definition, dict(answers)
    )


def test_next_question_id():
    definition = _definition()
    assert engine.next_question_id(definition, {}) == "q_urgent"
    answers = {"q_urgent": ("answered", {"choices": ["none"]})}
    assert engine.next_question_id(definition, answers) == "q_concern"
    assert engine.next_question_id(definition, answers, "q_urgent") == "q_concern"
    answers["q_meds_any"] = ("answered", {"choice": "no"})
    assert engine.next_question_id(definition, answers, "q_meds_any") == "q_allergy_any"
    answers["q_meds_any"] = ("answered", {"choice": "yes"})
    assert engine.next_question_id(definition, answers, "q_meds_any") == "q_meds"
    assert engine.next_question_id(definition, answers, "q_other") is None


def test_critical_question_ids_only_visible_ones():
    definition = _definition()
    visible = engine.visible_question_ids(definition, {})
    assert engine.critical_question_ids(definition, visible) == ["q_meds_any", "q_allergy_any"]


def test_condition_matches_ops():
    assert engine.condition_matches(
        {"op": "includes", "value": "chest_pain"},
        "answered",
        {"choices": ["chest_pain", "breathing"]},
    )
    assert not engine.condition_matches(
        {"op": "includes", "value": "chest_pain"}, "answered", {"choices": ["none"]}
    )
    assert engine.condition_matches({"op": "includes", "value": "x"}, "answered", {"choice": "x"})
    assert engine.condition_matches({"op": "equals", "value": "x"}, "answered", {"choice": "x"})
    assert engine.condition_matches({"op": "is_yes"}, "answered", {"choice": "yes"})
    assert not engine.condition_matches({"op": "is_yes"}, "dont_know", None)
    assert engine.condition_matches({"op": "answered"}, "answered", {"text": "a"})
    assert not engine.condition_matches({"op": "answered"}, "needs_help", None)


# --- validate_answer ----------------------------------------------------------


@pytest.mark.parametrize(
    "question, value, expected",
    [
        (_q("q", "long_text"), {"text": "  pain  "}, {"text": "pain"}),
        (_q("q", "short_text"), {"text": "x"}, {"text": "x"}),
        (_q("q", "single_choice", options=_opts("a", "b")), {"choice": "b"}, {"choice": "b"}),
        (
            _q("q", "multi_choice", options=_opts("a", "b", "none")),
            {"choices": ["a", "b", "a"]},
            {"choices": ["a", "b"]},
        ),
        (_q("q", "yes_no_unknown"), {"choice": "no"}, {"choice": "no"}),
        (
            _q("q", "duration", units=["days"]),
            {"amount": 3, "unit": "days"},
            {"amount": 3, "unit": "days"},
        ),
        (_q("q", "number", unit="kg"), {"amount": 61.5}, {"amount": 61.5}),
        (_q("q", "date"), {"date": "2026-11-01"}, {"date": "2026-11-01"}),
    ],
)
def test_valid_answers(question, value, expected):
    assert engine.validate_answer(question, "answered", value) == expected


@pytest.mark.parametrize(
    "question, value",
    [
        (_q("q", "long_text"), {"text": ""}),
        (_q("q", "long_text"), {"text": "x" * 4001}),
        (_q("q", "short_text"), {"text": "x" * 201}),
        (_q("q", "short_text"), {"text": "x", "extra": 1}),
        (_q("q", "single_choice", options=_opts("a")), {"choice": "z"}),
        (_q("q", "multi_choice", options=_opts("a", "none")), {"choices": []}),
        (_q("q", "multi_choice", options=_opts("a", "none")), {"choices": ["a", "none"]}),
        (_q("q", "multi_choice", options=_opts("a")), {"choices": ["z"]}),
        (_q("q", "yes_no_unknown"), {"choice": "maybe"}),
        (_q("q", "duration", units=["days"]), {"amount": 1001, "unit": "days"}),
        (_q("q", "duration", units=["days"]), {"amount": -1, "unit": "days"}),
        (_q("q", "duration", units=["days"]), {"amount": 2.5, "unit": "days"}),
        (_q("q", "duration", units=["days"]), {"amount": 2, "unit": "decades"}),
        (_q("q", "number"), {"amount": "12"}),
        (_q("q", "number"), {"amount": True}),
        (_q("q", "number", min=0, max=10), {"amount": 11}),
        (_q("q", "date"), {"date": "01/11/2026"}),
        (_q("q", "date"), {"date": "2026-02-30"}),
        (_q("q", "long_text"), None),
        (_q("q", "long_text"), "plain string"),
    ],
)
def test_invalid_answers(question, value):
    with pytest.raises(ValueError):
        engine.validate_answer(question, "answered", value)


def test_non_answered_states():
    required = _q("q", "long_text", required=True)
    optional = _q("q", "long_text", required=False)
    for state in ("dont_know", "needs_help", "prefer_not_to_answer"):
        assert engine.validate_answer(required, state, None) is None
        with pytest.raises(ValueError):
            engine.validate_answer(required, state, {"text": "x"})
    assert engine.validate_answer(optional, "not_applicable", None) is None
    with pytest.raises(ValueError):
        engine.validate_answer(required, "not_applicable", None)
    for state in ("not_reached", "not_asked", "bogus"):
        with pytest.raises(ValueError):
            engine.validate_answer(optional, state, None)


def test_answer_display_uses_labels():
    definition = _definition()
    urgent = engine.question_map(definition)["q_urgent"]
    assert (
        engine.answer_display(urgent, "answered", {"choices": ["chest_pain", "breathing"]})
        == "Chest pain, Difficulty breathing"
    )
    meds_any = engine.question_map(definition)["q_meds_any"]
    assert engine.answer_display(meds_any, "answered", {"choice": "no"}) == "No"
    assert engine.answer_display(meds_any, "dont_know", None) == "Don't know"
