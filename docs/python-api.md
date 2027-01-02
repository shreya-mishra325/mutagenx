# Python API

Import `mutagenx` from the `mutagnx` distribution. These examples use files from a [repository checkout](../README.md#run-the-examples-from-a-checkout) and run in order.

## Load a trace and verify a detector

`Trace.load(path)` reads schema-v1 JSON. Use `Trace.from_bytes(raw)` for encoded input or `Trace.from_dict(data)` for a decoded object. Decoding a dictionary cannot recover duplicate JSON keys. The [trace model](trace-model.md) describes validation, immutability and dependency-aware removal.

```python
from mutagenx import (
    Trace,
    ErrorWording,
    RenameIDs,
    verify,
    summarize,
)

trace = Trace.load("examples/trace.json")


def detector(trace: Trace) -> bool:
    return any(
        event.kind == "tool_result"
        and event.status == "error"
        for event in trace.events
    )


operators = [
    ErrorWording(),
    RenameIDs(),
]

results = verify(detector, trace, operators)

print(summarize(results))
```

## Detector Interface

A detector is a callable that accepts a trace and returns a Boolean verdict or abstains.

```python
from collections.abc import Callable

Detector = Callable[[Trace], bool | None]
```

| Return value | Interpretation |
| --- | --- |
| `True` | The target behavior is present |
| `False` | The target behavior is absent |
| `None` | Insufficient evidence or abstention |

Detectors should be deterministic and free of side effects to ensure reproducible verification.

## Results and coverage

`verify(detector, trace, operators)` returns one `Result` per generated case in request and generation order. Repeated requests remain distinct. `summarize(results)` excludes unresolved cases from the pass-rate denominator and returns `None` for the rate when no case is decisive.

Use `verify_with_coverage` instead of `verify` when you need applicability and counts in the same run. An operator that generates no cases has a coverage entry and no result. A generated case can be unresolved because of abstention, invalid output, a detector exception or rejected evidence.

```python
from mutagenx import verify_with_coverage

results, coverage = verify_with_coverage(detector, trace, operators)
for result in results:
    print(result.mutation.operator, result.before, result.after, result.outcome)
    record = result.to_dict(diagnostics=True, include_variant=True)
```

`original_execution` and `mutant_execution` distinguish execution failures from verification outcomes. Only exact Boolean verdicts are decisive. An exception on the original prevents the second invocation. Rejected evidence prevents both. Reports include trace content. See [verification semantics](verification.md) and [coverage denominators](verification.md#operator-coverage).

## Choose a contract

Pass operator instances explicitly. `ResolveSingleError()` expects a flip in either direction. `DirectionalResolveSingleError()` requires independent evidence of a positive original and negative mutant for the recorded tool-error predicate. See [recorded error evidence](verification.md#recorded-tool-error-evidence).

Custom implementations follow the [operator protocol](mutation-contracts.md#operator-interface). Invalid generated cases raise `MutationContractError` before evaluation. Stable variants distinguish edits sharing a target and relation.

## Reduce a violation

Use the same detector and producing operator. This example deliberately checks text instead of structured status.

```python
from mutagenx import minimize_with_stats

def brittle(trace: Trace) -> bool:
    return any(e.text.startswith("Error:") for e in trace.events)

operator = ErrorWording()
violation, = verify(brittle, trace, [operator])
assert violation.outcome == "violation"
small, stats = minimize_with_stats(
    brittle, violation, operator, strategy="greedy", max_checks=1000
)
print(len(small.original.events), stats.detector_calls, stats.stop_reason)
```

Both `greedy` and `ddmin` preserve the violation and ordered verdicts. The budget counts attempted deletions. Neither strategy guarantees a globally minimal witness. See [counterexample minimization](minimization.md).

## Execution Statistics

For engine-generated results, `sum(result.detector_calls for result in results)` counts detector invocations during verification, including abstentions and exceptions. Calls prevented by rejected evidence or an exception on the original trace contribute nothing.

For a violation, `minimize_with_stats(detector, result, operator, max_checks=1000)` returns the reduced `Result` and an immutable `ReductionStats` record. The original `minimize()` interface returns only the reduced result. Both functions require an exact nonnegative integer budget. See [work accounting](minimization.md#work-accounting) for the counting rules.

## Optional AutoFA integration

The [AutoFA guide](integrations/autofa.md#trusted-detector-bridge) describes `convert_item` and `DetectorBridge`. A projection failure can consume a bridge invocation without calling the wrapped detector. The [native validation experiment](evaluation/autofa.md#native-experiment) uses a separate test runner.
