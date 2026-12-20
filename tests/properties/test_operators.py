"""Predict built-in applicability and complete edit footprints from the seed."""
from dataclasses import replace

from hypothesis import example, given

from mutagenx import (
    DirectionalResolveSingleError, ErrorWording, Event, RenameIDs, ResolveSingleError,
    Trace, verify_with_coverage,
)
from mutagenx.engine import evaluate
from mutagenx.evidence import tool_error_evidence
from .reference import check_evidence, check_structure, descendants, renamed
from .strategies import bounded, error_traces, tool_pairs, traces


def expected_cases(events):
    errors = [e.id for e in events if e.kind == "tool_result" and e.status == "error"]
    matches = [e.id for e in events if e.id in errors and e.text == "Error: file not found"]
    wording = [(target, "same", tuple(replace(e, text="FileNotFoundException")
                                      if e.id == target else e for e in events))
               for target in matches]
    missing = "no_tool_errors" if events else "empty_trace"
    reason = "no_matching_error_wording" if errors else missing
    yield "error-wording", wording, None if wording else reason
    rename = [("*", "same", renamed(events))] if events else []
    yield "rename-ids", rename, None if events else "empty_trace"

    if not errors:
        reason = missing
    elif len(errors) > 1:
        reason = "multiple_tool_errors"
    elif len(descendants(events, errors)) > 1:
        reason = "error_has_dependents"
    else:
        reason = None
        resolved = tuple(replace(e, status="ok", text="File contents retrieved")
                         if e.id in errors else e for e in events)
    for name, relation in [("resolve-single-error", "flip"),
                           ("directional-resolve-single-error", "positive_to_negative")]:
        yield name, [] if reason else [(errors[0], relation, resolved)], reason


@bounded
@given(traces() | tool_pairs() | error_traces())
@example(Trace(()))
@example(Trace((Event("mut___c", "tool_call"),
                Event("r", "tool_result", "Error: file not found", ("mut___c",), "mut___c", "error"),
                Event("note", "message", depends_on=("r",)))))
def test_exact_mutations_and_applicability(trace):
    snapshot = trace.to_dict()
    expected = list(expected_cases(trace.events))
    ops = [ErrorWording(), RenameIDs(), ResolveSingleError(), DirectionalResolveSingleError()]
    results, coverage = verify_with_coverage(lambda _: False, trace, ops)
    rows = iter(results)
    for (name, cases, reason), row in zip(expected, coverage["operators"], strict=True):
        assert row["operator"] == name
        assert row["applicable"] is bool(cases)
        assert row["generated_mutations"] == len(cases)
        assert row["reason"] == reason
        for target, relation, events in cases:
            result = next(rows)
            mutation = result.mutation
            assert (mutation.operator, mutation.target, mutation.relation) == (name, target, relation)
            assert mutation.trace.events == events
            check_structure(mutation.trace.events)
            if relation == "positive_to_negative":
                assert result.evidence_status == "validated"
                check_evidence(mutation.evidence, trace, mutation.trace)
            else:
                assert mutation.evidence is None
    assert list(rows) == []
    assert trace.to_dict() == snapshot


@bounded
@given(traces() | tool_pairs(), traces() | tool_pairs())
def test_labels_on_arbitrary_pairs(original, mutant):
    check_evidence(tool_error_evidence(original, mutant), original, mutant)


@bounded
@given(error_traces())
def test_evidence_rejection_before_calls(trace):
    mutation, = DirectionalResolveSingleError().generate(trace)
    changed = Trace(tuple(replace(e, text="changed") if e.id == "call" else e
                          for e in trace.events))
    calls = []
    for invalid in (None, replace(mutation.evidence, original=changed),
                    replace(mutation.evidence, expected_before=False)):
        result = evaluate(calls.append, trace, replace(mutation, evidence=invalid))
        assert (result.evidence_status, result.outcome) == ("rejected", "unresolved")
    assert calls == []
