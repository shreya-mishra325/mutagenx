# Development roadmap

The [architecture](architecture.md) describes the current implementation. The work below is proposed. The [audit](../AUDIT.md#development-roadmap) gives the original acceptance criteria and the [design notes](../DESIGN.md#next-milestone) describe the research priorities.

## Establish the verification contract

Phase 2A introduced [six relations and runtime name validation](adr/0006-formal-relation-semantics.md). Phase 2B added an [opt-in directional check](adr/0007-evidence-backed-directional-contracts.md) for the presence of a recorded tool error. Its regression tests distinguish the status detector from its global complement.

Phase 2C added [per-request applicability and coverage](verification.md#operator-coverage). The opt-in report distinguishes empty generators from generated cases with unresolved outcomes. It reports both the fraction of requests that generated cases and the fraction of generated cases with decisive outcomes.

Phase 2D added [per-trace execution diagnostics](verification.md#execution-diagnostics). Each pair records verdicts, abstentions, invalid returns, exceptions and prevented calls separately from the verification outcome. Diagnostic serialization is opt-in.

Phase 2E added [CLI exit semantics and atomic report replacement](adr/0010-cli-failure-semantics-and-reporting-integrity.md). Subprocess tests distinguish loading and report failures from completed evaluations. Fault injection checks that failed writes preserve earlier reports.

Further work should identify mutation variants and support operator-specific explanations from custom generators.

## Build independent references

Define decoding, metadata and completion rules before extending the trace schema. Compare graph operations with an independent reachability implementation on generated DAGs. Test each operator's exact edit and verify seed preservation.

Use these references to evaluate reduction. Record the detector, input, configuration, variant, budget and stop reason for replay. On small traces, enumerate valid subsets to measure the gap between greedy and minimum size. Compare only witnesses preserving the same verdict pair and transformation.

## Prepare for external evaluation

Two lines of investigation can proceed once the contracts are explicit.

- **Execution.** Measure detector calls, peak memory and report size on controlled graph families. Compare targeted generation and streamed reporting against the reference cases. Test timeouts and crashes before batch execution. Treat isolation of untrusted code as a separate security requirement.
- **Trace interchange.** Inspect authorized examples before designing AutoFA or OpenTelemetry mappings. Account for lost fields and missing dependencies. Distinguish missing observations from evidence of absence.

Before making comparative claims, freeze held-out task families and independent labels. Compare with random mutation and ordinary regression testing at equal detector-call budgets. Report applicability, semantic validity, defect detection, false alarms and computational cost separately. Evaluate any future automated repair against held-out cases with unchanged contracts.
