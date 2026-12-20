"""Exercise custom cases on arbitrary valid seeds."""
from dataclasses import replace
from types import SimpleNamespace

import pytest
from hypothesis import given, strategies as st

from mutagenx import Event, Mutation, MutationContractError, Trace, verify, verify_with_coverage
from mutagenx.engine import evaluate
from .reference import TRUTH
from .strategies import bounded, identifiers, traces


@bounded
@given(traces(), st.sampled_from(tuple(TRUTH)), identifiers)
def test_value_identity_and_producer_are_independent_checks(seed, relation, name):
    calls = []
    copy = Trace.from_dict(seed.to_dict())
    assert copy == seed and copy is not seed
    case = Mutation(name, "summary:all", relation, copy, "Synthetic comparison.")
    with pytest.raises(MutationContractError):
        evaluate(calls.append, seed, case)

    edited = Trace(seed.events + (Event("extra-event", "message"),))
    changed = replace(case, trace=edited)
    wrong = SimpleNamespace(name=name + "!", generate=lambda _: [changed])
    for run in (verify, verify_with_coverage):
        with pytest.raises(MutationContractError):
            run(calls.append, seed, [wrong])
    assert calls == []

    valid = SimpleNamespace(name=name, generate=lambda _: [changed])
    results, coverage = verify_with_coverage(calls.append, seed, [valid, valid])
    assert calls == [seed, edited, seed, edited]
    assert [result.mutation for result in results] == [changed, changed]
    assert [row["operator"] for row in coverage["operators"]] == [name, name]
