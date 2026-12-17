"""Compare detector outputs on original and transformed traces."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal
from .trace import Trace
from .mutations import Mutation, Operator

Detector = Callable[[Trace], bool | None]
Outcome = Literal["pass", "violation", "unresolved"]


@dataclass(frozen=True, slots=True)
class Result:
    original: Trace
    mutation: Mutation
    before: bool | None
    after: bool | None
    outcome: Outcome
    reason: str = ""

    def to_dict(self) -> dict:
        return {"operator": self.mutation.operator, "target": self.mutation.target,
                "relation": self.mutation.relation, "assumption": self.mutation.assumption,
                "before": self.before, "after": self.after, "outcome": self.outcome,
                "reason": self.reason, "original": self.original.to_dict(),
                "mutant": self.mutation.trace.to_dict()}


def evaluate(detector: Detector, trace: Trace, mutation: Mutation) -> Result:
    before = after = None
    try:
        before = detector(trace)
        after = detector(mutation.trace)
        if (before is not None and type(before) is not bool) or (after is not None and type(after) is not bool):
            raise TypeError("detector must return bool or None")
    except Exception as exc:
        return Result(trace, mutation, None, None, "unresolved", f"{type(exc).__name__}: {exc}")
    if before is None or after is None:
        return Result(trace, mutation, before, after, "unresolved", "detector abstained")
    expected = before if mutation.relation == "same" else not before
    return Result(trace, mutation, before, after, "pass" if expected == after else "violation")


def verify(detector: Detector, trace: Trace, operators: list[Operator]) -> list[Result]:
    return [evaluate(detector, trace, m) for op in operators for m in op.generate(trace)]


def summarize(results: list[Result]) -> dict:
    counts = {k: sum(r.outcome == k for r in results) for k in ("pass", "violation", "unresolved")}
    decisive = counts["pass"] + counts["violation"]
    return {"total": len(results), **counts,
            "pass_rate": counts["pass"] / decisive if decisive else None}
