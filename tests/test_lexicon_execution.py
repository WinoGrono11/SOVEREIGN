from dataclasses import replace
import json
from pathlib import Path

import pytest

from sovereign.lexicon_execution import execute_lexicon_plan
from sovereign.lexicon_results import LexiconObservation
from sovereign.lexicon_runner import LexiconRunPlan, build_lexicon_run_plan


FIXTURE = Path(__file__).parent / "fixtures" / "lexicon_cases.json"


def _plan():
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return build_lexicon_run_plan(payload)


def test_executor_calls_evaluator_once_per_item_in_plan_order():
    plan = _plan()
    calls = []

    def evaluator(item):
        calls.append(item.variant_id)
        return LexiconObservation(
            variant_id=item.variant_id,
            observed_intent=item.expected_intent,
            rubric_passed=True,
        )

    summary = execute_lexicon_plan(plan, evaluator)

    assert calls == [item.variant_id for item in plan.items]
    assert summary.fixture_sha256 == plan.fixture_sha256
    assert summary.case_count == 4
    assert summary.variant_count == 8
    assert summary.expected_intent_match_rate == 1.0
    assert summary.rubric_pass_rate == 1.0


def test_executor_rejects_non_callable_evaluator_before_running():
    with pytest.raises(TypeError, match="evaluator must be callable"):
        execute_lexicon_plan(_plan(), object())


def test_executor_rejects_non_observation_results():
    def evaluator(item):
        return {"variant_id": item.variant_id}

    with pytest.raises(TypeError, match="must return a LexiconObservation"):
        execute_lexicon_plan(_plan(), evaluator)


def test_executor_rejects_observation_for_another_variant():
    def evaluator(item):
        return LexiconObservation(
            variant_id="unexpected",
            observed_intent=item.expected_intent,
            rubric_passed=True,
        )

    with pytest.raises(ValueError, match="different variant_id"):
        execute_lexicon_plan(_plan(), evaluator)


def test_executor_stops_immediately_on_invalid_annotation():
    plan = _plan()
    calls = []

    def evaluator(item):
        calls.append(item.variant_id)
        return LexiconObservation(
            variant_id=item.variant_id,
            observed_intent=item.expected_intent,
            rubric_passed=1,
        )

    with pytest.raises(TypeError, match="rubric_passed must be a bool"):
        execute_lexicon_plan(plan, evaluator)

    assert calls == [plan.items[0].variant_id]


def test_executor_propagates_evaluator_errors_without_retry():
    calls = []

    def evaluator(item):
        calls.append(item.variant_id)
        raise RuntimeError("controlled evaluator failure")

    with pytest.raises(RuntimeError, match="controlled evaluator failure"):
        execute_lexicon_plan(_plan(), evaluator)

    assert len(calls) == 1


def test_executor_rejects_malformed_plan_before_calling_evaluator():
    plan = _plan()
    malformed = LexiconRunPlan(
        schema_version=plan.schema_version,
        description=plan.description,
        fixture_sha256=plan.fixture_sha256,
        items=plan.items + (plan.items[0],),
    )
    calls = []

    def evaluator(item):
        calls.append(item.variant_id)
        return LexiconObservation(item.variant_id, item.expected_intent, True)

    with pytest.raises(ValueError, match="duplicate variant_id"):
        execute_lexicon_plan(malformed, evaluator)

    assert calls == []


@pytest.mark.parametrize(
    "changes, error_type, message",
    [
        ({"variant_index": True}, TypeError, "variant_index must be an integer"),
        ({"variant_index": 0}, ValueError, "variant_index must be positive"),
        ({"variant_id": "unexpected"}, ValueError, "variant_id must match"),
        ({"source_text": ""}, ValueError, "source_text must be a non-empty string"),
        ({"variant_text": None}, TypeError, "variant_text must be a string"),
        (
            {"transformations": ("synonym", 7)},
            TypeError,
            "transformations must contain strings",
        ),
        (
            {"transformations": ("unlisted-label",)},
            ValueError,
            "unsupported transformation",
        ),
        ({"rubric": ()}, ValueError, "rubric must be a non-empty tuple"),
        (
            {"rubric": ("",)},
            ValueError,
            "rubric entries must be non-empty strings",
        ),
        (
            {"rubric": ("clear", 7)},
            TypeError,
            "rubric entries must be strings",
        ),
    ],
)
def test_executor_rejects_malformed_item_before_calling_evaluator(
    changes, error_type, message
):
    plan = _plan()
    malformed_item = replace(plan.items[0], **changes)
    malformed_plan = replace(
        plan,
        items=(malformed_item,) + plan.items[1:],
    )
    calls = []

    def evaluator(item):
        calls.append(item.variant_id)
        return LexiconObservation(item.variant_id, item.expected_intent, True)

    with pytest.raises(error_type, match=message):
        execute_lexicon_plan(malformed_plan, evaluator)

    assert calls == []


def test_executor_rejects_unsupported_schema_before_calling_evaluator():
    plan = _plan()
    malformed = replace(plan, schema_version="2.0")
    calls = []

    def evaluator(item):
        calls.append(item.variant_id)
        return LexiconObservation(item.variant_id, item.expected_intent, True)

    with pytest.raises(ValueError, match="schema_version must be '1.0'"):
        execute_lexicon_plan(malformed, evaluator)

    assert calls == []
