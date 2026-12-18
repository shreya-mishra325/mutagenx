"""Dependency-aware greedy reduction of a metamorphic violation pair."""
from __future__ import annotations

from .engine import Detector, Result, evaluate
from .mutations import Operator, evidence_error


def minimize(detector: Detector, result: Result, operator: Operator, *, max_checks: int = 1000) -> Result:
    """Regenerate the same mutation on each reduced seed, never edit one side alone.

    Retain the original polarity pair and target. This is a bounded greedy reducer,
    not a globally minimal result or a proof of semantic equivalence.
    """
    if result.outcome != "violation" or result.mutation.operator != operator.name:
        raise ValueError("expected a violation and matching operator")
    error = evidence_error(result.original, result.mutation)
    if error:
        raise ValueError(error)
    if max_checks < 0:
        raise ValueError("max_checks must be nonnegative")
    current = result
    checks = 0
    changed = True
    while changed and checks < max_checks:
        changed = False
        for e in reversed(current.original.events):
            if checks >= max_checks:
                break
            candidate = current.original.remove({e.id})
            if len(candidate.events) == len(current.original.events):
                continue
            checks += 1
            for mutation in operator.generate(candidate):
                if (result.mutation.evidence is not None
                        and mutation.operator != result.mutation.operator):
                    continue
                if (mutation.target, mutation.relation) != (result.mutation.target, result.mutation.relation):
                    continue
                checked = evaluate(detector, candidate, mutation)
                if (checked.outcome == "violation" and
                    (checked.before, checked.after) == (result.before, result.after)):
                    current = checked
                    changed = True
                    break
            if changed:
                break
    return current
