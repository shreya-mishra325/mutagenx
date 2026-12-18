# Development roadmap

The [architecture](architecture.md) describes the current implementation. The work below is proposed. The [audit](../AUDIT.md#development-roadmap) gives the original acceptance criteria and the [design notes](../DESIGN.md#next-milestone) describe the research priorities.

## Establish the verification contract

Phase 2A introduced [six relations and runtime name validation](adr/0006-formal-relation-semantics.md). Phase 2B added an [opt-in directional check](adr/0007-evidence-backed-directional-contracts.md) for the presence of a recorded tool error. Its regression tests distinguish the status detector from its global complement.

Further work should identify mutation variants, distinguish skipped operators from evaluated ones and separate execution failures from detector findings. In particular, a failed import should never be counted as a violation.

## Build independent references

Define decoding, metadata and completion rules before extending the trace schema. Compare graph operations with an independent reachability implementation on generated DAGs. Test each operator's exact edit and verify seed preservation. Exercise CLI failure paths in subprocesses.

Use these references to evaluate reduction. Record the detector, input, configuration, variant, budget and stop reason for replay. On small traces, enumerate valid subsets to measure the gap between greedy and minimum size. Compare only witnesses preserving the same verdict pair and transformation.

## Prepare for external evaluation

Two lines of investigation can proceed once the contracts are explicit.

- **Execution.** Measure detector calls, peak memory and report size on controlled graph families. Compare targeted generation and streamed reporting against the reference cases. Test timeouts and crashes before batch execution. Treat isolation of untrusted code as a separate security requirement.
- **Trace interchange.** Inspect authorized examples before designing AutoFA or OpenTelemetry mappings. Account for lost fields and missing dependencies. Distinguish missing observations from evidence of absence.

Before making comparative claims, freeze held-out task families and independent labels. Compare with random mutation and ordinary regression testing at equal detector-call budgets. Report applicability, semantic validity, defect detection, false alarms and computational cost separately. Evaluate any future automated repair against held-out cases with unchanged contracts.
