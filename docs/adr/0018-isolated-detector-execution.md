# 0018. Isolated detector execution

**Status** Accepted for Phase 8. [ADR 0020](0020-worker-protocol-integrity.md) supersedes input handling and protocol version 1.

## Context

[Audit 0002, L5](../audits/0002-engineering-audit.md) identifies hangs, unsolicited output and early process exits. In the original CLI, a detector calling `os._exit(1)` could have the same process status as a completed violation. A fresh module for each verdict would change stateful detectors and invalidate reduction accounting.

## Decision

Keep the in-process path by default. For `run --isolate` and every batch item, start a fresh interpreter for the whole trace, including source loading, verification and all reductions. Redirect standard streams to the null device. The parent passes parsed CLI options via the original argument vector and the item index. The worker parses them again. A single run copies the validated trace bytes into the private working directory. Batch workers read their assigned input directly.

The worker writes a single JSON document in a temporary directory. Version 1 carries an integer version, integer index and either a complete report or a fixed error record. Accept only normal exit zero plus a valid response. Check duplicate keys, envelope, row verdicts and traces, summary counts, reduction identity and selected accounting fields. Derive verification status from the checked summary. The parent alone performs destination checks and [atomic publication](0010-cli-failure-semantics-and-reporting-integrity.md).

## Alternatives and rationale

Threads cannot reliably interrupt arbitrary detector code. A process per invocation loses state. Reusable process pools allow state to escape between traces. Reading the detector's stdout as a protocol permits unrelated output to corrupt it. Private files allow waiting without pipe backpressure and avoid deserializing executable Python objects.

## Consequences

Each trace pays for interpreter startup and JSON transfer. Reports can contain sensitive inputs. Validation catches malformed messages but cannot prove that a trusted worker computed every field correctly. A worker shares privileges with its caller. See [execution and cleanup](../execution.md) for the scope of the deadline and cancellation.

## Implementation references

[Supervisor](../../src/mutagenx/isolation.py), [worker](../../src/mutagenx/_worker.py), [CLI](../../src/mutagenx/cli.py), [regression tests](../../tests/test_isolation.py).
