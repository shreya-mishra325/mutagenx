"""Deterministic transformations with explicit, detector-specific assumptions."""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Iterable, Iterator, Literal, Protocol

from .contracts import Relation as Relation, evaluate_relation, validate_relation
from .evidence import ToolErrorEvidence, has_recorded_tool_error, tool_error_evidence
from .trace import Event, Trace
from .limits import active

NonApplicabilityReason = Literal[
    "empty_trace",
    "no_tool_errors",
    "no_matching_error_wording",
    "multiple_tool_errors",
    "error_has_dependents",
    "no_mutations",
]


class MutationContractError(ValueError):
    """An operator request or mutation violates the structural contract."""


def require_text(value: object, field: str) -> str:
    """Keep opaque identifiers and assumptions verbatim after validation."""
    if type(value) is not str or not value.strip():
        raise MutationContractError(f"{field}: expected a nonblank string")
    return value


def require_trace(value: object, field: str) -> None:
    """Accept only the immutable trace value type."""
    if type(value) is not Trace:
        raise MutationContractError(f"{field}: expected a Trace")


@dataclass(frozen=True, slots=True)
class Mutation:
    operator: str
    target: str
    relation: Relation
    trace: Trace
    assumption: str
    evidence: ToolErrorEvidence | None = None
    variant: str | None = None

    def __post_init__(self) -> None:
        validate_mutation(self)


def validate_mutation(mutation: Mutation) -> None:
    """Check retained fields independently of the seed and directional evidence."""
    if type(mutation) is not Mutation:
        raise MutationContractError("expected a Mutation")
    require_text(mutation.operator, "operator")
    require_text(mutation.target, "target")
    require_text(mutation.assumption, "assumption")
    require_trace(mutation.trace, "mutant trace")
    variant = mutation.variant
    if variant is not None and (
        type(variant) is not str or len(variant) > 128
        or not re.fullmatch(r"[A-Za-z0-9]+(?:[._:-][A-Za-z0-9]+)*", variant)
    ):
        raise MutationContractError("invalid mutation variant")
    if type(mutation.relation) is not str:
        raise MutationContractError("unsupported relation: expected a string")
    try:
        validate_relation(mutation.relation)
    except ValueError as exc:
        raise MutationContractError(str(exc)) from exc


def validate_pair(original: Trace, mutation: Mutation) -> None:
    """Validate both trace values and require an actual edit."""
    require_trace(original, "original trace")
    validate_mutation(mutation)
    if original == mutation.trace:
        raise MutationContractError("mutant trace must differ from the original")


class Operator(Protocol):
    name: str
    def generate(self, trace: Trace) -> Iterable[Mutation]: ...


def generate_cases(operator: Operator, trace: Trace) -> Iterator[Mutation]:
    """Return a single iterator after checking the generation contract."""
    return request_cases(operator, trace)[0]


def request_cases(operator: Operator, trace: Trace) -> tuple[Iterator[Mutation], str | None]:
    """Check an optional reason against the actual generator before any detector call."""
    reason = None
    hook = getattr(operator, "non_applicability_reason", None)
    if hook is not None:
        if not callable(hook):
            raise MutationContractError("non_applicability_reason must be callable")
        reason = hook(trace)
        if reason is not None and (
            type(reason) is not str or len(reason) > 64
            or not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", reason)
        ):
            raise MutationContractError("invalid non-applicability reason")
    generate = getattr(operator, "generate", None)
    if not callable(generate):
        raise MutationContractError("operator must define a callable generate method")
    generated = generate(trace)
    try:
        cases = iter(generated)
    except TypeError as exc:
        raise MutationContractError("generate must return an iterable of mutations") from exc
    if reason is not None:
        try:
            next(cases)
        except StopIteration:
            return iter(()), reason
        raise MutationContractError("non-applicability reason contradicts generated mutation")
    return cases, None


def _reserve_case() -> None:
    if (budget := active.get()) is not None:
        budget.charge("cases")


