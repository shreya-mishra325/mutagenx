# Counterexample minimization

`minimize(detector, result, operator, *, max_checks=1000)` returns a `Result`. Supply a violation, the same detector and the generating operator.

At entry the reducer captures the requested name and checks the [original and mutant](mutation-contracts.md#runtime-validation). The result must name that operator, report a violation and contain two exact Boolean verdicts that violate its relation. Any supplied execution records must confirm those verdicts. The reducer validates the evidence and checks any supplied evidence status. Legacy results may omit diagnostics and status.

An inconsistent witness or negative budget raises `ValueError`. Structural contract errors raise its subclass `MutationContractError`. A zero budget still validates the witness, then returns it unchanged. Entry validation never calls the detector.

## Search algorithm

1. Start with the supplied result as the current witness.
2. Visit events of its original trace in reverse order. For each event, [remove it and all recorded descendants](trace-model.md#validation-and-deletion).
3. Charge one check for the smaller candidate. Regenerate cases on it using the supplied operator. Validate each visited case structurally, including the requirement that it change the candidate trace. A malformed case raises immediately.
4. Skip any valid case with a different operator name, target or relation before detector execution. Continue through the generator until a matching case produces a violation with the initial ordered pair `(before, after)`. Accept that case and restart the reverse scan. If none qualify, continue to the next deletion.
5. Return the current witness after a full unsuccessful scan or when the budget runs out.

Matching the ordered pair prevents a change from `(True, False)` to `(False, True)` from being mistaken for the same invariance failure. The reducer never edits just the mutant.

## Worked example

```python
from examples.detector import brittle
from mutagenx import ErrorWording, Trace, minimize, verify

operator = ErrorWording()
trace = Trace.load("examples/trace.json")
failure, = verify(brittle, trace, [operator])
reduced = minimize(brittle, failure, operator, max_checks=4)
assert [e.id for e in reduced.original.events] == ["call", "result"]
assert (reduced.before, reduced.after) == (True, False)
```

| Check | Event removed | Outcome |
| --- | --- | --- |
| 1 | `note` | Accepted. The wording violation persists. |
| 2 | `result` | Rejected. The target is gone. |
| 3 | `call` | Rejected. Its removal also deletes the result. |
| 4 | `context` | Accepted. The call and result remain. |

Checks 2 and 3 consume budget without detector calls. The [sample report](../examples/brittle-report.json) shows the same reduced pair using the default budget.

## Guarantees and bounds

Each acceptance strictly shortens the original. For deterministic, terminating detectors and finite deterministic generation, a complete unsuccessful scan establishes that no single allowed deletion with its descendants preserves the witness under the matching rule. Budget exhaustion gives no such assurance. The result records neither the stop reason nor the number of checks. A smaller valid subset may exist, and unrecorded dependencies can make a reduction misleading.

For an [evidence-backed violation](verification.md#recorded-tool-error-evidence), the reducer validates the initial pair and requires the same operator during search. Each candidate must supply fresh evidence for its reduced original and regenerated mutant. The evaluator checks the same predicate, source, assumptions, edit and direction before calling the detector. Stale, missing or inconsistent evidence cannot justify a reduction.

Matching operator, target, relation and ordered verdicts preserves the witness under this rule. It cannot establish exact transformation-variant identity. A custom generator may change its edit or assumption under the same name. Even the built-in rename prefix can change when a conflicting ID disappears.

For n starting events, the scan lengths sum to at most n(n + 1)/2. The candidate count is bounded by the smaller of that value and `max_checks`. Each candidate requires O(n + m) time for deletion plus regeneration, structural checks and evaluation. Comparing the two traces of each visited case can inspect all events and dependencies. A built-in has at most one matching case per candidate, though wording generation may rebuild other errors first.

One deletion can produce zero, one or many matching cases, including on the final budgeted attempt. Each such case can invoke the detector up to twice. The budget imposes no general limit on detector calls or generator work.

See [minimize.py](../src/mutagenx/minimize.py), [ADR 0004](adr/0004-dependency-aware-reduction.md) and [ADR 0014](adr/0014-counterexample-witness-integrity.md).
