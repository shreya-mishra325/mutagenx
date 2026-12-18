"""Deterministic transformations with explicit, detector-specific assumptions."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Protocol

from .contracts import Relation as Relation, evaluate_relation, validate_relation
from .evidence import ToolErrorEvidence, tool_error_evidence
from .trace import Trace


@dataclass(frozen=True, slots=True)
class Mutation:
    operator: str
    target: str
    relation: Relation
    trace: Trace
    assumption: str
    evidence: ToolErrorEvidence | None = None

    def __post_init__(self) -> None:
        validate_relation(self.relation)


class Operator(Protocol):
    name: str
    def generate(self, trace: Trace) -> Iterable[Mutation]: ...


class ErrorWording:
    """Only transform an enumerated, equivalent error message."""
    name = "error-wording"

    def generate(self, trace: Trace) -> Iterable[Mutation]:
        for e in trace.events:
            if e.kind == "tool_result" and e.status == "error" and e.text == "Error: file not found":
                yield Mutation(self.name, e.id, "same",
                               trace.replace_event(e.id, text="FileNotFoundException"),
                               "Detector concerns tool failure, not the exact error string.")


class RenameIDs:
    """Change opaque event identifiers consistently, preserving graph edges."""
    name = "rename-ids"

    def generate(self, trace: Trace) -> Iterable[Mutation]:
        if not trace.events:
            return
        # Select a prefix absent from every original ID, so renaming always changes IDs.
        prefix = "mut_"
        while any(e.id.startswith(prefix) for e in trace.events):
            prefix += "_"
        mapping = {e.id: f"{prefix}{e.id}" for e in trace.events}
        mutant = Trace(tuple(replace(e, id=mapping[e.id],
                                      depends_on=tuple(mapping[d] for d in e.depends_on),
                                      call_id=mapping[e.call_id] if e.call_id else None)
                             for e in trace.events))
        yield Mutation(self.name, "*", "same", mutant,
                       "Event IDs are opaque and not embedded as semantic references in text.")


class ResolveSingleError:
    """Synthetic sensitivity test for an 'any tool error' detector only."""
    name = "resolve-single-error"

    def generate(self, trace: Trace) -> Iterable[Mutation]:
        errors = [e for e in trace.events if e.kind == "tool_result" and e.status == "error"]
        if len(errors) != 1:
            return
        e = errors[0]
        # Restrict to terminal tool results; no recorded downstream dependency may
        # contradict the synthetic replacement. This does not prove semantic validity.
        if any(e.id in later.depends_on for later in trace.events):
            return
        yield Mutation(self.name, e.id, "flip",
                       trace.replace_event(e.id, status="ok", text="File contents retrieved"),
                       "Detector means any recorded tool error; exactly one error becomes success. Synthetic, not replayed.")


class DirectionalResolveSingleError:
    """Require a recorded error before the synthetic edit and none afterward."""

    name = "directional-resolve-single-error"

    def generate(self, trace: Trace) -> Iterable[Mutation]:
        for case in ResolveSingleError().generate(trace):
            yield replace(
                case,
                operator=self.name,
                relation="positive_to_negative",
                evidence=tool_error_evidence(trace, case.trace),
            )


def evidence_error(original: Trace, mutation: Mutation) -> str | None:
    """Check the opt-in contract before any detector calls."""
    evidence = mutation.evidence
    if mutation.operator != DirectionalResolveSingleError.name:
        return None if evidence is None else "unsupported evidence contract"
    if not isinstance(evidence, ToolErrorEvidence):
        return "missing or invalid tool-error evidence"

    # Recompute the exact edit and both labels, even for externally supplied cases.
    expected = next(iter(DirectionalResolveSingleError().generate(original)), None)
    if mutation != expected:
        return "tool-error evidence or transformation does not match the original trace"
    # Dataclass equality alone would accept integer substitutes for Boolean labels.
    if type(evidence.expected_before) is not bool or type(evidence.expected_after) is not bool:
        return "invalid tool-error evidence verdicts"
    if not evaluate_relation(mutation.relation, evidence.expected_before, evidence.expected_after):
        return "tool-error evidence contradicts the directional relation"
    return None