class ErrorWording:
    """Only transform an enumerated, equivalent error message."""
    name = "error-wording"
    variant = "file-not-found-exception.v1"

    def generate(self, trace: Trace) -> Iterable[Mutation]:
        for e in trace.events:
            if e.kind == "tool_result" and e.status == "error" and e.text == "Error: file not found":
                _reserve_case()
                yield Mutation(self.name, e.id, "same",
                               trace.replace_event(e.id, text="FileNotFoundException"),
                               "Detector concerns tool failure, not the exact error string.",
                               variant=self.variant)


class RenameIDs:
    """Change opaque event identifiers consistently, preserving graph edges."""
    name = "rename-ids"
    variant = "fresh-prefix.v1"

    def generate(self, trace: Trace) -> Iterable[Mutation]:
        if not trace.events:
            return
        _reserve_case()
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
                       "Event IDs are opaque and not embedded as semantic references in text.",
                       variant=self.variant)


def _resolution_target(trace: Trace) -> Event | NonApplicabilityReason:
    errors = (e for e in trace.events if e.kind == "tool_result" and e.status == "error")
    error = next(errors, None)
    if error is None:
        return "no_tool_errors"
    if next(errors, None) is not None:
        return "multiple_tool_errors"
    if any(error.id in event.depends_on for event in trace.events):
        return "error_has_dependents"
    return error


class ResolveSingleError:
    """Synthetic sensitivity test for an 'any tool error' detector only."""
    name = "resolve-single-error"
    variant = "any-error.file-retrieved.v1"

    def generate(self, trace: Trace) -> Iterable[Mutation]:
        e = _resolution_target(trace)
        if isinstance(e, str):
            return
        _reserve_case()
        yield Mutation(self.name, e.id, "flip",
                       trace.replace_event(e.id, status="ok", text="File contents retrieved"),
                       "Detector means any recorded tool error; exactly one error becomes success. Synthetic, not replayed.",
                       variant=self.variant)


class DirectionalResolveSingleError:
    """Require a recorded error before the synthetic edit and none afterward."""

    name = "directional-resolve-single-error"
    variant = ResolveSingleError.variant

    def generate(self, trace: Trace) -> Iterable[Mutation]:
        for case in ResolveSingleError().generate(trace):
            yield replace(
                case,
                operator=self.name,
                relation="positive_to_negative",
                variant=self.variant,
                evidence=tool_error_evidence(trace, case.trace),
            )


def non_applicability_reason(operator: Operator, trace: Trace) -> NonApplicabilityReason:
    """Explain an exhausted, empty generation without invoking the operator again."""
    # A custom operator can share a built-in name or override its generation rules.
    if type(operator) not in (
        ErrorWording, RenameIDs, ResolveSingleError, DirectionalResolveSingleError
    ):
        return "no_mutations"
    if not trace.events:
        return "empty_trace"
    if type(operator) is ErrorWording:
        return "no_matching_error_wording" if has_recorded_tool_error(trace) else "no_tool_errors"
    if type(operator) in (ResolveSingleError, DirectionalResolveSingleError):
        target = _resolution_target(trace)
        if isinstance(target, str):
            return target
    return "no_mutations"


def evidence_error(original: Trace, mutation: Mutation) -> str | None:
    """Check the opt-in contract before any detector calls."""
    evidence = mutation.evidence
    if mutation.operator != DirectionalResolveSingleError.name:
        return None if evidence is None else "unsupported evidence contract"
    if not isinstance(evidence, ToolErrorEvidence):
        return "missing or invalid tool-error evidence"

    # Reconstruct the exact edit and labels without charging a second case.
    token = active.set(None)
    try:
        expected = next(iter(DirectionalResolveSingleError().generate(original)), None)
    finally:
        active.reset(token)
    if mutation != expected:
        return "tool-error evidence or transformation does not match the original trace"
    # Dataclass equality alone would accept integer substitutes for Boolean labels.
    if type(evidence.expected_before) is not bool or type(evidence.expected_after) is not bool:
        return "invalid tool-error evidence verdicts"
    if not evaluate_relation(mutation.relation, evidence.expected_before, evidence.expected_after):
        return "tool-error evidence contradicts the directional relation"
    return None
