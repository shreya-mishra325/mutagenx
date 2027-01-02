# Architectural decision records

These records describe MutagenX design decisions and their implementation status.

| Record | Subject | Evidence |
| --- | --- | --- |
| [0001](0001-immutable-traces.md) | Immutable traces | Value types and editing methods |
| [0002](0002-ordered-dependency-graphs.md) | Ordered dependency graphs | Recorded edge constraints and deletion |
| [0003](0003-metamorphic-verification.md) | Metamorphic verification | Detector relations and outcomes |
| [0004](0004-dependency-aware-reduction.md) | Dependency-aware reduction | Paired regeneration and greedy search |
| [0005](0005-deterministic-core.md) | Deterministic core | Built-in generation and evaluation order |
| [0006](0006-formal-relation-semantics.md) | Formal relation semantics | Runtime validation and ordered verdict pairs |
| [0007](0007-evidence-backed-directional-contracts.md) | Evidence-backed directional contracts | Recorded tool errors and pair-specific evidence |
| [0008](0008-operator-applicability-and-coverage.md) | Operator applicability and coverage | Request counts, reasons and rate denominators |
| [0009](0009-detector-execution-diagnostics.md) | Detector execution diagnostics | Per-trace outcomes, call order and exception handling |
| [0010](0010-cli-failure-semantics-and-reporting-integrity.md) | CLI failure semantics and reporting integrity | Exit precedence, detector loading and atomic replacement |
| [0011](0011-property-based-testing-and-independent-reference-models.md) | Property-based testing and independent reference models | Finite domains, independent expectations and replay |
| [0012](0012-strict-trace-decoding-and-immutable-value-boundaries.md) | Strict trace decoding and immutable value boundaries | Unique JSON keys, closed v1 schema and exact Python value types |
| [0013](0013-runtime-mutation-contract-validation.md) | Runtime mutation contract validation | Producer attribution, case structure and trace inequality |
| [0014](0014-counterexample-witness-integrity.md) | Counterexample witness integrity | Recorded violations, candidate matching and verdict polarity |
| [0015](0015-detector-source-integrity-and-report-destination-safety.md) | Detector source integrity and report destination safety | Source snapshots and input alias checks |
| [0016](0016-execution-manifests-and-work-accounting.md) | Execution manifests and work accounting | Artifact fingerprints, measured calls and search termination |
| [0017](0017-dependency-aware-ddmin.md) | Dependency-aware delta debugging | Optional group deletions under the existing witness contract |
| [0018](0018-isolated-detector-execution.md) | Isolated detector execution | Process lifetime, JSON responses and cleanup |
| [0019](0019-execution-budgets-and-batches.md) | Execution budgets and ordered batches | Per-trace limits and failure semantics |
| [0020](0020-worker-protocol-integrity.md) | Worker protocol integrity | Input snapshots, case completeness and reconstruction from observations |
| [0021](0021-custom-applicability-and-variant-identity.md) | Custom applicability and variant identity | Optional reason codes and stable edit selection |
| [0022](0022-dependency-provenance.md) | Partial detector dependency provenance | Import observations, metadata and worker validation |
| [0023](0023-provenance-transparency.md) | Dependency provenance and live builtins | Thread-local observation and its limits |
| [0024](0024-autofa-trajectories.md) | NVIDIA AutoFA trajectory projection | Explicit status, pairing and conversion provenance |
| [0025](0025-autofa-bridge.md) | Source-bound detector bridge | Trusted callable scope and projection invariants |

## Provenance

Records 0001–0005 are retrospective. The initial repository commit `0284619` contains the implementation, [design notes](../../DESIGN.md) and [audit](../../AUDIT.md). The [project overview](../../README.md) also describes the implemented design. These sources establish behavior and some intent. They do not establish a historical comparison of alternatives or a formal approval process.

The alternatives and rationale in those five records are retrospective analysis. Records 0006–0025 document decisions at implementation time, from Phase 2A through the AutoFA detector bridge.

## Adding a record

Use the next four-digit number and a short descriptive filename. State the status, context, decision, alternatives, rationale, consequences and implementation references. Identify proposals explicitly. When replacing a decision, link the new record and mark the earlier one as superseded so its original reasoning remains available. Update this index.
