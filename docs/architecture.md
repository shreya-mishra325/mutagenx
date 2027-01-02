# Architecture

MutagenX evaluates a Python detector on pairs of recorded traces. The engine works offline. It neither invokes the tools described in a trace nor replays the agent.

## Data flow

1. A caller constructs a [trace](trace-model.md) or loads one from JSON. Construction validates event fields and recorded dependencies.
2. Each [operator](mutation-contracts.md) receives the same original trace. It yields zero or more independent mutations. The engine does not compose operators.
3. [Verification](verification.md) evaluates each pair and returns an ordered list of results. A summary counts those results.
4. A caller can [reduce a violation](minimization.md) by regenerating a mutation on progressively smaller originals. The CLI keeps the reduced pair alongside the initial result. Reduction does not alter summary counts.

The [example report](../examples/brittle-report.json) shows this separation. Two checks produced two result rows. The smaller wording counterexample appears within the first row.

## Interfaces and dependencies

The [package namespace](../src/mutagenx/__init__.py) exposes the following Python interfaces.

| Module | Public names | Responsibility |
| --- | --- | --- |
| [trace](../src/mutagenx/trace.py) | `Event`, `Trace` | Value objects and graph operations |
| [mutations](../src/mutagenx/mutations.py) | `Operator`, `Mutation`, `MutationContractError`, `ErrorWording`, `RenameIDs`, `ResolveSingleError`, `DirectionalResolveSingleError` | Case generation, validation and assumptions |
| [evidence](../src/mutagenx/evidence.py) | `ToolErrorEvidence` | Reference labels bound to an ordered trace pair |
| [engine](../src/mutagenx/engine.py) | `DetectorExecution`, `Result`, `verify`, `verify_with_coverage`, `summarize` | [Execution diagnostics](verification.md#execution-diagnostics), pair evaluation, [operator coverage](verification.md#operator-coverage) and aggregation |
| [minimize](../src/mutagenx/minimize.py) | `minimize`, `minimize_with_stats`, `ReductionStats` | Candidate search and [work accounting](minimization.md#work-accounting) using the engine's pair evaluator |

The trace layer has no dependency on operators or detectors. The [contracts module](../src/mutagenx/contracts.py) defines relation names and permitted verdict pairs. Mutation construction uses its validator, and the engine delegates verdict comparison to its pure evaluator. Reduction and verification share pair validation and detector evaluation. Reduction checks [witness identity](minimization.md#search-algorithm) between those steps. A custom operator needs no registration in the Python API.

The evidence module depends only on trace values and the standard library. The [directional check](verification.md#recorded-tool-error-evidence) validates its evidence before calling the detector. The detector cannot supply its own reference labels through this interface.

Both the [console script](../pyproject.toml) and [module entry point](../src/mutagenx/__main__.py) dispatch to [`cli.main`](../src/mutagenx/cli.py). After trace validation, `run` checks any requested report destination, compiles one snapshot of the trusted detector source and runs verification with the selected built-ins. Publication checks the destination again immediately before atomic replacement. [ADR 0015](adr/0015-detector-source-integrity-and-report-destination-safety.md) describes both checks. The library accepts a callable directly. Library calls and default single runs execute in the caller's process. [Isolated execution](execution.md) moves detector initialization, verification and reduction into a fresh process per trace. The parent retains input snapshots, supervises deadlines and [reconstructs expected reports](execution.md#worker-response-validation) from observations before publication. See [ADR 0018](adr/0018-isolated-detector-execution.md) and [ADR 0019](adr/0019-execution-budgets-and-batches.md). See the [security policy](../SECURITY.md).

With `--manifest`, the [provenance module](../src/mutagenx/provenance.py) observes direct imports in the detector module and resolves distribution metadata. The supervisor independently derives deterministic fields from the validated observations and the CLI request. [ADR 0021](adr/0021-custom-applicability-and-variant-identity.md) describes variant matching and [ADR 0022](adr/0022-dependency-provenance.md) defines the metadata model. [ADR 0023](adr/0023-provenance-transparency.md) describes thread-local observation with live builtins.

## Reading the implementation

The algorithm pages use `n` for events and `m` for recorded dependency references. Expected time bounds assume ordinary constant-time hash table operations and bounded strings unless stated otherwise. They describe the implementation, without benchmarking detector code.

The [decision records](adr/README.md) explain trade-offs. The [audit](../AUDIT.md) records reproducible findings for the original snapshot. The [roadmap](roadmap.md) separates proposed changes from current behavior.

## AutoFA detector projection

The optional [source-bound bridge](integrations/autofa.md#trusted-detector-bridge) maps supported event subsets and edits onto independent source snapshots outside the engine. [ADR 0025](adr/0025-autofa-bridge.md) defines the boundary.
