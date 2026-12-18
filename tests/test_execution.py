"""Per-trace detector execution and compatibility of pair-level reports."""
from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path

import pytest

from mutagenx import (
    DetectorExecution, DirectionalResolveSingleError, ErrorWording, RenameIDs,
    Result, Trace, minimize, verify_with_coverage,
)
from mutagenx.cli import main
from mutagenx.engine import evaluate

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TRACE = Trace.load(EXAMPLES / "trace.json")
WORDING = ErrorWording()
MUTATION, = WORDING.generate(TRACE)


@pytest.mark.parametrize("before, after, first, second, outcome", [
    (True, True, "verdict", "verdict", "pass"),
    (False, True, "verdict", "verdict", "violation"),
    (None, False, "abstained", "verdict", "unresolved"),
    (True, None, "verdict", "abstained", "unresolved"),
    (None, None, "abstained", "abstained", "unresolved"),
    (0, True, "invalid_return", "verdict", "unresolved"),
    (False, 1, "verdict", "invalid_return", "unresolved"),
    (None, "yes", "abstained", "invalid_return", "unresolved"),
])
def test_return_values_and_call_order(before, after, first, second, outcome):
    calls = []

    def detector(trace):
        calls.append(trace)
        return before if trace is TRACE else after

    result = evaluate(detector, TRACE, MUTATION)
    assert result.outcome == outcome
    for execution, status, value in [
        (result.original_execution, first, before), (result.mutant_execution, second, after)
    ]:
        assert execution.status == status
        assert execution.verdict is (value if status == "verdict" else None)
        assert execution.type_name == (type(value).__name__ if status == "invalid_return" else None)
        assert execution.prevented_by is None
    result.to_dict(diagnostics=True)
    assert calls == [TRACE, MUTATION.trace]


def test_execution_is_immutable_and_old_result_constructor_remains_usable():
    result = evaluate(lambda _: False, TRACE, MUTATION)
    with pytest.raises(FrozenInstanceError):
        result.original_execution.verdict = True
    manual = Result(TRACE, MUTATION, False, False, "pass")
    assert manual.to_dict() == result.to_dict()
    assert manual.to_dict(diagnostics=True)["diagnostics"] == {"original": None, "mutant": None}


def test_original_exception_prevents_mutant_and_does_not_format_exception():
    class UnprintableError(Exception):
        def __str__(self):
            pytest.fail("exception message accessed")

    calls = []

    def detector(trace):
        calls.append(trace)
        raise UnprintableError("secret")

    result = evaluate(detector, TRACE, MUTATION)
    assert calls == [TRACE]
    assert result.outcome == "unresolved"
    assert result.to_dict(diagnostics=True)["diagnostics"] == {
        "original": {"status": "exception", "verdict": None,
                     "type_name": "UnprintableError", "prevented_by": None},
        "mutant": {"status": "prevented", "verdict": None,
                   "type_name": None, "prevented_by": "original_exception"},
    }


@pytest.mark.parametrize("value, expected", [
    (False, DetectorExecution("verdict", verdict=False)),
    (None, DetectorExecution("abstained")),
    (1, DetectorExecution("invalid_return", type_name="int")),
])
def test_mutant_exception_preserves_original_execution(value, expected):
    calls = []

    def detector(trace):
        calls.append(trace)
        if trace is TRACE:
            return value
        raise TypeError("private details")

    result = evaluate(detector, TRACE, MUTATION)
    assert calls == [TRACE, MUTATION.trace]
    assert result.outcome == "unresolved"
    assert result.before is result.after is None
    assert result.reason == "detector raised an exception"
    assert result.original_execution == expected
    assert result.mutant_execution == DetectorExecution("exception", type_name="TypeError")
    assert "private details" not in json.dumps(result.to_dict(diagnostics=True))


def test_invalid_value_is_never_formatted_or_serialized():
    class Invalid:
        def __repr__(self):
            pytest.fail("invalid return formatted")

    result = evaluate(lambda _: Invalid(), TRACE, MUTATION)
    assert result.outcome == "unresolved"
    assert "Invalid" not in json.dumps(result.to_dict())
    assert result.to_dict(diagnostics=True)["diagnostics"]["original"]["type_name"] == "Invalid"
    json.dumps(result.to_dict(diagnostics=True))


