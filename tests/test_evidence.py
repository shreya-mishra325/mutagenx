import json
from dataclasses import replace
from pathlib import Path

import pytest

from mutagenx import (
    DirectionalResolveSingleError,
    Event,
    Mutation,
    ResolveSingleError,
    Trace,
    minimize,
    summarize,
    verify,
)
from mutagenx.cli import main
from mutagenx.engine import evaluate
from mutagenx.evidence import has_recorded_tool_error, tool_error_evidence

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TRACE = Trace.load(EXAMPLES / "trace.json")
OP = DirectionalResolveSingleError()


def detects_error(trace):
    return any(event.status == "error" for event in trace.events)


def inverted(trace):
    return not detects_error(trace)


def crash(trace):
    raise RuntimeError("detector failed")


def unexpected_call(trace):
    pytest.fail("detector ran without valid evidence")


def test_reference_uses_structured_results_only():
    misleading = TRACE.replace_event("result", text="Everything worked")
    ok = TRACE.replace_event("result", status="ok")  # Error text is unchanged.
    assert has_recorded_tool_error(misleading) is True
    assert has_recorded_tool_error(ok) is False
    assert has_recorded_tool_error(Trace(())) is False
    assert has_recorded_tool_error(TRACE.remove({"result"})) is False
    assert has_recorded_tool_error(Trace((Event("m", "message", "error"),))) is False


def test_oracle_reads_each_side_independently():
    reworded = TRACE.replace_event("result", text="Still missing")
    unchanged = tool_error_evidence(TRACE, reworded)
    assert unchanged.expected_before is True and unchanged.expected_after is True

    ok = TRACE.replace_event("result", status="ok")
    reverse = tool_error_evidence(ok, TRACE)
    assert reverse.expected_before is False and reverse.expected_after is True


@pytest.mark.parametrize("detector, verdicts, outcome", [
    (detects_error, (True, False), "pass"),
    (inverted, (False, True), "violation"),
    (lambda _: True, (True, True), "violation"),
    (lambda _: False, (False, False), "violation"),
    (lambda _: None, (None, None), "unresolved"),
    (lambda _: 1, (None, None), "unresolved"),
    (lambda t: True if detects_error(t) else None, (True, None), "unresolved"),
    (crash, (None, None), "unresolved"),
])
def test_directional_verification(detector, verdicts, outcome):
    result, = verify(detector, TRACE, [OP])
    assert result.outcome == outcome
    assert result.evidence_status == "validated"
    assert result.to_dict()["evidence_status"] == "validated"
    assert (result.before, result.after) == verdicts
    assert result.mutation.relation == "positive_to_negative"
    evidence = result.mutation.evidence
    assert evidence.original == TRACE
    assert evidence.mutant == TRACE.replace_event(
        "result", status="ok", text="File contents retrieved"
    )
    assert evidence.expected_before is True
    assert evidence.expected_after is False
    row = result.to_dict()["evidence"]
    assert row["predicate"] == "any_recorded_tool_error"
    assert row["source"] == "trace-v1:tool_result.status"
    assert row["assumptions"]
    assert row["expected_before"] is True and row["expected_after"] is False


@pytest.mark.parametrize("relation, outcome", [
    ("positive_to_negative", "pass"),
    ("negative_to_positive", "violation"),
    ("always_positive", "violation"),
    ("always_negative", "violation"),
])
def test_caller_asserted_directional_relation(relation, outcome):
    class CustomOperator:
        name = "custom"

        def generate(self, trace):
            mutant = trace.replace_event("result", status="ok")
            yield Mutation(self.name, "result", relation, mutant, "caller expectation")

    result, = verify(detects_error, TRACE, [CustomOperator()])
    assert result.outcome == outcome
    assert result.evidence_status == "caller_asserted"
    row = result.to_dict()
    assert row["evidence_status"] == "caller_asserted"
    assert "evidence" not in row


@pytest.mark.parametrize("changes", [
    {"expected_before": False},
    {"expected_after": True},
    {"expected_before": 1},
    {"expected_after": 0},
    {"expected_before": None},
    {"source": ""},
    {"source": "detector output"},
    {"predicate": "agent_failure"},
    {"assumptions": ""},
])
def test_invalid_evidence_is_unresolved(changes):
    mutation, = OP.generate(TRACE)
    altered = replace(mutation, evidence=replace(mutation.evidence, **changes))
    result = evaluate(unexpected_call, TRACE, altered)
    assert result.outcome == "unresolved"
    assert result.evidence_status == "rejected"
    assert result.to_dict()["evidence_status"] == "rejected"
    assert result.mutation.evidence is None
    assert result.before is result.after is None
    assert result.reason and "evidence" not in result.to_dict()
    assert summarize([result])["pass_rate"] is None


@pytest.mark.parametrize("changes", [
    {"evidence": None},
    {"relation": "flip"},
    {"relation": "negative_to_positive"},
    {"operator": "resolve-single-error"},
    {"target": "note"},
    {"assumption": "proves recovery"},
])
def test_contract_mismatch_skips_detector(changes):
    mutation, = OP.generate(TRACE)
    result = evaluate(unexpected_call, TRACE, replace(mutation, **changes))
    assert result.outcome == "unresolved"
    assert result.evidence_status == "rejected"
    assert result.to_dict()["evidence_status"] == "rejected"
    assert "evidence" not in result.to_dict()


