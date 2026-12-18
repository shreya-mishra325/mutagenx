"""Reference evidence for the presence of a recorded tool error."""

from dataclasses import dataclass

from .trace import Trace


@dataclass(frozen=True, slots=True)
class ToolErrorEvidence:
    """Expected labels bound to one ordered pair of immutable traces."""

    original: Trace
    mutant: Trace
    expected_before: bool
    expected_after: bool
    predicate: str = "any_recorded_tool_error"
    source: str = "trace-v1:tool_result.status"
    assumptions: str = "Recorded statuses are authoritative for this predicate only."

    def to_dict(self) -> dict:
        """Serialize metadata alongside the report row's original and mutant."""
        return {
            "predicate": self.predicate,
            "source": self.source,
            "assumptions": self.assumptions,
            "expected_before": self.expected_before,
            "expected_after": self.expected_after,
        }


def has_recorded_tool_error(trace: Trace) -> bool:
    """Read only explicit tool results, regardless of text or episode outcome."""
    return any(e.kind == "tool_result" and e.status == "error" for e in trace.events)


def tool_error_evidence(original: Trace, mutant: Trace) -> ToolErrorEvidence:
    return ToolErrorEvidence(
        original, mutant, has_recorded_tool_error(original), has_recorded_tool_error(mutant)
    )
