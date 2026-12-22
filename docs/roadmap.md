# Development roadmap

The [architecture](architecture.md) describes the current implementation. The work below is proposed. The [audit](../AUDIT.md#development-roadmap) gives the original acceptance criteria and the [design notes](../DESIGN.md#next-milestone) describe the research priorities.

## Establish the verification contract

Phase 2A introduced [six relations and runtime name validation](adr/0006-formal-relation-semantics.md). Phase 2B added an [opt-in directional check](adr/0007-evidence-backed-directional-contracts.md) for the presence of a recorded tool error. Its regression tests distinguish the status detector from its global complement.

Phase 2C added [per-request applicability and coverage](verification.md#operator-coverage). The opt-in report distinguishes empty generators from generated cases with unresolved outcomes. It reports both the fraction of requests that generated cases and the fraction of generated cases with decisive outcomes.

Phase 2D added [per-trace execution diagnostics](verification.md#execution-diagnostics). Each pair records verdicts, abstentions, invalid returns, exceptions and prevented calls separately from the verification outcome. Diagnostic serialization is opt-in.

Phase 2E added [CLI exit semantics and atomic report replacement](adr/0010-cli-failure-semantics-and-reporting-integrity.md). Subprocess tests distinguish loading and report failures from completed evaluations. Fault injection checks that failed writes preserve earlier reports.

Further work should identify mutation variants and support operator-specific explanations from custom generators.

## Build independent references

Phase 3 added [property tests and independent reference models](testing.md). These compare removal with graph traversal, predict built-in edits and coverage, and check greedy reduction against exhaustive valid subsets on small inputs. A fixed example demonstrates a two-event gap between a completed greedy search and the minimum witness.

## Harden verification boundaries

Phase 4A addressed D1, D2, D7 and D8 from [Engineering Audit 0002](audits/0002-engineering-audit.md). [Strict v1 decoding](trace-model.md#decoding-and-compatibility) rejects repeated JSON keys, non-integer versions, unknown fields and noncanonical Python values. Completion and external metadata remain outside the v1 schema.

Phase 4B addressed D3 with [runtime mutation validation](adr/0013-runtime-mutation-contract-validation.md). Verification rejects malformed or unchanged pairs and checks each case against its producing request before detector execution.

Phase 4C addressed D4 and T1 with [witness validation](adr/0014-counterexample-witness-integrity.md) and [independent fault-injection checks](testing.md#test-effectiveness-and-packaging). Reduction preserves the operator name, target, relation and ordered verdicts of a violation.

Phase 4D addressed D5 and D6 with [detector source snapshots and report destination checks](adr/0015-detector-source-integrity-and-report-destination-safety.md). The CLI compiles the entry point directly and checks for aliases of both inputs before detector loading and report publication.

Further work includes comparing custom variants once variant identity is specified. Record the detector, dependencies, input, configuration, variant, budget and stop reason for replay.

## Prepare for external evaluation

Two lines of investigation can proceed once the contracts are explicit.

- **Execution.** Measure detector calls, peak memory and report size on controlled graph families. Compare targeted generation and streamed reporting against the reference cases. Test timeouts and crashes before batch execution. Treat isolation of untrusted code as a separate security requirement.
- **Trace interchange.** Inspect authorized examples before designing AutoFA or OpenTelemetry mappings. Account for lost fields and missing dependencies. Distinguish missing observations from evidence of absence.

Before making comparative claims, freeze held-out task families and independent labels. Compare with random mutation and ordinary regression testing at equal detector-call budgets. Report applicability, semantic validity, defect detection, false alarms and computational cost separately. Evaluate any future automated repair against held-out cases with unchanged contracts.
