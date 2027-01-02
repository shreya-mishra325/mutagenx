"""Independent source-level checks for the item-only bridge."""
from collections import Counter
from copy import deepcopy
from itertools import combinations
import json

import pytest
from hypothesis import given, settings, strategies as st

from mutagenx import RenameIDs, minimize, verify
from mutagenx.adapters import autofa_bridge as module
from mutagenx.adapters.autofa import convert_item
from mutagenx.adapters.autofa_bridge import DetectorBridge

trace = pytest.importorskip("autofa.trace")


def test_binding_interleaving(monkeypatch):
    row = {"source": "agent", "tool_calls": [{"id": "a", "name": "f", "arguments": {"x": 1}}]}
    item = {"response_text": {"steps": [row]}}
    expected = deepcopy(item)
    source = convert_item(item)

    def interleaved(snapshot):
        conversion = convert_item(snapshot)
        row["tool_calls"][0]["arguments"]["x"] = 2
        return conversion

    monkeypatch.setattr(module, "convert_item", interleaved)
    bridge = DetectorBridge(lambda _: True, source, item)
    assert bridge.project(source.trace) == expected


@settings(max_examples=15, deadline=None)
@given(st.permutations(["first", "second", "third"]), st.integers(0, 2))
def test_reference_pairs(order, drop):
    names = ["first", "second", "third"]
    calls = [{"id": key, "name": "read", "arguments": {"name": key}} for key in names]
    item = {"response_text": {"steps": [
        {"source": "agent", "step_id": 11, "tool_calls": calls, "reasoning": "retain"},
        *[{"source": "tool", "call_id": key, "observation": key, "status": "ok",
           "paired_call_idx": names.index(key), "paired_event_idx": 11} for key in order]]}}
    source = convert_item(item)
    bridge = DetectorBridge(lambda _: True, source, item)
    reduced = source.trace.remove({f"s1.call{drop + 1}"})
    mutation, = RenameIDs().generate(reduced)
    expected = deepcopy(item)
    rows = expected["response_text"]["steps"]
    rows[0]["step_id"] = "mut_11"
    rows[0]["tool_calls"].pop(drop)
    remaining = [key for key in names if key != names[drop]]
    for call in rows[0]["tool_calls"]:
        call["id"] = 'mut_"' + call["id"] + '"'
    rows[:] = [r for r in rows if r.get("call_id") != names[drop]]
    for row in rows[1:]:
        row.update(paired_event_idx="mut_11", paired_call_idx=remaining.index(row["call_id"]),
                   call_id='mut_"' + row["call_id"] + '"')
    assert bridge.project(mutation.trace) == expected


def exact_identifier_size(item, predicate, bound=8):
    """Enumerate all nonempty dependency-closed subsets of the flat test profile."""
    rows = item["response_text"]["steps"]
    if not 0 < len(rows) <= bound:
        raise ValueError("outside exhaustive domain")
    best = len(rows) + 1
    pairs = 0
    for size in range(1, len(rows) + 1):
        for subset in combinations(rows, size):
            calls = {r["tool_calls"][0]["id"] for r in subset if "tool_calls" in r}
            if any(r["call_id"] not in calls for r in subset if r["source"] == "tool"):
                continue
            mutant = deepcopy(list(subset))
            for r in mutant:
                if "tool_calls" in r:
                    call, = r["tool_calls"]
                    call["id"] = "mut_" + json.dumps(call["id"])
                if "call_id" in r:
                    r["call_id"] = "mut_" + json.dumps(r["call_id"])
            if not calls:
                continue
            before = predicate({"response_text": {"steps": list(subset)}})
            after = predicate({"response_text": {"steps": mutant}})
            pairs += 1
            if before is True and after is False:
                best = min(best, size)
    return best, pairs


def experiment(n, families, budget):
    rows = []
    for k in range(n):
        rows.extend([{"source": "agent", "tool_calls": [{"id": k + 1, "name": f"t{k}"}]},
                     {"source": "tool", "call_id": k + 1, "status": "ok", "observation": str(k)}])
    item = {"response_text": {"steps": rows}}

    def predicate(payload):
        steps = trace.steps(payload)
        ids = {s.metadata["call_id"] for s in steps if s.source == "tool"}
        return any(set(group) <= ids for group in families)

    source = convert_item(item)
    bridge = DetectorBridge(predicate, source, item)
    op = RenameIDs()
    witness, = verify(bridge, source.trace, [op])
    assert (witness.mutation.target, witness.mutation.variant, witness.mutation.relation,
            witness.before, witness.after) == ("*", "fresh-prefix.v1", "same", True, False)
    sizes = []
    for strategy in ("greedy", "ddmin"):
        small = minimize(bridge, witness, op, strategy=strategy, max_checks=budget)
        assert (small.outcome, small.before, small.after) == ("violation", True, False)
        sizes.append(len(small.original.events))
    best, pairs = exact_identifier_size(item, predicate)
    assert pairs == 3 ** n - 1
    return best, *sizes


@pytest.mark.parametrize("families", [((1,), (2, 3)), ((4,), (1, 2)), ((2,), (1, 3, 4)),
                                      ((3,), (1, 2, 4)), ((1, 4), (2, 3))])
def test_exact(families):
    best, greedy, ddmin = experiment(4, families, 1000)
    assert best == 2 * min(map(len, families))
    assert min(greedy, ddmin) >= best


def test_exact_grid():
    outcomes = Counter()
    for single in range(1, 5):
        for pair in combinations(sorted(set(range(1, 5)) - {single}), 2):
            outcomes[experiment(4, ((single,), pair), 1000)] += 1
    assert outcomes == {(2, 2, 2): 8, (2, 4, 2): 2, (2, 4, 4): 2}


@pytest.mark.parametrize("strategy", ["greedy", "ddmin"])
def test_budget_prefixes(strategy):
    from autofa_study import measure
    from mutagenx import minimize_with_stats

    item = {"response_text": {"steps": [
        {"source": "user", "message": "no identifier"},
        {"source": "agent", "tool_calls": [{"id": "x", "name": "read"}]},
        {"source": "tool", "call_id": "x", "status": "ok", "message": "done"},
    ]}}
    source = convert_item(item)
    op = RenameIDs()
    actual = []

    def fn(payload):
        actual.append(1)
        return any(c["call_id"] == "x" for s in trace.steps(payload) for c in s.tool_calls)

    bridge = DetectorBridge(fn, source, item)
    witness, = verify(bridge, source.trace, [op])
    rows, _ = measure(fn, source, item, witness, op, strategy, list(range(1, 11)))
    for limit, row in rows.items():
        actual.clear()
        small, stats = minimize_with_stats(bridge, witness, op, strategy=strategy, max_checks=limit)
        assert row["size"] == len(small.original.events)
        assert row["checks"] == stats.attempted_deletions
        assert row.get("actual", 0) == len(actual)
        assert row.get("calls", 0) == stats.detector_calls
        assert row["generated"] == stats.generated_candidates
        assert row["exhausted"] == (stats.stop_reason == "budget_exhausted")
