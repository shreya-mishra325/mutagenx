"""Dependency-aware reduction of a metamorphic violation pair."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterator, Literal

from .limits import active
from .contracts import evaluate_relation
from .engine import Detector, DetectorExecution, Result, _evaluate_valid_pair, _evidence_status
from .mutations import Mutation, Operator, evidence_error, generate_cases, require_text, validate_pair
from .trace import Trace

DEFAULT_MAX_CHECKS = 1000
Strategy = Literal["greedy", "ddmin"]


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


def _deletions(trace: Trace, strategy: Strategy, parts: int) -> Iterator[tuple[set[str], int]]:
    """Yield deletion roots and the next partition count if accepted."""
    if strategy == "greedy":
        for event in reversed(trace.events):
            yield {event.id}, 2
        return

    ids = [event.id for event in trace.events]
    size = len(ids)
    if size <= 1:
        if size:
            yield set(ids), 2
        return

    parts = min(parts, size)
    while True:
        # Try keeping each chunk, then dropping each chunk. With two
        # chunks the second pass would repeat the first in reverse.
        for keep in (True, False):
            if not keep and parts == 2:
                continue
            for i in range(parts):
                start, end = i * size // parts, (i + 1) * size // parts
                if keep:
                    yield set(ids[:start] + ids[end:]), 2
                else:
                    yield set(ids[start:end]), parts - 1
        if parts == size:
            return
        parts = min(size, parts * 2)


def minimize(
    detector: Detector, result: Result, operator: Operator, *,
    max_checks: int = DEFAULT_MAX_CHECKS, strategy: Strategy = "greedy",
) -> Result:
    """Reduce a violation while retaining its contract and ordered verdicts.

    Each attempted deletion costs one check regardless of the number of cases.
    """
    return minimize_with_stats(detector, result, operator, max_checks=max_checks, strategy=strategy)[0]


def minimize_with_stats(
    detector: Detector, result: Result, operator: Operator, *,
    max_checks: int = DEFAULT_MAX_CHECKS, strategy: Strategy = "greedy",
) -> tuple[Result, ReductionStats]:
    """Return the reduced witness and observed work for this search."""
    return _reduce(result, operator, max_checks, strategy,
                   lambda trace, mutation: _evaluate_valid_pair(detector, trace, mutation))


def _reduce(
    result: Result, operator: Operator, max_checks: int, strategy: Strategy,
    assess: Callable[[Trace, Mutation], Result],
) -> tuple[Result, ReductionStats]:
    """Traverse candidate traces using the supplied pair assessment."""
    if type(strategy) is not str or strategy not in ("greedy", "ddmin"):
        raise ValueError("strategy must be greedy or ddmin")
    if type(max_checks) is not int or max_checks < 0:
        raise ValueError("max_checks must be a nonnegative integer")
    name = require_text(getattr(operator, "name", None), "operator name")
    _validate_witness(result, name)
    current = result
    checks = generated = evaluated = accepted = calls = 0
    stop_reason = "budget_exhausted"
    parts = 2
    changed = True
    while changed:
        # Partition construction can allocate O(n) before its first yield.
        # An empty witness is already complete even at the budget boundary.
        if not current.original.events:
            stop_reason = "search_complete"
            break
        if checks >= max_checks:
            break
        changed = False
        seen: set[bytes] = set()
        for roots, next_parts in _deletions(current.original, strategy, parts):
            if checks >= max_checks:
                break
            if (budget := active.get()) is not None:
                budget.charge("deletions")
            candidate = current.original.remove(roots)
            checks += 1
            if strategy == "ddmin":
                # Different roots can remove the same descendants. Charge the
                # attempted deletion, but regenerate each surviving trace once.
                kept = {e.id for e in candidate.events}
                mask = bytes(e.id in kept for e in current.original.events)
                if mask in seen:
                    continue
                seen.add(mask)
            for mutation in generate_cases(operator, candidate):
                generated += 1
                validate_pair(candidate, mutation)
                if (mutation.operator != name
                        or mutation.target != result.mutation.target
                        or mutation.relation != result.mutation.relation
                        or mutation.variant != result.mutation.variant):
                    continue
                checked = assess(candidate, mutation)
                evaluated += 1
                calls += checked.detector_calls
                if (checked.outcome == "violation" and
                    (checked.before, checked.after) == (result.before, result.after)):
                    parts = next_parts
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
