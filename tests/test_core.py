import json
from pathlib import Path
import pytest
from mutagenx import Event, Trace, ErrorWording, RenameIDs, ResolveSingleError, verify, summarize, minimize
from mutagenx.cli import main

ROOT = Path(__file__).resolve().parents[1]


def sample():
    return Trace.load(ROOT / "examples/trace.json")


def brittle(t):
    return any(e.kind == "tool_result" and "error" in e.text.lower() for e in t.events)


def robust(t):
    return any(e.status == "error" for e in t.events)


def test_round_trip():
    t = sample()
    assert Trace.from_dict(t.to_dict()) == t


@pytest.mark.parametrize("events", [
    (Event("x", "message"), Event("x", "message")),
    (Event("x", "message", depends_on=("y",)), Event("y", "message")),
    (Event("x", "message", depends_on=("x",)),),
    (Event("x", "message"), Event("r", "tool_result", depends_on=("x",), call_id="x", status="ok")),
])
def test_invalid(events):
    with pytest.raises(ValueError):
        Trace(events)


def test_invalid_result():
    with pytest.raises(ValueError):
        Event("r", "tool_result", call_id="c", status="ok")


def test_removal_cascades():
    assert [e.id for e in sample().remove({"call"}).events] == ["context", "note"]


def test_mutations_and_minimization():
    t = sample()
    op = ErrorWording()
    results = verify(brittle, t, [op, RenameIDs(), ResolveSingleError()])
    assert [r.outcome for r in results] == ["violation", "pass", "pass"]
    reduced = minimize(brittle, results[0], op)
    assert [e.id for e in reduced.original.events] == ["call", "result"]
    assert reduced.outcome == "violation"
    assert t.events[2].text == "Error: file not found"
    assert minimize(brittle, results[0], op, max_checks=0) == results[0]


def test_robust_passes():
    assert summarize(verify(robust, sample(), [ErrorWording(), RenameIDs(), ResolveSingleError()])) == {
        "total": 3, "pass": 3, "violation": 0, "unresolved": 0, "pass_rate": 1.0}


def test_rename_preserves_dependencies():
    m = next(iter(RenameIDs().generate(sample())))
    assert m.trace.events[2].call_id == m.trace.events[1].id
    assert m.trace.events[2].depends_on == (m.trace.events[1].id,)


def test_abstention_error_and_invalid_return():
    def crash(_):
        raise RuntimeError("boom")
    for detector in (lambda _: None, crash, lambda _: 1):
        result = verify(detector, sample(), [ErrorWording()])[0]
        assert result.outcome == "unresolved"
        assert summarize([result])["pass_rate"] is None


def test_flip_detects_constant_detector():
    assert verify(lambda _: True, sample(), [ResolveSingleError()])[0].outcome == "violation"


def test_sensitivity_declines_dependent_trace():
    t = Trace(sample().events + (Event("final", "final", depends_on=("result",)),))
    assert list(ResolveSingleError().generate(t)) == []


def test_cli(tmp_path):
    report = tmp_path / "report.json"
    args = ["run", str(ROOT / "examples/trace.json"), "--detector", str(ROOT / "examples/detector.py") + ":brittle", "--report", str(report), "--minimize"]
    assert main(args) == 1
    data = json.loads(report.read_text())
    assert data["summary"]["violation"] == 1
    assert len(data["results"][0]["minimized"]["original"]["events"]) == 2
    assert main(["check", str(ROOT / "examples/trace.json")]) == 0
