"""Real parser projection and engine boundary checks."""
from copy import deepcopy
import json

import pytest
from hypothesis import given, settings, strategies as st

from mutagenx import (DirectionalResolveSingleError, ErrorWording, RenameIDs,
                       ResolveSingleError, minimize, verify)
from mutagenx.adapters.autofa import convert_item
from mutagenx.adapters.autofa_bridge import DetectorBridge, ProjectionError

trace = pytest.importorskip("autofa.trace")


def fixture():
    return {"response_text": {"steps": [
        {"source": "user", "message": "again"},
        {"source": "user", "message": "again"},
        {"source": "agent", "step_id": 5, "tool_calls": [
            {"name": "read", "id": "a", "arguments": {"x": 1}},
            {"name": "read", "id": "b", "arguments": {"x": 2}}]},
        {"source": "agent", "step_id": 6, "tool_calls": [{"name": "wait", "id": "c"}]},
        {"source": "tool", "call_id": "b", "paired_event_idx": 5, "paired_call_idx": 1,
         "status": "error", "metadata": {"is_error": True}, "observation": "Error: file not found"},
        {"source": "tool", "call_id": "a", "status": "ok", "observation": "unchanged"},
    ], "final_metrics": {"total_steps": 6}}}


def detect(item):
    return any(s.metadata.get("is_error") is True for s in trace.steps(item))


def test_bridge():
    item = fixture()
    saved = deepcopy(item)
    source = convert_item(item)
    bridge = DetectorBridge(detect, source, item)
    assert bridge.project(source.trace) == saved
    renamed, = RenameIDs().generate(source.trace)
    rows = bridge.project(renamed.trace)["response_text"]["steps"]
    assert rows[2]["tool_calls"][1] == {"id": 'mut_"b"', "name": "read", "arguments": {"x": 2}}
    assert rows[4]["call_id"] == 'mut_"b"'
    assert rows[4]["paired_event_idx"] == rows[2]["step_id"] == "mut_5"
    assert rows[5]["call_id"] == rows[2]["tool_calls"][0]["id"]
    assert item == saved
    item["response_text"]["steps"][2]["tool_calls"][1]["arguments"]["x"] = 10
    with pytest.raises(ProjectionError, match="source_mismatch"):
        DetectorBridge(detect, source, item)
    assert bridge.project(source.trace) == saved
    runs = verify(bridge, source.trace, [ErrorWording(), ResolveSingleError(),
                                         DirectionalResolveSingleError(), RenameIDs()])
    assert [(r.before, r.after) for r in runs] == [(True, True), (True, False),
                                                  (True, False), (True, True)]
    assert runs[2].evidence_status == "validated"
    expected = deepcopy(saved)
    expected["response_text"]["steps"][4].update(
        observation="File contents retrieved", status="ok", metadata={"is_error": False})
    assert bridge.project(runs[2].mutation.trace) == expected


def test_deletions():
    item = fixture()
    source = convert_item(item)
    bridge = DetectorBridge(detect, source, item)
    reduced = source.trace.remove({"s1.message", "s3.call1", "s4.call1"})
    blob = bridge.project(reduced)["response_text"]
    assert blob["final_metrics"]["total_steps"] == 3
    message, call, result = blob["steps"]
    assert message["message"] == "again"
    assert call["tool_calls"] == [{"name": "read", "id": "b", "arguments": {"x": 2}}]
    assert result["paired_call_idx"] == 0 and result["call_id"] == "b"
    assert not bridge(source.trace.remove({"s5.result1"}))
    with pytest.raises(ProjectionError):
        bridge.project(source.trace.remove({e.id for e in source.trace.events}))


@pytest.mark.parametrize("strategy", ["greedy", "ddmin"])
@pytest.mark.parametrize("op", [DirectionalResolveSingleError(), ErrorWording()])
def test_minimized(strategy, op):
    item = fixture()
    source = convert_item(item)

    def brittle(item):
        return any(s.observation == "Error: file not found" for s in trace.steps(item))

    fn = brittle if isinstance(op, ErrorWording) else lambda i: not detect(i)
    bridge = DetectorBridge(fn, source, item)
    result, = verify(bridge, source.trace, [op])
    small = minimize(bridge, result, op, strategy=strategy)
    assert small.outcome == result.outcome == "violation"
    assert small.mutation.variant == result.mutation.variant
    assert (small.before, small.after) == (result.before, result.after)
    assert len(small.original.events) == 2
    assert small.evidence_status == result.evidence_status
    assert bridge(small.original) == small.before


