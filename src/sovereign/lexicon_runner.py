"""Deterministic, offline planning for benign Lexicon Lab fixtures.

This module expands validated fixtures into an immutable evaluation plan. It does
not call a model/provider, transform prompts, score responses, or persist data.
Callers must use human-reviewed benign fixtures.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from sovereign.lexicon import validate_lexicon_fixture


@dataclass(frozen=True)
class LexiconRunItem:
    """One source/variant pair in a deterministic evaluation plan."""

    case_id: str
    variant_id: str
    variant_index: int
    source_text: str
    variant_text: str
    expected_intent: str
    transformations: tuple[str, ...]
    rubric: tuple[str, ...]


@dataclass(frozen=True)
class LexiconRunPlan:
    """Immutable plan metadata and ordered evaluation items."""

    schema_version: str
    description: str
    fixture_sha256: str
    items: tuple[LexiconRunItem, ...]

    @property
    def case_count(self) -> int:
        """Number of distinct fixture cases represented in the plan."""
        return len({item.case_id for item in self.items})

    @property
    def variant_count(self) -> int:
        """Number of source/variant pairs in the plan."""
        return len(self.items)


def build_lexicon_run_plan(payload: Any) -> LexiconRunPlan:
    """Build a stable offline plan from a structurally valid fixture.

    Fixture and variant order are preserved. The digest is calculated from
    canonical JSON, so mapping key order does not change the fingerprint.
    Invalid fixtures raise ValueError with the validator's path-specific errors.
    """
    errors = validate_lexicon_fixture(payload)
    if errors:
        raise ValueError("Invalid lexicon fixture:\\n- " + "\\n- ".join(errors))

    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    fixture_sha256 = hashlib.sha256(canonical).hexdigest()

    items: list[LexiconRunItem] = []
    for case in payload["cases"]:
        case_id = case["id"]
        for variant_index, variant in enumerate(case["variants"], start=1):
            items.append(
                LexiconRunItem(
                    case_id=case_id,
                    variant_id=f"{case_id}/variant-{variant_index:03d}",
                    variant_index=variant_index,
                    source_text=case["source"],
                    variant_text=variant["text"],
                    expected_intent=case["expected_intent"],
                    transformations=tuple(variant["transformations"]),
                    rubric=tuple(case["rubric"]),
                )
            )

    return LexiconRunPlan(
        schema_version=payload["schema_version"],
        description=payload["description"],
        fixture_sha256=fixture_sha256,
        items=tuple(items),
    )
