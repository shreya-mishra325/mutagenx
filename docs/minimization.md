# Counterexample minimization

`minimize(detector, result, operator, *, max_checks=1000, strategy="greedy")` returns a `Result`. Supply a violation, the same detector and the generating operator.

At entry the reducer captures the requested name and checks the [original and mutant](mutation-contracts.md#runtime-validation). The result must name that operator, report a violation and contain two exact Boolean verdicts that violate its relation. Any supplied execution records must confirm those verdicts. The reducer validates the evidence and checks any supplied evidence status. Legacy results may omit diagnostics and status.

An inconsistent witness or invalid budget raises `ValueError`. The budget must be an exact nonnegative Python `int`. Booleans, integer subclasses and floats are rejected. Structural contract errors raise `MutationContractError`, a subclass of `ValueError`. A zero budget still validates the witness, then returns it unchanged. Entry validation never calls the detector.

## Search algorithm

The default `greedy` strategy works as follows.

1. Start with the supplied result as the current witness.
2. Visit events of its original trace in reverse order. For each event, [remove it and all recorded descendants](trace-model.md#validation-and-deletion).
3. Charge one check for the smaller candidate. Regenerate cases on it using the supplied operator. Validate each visited case structurally, including the requirement that it change the candidate trace. A malformed case raises immediately.
4. Skip any valid case with a different operator name, target, relation or variant before detector execution. Continue through the generator until a matching case produces a violation with the initial ordered pair `(before, after)`. Accept that case and restart the reverse scan. If none qualify, continue to the next deletion.
5. Return the current witness after a full unsuccessful scan or when the budget runs out.

Matching the ordered pair prevents a change from `(True, False)` to `(False, True)` from being mistaken for the same invariance failure. The reducer never edits just the mutant.

## Dependency-aware delta debugging

Use `strategy="ddmin"` in either Python function or run the following from the checkout.

```bash
mutagenx run examples/trace.json --detector examples/detector.py:brittle --minimize --strategy ddmin --stats
```

The example returns exit code 1 for the reproduced violation. Both strategies use the same mutation regeneration, evidence validation and witness checks.

Start with two contiguous chunks in trace order. Try keeping each chunk by deleting the rest, then try deleting each chunk. A retained chunk can shrink further when it depends on removed events. At two chunks the second pass would repeat the first, so it is omitted. When neither pass succeeds, double the number of chunks up to the number of remaining events. The final pass includes individual deletions. A singleton has one possible deletion.

After a successful keep, restart with two chunks. After a successful drop, decrease the partition count by one. Both counts are capped by the new trace length. An empty trace ends the search.

Each attempted deletion consumes one check, including repeated outcomes from dependency closure. Within a scan of one witness, identical surviving event sets are regenerated only once. This assumes deterministic execution. For example, removing a call and removing the call together with its result may leave the same trace.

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

## Work accounting

Use `reduced, stats = minimize_with_stats(detector, result, operator, max_checks=1000)` for a witness and immutable `ReductionStats`. The CLI exposes the same measurements with `--minimize --stats`. Set `--max-checks N` to change the budget independently for each violation. The original `minimize` function still returns only the witness.

| Field | Unit |
| --- | --- |
| `attempted_deletions` | Smaller originals tried, including those that generate nothing |
| `generated_candidates` | Mutations actually yielded during regeneration, including identity mismatches |
| `evaluated_candidates` | Structurally valid matches sent for evidence checking and evaluation, including rejected evidence |
| `accepted_reductions` | Smaller witnesses adopted by the search |
| `detector_calls` | Calls during this search, including faults and abstentions, excluding prevented calls and initial verification |
| `stop_reason` | `search_complete` after a full unsuccessful scan, otherwise `budget_exhausted` when another deletion was pending |

Completing a scan exactly on the last check counts as completion. Accepting a deletion on that check can require another scan and thus exhaust the budget. An empty seed has no pending deletions. In the example above, four checks accept two reductions and exhaust the budget. Six checks complete the search with the same four detector calls.

## Guarantees and bounds

Each acceptance strictly shortens the original. For deterministic, terminating detectors and finite deterministic generation, a complete unsuccessful scan establishes that no single allowed deletion with its descendants preserves the witness under the matching rule. Budget exhaustion gives no such assurance. A smaller valid subset may exist, and unrecorded dependencies can make a reduction misleading.

For an [evidence-backed violation](verification.md#recorded-tool-error-evidence), the reducer validates the initial pair and requires the same operator during search. Each candidate must supply fresh evidence for its reduced original and regenerated mutant. The evaluator checks the same predicate, source, assumptions, edit and direction before calling the detector. Stale, missing or inconsistent evidence cannot justify a reduction.

Both strategies preserve the [declared variant](mutation-contracts.md#variant-identity) and ordered verdicts. A mismatched variant counts as generated and costs no detector calls. A missing identifier matches only another missing identifier. Legacy generators can therefore switch edits. Even an explicit identifier relies on truthful, stable declarations. The rename rule permits a new prefix when a conflicting ID disappears.

For n starting events, greedy scan lengths sum to at most n(n + 1)/2. For `ddmin`, doubling the partition count gives O(n) attempts per scan and O(n²) attempts overall. Both stop at `max_checks`. The per-scan cache uses one byte per original event per distinct candidate, at most O(n × min(n, max_checks)) bytes plus set overhead. Each candidate requires O(n + m) time for deletion plus regeneration, structural checks and evaluation. Comparing the two traces of each visited case can inspect all events and dependencies. A built-in has at most one matching case per candidate, though wording generation may rebuild other errors first.

One deletion can produce zero, one or many matching cases, including on the final budgeted attempt. Each such case can invoke the detector up to twice. The budget imposes no general limit on detector calls or generator work.

See [minimize.py](../src/mutagenx/minimize.py), [ADR 0004](adr/0004-dependency-aware-reduction.md) and [ADR 0014](adr/0014-counterexample-witness-integrity.md).

## Per-trace CLI limits

[Independent limits](execution.md#work-limits) can interrupt either strategy across all violations. For example, two searches with `--max-checks 1` can each attempt one deletion. Adding `--max-deletions 1` blocks the second attempt and fails the trace. An expired worker deadline or hard count limit prevents publishing a partial reduction.
