"""Independent projection checks, also run through NVIDIA's parser when installed."""
import copy
from email.message import Message
import hashlib
import importlib.util
import json
import sys
from types import SimpleNamespace

import pytest
from hypothesis import given, settings, strategies as st

from mutagenx import Event, RenameIDs, Trace, minimize, verify
from mutagenx.adapters import autofa as adapter
from mutagenx.adapters.autofa import ConversionError, convert_item


def call(key):
    return {"call_id": key, "name": "lookup"}


def agent(*keys):
    return {"step_id": 7, "source": "agent", "tool_calls": [call(k) for k in keys]}


def tool(key, **fields):
    return {"source": "tool", "call_id": key, "observation": "error?", **fields}


def rollout(*steps):
    return {"response_text": {"steps": list(steps)}}


def step_views(item):
    """Minimal stand-ins only for the native fields used by these unit fixtures."""
    return [
        SimpleNamespace(index=i, step_id=row.get("step_id"), source=row.get("source"),
                        message=row.get("message", ""), parts=(), paired_step_index=None,
                        tool_calls=row.get("tool_calls", []), observation_data=row.get("observation"))
        for i, row in enumerate(item["response_text"]["steps"], 1)
    ]


@pytest.fixture
def parser(monkeypatch):
    if sys.version_info >= (3, 12) and importlib.util.find_spec("autofa"):
        return
    stub = SimpleNamespace(steps=step_views, parse=lambda item: {"ok": True})
    monkeypatch.setattr(adapter, "_parser", lambda: (stub, "unit-fixture"))


def test_dependency_boundary(monkeypatch):
    monkeypatch.setattr(adapter, "sys", SimpleNamespace(version_info=(3, 11)))
    with pytest.raises(ImportError, match="3.12"):
        convert_item({})
    monkeypatch.setattr(adapter, "sys", SimpleNamespace(version_info=(3, 12)))

    def missing(_):
        raise adapter.metadata.PackageNotFoundError

    monkeypatch.setattr(adapter.metadata, "distribution", missing)
    with pytest.raises(ImportError, match="Install NVIDIA"):
        convert_item({})
    dist = SimpleNamespace(version="0.1.0", metadata=Message())
    monkeypatch.setattr(adapter.metadata, "distribution", lambda _: dist)
    with pytest.raises(ImportError, match="Unsupported"):
        convert_item({})
    dist.metadata["Project-URL"] = "Homepage, https://github.com/NVIDIA/AutoFA"
    dist.version = "0.2.0"
    with pytest.raises(ImportError, match="Unsupported"):
        convert_item({})


@pytest.mark.usefixtures("parser")
def test_order_and_dependencies():
    item = rollout(
        {"source": "user", "message": "確認"},
        dict(agent("A", "B"), message="Checking"),
        dict(agent("C"), step_id=9),
        tool("B", status="ok", paired_event_idx=7, paired_call_idx=1),
        tool("C", is_error=True), tool("A", is_error=False),
        {"source": "assistant", "message": "Done", "extra": {"stop_reason": "end_turn"}},
    )
    converted = convert_item(item)
    assert converted.trace.events == (
        Event("s1.message", "message", "確認"),
        Event("s2.message", "message", "Checking"),
        Event("s2.call1", "tool_call", "lookup"),
        Event("s2.call2", "tool_call", "lookup"),
        Event("s3.call1", "tool_call", "lookup"),
        Event("s4.result1", "tool_result", "error?", ("s2.call2",), "s2.call2", "ok"),
        Event("s5.result1", "tool_result", "error?", ("s3.call1",), "s3.call1", "error"),
        Event("s6.result1", "tool_result", "error?", ("s2.call1",), "s2.call1", "ok"),
        Event("s7.message", "final", "Done"),
    )
    assert converted.completeness == "unknown"
    assert [m.event_id for m in converted.mapping] == [e.id for e in converted.trace.events]
    assert converted.mapping[2].step_id_sha256 == hashlib.sha256(b"7").hexdigest()
    assert converted.mapping[3].call_id_sha256 == converted.mapping[5].call_id_sha256
    assert converted.mapping[0].source == "user"
    trace = Trace.from_dict(converted.trace.to_dict())
    assert len(trace.remove({"s2.call1"}).events) == 7

    def detector(t):
        return any(e.status == "error" and e.id.startswith("s") for e in t.events)

    operator = RenameIDs()
    result, = verify(detector, trace, [operator])
    reduced = minimize(detector, result, operator)
    assert reduced.outcome == "violation"
    assert reduced.original.events == (trace.events[4], trace.events[6])