def test_pair_binding_and_edit_validation():
    mutation, = OP.generate(TRACE)
    different = TRACE.replace_event("note", text="Different input")
    other, = OP.generate(different)
    # Identical status labels and target IDs do not make the evidence transferable.
    for evidence in (
        other.evidence,
        replace(mutation.evidence, original=different),
        replace(mutation.evidence, mutant=other.trace),
    ):
        stale = replace(mutation, evidence=evidence)
        assert evaluate(unexpected_call, TRACE, stale).outcome == "unresolved"

    # Even correct labels do not justify an unrelated edit.
    altered = mutation.trace.replace_event("context", text="Unrelated edit")
    case = replace(mutation, trace=altered, evidence=tool_error_evidence(TRACE, altered))
    assert evaluate(unexpected_call, TRACE, case).outcome == "unresolved"


@pytest.mark.parametrize("trace", [
    Trace(()),
    TRACE.replace_event("result", status="ok"),
    Trace(TRACE.events + (Event("dependent", "final", depends_on=("result",)),)),
    Trace(TRACE.events + (
        Event("other", "tool_call"),
        Event("second", "tool_result", depends_on=("other",), call_id="other", status="error"),
    )),
])
def test_inapplicable_resolution(trace):
    assert verify(unexpected_call, trace, [OP]) == []


def test_reduction_reestablishes_the_contract():
    initial, = verify(inverted, TRACE, [OP])
    reduced = minimize(inverted, initial, OP)
    assert reduced.original == TRACE.remove({"context", "note"})
    assert reduced.outcome == "violation"
    assert (reduced.before, reduced.after) == (False, True)
    assert reduced.mutation.target == "result"
    assert reduced.mutation.relation == "positive_to_negative"
    evidence = reduced.mutation.evidence
    assert evidence is not initial.mutation.evidence
    assert evidence.original == reduced.original
    assert evidence.mutant == reduced.mutation.trace
    assert evidence.predicate == initial.mutation.evidence.predicate
    assert evidence.expected_before is True and evidence.expected_after is False


def test_reduction_rejects_invalid_initial_evidence():
    initial, = verify(inverted, TRACE, [OP])
    invalid = replace(initial, mutation=replace(initial.mutation, evidence=None))
    with pytest.raises(ValueError, match="evidence"):
        minimize(unexpected_call, invalid, OP, max_checks=0)


@pytest.mark.parametrize("change", ["stale", "missing", "predicate", "downgrade"])
def test_reduction_rejects_evidence_drift(change):
    initial, = verify(inverted, TRACE, [OP])

    class ChangedOperator:
        name = OP.name

        def generate(self, trace):
            for case in OP.generate(trace):
                if change == "stale":
                    yield replace(case, evidence=initial.mutation.evidence)
                elif change == "missing":
                    yield replace(case, evidence=None)
                elif change == "predicate":
                    yield replace(case, evidence=replace(case.evidence, predicate="other"))
                else:
                    yield replace(case, operator="other", evidence=None)

    assert minimize(unexpected_call, initial, ChangedOperator()) == initial


def test_relative_operator_and_existing_report(tmp_path):
    relative, directional = verify(inverted, TRACE, [ResolveSingleError(), OP])
    assert relative.mutation.trace == directional.mutation.trace
    assert relative.mutation.relation == "flip"
    assert relative.outcome == "pass" and directional.outcome == "violation"
    assert relative.evidence_status is None
    assert "evidence_status" not in relative.to_dict()
    assert "evidence" not in relative.to_dict()

    report = tmp_path / "report.json"
    args = ["run", str(EXAMPLES / "trace.json"), "--report", str(report), "--detector"]
    assert main([*args, f"{EXAMPLES / 'detector.py'}:brittle", "--minimize"]) == 1
    assert report.read_bytes() == (EXAMPLES / "brittle-report.json").read_bytes()
    assert main([*args, f"{EXAMPLES / 'detector.py'}:robust", "--any-error-contract"]) == 0
    rows = json.loads(report.read_text())["results"]
    assert [row["relation"] for row in rows] == ["same", "same", "flip"]
    assert all("evidence" not in row for row in rows)
    assert all("evidence_status" not in row for row in rows)


def test_directional_cli(tmp_path):
    detector = tmp_path / "detector.py"
    detector.write_text("def constant(trace): return False\n")
    report = tmp_path / "report.json"
    args = ["run", str(EXAMPLES / "trace.json"), "--detector", f"{detector}:constant",
            "--directional-any-error", "--minimize", "--report", str(report)]
    assert main(args) == 1
    row, = json.loads(report.read_text())["results"]
    assert row["relation"] == "positive_to_negative"
    assert row["evidence_status"] == row["minimized"]["evidence_status"] == "validated"
    assert row["minimized"]["evidence"] == row["evidence"]
    assert len(row["minimized"]["original"]["events"]) == 2
    with pytest.raises(SystemExit) as exc:
        main([*args, "--any-error-contract"])
    assert exc.value.code == 2

    path = tmp_path / "no-error.json"
    path.write_text(json.dumps(TRACE.remove({"result"}).to_dict()))
    assert main(["run", str(path), *args[2:]]) == 2
    assert json.loads(report.read_text())["results"] == []
