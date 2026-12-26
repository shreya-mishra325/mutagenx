# 0020. Worker protocol integrity

**Status** Accepted for Phase 8B. [ADR 0022](0022-dependency-provenance.md) updates the protocol to version 3. Supersedes the message format and input handling in [ADR 0018](0018-isolated-detector-execution.md).

## Context

Phase 8 checked the internal consistency of selected fields in a worker report. Removing the sole violation and adjusting the summary could turn a failed verification into a pass. A well-formed trace could also be unrelated to the requested input. Checking only the rows received cannot establish completeness.

## Decision

For each isolated item, retain the validated trace, original trace bytes and Python source bytes in the supervisor. Give the worker copies of those bytes. Compare the private response with the input fingerprints and settings derived by the supervisor. Use an ordered record of actual invocations, including exceptions and abstentions. Infer prevented executions from the execution policy.

Generate the full requested built-in case sequence independently of the returned rows. Use the recorded observations to derive public results, coverage and the expected greedy or ddmin search. The parent traverses the same deterministic deletion schedule, applies dependency closure and regenerates each candidate on its own seed. Compare the complete reported result with the reconstruction, including JSON types, field sets, list ordering, evidence, statistics and any manifest. Require exact consumption of the observation stream. Reject inconsistent responses before publication.

## Alternatives and rationale

A checksum computed by the worker alone cannot detect a logically inconsistent report. A subset check on a reduced trace cannot establish which edits or budgets led to it. Comparing fixed rename prefixes would reject legitimate reductions. Calling the detector again could change state, execute side effects in the parent and invalidate accounting. Instead, share deterministic algorithms and public serialization while keeping execution of detector code inside the worker.

## Consequences

Protocol version 2 requires matching worker and supervisor implementations. Public report and manifest schemas are unchanged. The extra CPU and memory can be significant for large searches. The [measurements](../evaluation.md#worker-validation-cost) separate decoder cost from process startup.

The parent checks consistency conditional on reported observations. It cannot authenticate verdicts, error claims or execution history. Both sides share code, so a defect in a shared algorithm can affect both. No trust boundary for hostile code is established.

## Implementation references

[Worker](../../src/mutagenx/_worker.py), [validation](../../src/mutagenx/isolation.py), [execution records](../../src/mutagenx/engine.py), [reduction](../../src/mutagenx/minimize.py), [fault injection](../../tests/test_worker_integrity.py).
