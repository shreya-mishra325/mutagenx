from pathlib import Path
from typing import get_args

import pytest

from mutagenx import (
    ErrorWording,
    Event,
    Mutation,
    RenameIDs,
    ResolveSingleError,
    Trace,
    verify,
)
from mutagenx.contracts import Relation, evaluate_relation
from mutagenx.engine import evaluate
from mutagenx.mutations import Relation as MutationRelation

ORIGINAL = Trace((Event("a", "message"),))
MUTANT = ORIGINAL.replace_event("a", text="changed")
RELATIONS = (
    "same",
    "flip",
    "positive_to_negative",
    "negative_to_positive",
    "always_positive",
    "always_negative",
)


def test_relation_type_and_legacy_import():
    assert MutationRelation is Relation
    assert set(get_args(Relation)) == set(RELATIONS)


@pytest.mark.parametrize("relation", RELATIONS)
@pytest.mark.parametrize("before, after, passing", [
    (False, False, {"same", "always_negative"}),
    (False, True, {"flip", "negative_to_positive"}),
    (True, False, {"flip", "positive_to_negative"}),
    (True, True, {"same", "always_positive"}),
])
def test_truth_table(relation, before, after, passing):
    expected = relation in passing
    assert evaluate_relation(relation, before, after) is expected

    mutation = Mutation("example", "a", relation, MUTANT, "test pair")
    result = evaluate(lambda t: before if t is ORIGINAL else after, ORIGINAL, mutation)
    assert result.outcome == ("pass" if expected else "violation")
    assert result.to_dict()["relation"] == relation


@pytest.mark.parametrize("relation", ["saem", "FLIP", "", "same ", None, 1, []])
def test_invalid_relation(relation):
    with pytest.raises(ValueError, match="unsupported relation"):
        Mutation("example", "a", relation, MUTANT, "invalid")
    with pytest.raises(ValueError, match="unsupported relation"):
        evaluate_relation(relation, True, False)
    with pytest.raises(ValueError, match="unsupported relation"):
        evaluate_relation(relation, None, None)


def test_invalid_operator_contract_stops_before_detector():
    class Typo:
        name = "typo"

        def generate(self, trace):
            yield Mutation(self.name, "a", "saem", MUTANT, "invalid")

    def detector(trace):
        pytest.fail("invalid contract reached the detector")

    with pytest.raises(ValueError, match="saem"):
        verify(detector, ORIGINAL, [Typo()])


@pytest.mark.parametrize("before, after", [
    (0, False), (False, 0), (1, True), (True, 1),
    (1.0, True), (True, "yes"), (None, 0), (1, None),
])
def test_invalid_verdict_is_unresolved(before, after):
    with pytest.raises(TypeError, match="bool or None"):
        evaluate_relation("same", before, after)
    mutation = Mutation("example", "a", "same", MUTANT, "test pair")
    result = evaluate(lambda t: before if t is ORIGINAL else after, ORIGINAL, mutation)
    assert result.outcome == "unresolved"
    assert result.before is result.after is None
    assert result.reason == "TypeError: detector must return bool or None"


@pytest.mark.parametrize("relation", RELATIONS)
@pytest.mark.parametrize("before, after", [
    (None, False), (None, True), (False, None), (True, None), (None, None),
])
def test_abstention_keeps_valid_verdict(relation, before, after):
    assert evaluate_relation(relation, before, after) is None
    mutation = Mutation("example", "a", relation, MUTANT, "test pair")
    result = evaluate(lambda t: before if t is ORIGINAL else after, ORIGINAL, mutation)
    assert result.outcome == "unresolved"
    assert result.reason == "detector abstained"
    assert result.before is before and result.after is after


def test_builtin_relations_remain_relative():
    trace = Trace.load(Path(__file__).resolve().parents[1] / "examples/trace.json")
    operators = [ErrorWording(), RenameIDs(), ResolveSingleError()]

    def inverted_detector(t):
        return not any(event.status == "error" for event in t.events)

    results = verify(inverted_detector, trace, operators)
    assert [r.to_dict()["relation"] for r in results] == ["same", "same", "flip"]
    assert [r.outcome for r in results] == ["pass", "pass", "pass"]
