# Development roadmap

The [architecture](architecture.md) describes the current implementation. The [original audit](../AUDIT.md#development-roadmap) and [design notes](../DESIGN.md#next-milestone) give the engineering and research priorities behind this roadmap.

## Implemented capabilities

### Verification contracts and reporting

The Python API and CLI apply deterministic operators to immutable traces with ordered dependencies. [Greedy minimization](minimization.md) removes events and their recorded descendants, then regenerates the mutation on the smaller trace.

Phase 2A introduced [six relations and runtime name validation](adr/0006-formal-relation-semantics.md). Phase 2B added an [opt-in directional check](adr/0007-evidence-backed-directional-contracts.md) for the presence of a recorded tool error. Its regression tests distinguish the status detector from its global complement.

Phase 2C added [per-request applicability and coverage](verification.md#operator-coverage). The opt-in report distinguishes empty generators from generated cases with unresolved outcomes. It reports both the fraction of requests that generated cases and the fraction of generated cases with decisive outcomes.

Phase 2D added [per-trace execution diagnostics](verification.md#execution-diagnostics). Each pair records verdicts, abstentions, invalid returns, exceptions and prevented calls separately from the verification outcome. Diagnostic serialization is opt-in.

Phase 2E added [CLI exit semantics and atomic report replacement](adr/0010-cli-failure-semantics-and-reporting-integrity.md). Subprocess tests distinguish loading and report failures from completed evaluations. Fault injection checks that failed writes preserve earlier reports.

### Independent reference checks

Phase 3 added [property tests and independent reference models](testing.md). These compare removal with graph traversal, predict built-in edits and coverage, and check greedy reduction against exhaustive valid subsets on small inputs. A fixed example demonstrates a two-event gap between a completed greedy search and the minimum witness.

### Trace, witness and file integrity

Phase 4A addressed D1, D2, D7 and D8 from [Engineering Audit 0002](audits/0002-engineering-audit.md). [Strict v1 decoding](trace-model.md#decoding-and-compatibility) rejects repeated JSON keys, non-integer versions, unknown fields and noncanonical Python values. Completion and external metadata remain outside the v1 schema.

Phase 4B addressed D3 with [runtime mutation validation](adr/0013-runtime-mutation-contract-validation.md). Verification rejects malformed or unchanged pairs and checks each case against its producing request before detector execution.

Phase 4C addressed D4 and T1 with [witness validation](adr/0014-counterexample-witness-integrity.md) and [independent fault-injection checks](testing.md#test-effectiveness-and-packaging). Reduction preserves the operator name, target, relation and ordered verdicts of a violation.

Phase 4D addressed D5 and D6 with [detector source snapshots and report destination checks](adr/0015-detector-source-integrity-and-report-destination-safety.md). The CLI compiles the entry point directly and checks for aliases of both inputs before detector loading and report publication.

### Reproducibility and synthetic evaluation

Phases 5A, 5B and 6A added a [versioned CLI manifest](reproducibility.md), [search accounting](minimization.md#work-accounting) and [synthetic evaluations](evaluation.md). The manifest identifies the raw and canonical trace, detector entry point, operator requests and settings. Work statistics distinguish detector calls from deletion attempts. Three hand-authored scenarios exercise wording, identifier changes and inverted verdicts.

### Counterexample search

Phase 7 adds [dependency-aware delta debugging](minimization.md#dependency-aware-delta-debugging) alongside the default greedy reducer. Both preserve the ordered violation under the same witness checks.

### Execution controls

Phase 8 adds [per-trace workers, deadlines, execution budgets and ordered batches](execution.md) in the source tree. Phase 8B adds [snapshot-bound validation](execution.md#worker-response-validation) of case completeness, diagnostics, budgets and reduced witnesses. The [synthetic measurements](evaluation.md#worker-measurements) describe local costs.

### Custom contracts and dependency provenance

Phase 9 adds [custom non-applicability codes and stable variant identifiers](mutation-contracts.md#operator-interface). Both reduction strategies preserve declared identity. Opt-in manifests include [partial dependency provenance](reproducibility.md#dependency-provenance) with observed imports, candidate distributions and explicit requests. The supervisor checks deterministic fields and validates worker observations.

### Trajectory import

[Phase 10C](evaluation/autofa.md) compares bounded reduction strategies and validates two reviewed native examples. Phase 10B adds a restricted detector bridge with source-preserving projection. Phase 10A adds an optional [NVIDIA AutoFA native steps adapter](integrations/autofa.md) with explicit status evidence, call pairing and separate conversion provenance.

## Initial public alpha requirements

The first public alpha, [v0.1.0a1](https://github.com/shreya-mishra325/mutagenx/releases/tag/v0.1.0a1), is available on GitHub. See the [changelog](../CHANGELOG.md) for details. [Version 0.1.0a2](https://pypi.org/project/mutagnx/0.1.0a2/) is available on PyPI.

- [x] Build the source distribution and wheel. Validate metadata, license files, packaged tests, examples and documentation links.
- [x] Run the packaged tests locally against the installed wheel on Python 3.11 through 3.15. Check legacy report compatibility and run the examples and replay procedure without development dependencies.
- [x] Complete independent review and hosted CI for the alpha release. Check the installed wheel across the supported Python matrix.
- [x] Review repository history, author metadata and release artifacts for private information before public access.
- [x] Publish the GitHub alpha and verify [installation](../README.md#installation) from the release tag in a clean environment.

## Post-release planned development

### Package distribution

We published `mutagnx` through [Trusted Publishing](testing.md#publishing-distributions) and verified installation from PyPI in a clean environment. Checking for CLI name collisions remains open.

### Mutation contracts, replay and reduction

- Support composable, dependency-preserving transformations. Specify semantic preconditions and independent evidence for additional directional predicates.
- Evaluate replay fidelity for transitive imports, native extensions and unlabelled custom generators.
- Compare dependency-aware delta debugging with graph slicing. Compare reduction orders with exhaustive valid subsets on small inputs while preserving the witness. Report completed searches separately from budget exhaustion.

### Execution and scalability

- Measure detector calls, peak memory and report size on controlled graph families. Compare targeted generation and streamed reporting against the reference cases.
- Investigate memory, input and output quotas and containment of descendant processes across platforms. Evaluate sandboxing separately before accepting untrusted code.

### Trace interoperability

Independently verify the NVIDIA AutoFA detector bridge and end-to-end acceptance criteria before marking interoperability complete. Inspect authorized examples before building the OpenTelemetry adapter. Specify version handling, provenance, completion and missing dependencies. Document lost fields and distinguish missing observations from evidence of absence. Define how to represent streaming and multipart tool results before extending the current schema.

### Research benchmarks and repair

- Build reproducible research benchmarks from independently labeled traces and detector defects. Freeze held-out task families. Compare with random mutation and ordinary regression testing at equal detector-call budgets, including ablations of individual techniques.
- Report applicability, structural and reviewed semantic validity, defect detection, false alarms, abstentions, reduction size and computational cost separately. Publish input generators, measurements and environment details.
- Investigate optional MCP-based agentic detector repair after establishing reproducible baselines. Evaluate proposed repairs on held-out cases with unchanged verification contracts.