@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize("failing_trace", [TRACE, MUTATION.trace])
def test_control_flow_exceptions_propagate(error, failing_trace):
    def detector(trace):
        if trace is failing_trace:
            raise error
        return True

    with pytest.raises(error):
        evaluate(detector, TRACE, MUTATION)


def test_rejected_evidence_prevents_both_calls():
    mutation, = DirectionalResolveSingleError().generate(TRACE)
    result = evaluate(lambda _: pytest.fail("detector called"), TRACE, replace(mutation, evidence=None))
    assert result.evidence_status == "rejected"
    assert result.outcome == "unresolved"
    assert result.original_execution == result.mutant_execution == DetectorExecution(
        "prevented", prevented_by="evidence_rejected"
    )
    assert "evidence" not in result.to_dict(diagnostics=True)


def test_coverage_counts_pairs_even_when_original_raises():
    calls = []

    def detector(trace):
        calls.append(trace)
        if len(calls) == 1:
            raise RuntimeError
        return False

    results, coverage = verify_with_coverage(detector, TRACE, [WORDING, RenameIDs()])
    assert [r.outcome for r in results] == ["unresolved", "pass"]
    assert results[0].mutant_execution.status == "prevented"
    assert coverage["generated_mutations"] == 2
    assert coverage["decisive_evaluation_rate"] == 0.5
    assert [row["unresolved"] for row in coverage["operators"]] == [1, 0]
    assert calls == [TRACE, TRACE, results[1].mutation.trace]


def test_minimization_rejects_candidate_with_mutant_exception():
    calls = []

    def detector(trace):
        original_wording = any(e.text == "Error: file not found" for e in trace.events)
        calls.append((len(trace.events), original_wording))
        if len(trace.events) == 3 and not original_wording:
            raise ValueError
        return original_wording

    initial = evaluate(detector, TRACE, MUTATION)
    assert initial.outcome == "violation"
    assert minimize(detector, initial, WORDING, max_checks=1) is initial
    assert calls == [(4, True), (4, False), (3, True), (3, False)]


def test_cli_diagnostics_include_minimized_pair_and_preserve_legacy_output(tmp_path, capsys):
    path = tmp_path / "report.json"
    args = ["run", str(EXAMPLES / "trace.json"), "--detector",
            f"{EXAMPLES / 'detector.py'}:brittle", "--minimize"]
    assert main([*args, "--report", str(path)]) == 1
    legacy = (EXAMPLES / "brittle-report.json").read_bytes()
    assert path.read_bytes() == legacy
    summary = capsys.readouterr().out

    assert main([*args, "--diagnostics", "--report", str(path)]) == 1
    assert capsys.readouterr().out == summary
    assert main([*args, "--diagnostics"]) == 1
    assert capsys.readouterr().out.encode() == path.read_bytes()
    data = json.loads(path.read_bytes())
    for row in [*data["results"], data["results"][0]["minimized"]]:
        diagnostics = row.pop("diagnostics")
        assert diagnostics["original"]["verdict"] is row["before"]
        assert diagnostics["mutant"]["verdict"] is row["after"]
    assert data == json.loads(legacy)


@pytest.mark.parametrize("flags", [[], ["--diagnostics"]])
def test_cli_exception_redaction_and_coverage(tmp_path, capsys, flags):
    path = tmp_path / "report.json"
    source = tmp_path / "detector.py"
    source.write_text("def fail(trace): raise RuntimeError('sensitive message')\n")
    assert main(["run", str(EXAMPLES / "trace.json"), "--detector", f"{source}:fail",
                 "--report", str(path), "--coverage", *flags]) == 2
    streams = capsys.readouterr()
    text = path.read_text()
    assert not streams.err
    assert "sensitive message" not in text + streams.out
    assert "Traceback" not in text + streams.out
    assert ("RuntimeError" in text) == bool(flags)
    data = json.loads(text)
    assert data["coverage"]["decisive_evaluation_rate"] == 0
    assert data["summary"]["unresolved"] == 2
    assert all(("diagnostics" in row) == bool(flags) for row in data["results"])
