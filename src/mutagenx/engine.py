"""Compare detector outputs on original and transformed traces."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Callable, Iterator, Literal

from .limits import active
from .contracts import evaluate_relation
from .trace import Trace
from .mutations import (
    Mutation, MutationContractError, Operator, evidence_error, request_cases,
    non_applicability_reason, require_text, require_trace, validate_pair,
)

Detector = Callable[[Trace], bool | None]
Outcome = Literal["pass", "violation", "unresolved"]
EvidenceStatus = Literal["validated", "caller_asserted", "rejected"]


@dataclass(frozen=True, slots=True)
class DetectorExecution:
    """Outcome of one detector call or the reason it was prevented."""

    status: Literal["verdict", "abstained", "invalid_return", "exception", "prevented"]
    verdict: bool | None = None
    type_name: str | None = None
    prevented_by: Literal["evidence_rejected", "original_exception"] | None = None


def _execute(detector: Detector, trace: Trace) -> DetectorExecution:
    budget = active.get()
    if budget is None:
        return _invoke(detector, trace)
    budget.charge("calls")
    token = active.set(None)
    try:
        execution = _invoke(detector, trace)
    finally:
        active.reset(token)
    if budget.observations is not None:
        detail = execution.verdict if execution.status == "verdict" else execution.type_name
        budget.observations.append((execution.status, detail))
    return execution


def _invoke(detector: Detector, trace: Trace) -> DetectorExecution:
    try:
        value = detector(trace)
    except Exception as exc:
        return DetectorExecution("exception", type_name=type(exc).__name__)
    if value is None:
        return DetectorExecution("abstained")
    if type(value) is not bool:
        return DetectorExecution("invalid_return", type_name=type(value).__name__)
    return DetectorExecution("verdict", verdict=value)


@dataclass(frozen=True, slots=True)
class Result:
    original: Trace
    mutation: Mutation
    before: bool | None
    after: bool | None
    outcome: Outcome
    reason: str = ""
    evidence_status: EvidenceStatus | None = None
    original_execution: DetectorExecution | None = None
    mutant_execution: DetectorExecution | None = None

    @property
    def detector_calls(self) -> int:
        """Count actual invocations, including calls that raised or abstained."""
        if self.original_execution is None or self.mutant_execution is None:
            raise ValueError("call counts require both execution records")
        return sum(execution.status != "prevented"
                   for execution in (self.original_execution, self.mutant_execution))

    def to_dict(self, *, diagnostics: bool = False, include_variant: bool = False) -> dict:
        """Serialize the verification result, optionally including each execution."""
        row = {"operator": self.mutation.operator, "target": self.mutation.target,
               "relation": self.mutation.relation, "assumption": self.mutation.assumption,
               "before": self.before, "after": self.after, "outcome": self.outcome,
               "reason": self.reason, "original": self.original.to_dict(),
               "mutant": self.mutation.trace.to_dict()}
        if include_variant:
            row["variant"] = self.mutation.variant
        if self.evidence_status is not None:
            row["evidence_status"] = self.evidence_status
        if self.evidence_status == "validated" and self.mutation.evidence is not None:
            row["evidence"] = self.mutation.evidence.to_dict()
        if diagnostics:
            row["diagnostics"] = {
                "original": asdict(self.original_execution) if self.original_execution else None,
                "mutant": asdict(self.mutant_execution) if self.mutant_execution else None,
            }
        return row


def evaluate(detector: Detector, trace: Trace, mutation: Mutation) -> Result:
    """Validate a pair and evaluate its contract without producer context."""
    validate_pair(trace, mutation)
    return _evaluate_valid_pair(detector, trace, mutation)


def _evidence_status(mutation: Mutation) -> EvidenceStatus | None:
    """Classify provenance after the evidence check has succeeded."""
    if mutation.evidence is not None:
        return "validated"
    if mutation.relation not in ("same", "flip"):
        return "caller_asserted"
    return None


def _evaluate_valid_pair(detector: Detector, trace: Trace, mutation: Mutation) -> Result:
    """Check evidence and run the detector after structural validation."""
    error = evidence_error(trace, mutation)
    if error:
        # Never attach rejected evidence to a different pair in the report.
        prevented = DetectorExecution("prevented", prevented_by="evidence_rejected")
        return Result(trace, replace(mutation, evidence=None), None, None,
                      "unresolved", error, evidence_status="rejected",
                      original_execution=prevented, mutant_execution=prevented)

    original = _execute(detector, trace)
    if original.status == "exception":
        mutant = DetectorExecution("prevented", prevented_by="original_exception")
    else:
        mutant = _execute(detector, mutation.trace)

    return _observed_result(trace, mutation, original, mutant)


def _observed_result(
    trace: Trace, mutation: Mutation, original: DetectorExecution, mutant: DetectorExecution,
) -> Result:
    """Derive the public verdicts and outcome from a pair of execution records."""
    status = _evidence_status(mutation)
    before, after = original.verdict, mutant.verdict
    statuses = (original.status, mutant.status)
    outcome: Outcome = "unresolved"
    reason = ""
    # Legacy reports clear both verdicts on faults, even if one call succeeded.
    if "exception" in statuses:
        before = after = None
        reason = "detector raised an exception"
    elif "invalid_return" in statuses:
        before = after = None
        reason = "TypeError: detector must return bool or None"
    else:
        satisfied = evaluate_relation(mutation.relation, before, after)
        if satisfied is None:
            reason = "detector abstained"
        else:
            outcome = "pass" if satisfied else "violation"
    return Result(trace, mutation, before, after, outcome, reason, evidence_status=status,
                  original_execution=original, mutant_execution=mutant)


_Batch = tuple[Operator, str, list[Result], str | None]


def _batches(
    detector: Detector, trace: Trace, operators: list[Operator]
) -> Iterator[_Batch]:
    require_trace(trace, "original trace")
    for operator in operators:
        name = require_text(getattr(operator, "name", None), "operator name")
        batch = []
        cases, reason = request_cases(operator, trace)
        for mutation in cases:
            if type(mutation) is not Mutation:
                raise MutationContractError("operator must yield Mutation instances")
            if mutation.operator != name:
                raise MutationContractError("mutation operator does not match its producer")
            batch.append(evaluate(detector, trace, mutation))
        yield operator, name, batch, reason


def verify(detector: Detector, trace: Trace, operators: list[Operator]) -> list[Result]:
    """Evaluate each valid case in request order, then generation order."""
    return [result for _, _, batch, _ in _batches(detector, trace, operators) for result in batch]


def summarize(results: list[Result]) -> dict:
    counts = {k: sum(r.outcome == k for r in results) for k in ("pass", "violation", "unresolved")}
    decisive = counts["pass"] + counts["violation"]
    return {"total": len(results), **counts,
            "pass_rate": counts["pass"] / decisive if decisive else None}


def verify_with_coverage(
    detector: Detector, trace: Trace, operators: list[Operator]
) -> tuple[list[Result], dict]:
    """Return ordered results and JSON-ready coverage for each operator request."""
    return _collect_coverage(trace, _batches(detector, trace, operators))


def _collect_coverage(
    trace: Trace, batches: Iterator[_Batch],
) -> tuple[list[Result], dict]:
    results: list[Result] = []
    rows = []
    applicable = decisive = 0
    for operator, name, batch, reason in batches:
        results.extend(batch)
        counts = summarize(batch)
        applicable += bool(batch)
        decisive += counts["pass"] + counts["violation"]
        rows.append({
            "operator": name,
            "applicable": bool(batch),
            "generated_mutations": len(batch),
            "pass": counts["pass"],
            "violation": counts["violation"],
            "unresolved": counts["unresolved"],
            "reason": None if batch else reason or non_applicability_reason(operator, trace),
        })

    requested = len(rows)
    generated = len(results)
    return results, {
        "requested_operators": requested,
        "applicable_operators": applicable,
        "non_applicable_operators": requested - applicable,
        "generated_mutations": generated,
        "decisive_evaluation_rate": decisive / generated if generated else None,
        "operator_applicability_rate": applicable / requested if requested else None,
        "operators": rows,
    }
