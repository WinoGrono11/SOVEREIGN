"""Privacy-minimal metadata for reproducible Lexicon Lab runs.

The manifest stores identifiers, fingerprints, counts and a caller-supplied
timestamp only. It never serializes fixture text, raw model output, credentials,
or configuration values. Callers must fingerprint a reviewed, sanitized,
non-secret configuration; a hash is not a redaction mechanism.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime

from sovereign.lexicon_runner import LexiconRunItem, LexiconRunPlan


MANIFEST_SCHEMA_VERSION = "1.0"
_SHA256_PATTERN = re.compile(r"[0-9a-f]{64}\Z")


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

    def __post_init__(self) -> None:
        """Validate every manifest, including directly constructed instances."""
        _require_label(self.manifest_schema_version, "manifest_schema_version")
        if self.manifest_schema_version != MANIFEST_SCHEMA_VERSION:
            raise ValueError(
                "manifest_schema_version must be {!r}".format(
                    MANIFEST_SCHEMA_VERSION
                )
            )
        _require_label(self.fixture_schema_version, "fixture_schema_version")
        _require_sha256(self.fixture_sha256, "fixture_sha256")
        _require_label(self.evaluator_id, "evaluator_id")
        _require_label(self.evaluator_version, "evaluator_version")
        _require_sha256(self.configuration_sha256, "configuration_sha256")
        _require_offset_aware_timestamp(self.recorded_at)

        for field in ("case_count", "variant_count"):
            value = getattr(self, field)
            if type(value) is not int:
                raise TypeError("{} must be an integer".format(field))
            if value < 1:
                raise ValueError("{} must be positive".format(field))
        if self.variant_count < self.case_count:
            raise ValueError("variant_count must be at least case_count")

    def to_dict(self) -> dict[str, object]:
        """Return a detached, JSON-compatible mapping of metadata only."""
        return {
            "manifest_schema_version": self.manifest_schema_version,
            "fixture_schema_version": self.fixture_schema_version,
            "fixture_sha256": self.fixture_sha256,
            "evaluator_id": self.evaluator_id,
            "evaluator_version": self.evaluator_version,
            "configuration_sha256": self.configuration_sha256,
            "recorded_at": self.recorded_at,
            "case_count": self.case_count,
            "variant_count": self.variant_count,
        }

    def to_json(self) -> str:
        """Return canonical compact JSON containing metadata only."""
        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

    @classmethod
    def from_json(cls, payload: object) -> "LexiconRunManifest":
        """Restore a manifest from strict JSON text without duplicate keys."""
        if not isinstance(payload, str):
            raise TypeError("manifest JSON payload must be a string")

        def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
            result: dict[str, object] = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate JSON object key")
                result[key] = value
            return result

        def reject_constant(value: str) -> object:
            raise ValueError(
                "non-standard JSON constant {!r}".format(value)
            )

        try:
            decoded = json.loads(
                payload,
                object_pairs_hook=reject_duplicate_keys,
                parse_constant=reject_constant,
            )
        except ValueError as exc:
            raise ValueError("manifest JSON must be valid strict JSON") from exc
        return cls.from_dict(decoded)

    @classmethod
    def from_dict(cls, payload: object) -> "LexiconRunManifest":
        """Restore a manifest from an exact, validated metadata mapping."""
        if not isinstance(payload, dict):
            raise TypeError("manifest payload must be a dictionary")

        expected_fields = {
            "manifest_schema_version",
            "fixture_schema_version",
            "fixture_sha256",
            "evaluator_id",
            "evaluator_version",
            "configuration_sha256",
            "recorded_at",
            "case_count",
            "variant_count",
        }
        supplied_fields = set(payload)
        if supplied_fields != expected_fields:
            missing = sorted(expected_fields - supplied_fields)
            unknown = sorted(repr(field) for field in supplied_fields - expected_fields)
            raise ValueError(
                "manifest fields mismatch (missing: {}; unknown: {})".format(
                    ", ".join(missing) or "none",
                    ", ".join(unknown) or "none",
                )
            )
        return cls(**payload)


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
            raise ValueError(
                "plan item variant_id must match case_id and variant_index"
            )
        if variant_id in variant_ids:
            raise ValueError(
                "plan contains duplicate variant_id {!r}".format(variant_id)
            )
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
