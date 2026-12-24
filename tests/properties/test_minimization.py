"""Enumerate valid subsets before comparing the greedy path and witness cost."""
from dataclasses import replace

from hypothesis import event, given, strategies as st

from mutagenx import (
    DirectionalResolveSingleError, ErrorWording, Event, RenameIDs, ResolveSingleError, Trace,
    minimize, minimize_with_stats, verify,
)
from .reference import check_evidence, check_structure, outcome, renamed, subsets, survivors
from .strategies import bounded, error_traces

OPERATORS = {
    "rename-ids": (RenameIDs, "same"),
    "error-wording": (ErrorWording, "same"),
    "resolve-single-error": (ResolveSingleError, "flip"),
    "directional-resolve-single-error": (DirectionalResolveSingleError, "positive_to_negative"),
}


def edited(events, name):
    if name == "rename-ids":
        return renamed(events)
    changes = ({"text": "FileNotFoundException"} if name == "error-wording"
               else {"text": "File contents retrieved", "status": "ok"})
    return tuple(replace(e, **changes) if e.id == "result" else e for e in events)


def witnesses(events, name, detector, pair):
    """The input family contains one designated error sink and its required call."""
    for subset in subsets(events):
        ids = {e.id for e in subset}
        if not ids or (name != "rename-ids" and "result" not in ids):
            continue
        if any(p not in ids for e in subset for p in e.depends_on):
            continue
        if (detector(Trace(subset)), detector(Trace(edited(subset, name)))) == pair:
            yield subset


def reference_search(events, valid, budget):
    attempts = []
    while True:
        for e in reversed(events):
            if len(attempts) == budget:
                return events, attempts
            candidate = survivors(events, [e.id])
            attempts.append(candidate)
            if candidate in valid:
                events = candidate
                break
        else:
            return events, attempts


def compare(trace, name, inverted_sizes, budget):
    operator, relation = OPERATORS[name]
    op = operator()
    attempts = []

    original_ids = {e.id for e in trace.events}
    target = "*" if name == "rename-ids" else "result"

    def detector(t):
        invert = len(t.events) in inverted_sizes
        if name == "resolve-single-error":
            return invert
        if name == "rename-ids":
            return (t.events[0].id in original_ids) != invert
        return any(e.text == "Error: file not found" for e in t.events) != invert

    initial, = verify(detector, trace, [op])
    assert initial.outcome == "violation"
    pair = (detector(trace), detector(Trace(edited(trace.events, name))))
    assert outcome(relation, *pair) == "violation"
    assert (initial.before, initial.after) == pair
    valid = set(witnesses(trace.events, name, detector, pair))
    expected, path = reference_search(trace.events, valid, budget)

    class Observed:
        name = op.name

        def generate(self, candidate):
            attempts.append(candidate.events)
            return op.generate(candidate)

    reduced = minimize(detector, initial, Observed(), max_checks=budget)
    assert attempts == path
    assert len(attempts) <= budget
    assert reduced.original.events == expected
    assert reduced.original.events in valid
    assert len(reduced.original.events) <= len(trace.events)
    mutation = reduced.mutation
    assert (mutation.operator, mutation.target, mutation.relation) == (name, target, relation)
    assert mutation.trace.events == edited(expected, name)
    check_structure(expected)
    check_structure(mutation.trace.events)
    assert reduced.outcome == "violation"
    assert (reduced.before, reduced.after) == pair
    assert (detector(reduced.original), detector(mutation.trace)) == pair
    if relation == "positive_to_negative":
        assert reduced.evidence_status == "validated"
        check_evidence(mutation.evidence, reduced.original, mutation.trace)
        if reduced.original != trace:
            assert mutation.evidence is not initial.mutation.evidence
    return len(expected), min(map(len, valid))


@bounded
@given(error_traces(), st.sampled_from(tuple(OPERATORS)),
       st.sets(st.integers(2, 7)), st.integers(0, 10))
def test_greedy_witness_and_budget(trace, name, inverted_sizes, budget):
    n = len(trace.events)
    if name == "directional-resolve-single-error":
        inverted_sizes = inverted_sizes | {n}
    event(name)
    compare(trace, name, inverted_sizes, budget)
    size, optimum = compare(trace, name, inverted_sizes, n * (n + 1) // 2)
    event(f"completed size gap {size - optimum}")


def test_greedy_gap_when_single_deletion_reverses_polarity():
    trace = Trace((Event("a", "message"), Event("b", "message"), Event("call", "tool_call"),
                   Event("result", "tool_result", "Error: file not found",
                         ("call",), "call", "error")))
    # Either context deletion reverses the violation. Deleting both restores it.
    assert compare(trace, "error-wording", {3}, 10) == (4, 2)


@bounded
@given(error_traces(), st.sampled_from(tuple(OPERATORS)),
       st.sets(st.integers(2, 7)), st.integers(0, 10))
def test_ddmin_exhaustive_witness_set(trace, name, inverted_sizes, budget):
    op = OPERATORS[name][0]()
    original_ids = {e.id for e in trace.events}
    calls = []

    def detector(t):
        calls.append(t.events)
        invert = len(t.events) in inverted_sizes
        if name == "resolve-single-error":
            return invert
        if name == "rename-ids":
            return (t.events[0].id in original_ids) != invert
        if name == "directional-resolve-single-error":
            invert = invert or len(t.events) == len(trace.events)
        return any(e.text == "Error: file not found" for e in t.events) != invert

    initial, = verify(detector, trace, [op])
    pair = (initial.before, initial.after)
    valid = set(witnesses(trace.events, name, detector, pair))
    for limit in (budget, 1000):
        calls.clear()
        result, work = minimize_with_stats(detector, initial, op, strategy="ddmin", max_checks=limit)
        events = result.original.events
        assert work.detector_calls == len(calls)
        assert work.attempted_deletions <= limit
        assert events in valid
        assert result.mutation.trace.events == edited(events, name)
        assert result.outcome == "violation" and (result.before, result.after) == pair
        assert (result.mutation.operator, result.mutation.target, result.mutation.relation) == (
            name, initial.mutation.target, initial.mutation.relation)
        if name == "directional-resolve-single-error":
            check_evidence(result.mutation.evidence, result.original, result.mutation.trace)
        if work.stop_reason == "search_complete":
            assert all(survivors(events, [e.id]) not in valid for e in events)
        else:
            assert work.attempted_deletions == limit < 1000
        log = calls.copy()
        calls.clear()
        assert minimize(detector, initial, op, strategy="ddmin", max_checks=limit) == result
        assert calls == log


def test_ddmin_removes_joint_context_with_same_budget():
    trace = Trace((Event("a", "message"), Event("b", "message"), Event("call", "tool_call"),
                   Event("result", "tool_result", "Error: file not found",
                         ("call",), "call", "error")))
    op = ErrorWording()

    def detector(t):
        return any(e.text == "Error: file not found" for e in t.events) != (len(t.events) == 3)

    initial, = verify(detector, trace, [op])
    assert minimize(detector, initial, op, max_checks=4) == initial
    result, work = minimize_with_stats(detector, initial, op, strategy="ddmin", max_checks=4)
    assert result.original.events == trace.events[2:]
    assert work.stop_reason == "search_complete"
    assert work.attempted_deletions == 4 and work.accepted_reductions == 1
    assert work.detector_calls == 2
