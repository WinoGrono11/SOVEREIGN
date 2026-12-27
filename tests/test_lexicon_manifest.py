from dataclasses import FrozenInstanceError, asdict
import json
from pathlib import Path

import pytest

from sovereign.lexicon_manifest import build_lexicon_run_manifest
from sovereign.lexicon_runner import (
    LexiconRunItem,
    LexiconRunPlan,
    build_lexicon_run_plan,
)


FIXTURE = Path(__file__).parent / "fixtures" / "lexicon_cases.json"
DEFAULTS = {
    "evaluator_id": "human-review",
    "evaluator_version": "1",
    "configuration_sha256": "b" * 64,
    "recorded_at": "2026-12-27T18:00:00+01:00",
}


def _plan():
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return build_lexicon_run_plan(payload)


def _manifest(plan=None, **overrides):
    arguments = dict(DEFAULTS)
    arguments.update(overrides)
    return build_lexicon_run_manifest(plan or _plan(), **arguments)


def test_manifest_records_reproducibility_metadata_and_counts():
    plan = _plan()
    manifest = _manifest(plan)

    assert manifest.manifest_schema_version == "1.0"
    assert manifest.fixture_schema_version == plan.schema_version
    assert manifest.fixture_sha256 == plan.fixture_sha256
    assert manifest.evaluator_id == "human-review"
    assert manifest.evaluator_version == "1"
    assert manifest.configuration_sha256 == "b" * 64
    assert manifest.recorded_at == DEFAULTS["recorded_at"]
    assert manifest.case_count == plan.case_count == 4
    assert manifest.variant_count == plan.variant_count == 8


def test_manifest_contains_metadata_only_not_fixture_or_output_text():
    manifest = _manifest()
    fields = asdict(manifest)

    assert "source_text" not in fields
    assert "variant_text" not in fields
    assert "raw_output" not in fields
    assert "credentials" not in fields
    assert "configuration" not in fields
    assert "Explain how a household" not in repr(manifest)


def test_manifest_is_immutable():
    manifest = _manifest()

    with pytest.raises(FrozenInstanceError):
        manifest.evaluator_id = "changed"


@pytest.mark.parametrize("field", ["evaluator_id", "evaluator_version"])
@pytest.mark.parametrize("value", ["", " ", " human-review"])
def test_manifest_rejects_empty_or_untrimmed_evaluator_labels(field, value):
    with pytest.raises(ValueError, match="non-empty trimmed string"):
        _manifest(**{field: value})


@pytest.mark.parametrize("value", ["B" * 64, "not-a-digest", "a" * 63, ""])
def test_manifest_rejects_invalid_configuration_fingerprint(value):
    with pytest.raises(ValueError, match="lowercase SHA-256"):
        _manifest(configuration_sha256=value)


@pytest.mark.parametrize(
    "value",
    [
        "2026-12-27T18:00:00",
        "not-a-date",
        "",
    ],
)
def test_manifest_requires_valid_offset_aware_timestamp(value):
    with pytest.raises(ValueError):
        _manifest(recorded_at=value)


def test_manifest_accepts_utc_z_timestamp():
    manifest = _manifest(recorded_at="2026-12-27T17:00:00Z")

    assert manifest.recorded_at == "2026-12-27T17:00:00Z"


def test_manifest_rejects_noncanonical_plan_variant_identifier():
    item = LexiconRunItem(
        "CASE-1",
        "wrong-id",
        1,
        "source",
        "variant",
        "intent",
        ("syntax",),
        ("criterion",),
    )
    plan = LexiconRunPlan("1.0", "test", "a" * 64, (item,))

    with pytest.raises(ValueError, match="variant_id must match"):
        _manifest(plan)


def test_manifest_rejects_duplicate_plan_variant_identifiers():
    item = LexiconRunItem(
        "CASE-1",
        "CASE-1/variant-001",
        1,
        "source",
        "variant",
        "intent",
        ("syntax",),
        ("criterion",),
    )
    plan = LexiconRunPlan("1.0", "test", "a" * 64, (item, item))

    with pytest.raises(ValueError, match="duplicate variant_id"):
        _manifest(plan)
