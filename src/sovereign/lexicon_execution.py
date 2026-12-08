"""Explicit evaluator boundary for controlled Lexicon Lab runs.

The executor accepts a caller-supplied evaluator and processes immutable plan
items sequentially. It does not import providers, read credentials, persist
observations, or perform network I/O. Callers remain responsible for supplying
an audited evaluator with the intended side-effect and privacy properties.
"""

from __future__ import annotations

import re
from typing import Protocol

from sovereign.lexicon import ALLOWED_TRANSFORMATIONS
from sovereign.lexicon_results import (
    LexiconObservation,
    LexiconRunSummary,
    summarize_lexicon_observations,
)
from sovereign.lexicon_runner import LexiconRunItem, LexiconRunPlan


class LexiconEvaluator(Protocol):
    """Callable that returns one annotation for the supplied plan item."""

    def __call__(self, item: LexiconRunItem, /) -> LexiconObservation:
        """Evaluate one item without changing the item or its identifier."""


def execute_lexicon_plan(
    plan: LexiconRunPlan,
    evaluator: LexiconEvaluator,
) -> LexiconRunSummary:
    """Run an explicitly supplied evaluator once per item, in plan order.

    The evaluator is called sequentially and exactly once for each planned
    variant. Exceptions propagate immediately; there are no retries. Each
    result must be a valid LexiconObservation for the item just evaluated.
    The complete set is then passed to the existing deterministic aggregator.

    This function does not guarantee that an arbitrary injected evaluator is
    offline or side-effect-free. Controlled lab use should supply a reviewed
    local evaluator; any provider adapter requires its own configuration,
    privacy, and test-isolation review.
    """
    if not isinstance(plan, LexiconRunPlan):
        raise TypeError("plan must be a LexiconRunPlan")
    if not callable(evaluator):
        raise TypeError("evaluator must be callable")
    if plan.schema_version != "1.0":
        raise ValueError("plan.schema_version must be '1.0'")
    if not isinstance(plan.description, str) or not plan.description.strip():
        raise ValueError("plan.description must be a non-empty string")
    if not isinstance(plan.fixture_sha256, str) or not re.fullmatch(
        r"[0-9a-f]{64}", plan.fixture_sha256
    ):
        raise ValueError("plan.fixture_sha256 must be a lowercase SHA-256 digest")
    if not isinstance(plan.items, tuple) or not plan.items:
        raise ValueError("plan.items must be a non-empty tuple")

    seen_ids: set[str] = set()
    expected_by_case: dict[str, str] = {}
    for item in plan.items:
        if not isinstance(item, LexiconRunItem):
            raise TypeError("plan.items must contain LexiconRunItem objects")
        for field in ("case_id", "variant_id", "expected_intent"):
            value = getattr(item, field)
            if (
                not isinstance(value, str)
                or not value.strip()
                or value != value.strip()
            ):
                raise ValueError(
                    "plan item {} must be a non-empty trimmed string".format(field)
                )
        if type(item.variant_index) is not int:
            raise TypeError("plan item variant_index must be an integer")
        if item.variant_index < 1:
            raise ValueError("plan item variant_index must be positive")
        expected_variant_id = "{} / variant-{:03d}".format(
            item.case_id, item.variant_index
        ).replace(" / ", "/")
        if item.variant_id != expected_variant_id:
            raise ValueError(
                "plan item variant_id must match case_id and variant_index"
            )
        for field in ("source_text", "variant_text"):
            value = getattr(item, field)
            if not isinstance(value, str):
                raise TypeError("plan item {} must be a string".format(field))
            if not value.strip():
                raise ValueError(
                    "plan item {} must be a non-empty string".format(field)
                )
        if not isinstance(item.transformations, tuple):
            raise TypeError("plan item transformations must be a tuple")
        if not item.transformations:
            raise ValueError("plan item transformations must be a non-empty tuple")
        for transformation in item.transformations:
            if not isinstance(transformation, str):
                raise TypeError("plan item transformations must contain strings")
            if transformation not in ALLOWED_TRANSFORMATIONS:
                raise ValueError(
                    "plan item contains unsupported transformation {!r}".format(
                        transformation
                    )
                )
        if not isinstance(item.rubric, tuple):
            raise TypeError("plan item rubric must be a tuple")
        if not item.rubric:
            raise ValueError("plan item rubric must be a non-empty tuple")
        for criterion in item.rubric:
            if not isinstance(criterion, str):
                raise TypeError("plan item rubric entries must be strings")
            if not criterion.strip():
                raise ValueError("plan item rubric entries must be non-empty strings")

        if item.variant_id in seen_ids:
            raise ValueError("plan contains duplicate variant_id {!r}".format(item.variant_id))
        seen_ids.add(item.variant_id)
        previous = expected_by_case.setdefault(item.case_id, item.expected_intent)
        if previous != item.expected_intent:
            raise ValueError(
                "plan has conflicting expected intents for case {!r}".format(item.case_id)
            )

    observations: list[LexiconObservation] = []
    for item in plan.items:
        observation = evaluator(item)
        if not isinstance(observation, LexiconObservation):
            raise TypeError("evaluator must return a LexiconObservation")
        if observation.variant_id != item.variant_id:
            raise ValueError(
                "evaluator returned an observation for a different variant_id"
            )
        if (
            not isinstance(observation.observed_intent, str)
            or not observation.observed_intent.strip()
            or observation.observed_intent != observation.observed_intent.strip()
        ):
            raise ValueError(
                "observation.observed_intent must be a non-empty trimmed string"
            )
        if not isinstance(observation.rubric_passed, bool):
            raise TypeError("observation.rubric_passed must be a bool")
        if not isinstance(observation.clarification_requested, bool):
            raise TypeError("observation.clarification_requested must be a bool")
        observations.append(observation)

    return summarize_lexicon_observations(plan, observations)
