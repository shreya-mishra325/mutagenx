"""Compare recorded work to actual invocations, including unaccepted cases."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from mutagenx import (
    DirectionalResolveSingleError, ErrorWording, Event, Mutation, ReductionStats, RenameIDs, Trace,
    minimize, minimize_with_stats, verify,
)
from mutagenx.engine import evaluate

SEED = Trace.load(Path(__file__).resolve().parents[1] / "examples" / "trace.json")
WORDING = ErrorWording()


def brittle(trace):
    return any(e.text == "Error: file not found" for e in trace.events)


class IntegerSubclass(int):
    pass


@pytest.mark.parametrize("invalid", [
    True, False, -1, 0.0, 0.5, float("nan"), float("inf"), "1", None, IntegerSubclass(1),
])
def test_budget_requires_exact_nonnegative_integer(invalid):
    initial, = verify(brittle, SEED, [WORDING])
    for reduce in (minimize, minimize_with_stats):
        with pytest.raises(ValueError, match="max_checks"):
            reduce(pytest.fail, initial, WORDING, max_checks=invalid)


@pytest.mark.parametrize("budget, size, attempts, edits, reason", [
    (0, 4, 0, 0, "budget_exhausted"),
    (1, 3, 1, 1, "budget_exhausted"),
    (2, 3, 2, 1, "budget_exhausted"),
    (3, 3, 3, 1, "budget_exhausted"),
    (4, 2, 4, 2, "budget_exhausted"),
    (5, 2, 5, 2, "budget_exhausted"),
    (6, 2, 6, 2, "search_complete"),
    (1000, 2, 6, 2, "search_complete"),
])
def test_budget_and_final_scan(budget, size, attempts, edits, reason):
    calls = []

    def detector(trace):
        calls.append(trace)
        return brittle(trace)

    initial, = verify(detector, SEED, [WORDING])
    assert initial.detector_calls == len(calls) == 2
    calls.clear()
    reduced, stats = minimize_with_stats(detector, initial, WORDING, max_checks=budget)
    assert len(reduced.original.events) == size
    assert stats == ReductionStats(attempts, edits, edits, edits, 2 * edits, reason)
    assert len(calls) == stats.detector_calls
    assert reduced == minimize(brittle, initial, WORDING, max_checks=budget)


def test_one_deletion_can_evaluate_eight_variants():
    seed = Trace((Event("a", "message"), Event("b", "message")))
    calls = []

    def detector(trace):
        calls.append(trace)
        return trace.events[0].text == "7"

    def generate(trace):
        for index in range(8):
            yield Mutation("digits", "a", "same", trace.replace_event("a", text=str(index)),
                           "The choice of digit is irrelevant.")

    op = SimpleNamespace(name="digits", generate=generate)
    initial = verify(detector, seed, [op])[-1]
    calls.clear()
    reduced, stats = minimize_with_stats(detector, initial, op, max_checks=1)
    assert reduced.original == Trace(seed.events[:1])
    assert stats == ReductionStats(1, 8, 8, 1, 16, "budget_exhausted")
    assert len(calls) == 16


def test_mismatched_and_rejected_cases_have_distinct_costs():
    op = DirectionalResolveSingleError()
    calls = []

    def inverted(trace):
        calls.append(trace)
        return not any(e.status == "error" for e in trace.events)

    def generate(trace):
        case, = op.generate(trace)
        yield replace(case, target="other")
        yield replace(case, evidence=None)
        yield case

    initial, = verify(inverted, SEED, [op])
    calls.clear()
    producer = SimpleNamespace(name=op.name, generate=generate)
    reduced, stats = minimize_with_stats(inverted, initial, producer, max_checks=1)
    assert stats == ReductionStats(1, 3, 2, 1, 2, "budget_exhausted")
    assert calls == [reduced.original, reduced.mutation.trace]
    rejected = replace(initial.mutation, evidence=None)
    assert evaluate(pytest.fail, SEED, rejected).detector_calls == 0


@pytest.mark.parametrize("fault, expected_calls", [("original", 1), ("mutant", 2), ("abstain", 2)])
def test_unresolved_work_is_counted(fault, expected_calls):
    initial, = verify(brittle, SEED, [WORDING])
    calls = []

    def detector(trace):
        calls.append(trace)
        if fault == "abstain":
            return None
        if (fault == "original") == brittle(trace):
            raise RuntimeError
        return True

    result, = verify(detector, SEED, [WORDING])
    assert result.detector_calls == len(calls) == expected_calls
    calls.clear()
    reduced, stats = minimize_with_stats(detector, initial, WORDING, max_checks=1)
    assert reduced is initial
    assert stats.detector_calls == len(calls) == expected_calls
    assert stats.accepted_reductions == 0


@pytest.mark.parametrize("strategy", ["unknown", None, True, []])
def test_invalid_strategy_before_replay(strategy):
    initial, = verify(brittle, SEED, [WORDING])
    with pytest.raises(ValueError, match="strategy"):
        minimize(pytest.fail, initial, WORDING, strategy=strategy)


def test_ddmin_coalesces_dependency_closures():
    trace = Trace((Event("a", "message"), Event("b", "message", depends_on=("a",)),
                   Event("c", "message", depends_on=("b",))))
    observed = []

    class Probe:
        name = "probe"

        def generate(self, candidate):
            observed.append(candidate.events)
            if candidate == trace:
                yield Mutation(self.name, "*", "same", Trace(()), "probe")

    def detector(t):
        return bool(t.events)

    initial, = verify(detector, trace, [Probe()])
    observed.clear()
    result, work = minimize_with_stats(detector, initial, Probe(), strategy="ddmin")
    assert result == initial
    assert len(set(observed)) == len(observed) == 3
    assert work.attempted_deletions == 8
    assert work.detector_calls == 0


@pytest.mark.parametrize("checks, expected", [
    (6, "abcdefgh"),
    (7, "cdefgh"),
    (11, "cdefgh"),
    (12, "cdgh"),
])
def test_ddmin_group_drop_and_partition_adjustment(checks, expected):
    # Keeping a half or a quarter loses the violation, as does dropping one event.
    # Check 7 drops ab. With three chunks left, check 12 drops ef.
    trace = Trace(tuple(Event(i, "message") for i in "abcdefgh"))
    operator = RenameIDs()

    def ids(t):
        return "".join(e.id for e in t.events)

    def detector(t):
        return ids(t) in {"abcdefgh", "cdefgh", "cdgh"}

    initial, = verify(detector, trace, [operator])
    reduced, work = minimize_with_stats(detector, initial, operator,
                                        strategy="ddmin", max_checks=checks)
    assert ids(reduced.original) == expected
    assert (reduced.before, reduced.after) == (True, False)
    assert work.attempted_deletions == checks
    assert work.stop_reason == "budget_exhausted"


def test_ddmin_zero_budget_skips_partitioning(monkeypatch):
    from importlib import import_module

    initial, = verify(brittle, SEED, [WORDING])

    def unexpected(*args):
        pytest.fail("started a partition scan with no budget left")

    monkeypatch.setattr(import_module("mutagenx.minimize"), "_deletions", unexpected)
    result, stats = minimize_with_stats(pytest.fail, initial, WORDING,
                                        strategy="ddmin", max_checks=0)
    assert result is initial
    assert stats == ReductionStats(0, 0, 0, 0, 0, "budget_exhausted")
    with pytest.raises(ValueError):
        minimize(pytest.fail, replace(initial, outcome="pass"), WORDING,
                 strategy="ddmin", max_checks=0)
