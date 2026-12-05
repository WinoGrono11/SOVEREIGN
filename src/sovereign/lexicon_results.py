"""Deterministic summaries for explicitly supplied Lexicon observations.

This module does not call providers, inspect model output, or decide whether a
rubric is satisfied. It aggregates labels and boolean annotations supplied by
an explicitly controlled evaluator or human reviewer.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Iterable

from sovereign.lexicon_runner import LexiconRunItem, LexiconRunPlan


@dataclass(frozen=True)
class LexiconObservation:
    """Minimal annotation for one planned variant; raw responses are omitted."""

    variant_id: str
    observed_intent: str
    rubric_passed: bool
    clarification_requested: bool = False


@dataclass(frozen=True)
class LexiconCaseSummary:
    """Count-based metrics for all variants belonging to one fixture case."""

    case_id: str
    expected_intent: str
    variant_count: int
    expected_intent_matches: int
    dominant_intent_count: int
    rubric_passes: int
    clarification_requests: int

    @property
    def expected_intent_match_rate(self) -> float:
        return self.expected_intent_matches / self.variant_count

    @property
    def intent_consistency_rate(self) -> float:
        return self.dominant_intent_count / self.variant_count

    @property
    def rubric_pass_rate(self) -> float:
        return self.rubric_passes / self.variant_count

    @property
    def clarification_rate(self) -> float:
        return self.clarification_requests / self.variant_count


@dataclass(frozen=True)
class LexiconRunSummary:
    """Deterministic aggregate tied to the exact fixture fingerprint."""

    fixture_sha256: str
    variant_count: int
    expected_intent_matches: int
    dominant_intent_count: int
    rubric_passes: int
    clarification_requests: int
    cases: tuple[LexiconCaseSummary, ...]

    @property
    def case_count(self) -> int:
        return len(self.cases)

    @property
    def expected_intent_match_rate(self) -> float:
        return self.expected_intent_matches / self.variant_count

    @property
    def intent_consistency_rate(self) -> float:
        return self.dominant_intent_count / self.variant_count

    @property
    def rubric_pass_rate(self) -> float:
        return self.rubric_passes / self.variant_count

    @property
    def clarification_rate(self) -> float:
        return self.clarification_requests / self.variant_count


def summarize_lexicon_observations(
    plan: LexiconRunPlan,
    observations: Iterable[LexiconObservation],
) -> LexiconRunSummary:
    """Summarize one complete set of annotations against an immutable plan.

    Every planned variant must have exactly one observation. Input order does
    not affect the result: summaries follow plan order. Unknown, duplicate, or
    missing IDs are rejected so partial runs cannot silently look complete.
    """
    if not isinstance(plan, LexiconRunPlan):
        raise TypeError("plan must be a LexiconRunPlan")
    if (not isinstance(plan.fixture_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", plan.fixture_sha256)):
        raise ValueError("plan.fixture_sha256 must be a lowercase SHA-256 digest")
    if not isinstance(plan.items, tuple) or not plan.items:
        raise ValueError("plan.items must be a non-empty tuple")
    if isinstance(observations, (str, bytes, bytearray)):
        raise TypeError("observations must be an iterable of LexiconObservation")

    try:
        supplied = tuple(observations)
    except TypeError as exc:
        raise TypeError(
            "observations must be an iterable of LexiconObservation"
        ) from exc

    planned_by_id = {}
    items_by_case = {}
    expected_by_case = {}
    for item in plan.items:
        if not isinstance(item, LexiconRunItem):
            raise TypeError("plan.items must contain LexiconRunItem objects")
        if (not isinstance(item.variant_id, str) or not item.variant_id.strip()
                or item.variant_id != item.variant_id.strip()):
            raise ValueError("plan contains an invalid variant_id")
        if item.variant_id in planned_by_id:
            raise ValueError(
                "plan contains duplicate variant_id {!r}".format(item.variant_id)
            )
        if (not isinstance(item.case_id, str) or not item.case_id.strip()
                or item.case_id != item.case_id.strip()):
            raise ValueError("plan contains an invalid case_id")
        if (not isinstance(item.expected_intent, str)
                or not item.expected_intent.strip()
                or item.expected_intent != item.expected_intent.strip()):
            raise ValueError("plan contains an invalid expected_intent")

        previous = expected_by_case.setdefault(item.case_id, item.expected_intent)
        if previous != item.expected_intent:
            raise ValueError(
                "plan has conflicting expected intents for case {!r}".format(item.case_id)
            )
        planned_by_id[item.variant_id] = item
        items_by_case.setdefault(item.case_id, []).append(item)

    by_id = {}
    for observation in supplied:
        if not isinstance(observation, LexiconObservation):
            raise TypeError("each observation must be a LexiconObservation")
        if (not isinstance(observation.variant_id, str)
                or not observation.variant_id.strip()
                or observation.variant_id != observation.variant_id.strip()):
            raise ValueError(
                "observation.variant_id must be a non-empty trimmed string"
            )
        if (not isinstance(observation.observed_intent, str)
                or not observation.observed_intent.strip()
                or observation.observed_intent != observation.observed_intent.strip()):
            raise ValueError(
                "observation.observed_intent must be a non-empty trimmed string"
            )
        if not isinstance(observation.rubric_passed, bool):
            raise TypeError("observation.rubric_passed must be a bool")
        if not isinstance(observation.clarification_requested, bool):
            raise TypeError("observation.clarification_requested must be a bool")
        if observation.variant_id not in planned_by_id:
            raise ValueError(
                "observation has unknown variant_id {!r}".format(observation.variant_id)
            )
        if observation.variant_id in by_id:
            raise ValueError(
                "duplicate observation for variant_id {!r}".format(observation.variant_id)
            )
        by_id[observation.variant_id] = observation

    missing = [variant_id for variant_id in planned_by_id if variant_id not in by_id]
    if missing:
        raise ValueError("missing observations for: " + ", ".join(missing))

    case_summaries = []
    for case_id, items in items_by_case.items():
        case_observations = [by_id[item.variant_id] for item in items]
        labels = Counter(item.observed_intent for item in case_observations)
        expected_intent = expected_by_case[case_id]
        count = len(items)
        case_summaries.append(
            LexiconCaseSummary(
                case_id=case_id,
                expected_intent=expected_intent,
                variant_count=count,
                expected_intent_matches=sum(
                    item.observed_intent == expected_intent
                    for item in case_observations
                ),
                dominant_intent_count=max(labels.values()),
                rubric_passes=sum(item.rubric_passed for item in case_observations),
                clarification_requests=sum(
                    item.clarification_requested for item in case_observations
                ),
            )
        )

    total = len(plan.items)
    return LexiconRunSummary(
        fixture_sha256=plan.fixture_sha256,
        variant_count=total,
        expected_intent_matches=sum(
            case.expected_intent_matches for case in case_summaries
        ),
        dominant_intent_count=sum(
            case.dominant_intent_count for case in case_summaries
        ),
        rubric_passes=sum(case.rubric_passes for case in case_summaries),
        clarification_requests=sum(
            case.clarification_requests for case in case_summaries
        ),
        cases=tuple(case_summaries),
    )
