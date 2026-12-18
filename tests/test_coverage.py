import json
from dataclasses import replace
from pathlib import Path

import pytest

from mutagenx import (
    DirectionalResolveSingleError,
    ErrorWording,
    Event,
    Mutation,
    RenameIDs,
    ResolveSingleError,
    Trace,
    summarize,
    verify,
    verify_with_coverage,
)
from mutagenx.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TRACE = Trace.load(EXAMPLES / "trace.json")
MESSAGE = Trace((Event("m", "message"),))
TWO_ERRORS = Trace(TRACE.events + (
    Event("c2", "tool_call"),
    Event("r2", "tool_result", text="Error: file not found",
          depends_on=("c2",), call_id="c2", status="error"),
))


def unexpected_call(trace):
    pytest.fail("detector should not run")


def test_no_requests():
    results, coverage = verify_with_coverage(unexpected_call, TRACE, [])
    assert results == []
    assert coverage == {
        "requested_operators": 0,
        "applicable_operators": 0,
        "non_applicable_operators": 0,
        "generated_mutations": 0,
        "decisive_evaluation_rate": None,
        "operator_applicability_rate": None,
        "operators": [],
    }


def test_empty_trace():
    operators = [ErrorWording(), RenameIDs(), ResolveSingleError(), DirectionalResolveSingleError()]
    results, coverage = verify_with_coverage(unexpected_call, Trace(()), operators)
    assert results == []
    assert summarize(results)["pass_rate"] is None
    assert coverage["requested_operators"] == coverage["non_applicable_operators"] == 4
    assert coverage["applicable_operators"] == coverage["generated_mutations"] == 0
    assert coverage["operator_applicability_rate"] == 0.0
    assert coverage["decisive_evaluation_rate"] is None
    assert coverage["operators"] == [
        {"operator": op.name, "applicable": False, "generated_mutations": 0,
         "pass": 0, "violation": 0, "unresolved": 0, "reason": "empty_trace"}
        for op in operators
    ]


@pytest.mark.parametrize("trace, reason", [
    (MESSAGE, "no_tool_errors"),
    (TRACE.replace_event("result", status="ok"), "no_tool_errors"),
    (TWO_ERRORS, "multiple_tool_errors"),
    (Trace(TRACE.events + (Event("f", "final", depends_on=("result",)),)),
     "error_has_dependents"),
])
def test_resolution_reasons(trace, reason):
    ops = [ResolveSingleError(), DirectionalResolveSingleError()]
    results, coverage = verify_with_coverage(unexpected_call, trace, ops)
    assert results == []
    assert [row["reason"] for row in coverage["operators"]] == [reason, reason]


@pytest.mark.parametrize("trace, reason", [
    (MESSAGE, "no_tool_errors"),
    (TRACE.replace_event("result", text="Permission denied"), "no_matching_error_wording"),
])
def test_wording_reason(trace, reason):
    results, coverage = verify_with_coverage(unexpected_call, trace, [ErrorWording()])
    assert results == []
    assert coverage["operators"][0]["reason"] == reason


def test_mixed_applicability_and_decisiveness():
    def detector(trace):
        if trace.events[0].id.startswith("mut_"):
            return None
        return any(e.text == "FileNotFoundException" and e.id == "result" for e in trace.events)

    operators = [ErrorWording(), ResolveSingleError(), RenameIDs()]
    results, coverage = verify_with_coverage(detector, TWO_ERRORS, operators)
    assert results == verify(detector, TWO_ERRORS, operators)
    assert [r.outcome for r in results] == ["violation", "pass", "unresolved"]
    assert summarize(results)["pass_rate"] == 0.5
    assert coverage == {
        "requested_operators": 3,
        "applicable_operators": 2,
        "non_applicable_operators": 1,
        "generated_mutations": 3,
        "decisive_evaluation_rate": 2 / 3,
        "operator_applicability_rate": 2 / 3,
        "operators": [
            {"operator": "error-wording", "applicable": True, "generated_mutations": 2,
             "pass": 1, "violation": 1, "unresolved": 0, "reason": None},
            {"operator": "resolve-single-error", "applicable": False, "generated_mutations": 0,
             "pass": 0, "violation": 0, "unresolved": 0, "reason": "multiple_tool_errors"},
            {"operator": "rename-ids", "applicable": True, "generated_mutations": 1,
             "pass": 0, "violation": 0, "unresolved": 1, "reason": None},
        ],
    }


