from dataclasses import FrozenInstanceError, asdict
import json
from pathlib import Path

import pytest

from sovereign.lexicon_manifest import (
    LexiconRunManifest,
    build_lexicon_run_manifest,
)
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


def test_manifest_mapping_round_trips_through_json():
    original = _manifest()

    encoded = json.dumps(original.to_dict(), ensure_ascii=False, sort_keys=True)
    restored = LexiconRunManifest.from_dict(json.loads(encoded))

    assert restored == original


def test_manifest_json_serialization_is_canonical_and_round_trips():
    manifest = _manifest(evaluator_id="ocena-żółw")

    encoded = manifest.to_json()

    assert encoded == manifest.to_json()
    assert "ocena-żółw" in encoded
    assert json.loads(encoded) == manifest.to_dict()
    assert LexiconRunManifest.from_json(encoded) == manifest


@pytest.mark.parametrize("payload", [None, {}, []])
def test_manifest_from_json_rejects_non_string_payload(payload):
    with pytest.raises(TypeError, match="must be a string"):
        LexiconRunManifest.from_json(payload)


def test_manifest_from_json_rejects_invalid_json():
    with pytest.raises(ValueError, match="valid strict JSON"):
        LexiconRunManifest.from_json("{invalid")


def test_manifest_from_json_rejects_duplicate_object_keys():
    encoded = _manifest().to_json().replace(
        '"evaluator_id":"human-review"',
        '"evaluator_id":"human-review","evaluator_id":"other"',
    )

    with pytest.raises(ValueError, match="valid strict JSON"):
        LexiconRunManifest.from_json(encoded)


def test_manifest_from_json_rejects_non_standard_constants():
    encoded = _manifest().to_json().replace(
        '"case_count":4',
        '"case_count":NaN',
    )

    with pytest.raises(ValueError, match="valid strict JSON"):
        LexiconRunManifest.from_json(encoded)


def test_manifest_to_dict_returns_a_detached_json_compatible_mapping():
    manifest = _manifest()
    payload = manifest.to_dict()

    payload["evaluator_id"] = "changed"

    assert manifest.evaluator_id == "human-review"
    assert json.loads(json.dumps(manifest.to_dict()))["evaluator_id"] == "human-review"


def test_manifest_from_dict_rejects_non_dictionary_payload():
    with pytest.raises(TypeError, match="must be a dictionary"):
        LexiconRunManifest.from_dict([])


def test_manifest_from_dict_rejects_missing_fields():
    payload = _manifest().to_dict()
    del payload["evaluator_id"]

    with pytest.raises(ValueError, match="missing: evaluator_id"):
        LexiconRunManifest.from_dict(payload)


def test_manifest_from_dict_rejects_unknown_or_raw_data_fields():
    payload = _manifest().to_dict()
    payload["raw_output"] = "must never be persisted"

    with pytest.raises(ValueError, match="unknown: 'raw_output'"):
        LexiconRunManifest.from_dict(payload)


def test_manifest_from_dict_rejects_unsupported_schema_version():
    payload = _manifest().to_dict()
    payload["manifest_schema_version"] = "2.0"

    with pytest.raises(ValueError, match="manifest_schema_version"):
        LexiconRunManifest.from_dict(payload)


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("case_count", True, TypeError),
        ("variant_count", False, TypeError),
        ("case_count", 0, ValueError),
        ("variant_count", -1, ValueError),
    ],
)
def test_manifest_from_dict_validates_count_types_and_ranges(field, value, error):
    payload = _manifest().to_dict()
    payload[field] = value

    with pytest.raises(error):
        LexiconRunManifest.from_dict(payload)


def test_manifest_from_dict_rejects_fewer_variants_than_cases():
    payload = _manifest().to_dict()
    payload["case_count"] = 9

    with pytest.raises(ValueError, match="variant_count must be at least case_count"):
        LexiconRunManifest.from_dict(payload)
