# 0009. Detector execution diagnostics

Status - Implemented in Phase 2D.

## Context

An unresolved pair can reflect missing evidence, abstention, an invalid return or a detector exception. The earlier pair-level fields could lose a valid verdict when the other call failed. Formatting a caught exception also exposed arbitrary message text and could itself raise an exception.

## Decision

The engine records an immutable `DetectorExecution` for each side of every evaluated pair. The [execution status](../verification.md#execution-diagnostics) describes a single invocation or why it was prevented. Evidence status describes the basis of the expectation. The pair outcome remains `pass`, `violation` or `unresolved` under [ADR 0006](0006-formal-relation-semantics.md).

1. Validate evidence before execution. On rejection, mark both calls prevented and return an unresolved result.
2. Call the detector on the original. Catch only `Exception` from the call. An exception prevents the mutant call. A returned value, including an invalid value or `None`, allows it.
3. Classify each return using exact Boolean type and identity with `None`. Record only a Boolean verdict, a failure type name or a prevention reason as applicable. An exception on either side or an invalid return leaves the pair unresolved. Delegate valid verdicts and abstentions to the relation evaluator.

The engine keeps execution records on Python results. `Result.to_dict(diagnostics=True)` and `--diagnostics` opt into serialization, including for a minimized result. A reduced pair carries the observations from its own evaluation. An unresolved candidate cannot replace a violation. [Coverage](0008-operator-applicability-and-coverage.md) continues to count each generated pair once, even if neither call ran.

## Rationale and alternatives

Splitting the verification outcome into execution-specific categories would change the meaning of existing counts. Reconstructing diagnostics from the legacy fields cannot distinguish a skipped call from an abstention. Replaying a detector to recover a verdict could repeat side effects or give a different answer. Recording both observations as they occur costs two small records per pair and preserves the existing call order.

Always running the mutant after an original exception would add calls. Stopping after an invalid return or abstention would remove calls and lose observations. Both changes could affect stateful detectors.

## Compatibility and trust boundaries

The original `Result` constructor arguments, default report keys, summary and exit rules remain available. Legacy `before` and `after` stay empty on exceptions and invalid returns. The exception `reason` deliberately changes to a fixed message. No report formats the exception or stores its traceback or the invalid return object. Diagnostic class names are descriptive and can be ambiguous or sensitive.

Only the detector call is covered by this handling. `KeyboardInterrupt` and `SystemExit` propagate. Loading modules, generating mutations and writing reports have separate failure paths. Trusted detector code runs in process and can print, change state or block indefinitely. Report files and diagnostic stdout include trace contents. See [security guidance](../../SECURITY.md).

## Implementation references

[Execution and result serialization](../../src/mutagenx/engine.py), [CLI](../../src/mutagenx/cli.py), [reduction](../../src/mutagenx/minimize.py) and [regression tests](../../tests/test_execution.py).
