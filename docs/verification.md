# Verification

`verify(detector, trace, operators)` returns a list of `Result` objects in operator order, then generation order. A detector accepts one `Trace` and returns exactly `True`, `False` or `None`. The caller defines the behavior that `True` denotes.

## Evaluating a pair

`verify` and `verify_with_coverage` validate the original before generation. Each request supplies a name and a callable `generate` returning an iterable. Both paths check each yielded case against the name captured before generation. Direct `mutagenx.engine.evaluate(detector, trace, mutation)` checks the same [structural rules](mutation-contracts.md#runtime-validation) for the pair. It has no producer to check against.

A structural error raises `mutagenx.MutationContractError` before either call for that case. Verification stops without returning partial results or coverage. Earlier valid cases may already have invoked the detector. Exceptions raised by the generator itself propagate.

After structural validation the engine checks evidence. Rejection produces a generated, unresolved result and prevents both calls. Otherwise it calls the detector on the original, then on the mutant unless the original raised an exception. An abstention or invalid return still allows the mutant call. The engine repeats the original call for each accepted pair. Keep detectors deterministic and free of side effects.

The engine catches `Exception` around each detector call. In process, `KeyboardInterrupt` and `SystemExit` propagate. Generator failures and detector loading are outside this boundary.

## Execution diagnostics

Each engine result carries two immutable `DetectorExecution` records, `original_execution` and `mutant_execution`. Each describes one side of the pair. Only two Boolean verdicts can produce a decisive verification outcome.

| Execution status | Meaning | Additional field |
| --- | --- | --- |
| `verdict` | Exact Python `bool` | `verdict` is `True` or `False` |
| `abstained` | Returned `None` | None |
| `invalid_return` | Any other return, including `0` and `1` | `type_name` of the returned object |
| `exception` | Raised an ordinary exception | `type_name` of the exception |
| `prevented` | No call took place | `prevented_by` is `evidence_rejected` or `original_exception` |

`result.to_dict(diagnostics=True)` adds `diagnostics.original` and `diagnostics.mutant`. Unused fields serialize as `null`. A manually constructed legacy `Result` may lack execution records, in which case the corresponding entries are `null`. Serialization never reruns the detector.

For an unresolved pair, exceptions take precedence over invalid returns, which take precedence over abstention in `reason`. An exception or invalid return clears both legacy fields `before` and `after`. An abstention alone preserves the other verdict. The execution records retain each observed Boolean in all cases.

```python
from mutagenx import ErrorWording, Trace, verify

trace = Trace.load("examples/trace.json")

def detector(t):
    if any(e.text == "FileNotFoundException" for e in t.events):
        raise ValueError("unsupported wording")
    return True

result, = verify(detector, trace, [ErrorWording()])
assert result.outcome == "unresolved"
assert result.before is result.after is None
assert result.original_execution.verdict is True
assert result.to_dict(diagnostics=True)["diagnostics"]["mutant"]["type_name"] == "ValueError"
```

The exception reason is now the fixed string `detector raised an exception`. Even diagnostic rows omit exception messages, tracebacks and invalid return values. See [ADR 0009](adr/0009-detector-execution-diagnostics.md) for the trust boundary.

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

`summarize(results)` reports `total`, `pass`, `violation`, `unresolved` and `pass_rate`. The denominator is passes plus violations. Zero decisive checks yield Python `None` or JSON `null`. One pass and nine abstentions still give a rate of 1.0. An operator that yields nothing contributes no result row. Use coverage to identify those requests.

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

## Operator coverage

`verify_with_coverage(detector, trace, operators)` returns the usual ordered results and a JSON-ready coverage dictionary in one run. An operator is applicable when it generates at least one mutation. Even if every generated result is unresolved, the operator is applicable.

```python
from mutagenx import Event, RenameIDs, ResolveSingleError, Trace, verify_with_coverage

trace = Trace((Event("m", "message"),))
results, coverage = verify_with_coverage(
    lambda _: False, trace, [RenameIDs(), ResolveSingleError()]
)
assert len(results) == 1
assert coverage["operator_applicability_rate"] == 0.5
assert coverage["decisive_evaluation_rate"] == 1.0
assert coverage["operators"][1]["reason"] == "no_tool_errors"
```

The `operators` list has one row per request, in request order. Repeated names occupy separate rows. Each row records `operator`, Boolean `applicable`, `generated_mutations`, `pass`, `violation`, `unresolved` and `reason`. The three outcome counts sum to the generated count. An applicable row has a null reason. A non-applicable row has zero counts and a reason code.

| Aggregate field | Definition |
| --- | --- |
| `requested_operators` | Number of operator requests, including repeats |
| `applicable_operators` | Requests with at least one generated mutation |
| `non_applicable_operators` | Requested minus applicable operators |
| `generated_mutations` | Sum of generated counts across requests, equal to `summary.total` |
| `decisive_evaluation_rate` | Total passes plus violations, divided by generated mutations |
| `operator_applicability_rate` | Applicable operators divided by requested operators |

Rates with a zero denominator are `None` in Python and `null` in JSON. No requests means both coverage rates are undefined. On an empty trace with built-ins requested, applicability is zero and the decisive rate is undefined. When all generated cases are unresolved, the decisive rate is zero and the pass rate is undefined.

### Non-applicability reasons

| Code | Condition after generation yields no cases |
| --- | --- |
| `empty_trace` | Any built-in on an empty trace. Takes precedence over other reasons. |
| `no_tool_errors` | Wording or either resolution operator finds no recorded tool error. |
| `no_matching_error_wording` | Recorded errors exist but none has the supported wording. |
| `multiple_tool_errors` | Either resolution operator finds more than one error. |
| `error_has_dependents` | The sole error has a recorded dependent, preventing either resolution. |
| `no_mutations` | Generic fallback for an empty custom generator, including subclasses and operators sharing a built-in name. |

Custom operators may supply [validated reason codes](mutation-contracts.md#optional-custom-reasons). An explanation cannot suppress generated cases. A malformed or contradictory declaration aborts the request without publishing coverage.

Coverage excludes candidate checks during minimization and internal evidence validation. See [ADR 0008](adr/0008-operator-applicability-and-coverage.md).

## CLI and cost

By default `mutagenx run` prints the summary. Add `--coverage` to print a JSON object containing `summary` and `coverage`. Partial applicability alone does not change the exit code.

Use `--manifest` for versioned input identities, variants, execution settings and partial dependency observations. Use `--stats` for detector calls and [reduction work](minimization.md#work-accounting). Either option adds its own field alongside `summary`. See [replay and fingerprint comparison](reproducibility.md). In Python, `sum(r.detector_calls for r in results)` counts verification calls. A manually constructed result without both execution records raises `ValueError` when queried for this count.

`--report PATH` writes a full report including `results`. Add `--diagnostics` to include execution records on each result and any minimized pair. **Without a report path, `--diagnostics` prints the full report, including traces, to stdout.** Both options work with `--coverage`. Use a private path when handling sensitive traces.

### Detector loading

`--detector file.py:function` accepts a trusted Python source file with the literal suffix `.py` and a callable attribute. Bytecode files, native extensions, archives and other suffixes are unsupported. The CLI reads the entry point once as bytes and compiles those bytes with the source filename. Python handles source encoding declarations and the source's own future statements. The loader neither consumes nor updates the entry point's bytecode cache.

During initialization and callable lookup, the loader temporarily registers the module as `_user_detector` in `sys.modules`. This supports dataclasses with postponed annotations. The loader restores the prior entry on success or failure. Detector calls run after restoration. Avoid concurrent loads or relying on importing `_user_detector` later.

Dependencies use ordinary Python imports, including their caches. Keep sources stable while they are being read. The loader cannot establish source authenticity or reproduce the dependency environment.

### Exit codes and report handling

For [worker failures, per-trace limits and batch precedence](execution.md#termination-and-cancellation), see the execution guide. The default CLI applies [`ExitCode`](../src/mutagenx/cli.py) in execution order.

1. Invalid arguments, including a malformed `--detector file.py:function` specification, or a trace that cannot be read or validated yield **2**. A successful `check` returns **0**.
2. A report destination that aliases either input or fails the preflight check yields **4** before detector initialization.
3. A well-formed detector reference that fails to load yields **3**. This includes an unsupported format, missing file, syntax error, failed import or initialization, missing attribute, or non-callable attribute. No verification or report write follows. An ordinary exception during a detector **call** instead produces an unresolved result.
4. An unexpected ordinary exception during verification, coverage accounting, minimization, summarization or result construction yields **5**. The CLI emits a fixed error on stderr, prints no summary and leaves any prior report untouched. Direct library calls still propagate internal exceptions.
5. Failure to serialize JSON output, write or close a report's temporary file, recheck the destination or replace it yields **4**, regardless of verification outcomes. The CLI prints its summary only after any requested report succeeds.
6. Otherwise no generated cases or any unresolved result yields **2**, even alongside violations. At least one violation with no unresolved results yields **1**. A nonempty set of passes alone yields **0**.

For automation, use a fresh report path. Code 2 with a completed evaluation produces a summary and any requested report. Code 2 for invalid input produces an error on stderr before evaluation. The CLI emits fixed messages for trace, loader and report failures. Argument parsing may print usage and offending arguments.

The CLI anchors relative paths to the working directory before detector initialization. It compares resolved paths and file identities to catch normalized aliases, symbolic links and hard links to the trace or detector source. A collision emits `Error: cannot write report` on stderr and suppresses the summary.

The CLI serializes JSON in memory, writes it to a temporary file in the destination directory, closes it and repeats the collision check immediately before `os.replace`. On filesystems supporting atomic replacement, readers opening the path see the old file or the complete new file. For an independent symbolic link, replacement removes the link and installs the report at that path. The link target remains unchanged. Use trusted directories because a concurrent writer can change paths between checks and publication.

Under stable filesystem conditions a failed write leaves the prior report in place. An absent destination stays absent on failure. The CLI attempts to remove the temporary file on failure. It does not sync the file or directory to durable storage, coordinate concurrent writers or preserve the previous file's permissions. See [ADR 0010](adr/0010-cli-failure-semantics-and-reporting-integrity.md) and [ADR 0015](adr/0015-detector-source-integrity-and-report-destination-safety.md).

Only trusted detectors are supported. Module code can write its own output, mutate files or terminate the process. `KeyboardInterrupt` and `SystemExit` propagate, so a detector can supply its own exit code. See the [security guidance](../SECURITY.md).

### Cost

Checking for identity can compare all events and dependencies, taking O(n + m) time per pair for bounded strings. Verification processes one request at a time and temporarily retains references to that request's results.

For g cases, verification adds at most 2g detector calls to generation and retains two fixed-size execution records per case. Summarization takes O(g) time. The result list retains all mutants. The CLI builds O(g(n + m)) report containers and references even without a report path. Serializing full pairs can cost O(gS) bytes for maximum serialized trace size S. Reduction adds work per violation.

For r requests, coverage accounting takes O(r + g) time plus at most O(n + m) per skipped built-in to diagnose its reason. It retains O(r) coverage rows. Coverage adds no generation or detector calls.

See [contracts.py](../src/mutagenx/contracts.py), [engine.py](../src/mutagenx/engine.py), [cli.py](../src/mutagenx/cli.py) and the [contract tests](../tests/test_contracts.py).
