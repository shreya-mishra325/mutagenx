# Counterexample minimization

`minimize(detector, result, operator, *, max_checks=1000)` returns a `Result`. Supply a violation, the same detector and the generating operator. A non-violation, a mismatched operator name or a negative budget raises `ValueError`. A zero budget returns the supplied violation unchanged.

## Search algorithm

1. Start with the supplied result as the current witness.
2. Visit events of its original trace in reverse order. For each event, [remove it and all recorded descendants](trace-model.md#validation-and-deletion).
3. Charge one check for the smaller candidate. Regenerate cases on it using the supplied operator. Evaluate only cases matching the initial target and relation.
4. Accept the first violation with the initial ordered pair `(before, after)`. Restart the reverse scan from the new witness. Otherwise continue to the next deletion.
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

For ordinary cases, name equality is checked only at entry. Regenerated cases are matched by target and relation, without checking operator name, assumption or edit parameters. A custom generator can change the transformation. Even the built-in rename prefix can change when a conflicting ID disappears.

For n starting events, the scan lengths sum to at most n(n + 1)/2. The candidate count is bounded by the smaller of that value and `max_checks`. Each candidate requires O(n + m) time for deletion plus regeneration and evaluation. A built-in has at most one matching case per candidate, though wording generation may rebuild every other matching error first. Custom iterators and detectors have no time bound.

See [minimize.py](../src/mutagenx/minimize.py) and [ADR 0004](adr/0004-dependency-aware-reduction.md).
