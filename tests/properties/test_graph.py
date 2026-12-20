"""Graph closure, structural invariants and immutable value boundaries."""
from dataclasses import FrozenInstanceError
from itertools import combinations
import json

from hypothesis import example, given, strategies as st
import pytest

from mutagenx import Event, Trace
from .reference import check_structure, subsets, survivors
from .strategies import bounded, malformed_graphs, tool_pairs, traces


def test_all_ordered_graphs_through_five_nodes():
    for n in range(6):
        ids = "abcde"[:n]
        for edges in subsets(tuple(combinations(ids, 2))):
            events = tuple(Event(v, "message", depends_on=tuple(u for u, w in edges if w == v))
                           for v in ids)
            trace = Trace(events)
            for roots in subsets(ids):
                assert trace.remove(set(roots)).events == survivors(events, roots), (edges, roots)


@bounded
@given(traces() | tool_pairs(), st.integers(0, 4095))
@example(Trace((Event("c", "tool_call"), Event("r", "tool_result", depends_on=("c",),
                                               call_id="c", status="ok"))), 2)
def test_removal(trace, mask):
    before = trace.to_dict()
    roots = {e.id for i, e in enumerate(trace.events) if mask & (1 << i)}
    expected = survivors(trace.events, roots)
    requested = roots | {"unknown-id"}
    reduced = trace.remove(requested)
    assert requested == roots | {"unknown-id"}
    assert reduced.events == expected
    check_structure(reduced.events)
    assert trace.to_dict() == before


@bounded
@given(traces() | tool_pairs())
def test_round_trip_and_immutability(trace):
    check_structure(trace.events)
    encoded = trace.to_dict()
    data = json.loads(json.dumps(encoded))
    decoded = Trace.from_dict(data)
    assert decoded == trace
    with pytest.raises(FrozenInstanceError):
        trace.events = ()
    if trace.events:
        with pytest.raises(FrozenInstanceError):
            trace.events[0].text = "changed"
        data["events"][0]["depends_on"].append("extra")
        data["events"].clear()
        encoded["events"][0]["depends_on"].append("missing")
        encoded["events"].clear()
        assert trace == decoded
        assert isinstance(trace.events, tuple)
        assert isinstance(trace.events[0].depends_on, tuple)


@bounded
@given(malformed_graphs())
def test_invalid_graphs(data):
    with pytest.raises(ValueError):
        Trace.from_dict(data)
