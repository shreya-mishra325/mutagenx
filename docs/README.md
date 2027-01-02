# MutagenX documentation

Start with [installation](../README.md#installation) and the [quickstart](../README.md#quickstart) to reproduce a detector violation using the bundled [examples](../examples/).

## Run a verification

| Task | Reference |
| --- | --- |
| Validate a trace, run a detector or interpret exit codes | [Command-line reference](cli.md) |
| Write a detector, inspect results or reduce a witness | [Python API](python-api.md) |
| Configure workers, timeouts and work limits | [Execution controls](execution.md) |
| Compare fingerprints and replay an experiment | [Reproducibility](reproducibility.md) |

## Understand the verification model

Read the [trace model](trace-model.md) for event and dependency invariants. [Mutation contracts](mutation-contracts.md) define the transformations and their assumptions. [Verification](verification.md) explains relations, evidence, execution diagnostics and coverage. [Minimization](minimization.md) describes witness preservation and the cost of greedy and ddmin searches.

## Integrate and evaluate

- [Synthetic evaluation](evaluation.md) isolates three detector defects with controlled fixtures.
- [AutoFA integration](integrations/autofa.md) documents the optional adapter, trusted callable interface and projection limits.
- [AutoFA interoperability and paired reduction](evaluation/autofa.md) reports the experimental native runner checks, ShellBench results and limits of the comparison.

## Develop and review

- [Contributing](../CONTRIBUTING.md) covers setup, repository layout and pull requests. The [testing guide](testing.md) describes reference models, generated inputs and reproducible test runs.
- [Architecture](architecture.md), [design notes](../DESIGN.md) and [decision records](adr/README.md) explain implementation choices, including [manifests and work accounting](adr/0016-execution-manifests-and-work-accounting.md).
- [Original audit](../AUDIT.md) and [second engineering audit](audits/0002-engineering-audit.md) record findings at their respective revisions.
- [Changelog](../CHANGELOG.md), [roadmap](roadmap.md) and [security policy](../SECURITY.md) cover release history, planned work and vulnerability reporting.
