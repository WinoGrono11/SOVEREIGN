"""Privacy-minimal metadata for reproducible Lexicon Lab runs.

The manifest stores identifiers, fingerprints, counts and a caller-supplied
timestamp only. It never serializes fixture text, raw model output, credentials,
or configuration values. Callers must fingerprint a reviewed, sanitized,
non-secret configuration; a hash is not a redaction mechanism.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from sovereign.lexicon_runner import LexiconRunItem, LexiconRunPlan


MANIFEST_SCHEMA_VERSION = "1.0"
_SHA256_PATTERN = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class LexiconRunManifest:
    """Immutable metadata that identifies one explicitly recorded lab run."""

    manifest_schema_version: str
    fixture_schema_version: str
    fixture_sha256: str
    evaluator_id: str
    evaluator_version: str
    configuration_sha256: str
    recorded_at: str
    case_count: int
    variant_count: int


def _require_label(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise TypeError("{} must be a string".format(field))
    if not value or value != value.strip():
        raise ValueError("{} must be a non-empty trimmed string".format(field))
    return value


def _require_sha256(value: object, field: str) -> str:
    if not isinstance(value, str) or not _SHA256_PATTERN.fullmatch(value):
        raise ValueError("{} must be a lowercase SHA-256 digest".format(field))
    return value


def _require_offset_aware_timestamp(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError("recorded_at must be an ISO 8601 string")
    if not value or value != value.strip():
        raise ValueError("recorded_at must be a non-empty trimmed string")

    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError("recorded_at must be a valid ISO 8601 timestamp") from exc

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("recorded_at must include a UTC offset")
    return value


def build_lexicon_run_manifest(
    plan: LexiconRunPlan,
    *,
    evaluator_id: str,
    evaluator_version: str,
    configuration_sha256: str,
    recorded_at: str,
) -> LexiconRunManifest:
    """Create a privacy-minimal manifest for an already-built run plan.

    The caller supplies a stable evaluator identity/version, a SHA-256 digest
    of reviewed non-secret configuration, and an explicit offset-aware
    timestamp. The manifest contains no source text, variant text, raw output,
    credentials, or configuration values.
    """
    if not isinstance(plan, LexiconRunPlan):
        raise TypeError("plan must be a LexiconRunPlan")
    if plan.schema_version != "1.0":
        raise ValueError("plan.schema_version must be '1.0'")
    _require_label(plan.description, "plan.description")
    fixture_sha256 = _require_sha256(plan.fixture_sha256, "plan.fixture_sha256")

    if not isinstance(plan.items, tuple) or not plan.items:
        raise ValueError("plan.items must be a non-empty tuple")

    case_ids: set[str] = set()
    variant_ids: set[str] = set()
    for item in plan.items:
        if not isinstance(item, LexiconRunItem):
            raise TypeError("plan.items must contain LexiconRunItem objects")
        case_id = _require_label(item.case_id, "plan item case_id")
        variant_id = _require_label(item.variant_id, "plan item variant_id")
        if type(item.variant_index) is not int:
            raise TypeError("plan item variant_index must be an integer")
        if item.variant_index < 1:
            raise ValueError("plan item variant_index must be positive")
        expected_id = "{}/variant-{:03d}".format(case_id, item.variant_index)
        if variant_id != expected_id:
            raise ValueError(\n                "plan item variant_id must match case_id and variant_index"\n            )
        if variant_id in variant_ids:
            raise ValueError(\n                "plan contains duplicate variant_id {!r}".format(variant_id)\n            )
        variant_ids.add(variant_id)
        case_ids.add(case_id)

    evaluator_id = _require_label(evaluator_id, "evaluator_id")
    evaluator_version = _require_label(evaluator_version, "evaluator_version")
    configuration_sha256 = _require_sha256(
        configuration_sha256, "configuration_sha256"
    )
    recorded_at = _require_offset_aware_timestamp(recorded_at)

    return LexiconRunManifest(
        manifest_schema_version=MANIFEST_SCHEMA_VERSION,
        fixture_schema_version=plan.schema_version,
        fixture_sha256=fixture_sha256,
        evaluator_id=evaluator_id,
        evaluator_version=evaluator_version,
        configuration_sha256=configuration_sha256,
        recorded_at=recorded_at,
        case_count=len(case_ids),
        variant_count=len(variant_ids),
    )
