"""Discriminate each reduction guard from the other witness conditions."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from mutagenx import (
    DetectorExecution, DirectionalResolveSingleError, ErrorWording, Event, Mutation,
    MutationContractError, Result, Trace, minimize, verify,
)
from mutagenx.engine import evaluate

SEED = Trace((Event("a", "message"), Event("b", "message")))
SMALL = Trace(SEED.events[:1])


def edit(trace):
    return Mutation("op", "a", "same", trace.replace_event("a", text="X"), "Opaque text.")


def detects_x(trace):
    return trace.events[0].text == "X"


def unexpected_call(trace):
    pytest.fail("unexpected detector or generator invocation")


@pytest.mark.parametrize("field, value", [
    ("operator", "other"), ("target", "other"), ("relation", "always_positive"),
], ids=["operator", "target", "relation"])
@pytest.mark.parametrize("strategy", ["greedy", "ddmin"])
def test_single_field_drift(field, value, strategy):
    def generate(trace):
        case = edit(trace)
        yield case if len(trace.events) == 2 else replace(case, **{field: value})

    operator = SimpleNamespace(name="op", generate=generate)
    initial, = verify(detects_x, SEED, [operator])
    changed, = generate(SMALL)
    # Even always_positive fails on this same ordered pair.
    control = evaluate(detects_x, SMALL, changed)
    assert control.outcome == initial.outcome == "violation"
    assert (control.before, control.after) == (initial.before, initial.after) == (False, True)

    calls = []

    def detector(trace):
        calls.append(trace)
        return detects_x(trace)

    reduced = minimize(detector, initial, operator, max_checks=1, strategy=strategy)
    assert calls == []
    assert reduced is initial


def test_wording_keeps_second_target():
    seed = Trace((
        Event("c1", "tool_call"),
        Event("r1", "tool_result", "Error: file not found", ("c1",), "c1", "error"),
        Event("c2", "tool_call"),
        Event("r2", "tool_result", "Error: file not found", ("c2",), "c2", "error"),
    ))
    snapshot = seed.to_dict()
    calls = []

    def detector(trace):
        calls.append(trace)
        return any(e.text == "FileNotFoundException" for e in trace.events)

    op = ErrorWording()
    first, second = verify(detector, seed, [op])
    assert [(r.before, r.after) for r in (first, second)] == [(False, True)] * 2
    calls.clear()
    reduced = minimize(detector, second, op)
    assert reduced.mutation.target == "r2"
    assert reduced.original == Trace(seed.events[2:])
    assert len(calls) == 4
    assert all(any(e.id == "r2" for e in t.events) for t in calls)
    assert seed.to_dict() == snapshot


def test_reversed_pair_is_still_a_violation():
    calls = []

    def detector(trace):
        calls.append(trace)
        return detects_x(trace) != (len(trace.events) == 1)

    initial = evaluate(detector, SEED, edit(SEED))
    control = evaluate(detector, SMALL, edit(SMALL))
    assert initial.outcome == control.outcome == "violation"
    assert (initial.before, initial.after) == (False, True)
    assert (control.before, control.after) == (True, False)
    calls.clear()
    operator = SimpleNamespace(name="op", generate=lambda t: [edit(t)])
    assert minimize(detector, initial, operator, max_checks=1) is initial
    assert calls == [SMALL, edit(SMALL).trace]


def test_one_deletion_can_consider_multiple_cases():
    initial = evaluate(detects_x, SEED, edit(SEED))
    snapshot = initial.to_dict(diagnostics=True)
    calls = []
    attempts = []

    class ChangingName:
        name = "op"

        def generate(self, trace):
            attempts.append(trace)
            self.name = "other"
            case = edit(trace)
            yield replace(case, operator=self.name)
            yield replace(case, target="other")
            yield replace(case, relation="always_positive")
            yield replace(case, trace=trace.replace_event("a", text="Y"))
            yield case
            pytest.fail("generator resumed after acceptance")

    def detector(trace):
        calls.append(trace)
        return detects_x(trace)

    op = ChangingName()
    assert minimize(detector, initial, op, max_checks=0) is initial
    assert attempts == calls == []
    reduced = minimize(detector, initial, op, max_checks=1)
    assert attempts == [SMALL]
    assert calls == [SMALL, SMALL.replace_event("a", text="Y"), SMALL, edit(SMALL).trace]
    assert reduced.mutation == edit(SMALL)
    assert initial.to_dict(diagnostics=True) == snapshot


def test_exhausted_budget_after_unmatched_deletion():
    initial = evaluate(detects_x, SEED, edit(SEED))
    attempts = []

    def generate(trace):
        attempts.append(trace)
        yield replace(edit(trace), target="other")

    op = SimpleNamespace(name="op", generate=generate)
    assert minimize(unexpected_call, initial, op, max_checks=1) is initial
    assert attempts == [SMALL]


@pytest.mark.parametrize("generate", [
    None, lambda _: None, lambda _: [object()],
    lambda t: [replace(edit(t), target="other", trace=Trace(t.events))],
])
def test_malformed_generation_is_not_a_mismatch(generate):
    initial = evaluate(detects_x, SEED, edit(SEED))
    op = SimpleNamespace(name="op", generate=generate)
    with pytest.raises(MutationContractError):
        minimize(unexpected_call, initial, op, max_checks=1)


@pytest.mark.parametrize("changes", [
    {"outcome": "pass"}, {"before": 0}, {"after": 1}, {"after": None},
    {"after": False, "mutant_execution": None},
    {"original_execution": DetectorExecution("verdict", True)},
    {"mutant_execution": DetectorExecution("abstained")},
    {"evidence_status": "validated"},
])
def test_inconsistent_initial_violation(changes):
    initial = evaluate(detects_x, SEED, edit(SEED))
    op = SimpleNamespace(name="op", generate=unexpected_call)
    with pytest.raises(ValueError):
        minimize(unexpected_call, replace(initial, **changes), op, max_checks=0)


@pytest.mark.parametrize("relation, passing, violating", [
    ("same", (True, True), (True, False)),
    ("flip", (False, True), (False, False)),
    ("positive_to_negative", (True, False), (False, True)),
    ("negative_to_positive", (False, True), (True, False)),
    ("always_positive", (True, True), (False, True)),
    ("always_negative", (False, False), (False, True)),
])
def test_legacy_result_is_checked_without_replay(relation, passing, violating):
    case = replace(edit(SEED), relation=relation)
    op = SimpleNamespace(name="op", generate=unexpected_call)
    valid = Result(SEED, case, *violating, "violation")
    assert minimize(unexpected_call, valid, op, max_checks=0) is valid
    forged = Result(SEED, case, *passing, "violation")
    with pytest.raises(ValueError):
        minimize(unexpected_call, forged, op, max_checks=0)


@pytest.mark.parametrize("changes", [
    {"original": None}, {"mutation": None}, {"mutation": replace(edit(SEED), trace=SEED)},
])
def test_malformed_initial_pair(changes):
    initial = evaluate(detects_x, SEED, edit(SEED))
    op = SimpleNamespace(name="op", generate=unexpected_call)
    with pytest.raises(MutationContractError):
        minimize(unexpected_call, replace(initial, **changes), op, max_checks=0)


def test_request_identity_checked_even_with_zero_budget():
    initial = evaluate(detects_x, SEED, edit(SEED))
    for name in (None, " ", "different"):
        op = SimpleNamespace(name=name, generate=unexpected_call)
        with pytest.raises(ValueError):
            minimize(unexpected_call, initial, op, max_checks=0)


def test_fresh_evidence_after_mismatched_and_stale_cases():
    seed = Trace((Event("c", "tool_call"),
                  Event("r", "tool_result", "error", ("c",), "c", "error"),
                  Event("note", "message")))
    calls = []

    def detector(trace):
        calls.append(trace)
        return any(e.status == "ok" for e in trace.events)

    op = DirectionalResolveSingleError()
    initial, = verify(detector, seed, [op])
    calls.clear()

    def generate(trace):
        case, = op.generate(trace)
        yield replace(case, operator="other", evidence=None)
        yield replace(case, evidence=initial.mutation.evidence)
        yield case

    custom = SimpleNamespace(name=op.name, generate=generate)
    reduced = minimize(detector, initial, custom, max_checks=1)
    assert reduced.original == Trace(seed.events[:2])
    assert calls == [reduced.original, reduced.mutation.trace]
    assert reduced.outcome == "violation"
    assert (reduced.before, reduced.after) == (False, True)
    assert reduced.evidence_status == "validated"
    evidence = reduced.mutation.evidence
    assert evidence is not initial.mutation.evidence
    assert (evidence.original, evidence.mutant) == (reduced.original, reduced.mutation.trace)