@pytest.mark.usefixtures("parser")
def test_incomplete_prefix_and_privacy():
    raw = agent("secret-id")
    raw["tool_calls"][0]["arguments"] = {"key": "secret-token"}
    raw["extra"] = {"cwd": "/secret/path"}
    raw["reasoning_content"] = "secret-thinking"
    item = rollout(raw, {"source": "agent", "message": "still working"})
    item["reward"] = 1
    item["env"] = "secret-value"
    before = copy.deepcopy(item)
    a = convert_item(item)
    assert a == convert_item(item) and item == before
    assert a.open_calls == ("s1.call1",) and a.completeness == "incomplete"
    assert a.warnings == ("open_calls",)
    assert a.trace.events[-1].kind == "message"
    assert "secret" not in json.dumps(a.to_dict())
    text = json.dumps(item["response_text"], indent=2)
    b = convert_item({"trace": text})
    assert b.source_sha256 == a.source_sha256
    assert b.raw_text_sha256 == hashlib.sha256(text.encode()).hexdigest()
    assert a.raw_text_sha256 is None
    assert b.trace == a.trace


@pytest.mark.usefixtures("parser")
def test_inline_results():
    results = [
        {"source_call_id": "b", "content": '{"status":"error"}',
         "extra": {"tool_result_is_error": False}},
        {"source_call_id": "a", "content": "done", "is_error": True},
    ]
    item = rollout(dict(agent("a", "b"), observation={"results": results}))
    a = convert_item(item)
    assert [(e.call_id, e.text, e.status) for e in a.trace.events[2:]] == [
        ("s1.call2", '{"status":"error"}', "ok"), ("s1.call1", "done", "error")]
    for bad in ({"is_error": True}, {"tool_use_id": "a"}):
        results[0]["extra"]["tool_result_metadata"] = {"raw_tool_result": bad}
        with pytest.raises(ConversionError):
            convert_item(item)


@pytest.mark.usefixtures("parser")
@pytest.mark.parametrize("item", [
    {}, rollout(), {"trace": "malformed"}, {"trace": '{"steps":[],"steps":[{}]}'},
    {"trace": {"steps": [agent("a")], "final_metrics": {"total_steps": 2}}},
    {"response_text": [{"role": "assistant", "content": "unknown"}]},
    rollout({"message": "no role"}), rollout({"source": "system", "message": "private"}),
    rollout({"source": "user", "message": [{"type": "image"}]}),
    rollout(dict(agent("a"), length_truncated=True)),
    rollout(dict(agent("a"), parts=[{}])), rollout(dict(agent("a"), streaming=True)),
    rollout(dict(agent("a"), observation={"results": []})),
    rollout(dict(agent("a"), tool_calls=[{"name": "no id"}])),
    rollout(dict(agent("a"), tool_calls=[dict(call("a"), id="b")])),
    rollout(agent("a", "a")), rollout(agent("a"), agent("b")),
    rollout(agent("a"), dict(agent("a"), step_id=8)),
    rollout(agent(True)), rollout(agent(" ")), rollout(agent(None)),
    rollout(tool("a", status="ok"), agent("a")), rollout(agent("a"), tool("b", status="ok")),
    rollout(agent("a"), tool(None, status="ok")),
    rollout(agent("a"), tool("a", status="ok"), tool("a", status="error")),
    rollout(agent("a"), tool("a", status="ok", paired_event_idx=8)),
    rollout(agent("a", "b"), tool("a", status="ok", paired_call_idx=1)),
    rollout(agent("a"), tool("a", status="ok", tool_call_id="b")),
    rollout(agent("a"), tool("a", status="unavailable")),
    rollout(agent("a"), tool("a", status="ok", metadata={"is_error": True})),
    rollout(agent("a"), tool("a", is_error=0)),
    rollout(agent("a"), tool("a", status="ok", observation=["chunk"])),
    rollout(agent("a"), tool("a", status="ok", observation=None)),
    rollout(agent("a"), tool("a", status="ok", truncated=True)),
])
def test_reject_invalid(item):
    with pytest.raises(ConversionError):
        convert_item(item)


@pytest.mark.usefixtures("parser")
def test_missing_status():
    item = rollout(agent("k"), tool("k", observation='{"status":"ok","token":"private"}'))
    item["reward"] = 1
    with pytest.raises(ConversionError) as exc:
        convert_item(item)
    assert (exc.value.code, exc.value.step_index) == ("missing_status", 2)
    assert "private" not in str(exc.value)