def test_rejected_evidence_is_generated_but_unresolved():
    class MissingEvidence:
        name = DirectionalResolveSingleError.name

        def generate(self, trace):
            for mutation in DirectionalResolveSingleError().generate(trace):
                yield replace(mutation, evidence=None)

    results, coverage = verify_with_coverage(unexpected_call, TRACE, [MissingEvidence()])
    assert results[0].evidence_status == "rejected"
    assert coverage["operator_applicability_rate"] == 1.0
    assert coverage["decisive_evaluation_rate"] == 0.0
    assert summarize(results)["pass_rate"] is None
    row, = coverage["operators"]
    assert row["applicable"] is True and row["reason"] is None
    assert row["generated_mutations"] == row["unresolved"] == 1


def test_custom_requests_are_counted_in_order_without_replaying():
    calls = []

    class Custom:
        name = "error-wording"  # A name collision must not imply built-in semantics.

        def __init__(self, count):
            self.count = count

        def generate(self, trace):
            calls.append(("generate", self.count))
            for index in range(self.count):
                mutant = trace.replace_event("m", text=str(index))
                yield Mutation(self.name, "m", "same", mutant, "test")

    def detector(trace):
        calls.append(("detect", trace.events[0].text))
        return True

    results, coverage = verify_with_coverage(detector, MESSAGE, [Custom(0), Custom(2)])
    assert calls == [
        ("generate", 0), ("generate", 2),
        ("detect", ""), ("detect", "0"), ("detect", ""), ("detect", "1"),
    ]
    first, second = coverage["operators"]
    assert first["reason"] == "no_mutations" and second["reason"] is None
    assert second["pass"] == len(results) == 2
    assert coverage["requested_operators"] == 2
    assert coverage["operator_applicability_rate"] == 0.5
    assert coverage["decisive_evaluation_rate"] == 1.0


def test_generator_error_is_not_non_applicability():
    class Broken:
        name = "broken"

        def generate(self, trace):
            raise RuntimeError("cannot generate")

    with pytest.raises(RuntimeError, match="cannot generate"):
        verify_with_coverage(unexpected_call, TRACE, [Broken()])


def test_extended_report_is_deterministic_and_excludes_reduction(tmp_path, capsys):
    report = tmp_path / "report.json"
    args = ["run", str(EXAMPLES / "trace.json"), "--detector",
            f"{EXAMPLES / 'detector.py'}:brittle", "--minimize", "--report", str(report)]
    assert main(args) == 1
    legacy = report.read_bytes()
    assert legacy == (EXAMPLES / "brittle-report.json").read_bytes()
    capsys.readouterr()

    assert main([*args, "--coverage"]) == 1
    extended = report.read_bytes()
    data = json.loads(extended)
    assert json.loads(capsys.readouterr().out) == {
        "summary": data["summary"], "coverage": data["coverage"],
    }
    assert data.pop("coverage")["generated_mutations"] == 2
    assert data == json.loads(legacy)
    assert main([*args, "--coverage"]) == 1
    assert report.read_bytes() == extended


def test_cli_partial_and_zero_coverage(tmp_path, capsys):
    trace = tmp_path / "trace.json"
    trace.write_text(json.dumps(MESSAGE.to_dict()))
    args = ["run", str(trace), "--detector", f"{EXAMPLES / 'detector.py'}:robust", "--coverage"]
    assert main([*args, "--any-error-contract"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["summary"]["pass_rate"] == 1.0
    assert output["coverage"]["operator_applicability_rate"] == 1 / 3
    assert main([*args, "--directional-any-error"]) == 2
    output = json.loads(capsys.readouterr().out)
    assert output["coverage"]["operators"][0]["reason"] == "no_tool_errors"
    assert output["coverage"]["decisive_evaluation_rate"] is None
