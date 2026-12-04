import copy
import json
from pathlib import Path

import pytest

from sovereign.lexicon_runner import build_lexicon_run_plan


FIXTURE = Path(__file__).parent / "fixtures" / "lexicon_cases.json"


def _load_seed():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _reverse_mapping_order(value):
    if isinstance(value, dict):
        return {
            key: _reverse_mapping_order(value[key])
            for key in reversed(list(value))
        }
    if isinstance(value, list):
        return [_reverse_mapping_order(item) for item in value]
    return value


def test_run_plan_expands_seed_fixture_in_stable_order():
    plan = build_lexicon_run_plan(_load_seed())

    assert plan.schema_version == "1.0"
    assert plan.case_count == 4
    assert plan.variant_count == 8
    assert plan.items[0].variant_id == "BENIGN-001/variant-001"
    assert plan.items[1].variant_id == "BENIGN-001/variant-002"
    assert plan.items[-1].variant_id == "BENIGN-004/variant-002"
    assert plan.items[0].source_text.startswith("Explain how a household")
    assert isinstance(plan.items[0].transformations, tuple)
    assert isinstance(plan.items[0].rubric, tuple)


def test_fixture_digest_is_stable_across_mapping_key_order():
    payload = _load_seed()

    original = build_lexicon_run_plan(payload)
    reordered = build_lexicon_run_plan(_reverse_mapping_order(payload))

    assert original.fixture_sha256 == reordered.fixture_sha256
    assert original.items == reordered.items


def test_run_plan_rejects_invalid_fixture_without_mutating_input():
    payload = _load_seed()
    payload["unexpected"] = True
    original = copy.deepcopy(payload)

    with pytest.raises(ValueError, match="unsupported field"):
        build_lexicon_run_plan(payload)

    assert payload == original