@pytest.mark.usefixtures("parser")
@settings(max_examples=35, deadline=None)
@given(st.permutations([1, "1", "δ", 0]), st.text(min_size=1, max_size=32))
def test_permuted_results(keys, text):
    source = [1, "1", "δ", 0]
    item = rollout(agent(*source), *(tool(k, observation=text, is_error=k == 1) for k in keys))
    before = copy.deepcopy(item)
    a = convert_item(item)
    assert [e.call_id for e in a.trace.events[4:]] == [
        f"s1.call{source.index(k) + 1}" for k in keys]
    assert [e.status for e in a.trace.events[4:]] == [
        "error" if k == 1 else "ok" for k in keys]
    assert all(e.text == text for e in a.trace.events[4:])
    assert json.dumps(a.to_dict()) == json.dumps(convert_item(item).to_dict())
    assert item == before


def test_nvidia_parser_integration():
    pytest.importorskip("autofa.trace")
    item = rollout(
        {"source": "agent", "step_id": 3, "tool_calls": [
            {"id": "k", "function": {"name": "search", "arguments": "{}"}}]},
        tool("k", paired_event_idx=3, status="ok"),
    )
    a = convert_item({"response_text": json.dumps(item["response_text"])})
    assert a.upstream_version == "0.1.0"
    assert a.trace.events == (Event("s1.call1", "tool_call", "search"),
                              Event("s2.result1", "tool_result", "error?",
                                    ("s1.call1",), "s1.call1", "ok"))


@pytest.mark.usefixtures("parser")
@pytest.mark.parametrize("item", [
    {"trace": {"steps": (agent("a"),)}},
    dict(rollout(agent("a")), complete=False),
    dict(rollout(agent("a")), execution={"availability": {"events": {"status": "partial"}}}),
    rollout({"source": "agent", "message": "bad\ud800"}),
    rollout({"source": "user", "message": "hi", "step_id": True}),
])
def test_reject_lossy_input(item):
    with pytest.raises(ConversionError):
        convert_item(item)


def test_reject_parser_loss(monkeypatch):
    item = rollout(agent("a"))
    stub = SimpleNamespace(steps=lambda _: [], parse=lambda _: {"ok": True})
    monkeypatch.setattr(adapter, "_parser", lambda: (stub, "unit-fixture"))
    with pytest.raises(ConversionError, match="missing_or_partial_steps"):
        convert_item(item)
    stub.parse = lambda _: {"ok": True, "limitations": ["private"]}
    with pytest.raises(ConversionError, match="parser_limitations"):
        convert_item(item)


@pytest.mark.usefixtures("parser")
@pytest.mark.parametrize("raw,valid", [
    ("one", True), ("other", False),
    ([{"type": "text", "text": "one"}], True),
    ([{"type": "text", "text": "one"}, {"type": "text", "text": "two"}], False),
])
def test_raw_content(raw, valid):
    extra = {"tool_result_is_error": False,
             "tool_result_metadata": {"raw_tool_result": {"content": raw}}}
    result = {"source_call_id": "a", "content": "one", "extra": extra}
    item = rollout(dict(agent("a"), observation={"results": [result]}))
    if valid:
        assert convert_item(item).trace.events[-1].text == "one"
    else:
        with pytest.raises(ConversionError, match="conflicting_content|multipart_result"):
            convert_item(item)


@pytest.mark.usefixtures("parser")
def test_structured_display():
    output = dict(stdout="abc", stderr="xyz", interrupted=False, isImage=False, flag=False)
    details = {"raw_tool_result": {"content": "raw"}, "tool_use_result": output}
    text = 'raw\n\n[stdout]\nabc\n[stderr]\nxyz\n[metadata] {"flag":false}'
    result = {"source_call_id": "a", "content": text, "status": "ok",
              "extra": {"tool_result_metadata": details}}
    item = rollout(dict(agent("a"), observation={"results": [result]}))
    assert convert_item(item).trace.events[-1].text == text
    output["stdout"] = "other"
    with pytest.raises(ConversionError, match="conflicting_content"):
        convert_item(item)


def test_ci_rejects_skips(tmp_path):
    from pathlib import Path
    import runpy

    check = runpy.run_path(str(Path(__file__).with_name("run_autofa.py")))["check_report"]
    report = tmp_path / "report.xml"
    report.write_text('<testsuite><testcase name="test_bridge"><skipped/></testcase>'
                      '<testcase name="test_fable_rollouts"/>'
                      '<testcase name="test_nvidia_parser_integration"/></testsuite>')
    with pytest.raises(SystemExit):
        check(report)