def test_unsupported():
    item = {"response_text": {"steps": [{"source": "user", "message": "again"}]}}
    calls = []
    source = convert_item(item)
    bridge = DetectorBridge(lambda i: calls.append(i) or True, source, item)
    run, = verify(bridge, source.trace, [RenameIDs()])
    assert run.outcome == "unresolved"
    assert run.mutant_execution.type_name == "ProjectionError"
    assert len(calls) == 1
    with pytest.raises(ProjectionError):
        DetectorBridge(detect, source, dict(item, actions_text="stale"))
    with pytest.raises(ProjectionError):
        bridge(source.trace.replace_event("s1.message", text="wrong"))


@pytest.mark.parametrize("value,status", [(None, "abstained"), (1, "invalid_return"),
                                           (False, "verdict"), (RuntimeError(), "exception")])
def test_outcomes(value, status):
    item = fixture()
    source = convert_item(item)

    def fn(i):
        if isinstance(value, Exception):
            raise value
        return value

    run, = verify(DetectorBridge(fn, source, item), source.trace, [RenameIDs()])
    assert run.original_execution.status == status
    assert run.detector_calls == (1 if status == "exception" else 2)


@settings(max_examples=15, deadline=None)
@given(st.permutations([1, "1", "mut_1"]))
def test_inline(ids):
    calls = [{"id": k, "name": "f"} for k in ids]
    results = [{"source_call_id": k, "content": "old", "extra": {
        "tool_result_is_error": k == 1, "tool_result_metadata": {
            "raw_tool_result": {"tool_use_id": k, "content": "old", "is_error": k == 1}}}}
               for k in reversed(ids)]
    item = {"response_text": json.dumps({"steps": [
        {"source": "agent", "tool_calls": calls, "observation": {"results": results}}]})}
    source = convert_item(item)
    bridge = DetectorBridge(detect, source, item)
    case, = ResolveSingleError().generate(source.trace)
    row, = json.loads(bridge.project(case.trace)["response_text"])["steps"]
    for entry in row["observation"]["results"]:
        expected = "File contents retrieved" if entry["source_call_id"] == 1 else "old"
        assert entry["content"] == entry["extra"]["tool_result_metadata"]["raw_tool_result"]["content"] == expected
    renamed, = RenameIDs().generate(source.trace)
    row, = json.loads(bridge.project(renamed.trace)["response_text"])["steps"]
    assert len({c["id"] for c in row["tool_calls"]}) == 3
    for call, entry in zip(row["tool_calls"], reversed(row["observation"]["results"])):
        assert call["id"] == entry["source_call_id"]
        assert call["id"] == entry["extra"]["tool_result_metadata"]["raw_tool_result"]["tool_use_id"]


def test_rejected_edit():
    item = fixture()
    source = convert_item(item)
    bridge = DetectorBridge(detect, source, item)
    with pytest.raises(ProjectionError, match="unsupported_edit"):
        bridge(source.trace.replace_event("s5.result1", text="fabricated"))
    assert item == fixture()


def test_unrepresentable_reduction():
    item = {"response_text": {"steps": [
        {"source": "agent", "step_id": 1, "message": "earlier",
         "extra": {"stop_reason": "end_turn"}},
        {"source": "user", "message": "later"}]}}
    source = convert_item(item)
    bridge = DetectorBridge(detect, source, item)
    with pytest.raises(ProjectionError, match="reparse_mismatch"):
        bridge.project(source.trace.remove({"s2.message"}))
    bridge = DetectorBridge(lambda x: trace.steps(x)[0].step_id == 1, source, item)
    result, = verify(bridge, source.trace, [RenameIDs()])
    assert result.outcome == "violation"
    assert minimize(bridge, result, RenameIDs(), max_checks=0) == result
