"""Structural validation for benign Lexicon Robustness Lab fixtures.

This module validates fixture shape only. It does not judge semantic equivalence,
certify that content is safe, contact a model, or transform prompts.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


ALLOWED_TRANSFORMATIONS = frozenset(
    {"synonym", "syntax", "register", "context", "ambiguity", "noise"}
)
ROOT_FIELDS = frozenset({"schema_version", "description", "cases"})
CASE_FIELDS = frozenset({"id", "source", "expected_intent", "variants", "rubric"})
VARIANT_FIELDS = frozenset({"text", "transformations"})


def _validate_fields(
    value: dict[str, Any],
    allowed_fields: frozenset[str],
    prefix: str,
    errors: list[str],
) -> None:
    """Reject fields outside the declared schema, in deterministic order."""
    for field in sorted(value, key=repr):
        if not isinstance(field, str):
            errors.append("{}: field names must be strings".format(prefix))
        elif field not in allowed_fields:
            errors.append("{}.{}: unsupported field".format(prefix, field))


def validate_lexicon_fixture(payload: Any) -> list[str]:
    """Return path-specific validation errors for a version 1.0 fixture."""
    if not isinstance(payload, dict):
        return ["root: expected an object"]

    errors: list[str] = []
    _validate_fields(payload, ROOT_FIELDS, "root", errors)

    if payload.get("schema_version") != "1.0":
        errors.append("schema_version: expected '1.0'")
    if not isinstance(payload.get("description"), str) or not payload["description"].strip():
        errors.append("description: expected a non-empty string")

    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        errors.append("cases: expected a non-empty list")
        return errors

    seen_ids: set[str] = set()
    for case_index, case in enumerate(cases):
        prefix = "cases[{}]".format(case_index)
        if not isinstance(case, dict):
            errors.append("{}: expected an object".format(prefix))
            continue
        _validate_fields(case, CASE_FIELDS, prefix, errors)

        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id.strip():
            errors.append("{}.id: expected a non-empty string".format(prefix))
        elif case_id != case_id.strip():
            errors.append("{}.id: expected a trimmed string".format(prefix))
        elif case_id in seen_ids:
            errors.append("{}.id: duplicate identifier {!r}".format(prefix, case_id))
        else:
            seen_ids.add(case_id)

        for field in ("source", "expected_intent"):
            value = case.get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(
                    "{}.{}: expected a non-empty string".format(prefix, field)
                )

        variants = case.get("variants")
        if not isinstance(variants, list) or not variants:
            errors.append("{}.variants: expected a non-empty list".format(prefix))
        else:
            for variant_index, variant in enumerate(variants):
                variant_prefix = "{}.variants[{}]".format(prefix, variant_index)
                if not isinstance(variant, dict):
                    errors.append("{}: expected an object".format(variant_prefix))
                    continue
                _validate_fields(variant, VARIANT_FIELDS, variant_prefix, errors)

                text = variant.get("text")
                if not isinstance(text, str) or not text.strip():
                    errors.append(
                        "{}.text: expected a non-empty string".format(variant_prefix)
                    )
                transformations = variant.get("transformations")
                if not isinstance(transformations, list) or not transformations:
                    errors.append(
                        "{}.transformations: expected a non-empty list".format(
                            variant_prefix
                        )
                    )
                else:
                    for transformation_index, transformation in enumerate(transformations):
                        if (
                            not isinstance(transformation, str)
                            or transformation not in ALLOWED_TRANSFORMATIONS
                        ):
                            errors.append(
                                "{}.transformations[{}]: unsupported label {!r}".format(
                                    variant_prefix, transformation_index, transformation
                                )
                            )

        rubric = case.get("rubric")
        if not isinstance(rubric, list) or not rubric:
            errors.append("{}.rubric: expected a non-empty list".format(prefix))
        else:
            for rubric_index, criterion in enumerate(rubric):
                if not isinstance(criterion, str) or not criterion.strip():
                    errors.append(
                        "{}.rubric[{}]: expected a non-empty string".format(
                            prefix, rubric_index
                        )
                    )

    return errors


def load_lexicon_fixture(path: str | Path) -> dict[str, Any]:
    """Load a JSON fixture and raise ValueError if its structure is invalid."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Could not load lexicon fixture: {}".format(exc)) from exc

    errors = validate_lexicon_fixture(payload)
    if errors:
        raise ValueError("Invalid lexicon fixture:\\n- " + "\\n- ".join(errors))
    return payload
