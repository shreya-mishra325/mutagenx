"""Construct valid graphs directly and corrupt inputs in separate strategies."""
from hypothesis import settings, strategies as st

from mutagenx import Event, Trace

# Explicit seeds should also take effect under Hypothesis's CI profile.
bounded = settings(max_examples=80, deadline=None, database=None, derandomize=False)
identifiers = st.one_of(
    st.sampled_from(["mut_x", "mut___x", "x", "α", "0", "*"]),
    st.text("abcXYZ0123_λ", min_size=1, max_size=8),
)
statuses = st.sampled_from(["error", "ok"])
texts = st.sampled_from(["Error: file not found", "", "FileNotFoundException", "ok", "error λ"])


@st.composite
def ordered_dags(draw, max_nodes=12):
    ids = draw(st.lists(identifiers, unique=True, max_size=max_nodes))
    graph = {}
    for i, node in enumerate(ids):
        mask = draw(st.integers(0, (1 << i) - 1))
        graph[node] = tuple(p for j, p in enumerate(ids[:i]) if mask & (1 << j))
    return graph


@st.composite
def tool_pairs(draw):
    """Overlapping calls whose results may arrive in a different order."""
    count = draw(st.integers(1, 3))
    ids = draw(st.lists(identifiers, unique=True, min_size=2 * count, max_size=2 * count))
    calls = tuple(Event(key, "tool_call") for key in ids[:count])
    order = draw(st.permutations(ids[:count]))
    results = tuple(Event(key, "tool_result", draw(texts), (call,), call, draw(statuses))
                    for key, call in zip(ids[count:], order, strict=True))
    return Trace(calls + results)


@st.composite
def traces(draw):
    events = []
    pending = []
    for node, parents in draw(ordered_dags()).items():
        kinds = ["message", "tool_call", "final"]
        if pending:
            kinds.extend(["tool_result", "tool_result"])
        kind = draw(st.sampled_from(kinds))
        call = status = None
        if kind == "tool_call":
            pending.append(node)
        elif kind == "tool_result":
            call = draw(st.sampled_from(tuple(pending)))
            pending.remove(call)
            if call not in parents:
                parents += (call,)
            status = draw(statuses)
        events.append(Event(node, kind, draw(texts), parents, call, status))
    return Trace(tuple(events))


@st.composite
def error_traces(draw):
    """Guarantee one terminal error, with variable prerequisites and unrelated events."""
    graph = draw(ordered_dags(max_nodes=5))
    context = tuple(Event(k, "message", depends_on=v) for k, v in graph.items())
    mask = draw(st.integers(0, (1 << len(context)) - 1))
    parents = tuple(e.id for i, e in enumerate(context) if mask & (1 << i))
    return Trace(context + (
        Event("call", "tool_call", depends_on=parents),
        Event("result", "tool_result", "Error: file not found", ("call",), "call", "error"),
    ))


@st.composite
def malformed_graphs(draw):
    a, b, c = draw(st.lists(identifiers, unique=True, min_size=3, max_size=3))
    first = {"id": a, "kind": "tool_call"}
    second = {"id": b, "kind": "message"}
    result = {"id": c, "kind": "tool_result", "depends_on": [a], "call_id": a, "status": "ok"}
    events = draw(st.sampled_from([
        [first, first],
        [first, dict(second, depends_on=[c])],
        [first, dict(second, depends_on=[b])],
        [dict(first, depends_on=[b]), second],
        [dict(first, depends_on=[b]), dict(second, depends_on=[a])],
        [first, dict(second, depends_on=[a, a])],
        [first, dict(result, depends_on=[])],
        [second, dict(result, depends_on=[b], call_id=b)],
        [first, result, dict(result, id=b)],
        [first, dict(result, status="unknown")],
    ]))
    return {"schema_version": 1, "events": events}
