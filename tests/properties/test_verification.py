"""Compare request-level accounting with a table-driven model of scripted calls."""
from collections import Counter
from dataclasses import dataclass
from itertools import product

from hypothesis import example, given, strategies as st

from mutagenx import Event, Mutation, Trace, summarize, verify_with_coverage
from .reference import TRUTH, outcome
from .strategies import bounded

SEED = Trace((Event("m", "message"),))
VERDICTS = st.sampled_from([False, True, None])
CASE = st.tuples(st.sampled_from(tuple(TRUTH)), VERDICTS, VERDICTS)


@dataclass
class Batch:
    cases: list
    name = "scripted"

    def generate(self, trace):
        for index, (relation, _, _) in enumerate(self.cases):
            mutant = Trace((Event("m", "message", str(index)),))
            yield Mutation(self.name, "m", relation, mutant, "scripted pair")


def reference(batches):
    rows = []
    outcomes = []
    for batch in batches:
        expected = [outcome(*case) for case in batch]
        counts = Counter(expected)
        outcomes.extend(expected)
        rows.append({"operator": "scripted", "applicable": bool(batch),
                     "generated_mutations": len(batch), "pass": counts["pass"],
                     "violation": counts["violation"], "unresolved": counts["unresolved"],
                     "reason": None if batch else "no_mutations"})
    total = len(outcomes)
    unresolved = outcomes.count("unresolved")
    decisive = total - unresolved
    applicable = len(batches) - batches.count([])
    coverage = {
        "requested_operators": len(batches), "applicable_operators": applicable,
        "non_applicable_operators": batches.count([]), "generated_mutations": total,
        "operator_applicability_rate": applicable / len(batches) if batches else None,
        "decisive_evaluation_rate": decisive / total if total else None, "operators": rows,
    }
    passed = outcomes.count("pass")
    summary = {"total": total, "pass": passed, "violation": decisive - passed,
               "unresolved": unresolved, "pass_rate": passed / decisive if decisive else None}
    return outcomes, coverage, summary


@bounded
@given(st.lists(st.lists(CASE, max_size=4), max_size=6))
@example([])
@example([[], []])
@example([[("flip", None, True)], [], [("flip", None, True)]])
@example([list(product(TRUTH, [False, True], [False, True]))])
def test_coverage_and_relations(batches):
    outcomes, expected, summary = reference(batches)
    scripted = iter(value for batch in batches for _, a, b in batch for value in (a, b))
    calls = []

    def detector(trace):
        calls.append(trace)
        return next(scripted)

    results, coverage = verify_with_coverage(detector, SEED, [Batch(b) for b in batches])
    assert calls == [t for batch in batches for i in range(len(batch))
                     for t in (SEED, Trace((Event("m", "message", str(i)),)))]
    assert [r.outcome for r in results] == outcomes
    assert coverage == expected
    assert summarize(results) == summary
