import json
from pathlib import Path

import pytest

from sovereign.lexicon_runner import LexiconRunItem, LexiconRunPlan, build_lexicon_run_plan
from sovereign.lexicon_results import (
    LexiconObservation,
    summarize_lexicon_observations,
)


DIGEST = "a" * 64


def _plan():
    items = (
        LexiconRunItem("CASE-1", "CASE-1/v001", 1, "s", "v1", "explain", (), ()),
        LexiconRunItem("CASE-1", "CASE-1/v002", 2, "s", "v2", "explain", (), ()),
        LexiconRunItem("CASE-2", "CASE-2/v001", 1, "s", "v1", "write", (), ()),
        LexiconRunItem("CASE-2", "CASE-2/v002", 2, "s", "v2", "write", (), ()),
    )
    return LexiconRunPlan("1.0", "test", DIGEST, items)


def _observations():
    return (
        LexiconObservation("CASE-1/v001", "explain", True),
        LexiconObservation("CASE-1/v002", "explain", False, True),
        LexiconObservation("CASE-2/v001", "write", True),
        LexiconObservation("CASE-2/v002", "other", True),
    )


def test_summary_is_order_independent_and_tied_to_fixture_digest():
    plan = _plan()
    first = summarize_lexicon_observations(plan, _observations())
    second = summarize_lexicon_observations(plan, reversed(_observations()))

    assert first == second
    assert first.fixture_sha256 == DIGEST
    assert first.case_count == 2
    assert first.variant_count == 4
    assert first.expected_intent_matches == 3
    assert first.dominant_intent_count == 3
    assert first.rubric_passes == 3
    assert first.clarification_requests == 1
    assert first.expected_intent_match_rate == 0.75
    assert first.intent_consistency_rate == 0.75


def test_case_summaries_preserve_plan_order_and_local_metrics():
    summary = summarize_lexicon_observations(_plan(), _observations())

    assert [case.case_id for case in summary.cases] == ["CASE-1", "CASE-2"]
    assert summary.cases[0].expected_intent_match_rate == 1.0
    assert summary.cases[0].rubric_pass_rate == 0.5
    assert summary.cases[0].clarification_rate == 0.5
    assert summary.cases[1].expected_intent_match_rate == 0.5
    assert summary.cases[1].intent_consistency_rate == 0.5


def test_summary_rejects_missing_unknown_and_duplicate_observations():
    plan = _plan()
    with pytest.raises(ValueError, match="missing observations"):
        summarize_lexicon_observations(plan, _observations()[:-1])

    unknown = _observations()[:-1] + (
        LexiconObservation("UNKNOWN", "write", True),
    )
    with pytest.raises(ValueError, match="unknown variant_id"):
        summarize_lexicon_observations(plan, unknown)

    duplicate = _observations() + (_observations()[0],)
    with pytest.raises(ValueError, match="duplicate observation"):
        summarize_lexicon_observations(plan, duplicate)


def test_summary_rejects_invalid_annotation_fields():
    plan = _plan()
    bad_label = list(_observations())
    bad_label[0] = LexiconObservation("CASE-1/v001", " explain", True)
    with pytest.raises(ValueError, match="trimmed string"):
        summarize_lexicon_observations(plan, bad_label)

    bad_flag = list(_observations())
    bad_flag[0] = LexiconObservation("CASE-1/v001", "explain", 1)
    with pytest.raises(TypeError, match="must be a bool"):
        summarize_lexicon_observations(plan, bad_flag)


def test_summary_rejects_inconsistent_plan_metadata():
    plan = _plan()
    bad_item = LexiconRunItem(
        "CASE-1", "CASE-1/v003", 3, "s", "v3", "different", (), ()
    )
    bad_plan = LexiconRunPlan("1.0", "test", DIGEST, plan.items + (bad_item,))
    with pytest.raises(ValueError, match="conflicting expected intents"):
        summarize_lexicon_observations(bad_plan, _observations())


def test_seed_fixture_produces_complete_report_without_raw_output_storage():
    fixture_path = Path(__file__).parent / "fixtures" / "lexicon_cases.json"
    payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    plan = build_lexicon_run_plan(payload)
    observations = tuple(
        LexiconObservation(
            variant_id=item.variant_id,
            observed_intent=item.expected_intent,
            rubric_passed=True,
        )
        for item in plan.items
    )

    summary = summarize_lexicon_observations(plan, observations)

    assert summary.fixture_sha256 == plan.fixture_sha256
    assert summary.case_count == 4
    assert summary.variant_count == 8
    assert summary.expected_intent_match_rate == 1.0
    assert summary.intent_consistency_rate == 1.0
    assert summary.rubric_pass_rate == 1.0
    assert summary.clarification_rate == 0.0
    assert not hasattr(summary, "raw_output")
