# 0019. Execution budgets and ordered batches

**Status** Accepted for Phase 8

## Context

One deletion can generate multiple candidates, and a candidate can require zero, one or two detector calls. The [per-witness search budget](0016-execution-manifests-and-work-accounting.md) cannot bound total work. A partial run can make a detector look consistent if untested cases disappear from coverage.

## Decision

Use independent per-trace allowances for built-in mutation cases, detector calls and attempted deletions. Charge before the operation. Scope the counters to a CLI evaluation with a context variable, excluding detector internals and validation-only evidence reconstruction. Preserve the library interfaces and the search semantics of both reducers. Refuse the next excess operation with code 6. The same code covers an expired wall-clock deadline. Never synthesize a verdict, partial coverage or a completed manifest on failure.

Use at most the requested number of supervisor threads to wait on independent processes. Collect each record by input position, including duplicate paths and failures. Peers continue after individual failures. Interrupting the batch requests cancellation of all work. Only publish the combined file if all records are complete.

## Alternatives and consequences

A shared batch budget would make outcomes depend on scheduling. Publishing partial reports would require downstream consumers to detect truncation. Completion-order output is cheaper to stream but changes ordering across runs. Ordered collection retains all results in memory, so callers must bound input sizes and batch length. Detector state is private to one trace, while external state can still affect reproducibility.

## Implementation references

[Budget](../../src/mutagenx/limits.py), [mutation construction](../../src/mutagenx/mutations.py), [invocations](../../src/mutagenx/engine.py), [deletions](../../src/mutagenx/minimize.py), [supervisor](../../src/mutagenx/isolation.py) and [accounting rules](../execution.md).
