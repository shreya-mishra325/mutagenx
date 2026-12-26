"""Discriminate declared edits that satisfy the same older witness checks."""
from dataclasses import FrozenInstanceError, replace
from types import SimpleNamespace

import pytest

from mutagenx import (
    DirectionalResolveSingleError, ErrorWording, Event, Mutation, MutationContractError,
    RenameIDs, ResolveSingleError, Trace, minimize, minimize_with_stats, verify,
    verify_with_coverage,
)
from mutagenx.engine import evaluate

SEED = Trace((Event("a", "message"), Event("b", "message")))


def forbidden(trace):
    pytest.fail("unexpected detector invocation")


def edit(trace, text, variant):
    return Mutation("edit", "a", "same", trace.replace_event("a", text=text),
                    "Opaque text", variant=variant)


def detect(trace):
    return bool(trace.events[0].text)


@pytest.mark.parametrize("strategy", ["greedy", "ddmin"])
def test_preserve_second_variant(strategy):
    def generate(trace):
        if any(e.id == "a" for e in trace.events):
            for label in ("A", "B"):
                yield edit(trace, label, f"text.{label}.v1")

    op = SimpleNamespace(name="edit", generate=generate)
    first, witness = verify(detect, SEED, [op])
    assert [(r.before, r.after, r.outcome) for r in (first, witness)] == [
        (False, True, "violation")] * 2
    calls = []

    def record(trace):
        calls.append(trace.events[0].text)
        return detect(trace)

    reduced, work = minimize_with_stats(record, witness, op, strategy=strategy, max_checks=1)
    assert reduced.original == Trace(SEED.events[:1])
    assert reduced.mutation.trace.events[0].text == "B"
    assert reduced.mutation.variant == witness.mutation.variant == "text.B.v1"
    assert calls == ["", "B"]
    assert (work.generated_candidates, work.evaluated_candidates, work.detector_calls) == (2, 1, 2)
    assert reduced.to_dict(include_variant=True)["variant"] == "text.B.v1"
    assert "variant" not in reduced.to_dict()


@pytest.mark.parametrize("initial,other", [("v1", "v2"), ("v1", None), (None, "v1")])
@pytest.mark.parametrize("strategy", ["greedy", "ddmin"])
def test_only_variant_differs(initial, other, strategy):
    witness = evaluate(detect, SEED, edit(SEED, "B", initial))
    op = SimpleNamespace(name="edit", generate=lambda t: [edit(t, "B", other)])
    assert minimize(forbidden, witness, op, strategy=strategy, max_checks=1) is witness


def test_unidentified_legacy_edits_still_match():
    witness = evaluate(detect, SEED, edit(SEED, "B", None))
    op = SimpleNamespace(name="edit", generate=lambda t: [edit(t, "A", None)])
    result = minimize(detect, witness, op, max_checks=1)
    assert result.mutation.trace.events[0].text == "A"
    assert result.to_dict(include_variant=True)["variant"] is None


@pytest.mark.parametrize("value", ["", " a", "abc\n", "a/b", "a..b", "ä", "a"*129,
                                   True, 1, [], {}, type("Label", (str,), {})("abc")])
def test_invalid_variants(value):
    with pytest.raises(MutationContractError):
        edit(SEED, "A", value)


def test_corrupt_variant_validated_before_comparison():
    witness = evaluate(detect, SEED, edit(SEED, "B", "v1"))
    with pytest.raises(FrozenInstanceError):
        witness.mutation.variant = "v2"
    bad = edit(Trace(SEED.events[:1]), "B", "v1")
    object.__setattr__(bad, "variant", [])
    operator = SimpleNamespace(name="edit", generate=lambda t: [bad])
    with pytest.raises(MutationContractError):
        minimize(forbidden, witness, operator, max_checks=1)


def test_builtins_dynamic_parameters_and_directional_evidence():
    seed = Trace((Event("c", "tool_call"),
                  Event("r", "tool_result", "Error: file not found", ("c",), "c", "error"),
                  Event("mut_extra", "message")))
    ops = [ErrorWording(), RenameIDs(), ResolveSingleError(), DirectionalResolveSingleError()]
    cases = [next(iter(op.generate(seed))) for op in ops]
    assert [m.variant for m in cases] == [
        "file-not-found-exception.v1", "fresh-prefix.v1", "any-error.file-retrieved.v1",
        "any-error.file-retrieved.v1"]
    for op, case in zip(ops, cases):
        small, = op.generate(seed.remove({"mut_extra"}))
        assert small.variant == case.variant
    assert cases[1].trace.events[0].id == "mut__c"
    renamed, = ops[1].generate(seed.remove({"mut_extra"}))
    assert renamed.trace.events[0].id == "mut_c"
    rejected = evaluate(forbidden, seed, replace(cases[-1], variant="other"))
    assert rejected.evidence_status == "rejected"

    def detector(t):
        return False

    for strategy in ("greedy", "ddmin"):
        witness = evaluate(detector, seed, cases[-1])
        result = minimize(detector, witness, ops[-1], strategy=strategy)
        assert len(result.original.events) == 2
        assert result.mutation.variant == cases[-1].variant
        assert result.evidence_status == "validated"
        assert result.mutation.evidence.original == result.original


@pytest.mark.parametrize("reason", ["", "ALL", "bad text", "a__b", "abc_", "x"*65, "é",
                                    0, False, {}, [], type("Label", (str,), {})("absent")])
@pytest.mark.parametrize("run", [verify, verify_with_coverage])
def test_bad_reason_codes(reason, run):
    op = SimpleNamespace(name="edit", generate=lambda t: [],
                         non_applicability_reason=lambda t: reason)
    with pytest.raises(MutationContractError):
        run(forbidden, SEED, [op])


@pytest.mark.parametrize("hook", ["missing_target", lambda t: "missing_target"])
def test_invalid_or_contradictory_reason(hook):
    op = SimpleNamespace(name="edit", generate=lambda t: [edit(t, "A", "v1")],
                         non_applicability_reason=hook)
    for run in (verify, verify_with_coverage):
        with pytest.raises(MutationContractError):
            run(forbidden, SEED, [op])
    witness = evaluate(detect, SEED, edit(SEED, "A", "v1"))
    with pytest.raises(MutationContractError):
        minimize(forbidden, witness, op)


def test_custom_reasons_single_pass_and_fallback():
    log = []

    class Custom:
        name = "rename-ids"

        def __init__(self, reason, applicable=False):
            self.reason = reason
            self.applicable = applicable

        def non_applicability_reason(self, trace):
            log.append("reason")
            return self.reason

        def generate(self, trace):
            log.append("generate")
            if self.applicable:
                yield replace(edit(trace, "A", "v1"), operator=self.name)

    missing = Custom("missing_attachment")
    requests = [missing, Custom(None, True), Custom(None), missing]

    def detector(t):
        log.append("detect")
        return None

    results, coverage = verify_with_coverage(detector, SEED, requests)
    assert log == ["reason", "generate"] * 2 + ["detect"] * 2 + ["reason", "generate"] * 2
    assert len(results) == 1 and results[0].outcome == "unresolved"
    assert [row["reason"] for row in coverage["operators"]] == [
        "missing_attachment", None, "no_mutations", "missing_attachment"]
    assert coverage["operator_applicability_rate"] == 0.25
    assert coverage["decisive_evaluation_rate"] == 0
