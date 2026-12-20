"""Test-only oracles. Work from event fields without production graph or contract helpers."""
from dataclasses import replace
from itertools import combinations


def subsets(items):
    for size in range(len(items) + 1):
        yield from combinations(items, size)


def descendants(events, roots):
    """Visit outgoing edges from the deletion roots, independent of event order."""
    children = {e.id: [] for e in events}
    for event in events:
        for parent in event.depends_on:
            children[parent].append(event.id)
    pending = list(roots)
    reached = set()
    while pending:
        vertex = pending.pop()
        if vertex in children and vertex not in reached:
            reached.add(vertex)
            pending.extend(children[vertex])
    return reached


def survivors(events, roots):
    excluded = descendants(events, roots)
    return tuple(event for event in events if event.id not in excluded)


def check_structure(events):
    positions = {e.id: i for i, e in enumerate(events)}
    assert len(positions) == len(events)
    calls = {e.id for e in events if e.kind == "tool_call"}
    completed = set()
    for i, event in enumerate(events):
        assert len(set(event.depends_on)) == len(event.depends_on)
        assert all(p in positions and positions[p] < i for p in event.depends_on)
        if event.kind == "tool_result":
            assert event.call_id in calls - completed
            assert event.call_id in event.depends_on
            assert event.status in {"ok", "error"}
            completed.add(event.call_id)
        else:
            assert event.call_id is event.status is None


# Columns are FF, FT, TF, TT in that order.
TRUTH = {
    "same": (True, False, False, True),
    "flip": (False, True, True, False),
    "positive_to_negative": (False, False, True, False),
    "negative_to_positive": (False, True, False, False),
    "always_positive": (False, False, False, True),
    "always_negative": (True, False, False, False),
}


def outcome(relation, before, after):
    if before is None or after is None:
        return "unresolved"
    return "pass" if TRUTH[relation][2 * before + after] else "violation"


def check_evidence(evidence, original, mutant):
    assert evidence.predicate == "any_recorded_tool_error"
    assert evidence.source == "trace-v1:tool_result.status"
    assert (evidence.original, evidence.mutant) == (original, mutant)
    for side, label in [(original, evidence.expected_before), (mutant, evidence.expected_after)]:
        statuses = [e.status for e in side.events if e.kind == "tool_result"]
        assert label is ("error" in statuses)


def renamed(events):
    # One more underscore than the longest run immediately following "mut".
    suffixes = [e.id[3:] for e in events if e.id.startswith("mut")]
    length = max((len(s) - len(s.lstrip("_")) for s in suffixes), default=0)
    mapping = {e.id: "mut" + "_" * (length + 1) + e.id for e in events}
    return tuple(replace(e, id=mapping[e.id], call_id=mapping.get(e.call_id),
                         depends_on=tuple(mapping[p] for p in e.depends_on)) for e in events)
