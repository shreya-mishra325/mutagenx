"""Structural errors must stop verification before either detector call."""
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from mutagenx import (
    DirectionalResolveSingleError, Event, Mutation, MutationContractError, Trace,
    verify, verify_with_coverage,
)
from mutagenx.engine import evaluate

SEED = Trace((Event("a", "message"),))
EDIT = SEED.replace_event("a", text="changed")
CASE = Mutation("custom", "section:summary", "same", EDIT, "Wording is irrelevant.")


class StringSubclass(str):
    pass


class TraceSubclass(Trace):
    pass


def unexpected_call(trace):
    pytest.fail("malformed case reached the detector")


@pytest.mark.parametrize("field", ["operator", "target", "assumption"])
@pytest.mark.parametrize("value", ["", " \t", None, 1, [], StringSubclass("name")])
def test_invalid_text_metadata(field, value):
    with pytest.raises(MutationContractError, match=field):
        replace(CASE, **{field: value})


@pytest.mark.parametrize("relation", ["saem", StringSubclass("same"), []])
def test_invalid_relation_metadata(relation):
    with pytest.raises(MutationContractError, match="unsupported relation"):
        replace(CASE, relation=relation)


@pytest.mark.parametrize("invalid", [None, {}, TraceSubclass(EDIT.events)])
def test_invalid_trace_values(invalid):
    with pytest.raises(MutationContractError, match="trace"):
        replace(CASE, trace=invalid)
    with pytest.raises(MutationContractError, match="trace"):
        evaluate(unexpected_call, invalid, CASE)
    for run in (verify, verify_with_coverage):
        operator = SimpleNamespace(name="custom", generate=unexpected_call)
        with pytest.raises(MutationContractError, match="trace"):
            run(unexpected_call, invalid, [operator])


@pytest.mark.parametrize("case", [
    None, SimpleNamespace(**{k: getattr(CASE, k) for k in CASE.__slots__}),
    replace(CASE, trace=SEED), replace(CASE, trace=Trace.from_dict(SEED.to_dict()), relation="flip"),
])
def test_invalid_pair_on_every_path(case):
    with pytest.raises(MutationContractError):
        evaluate(unexpected_call, SEED, case)
    operator = SimpleNamespace(name="custom", generate=lambda _: [case])
    for run in (verify, verify_with_coverage):
        with pytest.raises(MutationContractError):
            run(unexpected_call, SEED, [operator])


@pytest.mark.parametrize("run", [verify, verify_with_coverage])
def test_producer_mismatch_on_a_real_edit(run):
    operator = SimpleNamespace(name="requested", generate=lambda _: [CASE])
    with pytest.raises(MutationContractError, match="operator"):
        run(unexpected_call, SEED, [operator])


@pytest.mark.parametrize("name", [None, " ", StringSubclass("custom")])
def test_invalid_request_name_precedes_generation(name):
    operator = SimpleNamespace(name=name, generate=unexpected_call)
    for run in (verify, verify_with_coverage):
        with pytest.raises(MutationContractError, match="operator"):
            run(unexpected_call, SEED, [operator])


@pytest.mark.parametrize("operator", [
    SimpleNamespace(name="custom"),
    SimpleNamespace(name="custom", generate=lambda _: None),
])
def test_invalid_generator_interface(operator):
    for run in (verify, verify_with_coverage):
        with pytest.raises(MutationContractError, match="generate"):
            run(unexpected_call, SEED, [operator])


def test_preexisting_case_fields_checked_on_entry():
    case = replace(CASE)
    # Simulate a case restored without the current constructor checks.
    object.__setattr__(case, "trace", None)
    with pytest.raises(MutationContractError, match="trace"):
        evaluate(unexpected_call, SEED, case)
    operator = SimpleNamespace(name="custom", generate=lambda _: [case])
    for run in (verify, verify_with_coverage):
        with pytest.raises(MutationContractError, match="trace"):
            run(unexpected_call, SEED, [operator])


def test_request_name_is_captured_before_generation():
    class ChangingName:
        name = "custom"

        def generate(self, trace):
            yield CASE
            self.name = "later"

    results, coverage = verify_with_coverage(lambda _: False, SEED, [ChangingName()])
    assert coverage["operators"][0]["operator"] == results[0].mutation.operator == "custom"


def test_late_invalid_case_stops_only_after_valid_calls():
    calls = []
    operator = SimpleNamespace(name="custom", generate=lambda _: [CASE, replace(CASE, operator="x")])
    with pytest.raises(MutationContractError):
        verify_with_coverage(calls.append, SEED, [operator])
    assert calls == [SEED, EDIT]


def test_symbolic_targets_repeated_requests_and_serialization():
    directional = replace(CASE, relation="always_positive")
    operator = SimpleNamespace(name="custom", generate=lambda _: [CASE, directional])
    results, coverage = verify_with_coverage(lambda _: True, SEED, [operator, operator])
    assert [r.mutation for r in results] == [CASE, directional] * 2
    assert [row["pass"] for row in coverage["operators"]] == [2, 2]
    rows = [result.to_dict() for result in results]
    assert rows[0] == {
        "operator": "custom", "target": "section:summary", "assumption": CASE.assumption,
        "relation": "same", "before": True, "after": True, "outcome": "pass",
        "reason": "", "original": SEED.to_dict(), "mutant": EDIT.to_dict(),
    }
    assert rows[1]["evidence_status"] == "caller_asserted"
    assert json.loads(json.dumps([rows, coverage])) == [rows, coverage]


def test_structural_validation_precedes_evidence_handling():
    seed = Trace((Event("c", "tool_call"),
                  Event("r", "tool_result", "error", ("c",), "c", "error")))
    op = DirectionalResolveSingleError()
    case, = op.generate(seed)
    missing = replace(case, evidence=None)
    with pytest.raises(MutationContractError):
        evaluate(unexpected_call, seed, replace(missing, trace=seed))
    calls = []

    def detector(trace):
        calls.append(trace)
        return trace.events[-1].status == "error"

    producer = SimpleNamespace(name=op.name, generate=lambda _: [case, missing])
    results, coverage = verify_with_coverage(detector, seed, [producer])
    assert calls == [seed, case.trace]
    assert [r.evidence_status for r in results] == ["validated", "rejected"]
    assert [r.outcome for r in results] == ["pass", "unresolved"]
    assert coverage["operators"][0]["unresolved"] == 1
