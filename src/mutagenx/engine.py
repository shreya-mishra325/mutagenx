"""Compare detector outputs on original and transformed traces."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable, Literal

from .contracts import evaluate_relation
from .trace import Trace
from .mutations import Mutation, Operator, evidence_error

Detector = Callable[[Trace], bool | None]
Outcome = Literal["pass", "violation", "unresolved"]
EvidenceStatus = Literal["validated", "caller_asserted", "rejected"]


@dataclass(frozen=True, slots=True)
class Result:
    original: Trace
    mutation: Mutation
    before: bool | None
    after: bool | None
    outcome: Outcome
    reason: str = ""
    evidence_status: EvidenceStatus | None = None

    def to_dict(self) -> dict:
        row = {"operator": self.mutation.operator, "target": self.mutation.target,
               "relation": self.mutation.relation, "assumption": self.mutation.assumption,
               "before": self.before, "after": self.after, "outcome": self.outcome,
               "reason": self.reason, "original": self.original.to_dict(),
               "mutant": self.mutation.trace.to_dict()}
        if self.evidence_status is not None:
            row["evidence_status"] = self.evidence_status
        if self.evidence_status == "validated" and self.mutation.evidence is not None:
            row["evidence"] = self.mutation.evidence.to_dict()
        return row


def evaluate(detector: Detector, trace: Trace, mutation: Mutation) -> Result:
    error = evidence_error(trace, mutation)
    if error:
        # Never attach rejected evidence to a different pair in the report.
        return Result(trace, replace(mutation, evidence=None), None, None,
                      "unresolved", error, evidence_status="rejected")

    status: EvidenceStatus | None = None
    if mutation.evidence is not None:
        status = "validated"
    elif mutation.relation not in ("same", "flip"):
        status = "caller_asserted"

    try:
        before = detector(trace)
        after = detector(mutation.trace)
    except Exception as exc:
        return Result(trace, mutation, None, None, "unresolved", f"{type(exc).__name__}: {exc}",
                      evidence_status=status)

    try:
        satisfied = evaluate_relation(mutation.relation, before, after)
    except TypeError as exc:
        return Result(trace, mutation, None, None, "unresolved", f"TypeError: {exc}",
                      evidence_status=status)
    if satisfied is None:
        return Result(trace, mutation, before, after, "unresolved", "detector abstained",
                      evidence_status=status)
    return Result(trace, mutation, before, after, "pass" if satisfied else "violation",
                  evidence_status=status)


def verify(detector: Detector, trace: Trace, operators: list[Operator]) -> list[Result]:
    return [evaluate(detector, trace, m) for op in operators for m in op.generate(trace)]


def summarize(results: list[Result]) -> dict:
    counts = {k: sum(r.outcome == k for r in results) for k in ("pass", "violation", "unresolved")}
    decisive = counts["pass"] + counts["violation"]
    return {"total": len(results), **counts,
            "pass_rate": counts["pass"] / decisive if decisive else None}
