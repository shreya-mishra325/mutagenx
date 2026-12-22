"""Dependency-aware greedy reduction of a metamorphic violation pair."""
from __future__ import annotations

from .contracts import evaluate_relation
from .engine import Detector, DetectorExecution, Result, _evaluate_valid_pair, _evidence_status
from .mutations import Operator, evidence_error, generate_cases, require_text, validate_pair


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


def minimize(detector: Detector, result: Result, operator: Operator, *, max_checks: int = 1000) -> Result:
    """Greedily reduce a violation while retaining its contract and ordered verdicts.

    Each attempted deletion costs one check regardless of the number of cases.
    """
    name = require_text(getattr(operator, "name", None), "operator name")
    _validate_witness(result, name)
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
            for mutation in generate_cases(operator, candidate):
                validate_pair(candidate, mutation)
                if (mutation.operator != name
                        or mutation.target != result.mutation.target
                        or mutation.relation != result.mutation.relation):
                    continue
                checked = _evaluate_valid_pair(detector, candidate, mutation)
                if (checked.outcome == "violation" and
                    (checked.before, checked.after) == (result.before, result.after)):
                    current = checked
                    changed = True
                    break
            if changed:
                break
    return current
