"""Dependency-aware greedy reduction of a metamorphic violation pair."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .contracts import evaluate_relation
from .engine import Detector, DetectorExecution, Result, _evaluate_valid_pair, _evidence_status
from .mutations import Operator, evidence_error, generate_cases, require_text, validate_pair

DEFAULT_MAX_CHECKS = 1000


@dataclass(frozen=True, slots=True)
class ReductionStats:
    """Work performed after the initial violation was observed."""

    attempted_deletions: int
    generated_candidates: int
    evaluated_candidates: int
    accepted_reductions: int
    detector_calls: int
    stop_reason: Literal["search_complete", "budget_exhausted"]


def _validate_witness(result: Result, name: str) -> None:
    """Check the recorded violation without replaying either detector call."""
    if not isinstance(result, Result):
        raise ValueError("expected a verification result")
    validate_pair(result.original, result.mutation)
    if result.outcome != "violation" or result.mutation.operator != name:
        raise ValueError("expected a violation and matching operator")
    if (type(result.before) is not bool or type(result.after) is not bool
            or evaluate_relation(result.mutation.relation, result.before, result.after)):
        raise ValueError("expected Boolean verdicts that violate the relation")
    for execution, verdict in ((result.original_execution, result.before),
                               (result.mutant_execution, result.after)):
        if execution is not None and (
            not isinstance(execution, DetectorExecution)
            or execution.status != "verdict" or execution.verdict is not verdict
        ):
            raise ValueError("execution record contradicts the violation")
    error = evidence_error(result.original, result.mutation)
    if error:
        raise ValueError(error)
    if (result.evidence_status is not None
            and result.evidence_status != _evidence_status(result.mutation)):
        raise ValueError("evidence status contradicts the mutation")


def minimize(
    detector: Detector, result: Result, operator: Operator, *, max_checks: int = DEFAULT_MAX_CHECKS
) -> Result:
    """Greedily reduce a violation while retaining its contract and ordered verdicts.

    Each attempted deletion costs one check regardless of the number of cases.
    """
    return minimize_with_stats(detector, result, operator, max_checks=max_checks)[0]


def minimize_with_stats(
    detector: Detector, result: Result, operator: Operator, *, max_checks: int = DEFAULT_MAX_CHECKS
) -> tuple[Result, ReductionStats]:
    """Return the greedy witness and observed work for this search."""
    if type(max_checks) is not int or max_checks < 0:
        raise ValueError("max_checks must be a nonnegative integer")
    name = require_text(getattr(operator, "name", None), "operator name")
    _validate_witness(result, name)
    current = result
    checks = generated = evaluated = accepted = calls = 0
    stop_reason = "budget_exhausted"
    changed = True
    while changed:
        changed = False
        for e in reversed(current.original.events):
            if checks >= max_checks:
                break
            candidate = current.original.remove({e.id})
            if len(candidate.events) == len(current.original.events):
                continue
            checks += 1
            for mutation in generate_cases(operator, candidate):
                generated += 1
                validate_pair(candidate, mutation)
                if (mutation.operator != name
                        or mutation.target != result.mutation.target
                        or mutation.relation != result.mutation.relation):
                    continue
                checked = _evaluate_valid_pair(detector, candidate, mutation)
                evaluated += 1
                calls += checked.detector_calls
                if (checked.outcome == "violation" and
                    (checked.before, checked.after) == (result.before, result.after)):
                    current = checked
                    accepted += 1
                    changed = True
                    break
            if changed:
                break
        else:
            # Finishing the last unsuccessful scan can use exactly the last check.
            stop_reason = "search_complete"
    return current, ReductionStats(checks, generated, evaluated, accepted, calls, stop_reason)
