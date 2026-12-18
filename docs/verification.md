# Verification

`verify(detector, trace, operators)` returns a list of `Result` objects in operator order, then generation order. A detector accepts one `Trace` and returns exactly `True`, `False` or `None`. The caller defines the behavior that `True` denotes.

## Evaluating a pair

After any required evidence checks, the engine calls the detector on the original and then on the mutant. It repeats the original call even when several cases share a seed. Keep detectors deterministic and free of side effects. A counter that changes with each invocation can create a violation even if the detector ignores the trace.

Return types are checked after both calls. Values such as `1` are invalid. A caught `Exception` or invalid return yields `unresolved`, clears both verdicts and stores the exception type and message in `reason`. An exception on the original prevents the mutant call. An abstention retains the other valid verdict. Generator failures and exceptions such as `SystemExit` fall outside this handling.

## Permitted verdict pairs

Each pair is ordered as `(original, mutant)`. A Boolean pair listed for its relation passes. Any other Boolean pair violates that relation.

| Relation | Permitted pairs |
| --- | --- |
| `same` | `(False, False)`, `(True, True)` |
| `flip` | `(False, True)`, `(True, False)` |
| `positive_to_negative` | `(True, False)` |
| `negative_to_positive` | `(False, True)` |
| `always_positive` | `(True, True)` |
| `always_negative` | `(False, False)` |

The pure function `mutagenx.contracts.evaluate_relation(relation, before, after)` returns a Boolean for decisive pairs. If either verdict is `None` and both returns are valid, it returns `None` and the engine reports `unresolved`. Invalid verdict types raise `TypeError` in the function, even when paired with an abstention. Unsupported relation names raise `ValueError` before verdict checks and produce no detector finding.

```python
from mutagenx.contracts import evaluate_relation

assert evaluate_relation("flip", False, True) is True
assert evaluate_relation("positive_to_negative", False, True) is False
assert evaluate_relation("always_negative", False, None) is None
```

The four single-pair relations require independent evidence for both expected verdicts. The engine cannot establish that evidence from the detector's answers. See [ADR 0006](adr/0006-formal-relation-semantics.md).

## Recorded tool error evidence

Use `DirectionalResolveSingleError` when a positive verdict means that at least one recorded tool result has status `error`. The reference oracle reads both traces independently. Message text, the detector's predictions and any unrecorded events play no role.

```python
from examples.detector import robust
from mutagenx import DirectionalResolveSingleError, Trace, verify

trace = Trace.load("examples/trace.json")
operator = DirectionalResolveSingleError()
correct, = verify(robust, trace, [operator])
inverse, = verify(lambda t: not robust(t), trace, [operator])
assert correct.outcome == "pass"
assert inverse.outcome == "violation"
assert correct.evidence_status == inverse.evidence_status == "validated"
assert (inverse.before, inverse.after) == (False, True)
evidence = inverse.mutation.evidence
assert (evidence.expected_before, evidence.expected_after) == (True, False)
```

The engine checks the exact edit and the ordered trace values, including unrelated events. It rejects a missing label, wrong source, different predicate or contradictory relation before calling the detector. The result is `unresolved` with a reason, no observed verdicts and no accepted evidence. An inapplicable operator yields no case.

Validated evidence remains available on detector errors and abstentions. Its report field `evidence` contains `predicate`, `source`, `assumptions`, `expected_before` and `expected_after`. The row's `original` and `mutant` supply the pair. See [ADR 0007](adr/0007-evidence-backed-directional-contracts.md) for the trust assumptions.

## Reading results

A `Result` contains `original`, `mutation`, `before`, `after`, `outcome` and `reason`. The [JSON report](../examples/brittle-report.json) has `summary` and `results`. Each row flattens the mutation fields and calls its transformed trace `mutant`. With `--minimize`, violation rows also contain a [reduced result](minimization.md) under `minimized`.

`Result.evidence_status` describes the basis of the expectation independently of `outcome`. Each report row, including a reduced result, follows the same rules.

| Python value | Meaning | JSON fields |
| --- | --- | --- |
| `"validated"` | The reference oracle confirmed the expected labels for this pair. The detector may still violate the contract or abstain. | `evidence_status` and `evidence` |
| `"caller_asserted"` | The caller supplied a single-pair expectation without independent validation by MutagenX. | `evidence_status` only |
| `"rejected"` | Required evidence was missing or supplied evidence failed validation. The detector was skipped and the outcome is `unresolved`. | `evidence_status` only |
| `None` | Ordinary relative check using `same` or `flip`. | Neither field |

`summarize(results)` reports `total`, `pass`, `violation`, `unresolved` and `pass_rate`. The denominator is passes plus violations. Zero decisive checks yield Python `None` or JSON `null`. One pass and nine abstentions still give a rate of 1.0. An operator that yields nothing contributes no row, even if explicitly requested. Inspect counts and target coverage before comparing runs.

A constant verdict satisfies every `same` case. Complementing both Boolean verdicts preserves equality and inequality, so it also preserves both kinds of check. For a directional test, supply independent evidence about which side should be positive. For example, the [any-error contract](mutation-contracts.md#resolvesingleerror) permits a direct check against the recorded statuses.

```python
from examples.detector import robust
from mutagenx import ResolveSingleError, Trace, verify

trace = Trace.load("examples/trace.json")
result, = verify(robust, trace, [ResolveSingleError()])
assert (result.before, result.after) == (True, False)

inverse, = verify(lambda t: not robust(t), trace, [ResolveSingleError()])
assert (inverse.before, inverse.after) == (False, True)
assert result.outcome == inverse.outcome == "pass"
```

The caller checks direction in the first assertion. The built-in `ResolveSingleError` still requests `flip`, so both detectors pass. Review the assumption and the trace before attributing a violation to a detector defect.

## CLI and cost

For completed runs, an empty result list or any unresolved result takes precedence and yields exit code 2. Otherwise a violation yields 1 and all passes yield 0. Handled input failures also exit 2. An import failure can exit 1 before any evaluation. Use a fresh report path, confirm that the report is complete and inspect diagnostics. The CLI prints the summary before writing the file.

For g cases, verification adds at most 2g detector calls to generation. Summarization takes O(g) time. The result list retains all mutants. The CLI builds O(g(n + m)) report containers and references even without a report path. Serializing full pairs can cost O(gS) bytes for maximum serialized trace size S. Reduction adds work per violation.

See [contracts.py](../src/mutagenx/contracts.py), [engine.py](../src/mutagenx/engine.py), [cli.py](../src/mutagenx/cli.py) and the [contract tests](../tests/test_contracts.py).
