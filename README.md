# MutagenX

[![PyPI](https://img.shields.io/pypi/v/mutagnx?include_prereleases)](https://pypi.org/project/mutagnx/)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue)](https://github.com/shreya-mishra325/mutagenx/blob/main/pyproject.toml)
[![CI](https://github.com/shreya-mishra325/mutagenx/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shreya-mishra325/mutagenx/actions/workflows/ci.yml)
[![Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue)](https://github.com/shreya-mishra325/mutagenx/blob/main/LICENSE)

**Mutation-driven verification for AI agent failure detectors.**

MutagenX is an open-source Python library for evaluating the reliability of agent failure detectors through controlled execution-trace transformations, metamorphic testing, and dependency-aware counterexample minimization.

## Overview

Identifying why an AI agent fails is a fundamental problem in agent evaluation. Systems such as [NVIDIA AutoFA](https://github.com/NVIDIA/AutoFA) address this through automated failure discovery and classification.

However, the detectors responsible for identifying these failures may themselves be unreliable. They can depend on superficial correlations, specific error messages, execution identifiers, or assumptions that do not generalize across execution traces.

MutagenX addresses this second-order verification problem by systematically transforming execution traces and examining whether detector outputs satisfy explicitly defined behavioral relations.

The project brings together concepts from software testing, graph theory, program analysis, and agentic AI reliability.

### Features

- **Trace representation:** Immutable, versioned execution traces with explicit dependency relationships.
- **Mutation engine:** Deterministic, dependency-aware trace transformations.
- **Metamorphic verification:** Evaluation of detector behavior under controlled input transformations.
- **Counterexample minimization:** Reduction of violating trace pairs while preserving recorded dependencies.
- **Extensibility:** A protocol-based interface for implementing custom mutation operators.
- **Developer tooling:** Python API, command-line interface, structured JSON reports, and CI-compatible exit codes.

The core engine has no external runtime dependencies and requires neither model API access nor GPU acceleration.

## Installation

MutagenX requires Python 3.11 or later. Install the [PyPI alpha](https://pypi.org/project/mutagnx/) in a fresh virtual environment.

```bash
python -m pip install mutagnx==0.1.0a3
mutagenx --help
```

Use `mutagnx` for installation, `import mutagenx` in Python, and `mutagenx` on the command line.

**Migrating from the GitHub alpha?** Create a new virtual environment. Both the earlier alpha and the [unrelated audio library](https://pypi.org/project/mutagenx/) install files under `mutagenx/`. Installing either alongside `mutagnx` can overwrite files. Avoid `pip install mutagenx`.

### Install directly from GitHub

To reproduce the [original GitHub alpha](https://github.com/shreya-mishra325/mutagenx/releases/tag/v0.1.0a1), use Git and a separate virtual environment.

```bash
python -m pip install "mutagenx @ git+https://github.com/shreya-mishra325/mutagenx.git@v0.1.0a1"
mutagenx --help
```

To use the development version, install from `main` in a separate environment.

```bash
python -m pip install "git+https://github.com/shreya-mishra325/mutagenx.git@main"
```

Replace `main` with a reviewed full commit SHA to pin a specific revision.

### Run the examples from a checkout

The quickstart uses the repository's `examples/` directory and [uv](https://github.com/astral-sh/uv). The wheel contains only the library and CLI.

```bash
git clone https://github.com/shreya-mishra325/mutagenx.git
cd mutagenx
uv sync --locked --extra dev
```

With pip, run `python -m pip install -e .` from the checkout in a virtual environment and omit `uv run` from the examples.

## Quickstart

Validate an execution trace:

```bash
uv run mutagenx check examples/trace.json
```

Evaluate a failure detector against controlled trace transformations:

```bash
uv run mutagenx run examples/trace.json \
    --detector examples/detector.py:brittle \
    --minimize \
    --report report.json
```

Output:

```json
{
  "total": 2,
  "pass": 1,
  "violation": 1,
  "unresolved": 0,
  "pass_rate": 0.5
}
```

Consider a detector that identifies tool failures by searching for the word `error`.

| Tool response | Detector verdict |
| --- | --- |
| `Error: file not found` | `True` |
| `FileNotFoundException` | `False` |

Although both responses represent the same recorded tool failure, the detector produces different verdicts.

MutagenX identifies this inconsistency as a metamorphic violation and attempts to reduce the violating trace pair to a smaller reproducible counterexample.

The generated report contains the original trace, transformed trace, mutation assumptions, detector verdicts, verification outcome, and minimized counterexample.

This command exits with code `1` because the wording transformation exposes a violation. In the [example report](https://github.com/shreya-mishra325/mutagenx/blob/main/examples/brittle-report.json), the minimized pair retains only the tool call and its result. Both results have status `error`, yet the verdict changes from `True` to `False`.

## How It Works

```mermaid
flowchart TD
    A[Execution Trace] --> B[Structural Validation]
    B --> C[Original Trace]
    B --> D[Mutation Engine]
    D --> E[Transformed Trace]
    C --> F[Detector Execution]
    E --> F
    F --> G[Metamorphic Verification]
    G --> H[Pass]
    G --> I[Violation]
    G --> J[Unresolved]
    I --> K[Counterexample Minimization]
    H --> L[Verification Report]
    K --> L
    J --> L
```

### 1. Trace Intermediate Representation

An execution trace is represented as an ordered sequence of immutable events with explicit dependency relationships.

Its dependency structure forms a directed acyclic graph (DAG), where vertices represent execution events and edges represent recorded dependencies.

```mermaid
flowchart TD
    A[User Request] --> B[Tool Call]
    B --> C[Tool Result]
    C --> D[Agent Response]
```

Dependencies must reference preceding events. This allows structural validation in expected:

$$
O(V + E)
$$

time, where $V$ is the number of events and $E$ is the number of dependency edges.

Representing execution histories as structured graphs rather than unstructured text enables dependency-preserving transformations and counterexample reduction.

Immutable traces prevent accidental state contamination between independent mutation experiments.

### 2. Metamorphic Testing

Conventional software testing requires an expected output for each input. For complex agent failure detectors, independently establishing these outputs can be expensive or impractical.

This is known as the **test oracle problem**.

Metamorphic testing addresses this problem by specifying expected relationships between outputs obtained from related inputs.

Let $T$ denote an execution trace, $M$ a mutation operator, and $D$ a failure detector.

A transformed trace is defined as:

$$
T' = M(T)
$$

The verification engine evaluates the relationship between:

$$
D(T) \quad \text{and} \quad D(T')
$$

#### Behavioral Invariance

For a transformation that preserves the target behavior, the detector's verdict should remain unchanged:

$$
D(T) = D(M(T))
$$

Examples include equivalent error-message transformations and consistent renaming of opaque event identifiers.

#### Behavioral Sensitivity

For an applicable transformation that changes the presence of the target behavior, the detector's Boolean verdict should change:

$$
D(T) \neq D(M(T))
$$

Such relations are valid only under the corresponding detector-specific assumptions.

Unlike traditional mutation testing, which modifies the program under test, MutagenX transforms the inputs supplied to the detector.

### 3. Counterexample Minimization

Agent execution traces may contain numerous events unrelated to a detector inconsistency.

MutagenX attempts to reduce a violating trace pair by removing events and their transitive dependants while reproducing the original violation.

The underlying optimization objective is:

$$
\min_{T' \subseteq T} |T'|
$$

Subject to the following constraints:

- The reduced trace remains structurally valid.
- The original mutation remains applicable.
- The operator, target, declared variant and metamorphic relation are preserved.
- The original detector verdict pair and violation are reproduced.

Greedy reduction tries one event at a time in reverse order. With `--minimize --strategy ddmin`, the reducer tries groups of events together. This can remove two context messages even when deleting either one alone changes the verdict pair. Neither strategy guarantees a globally smallest example.

The default budget is 1,000 attempted deletions per violation. Each deletion includes the selected events and their recorded descendants. A single attempt may generate multiple mutations and invoke the detector more than twice. Separate CLI limits can bound calls and worker time.

In Python, pass `strategy="ddmin"` to `minimize()` or `minimize_with_stats()`. Both default to `"greedy"`.

## Python API

MutagenX can be used independently of its command-line interface.

```python
from mutagenx import (
    Trace,
    ErrorWording,
    RenameIDs,
    verify,
    summarize,
)

trace = Trace.load("examples/trace.json")


def detector(trace: Trace) -> bool:
    return any(
        event.kind == "tool_result"
        and event.status == "error"
        for event in trace.events
    )


operators = [
    ErrorWording(),
    RenameIDs(),
]

results = verify(detector, trace, operators)

print(summarize(results))
```

### Detector Interface

A detector is a callable that accepts a trace and returns a Boolean verdict or abstains.

```python
Callable[[Trace], bool | None]
```

| Return value | Interpretation |
| --- | --- |
| `True` | The target behavior is present |
| `False` | The target behavior is absent |
| `None` | Insufficient evidence or abstention |

Detectors should be deterministic and free of side effects to ensure reproducible verification.

### Execution Statistics

For engine-generated results, `sum(result.detector_calls for result in results)` counts actual verification calls, including abstentions and exceptions. Calls prevented by rejected evidence or an exception on the original trace contribute nothing.

For a violation, `minimize_with_stats(detector, result, operator, max_checks=1000)` returns the reduced `Result` and an immutable `ReductionStats` record. The original `minimize()` interface returns only the reduced result. Both functions require an exact nonnegative integer budget. See [work accounting](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/minimization.md#work-accounting) for the counting rules.

## CLI Reference

The [Phase 8 execution options](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/execution.md) require this checkout. They are absent from the published 0.1.0a3 package.

| Command or option | Description |
| --- | --- |
| `mutagenx check` | Validate an execution trace |
| `mutagenx run` | Evaluate a detector against trace mutations |
| `mutagenx batch` | Verify traces in independent processes, returning results in input order |
| `--jobs N` | Set batch concurrency (default 1) |
| `--isolate` | Run a single trace in a fresh process |
| `--timeout S` | Set a wall-clock deadline in seconds for each isolated worker |
| `--max-calls N`, `--max-cases N`, `--max-deletions N` | Limit detector calls, generated cases and reduction attempts across one trace |
| `--detector` | Execute a trusted Python source file as `file.py:function` |
| `--minimize` | Reduce violating counterexamples |
| `--strategy {greedy,ddmin}` | Select the search used with `--minimize` (default `greedy`) |
| `--max-checks N` | Set the deletion budget per violation with `--minimize` (default 1000) |
| `--manifest` | Include input fingerprints, variants, dependency observations, configuration, and termination reasons |
| `--dependency NAME` | With `--manifest`, request installed metadata for a distribution (repeatable) |
| `--stats` | Report detector calls separately for verification and minimization, with work statistics for each reduction |
| `--report` | Export a structured JSON report to a path distinct from both inputs |
| `--coverage` | Include per-operator applicability, reasons and outcome counts |
| `--diagnostics` | Include per-trace execution details. Without `--report`, print the full report including traces to stdout. |
| `--any-error-contract` | Add the relative tool-error sensitivity test |
| `--directional-any-error` | Run only the evidence-backed recorded tool error check |

The CLI compiles the specified `.py` file from its current source bytes. Imported dependencies follow normal Python cache rules. See [detector loading](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/verification.md#detector-loading) for supported formats and limitations.

For additional options:

```bash
uv run mutagenx --help
uv run mutagenx run --help
```

### Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | Trace validation succeeded, or at least one check ran and all passed |
| `1` | One or more violations without unresolved checks |
| `2` | Invalid arguments or trace, unresolved checks, or no generated cases |
| `3` | Detector loading failed |
| `4` | Unsafe report destination, JSON serialization failure or report writing failure |
| `5` | Internal failure, worker failure or invalid worker response |
| `6` | Worker timeout or exhausted per-trace limit |
| `130` | Interrupted worker supervision |

An unresolved check takes precedence over a violation. A single run interrupted by an operational failure emits no summary. Batch reports individual failures on stdout and preserves the previous file. The CLI rejects report paths that alias the trace or detector, including symbolic and hard links. Publication replaces an independent destination symlink itself and leaves its target unchanged. See [exit precedence and report handling](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/verification.md#exit-codes-and-report-handling).

### Execution Manifests and Reproducibility

The quickstart experiment can also record input fingerprints and measure the work required to reproduce the violation.

```bash
uv run mutagenx run examples/trace.json \
    --detector examples/detector.py:brittle \
    --minimize --max-checks 6 \
    --manifest --stats \
    --report run.json
```

The versioned manifest records SHA-256 fingerprints of the raw trace bytes, the canonical trace representation, and the exact detector source bytes compiled. It also records the MutagenX and Python versions, selected callable, ordered operator requests, configuration, verification outcome, and termination reasons. It distinguishes direct import observations from candidate distributions and explicitly requested metadata.

In this example, verification makes four detector calls. Minimization attempts six deletions, generates and evaluates two candidates, accepts both, and makes four additional calls. The final unsuccessful scan completes exactly at the budget limit. A budget of four produces the same reduced pair but stops before that scan can establish completion.

Both reporting options are independent and opt-in. The [replay procedure](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/reproducibility.md) compares fingerprints, settings, and observed results. Matching fingerprints cannot establish identical behavior for stateful detectors, imported dependencies, or external services.

## Mutation Operators

Mutation operators define trace transformations together with assumptions about expected detector behavior.

| Operator | Relation | Transformation |
| --- | --- | --- |
| `ErrorWording` | Invariance | Replaces a supported file-not-found error message with equivalent wording |
| `RenameIDs` | Invariance | Consistently renames event identifiers and structured references |
| `ResolveSingleError` | Sensitivity | Replaces a sole terminal tool error with a synthetic success |
| `DirectionalResolveSingleError` | Positive to negative | Applies the same edit and independently checks both expected verdicts against recorded statuses |

The first two operators are enabled by default.

`ResolveSingleError` is an explicit opt-in operator intended specifically for detectors of any recorded tool error. It does not simulate actual agent recovery.

To require a positive verdict before the edit and a negative one afterward, use `DirectionalResolveSingleError()` in Python or run the standalone check with the CLI.

```bash
uv run mutagenx run examples/trace.json --detector examples/detector.py:robust --directional-any-error
```

The [reference oracle](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/verification.md#recorded-tool-error-evidence) reads structured tool-result statuses on each trace. It makes no claim about overall task failure. The two tool-error flags are mutually exclusive. If no single terminal error can be resolved, the standalone check generates no cases and exits with code 2.

Custom operators implement the [`Operator` protocol](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/mutation-contracts.md#runtime-validation). Malformed cases, mismatched producer names and unchanged traces raise `MutationContractError` before the detector runs on that pair.

## Verification Semantics

Each structurally valid mutation produces one of three verification outcomes:

| Outcome | Description |
| --- | --- |
| `pass` | The expected metamorphic relation is satisfied |
| `violation` | The observed verdicts contradict the expected relation |
| `unresolved` | Required evidence was invalid or missing, or the detector abstained, returned an invalid value, or raised an exception |

The reported pass rate is calculated over decisive checks:

$$
\text{Pass Rate} =
\frac{\text{Passed}}
{\text{Passed} + \text{Violations}}
$$

When no decisive checks exist, the pass rate is undefined.

Custom operators can supply a `non_applicability_reason(trace)` hook and a stable `Mutation.variant` for each distinct edit. Both reducers preserve declared variants. Unlabelled custom edits retain weaker matching.

To see which operators generated cases, use `verify_with_coverage()` in Python or add `--coverage` to `mutagenx run`. The [coverage report](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/verification.md#operator-coverage) separates operator applicability from the fraction of generated cases with decisive verdicts. A run can pass even when some requested operators generated no cases.

Inspect `result.original_execution` and `result.mutant_execution` to see which calls returned a verdict, abstained, failed or were prevented. Use `result.to_dict(diagnostics=True)` or `--diagnostics` to include [execution diagnostics](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/verification.md#execution-diagnostics) in reports.

Metamorphic consistency should not be interpreted as absolute detector correctness.

For example, a detector that globally inverts its Boolean outputs can still satisfy both equality and inequality relations. Establishing directional correctness requires independently grounded behavioral evidence.

Directional results include [`evidence_status`](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/verification.md#reading-results) to distinguish independently validated labels (`validated`), caller-defined expectations (`caller_asserted`) and failed evidence checks (`rejected`). Ordinary relative reports omit this field.

Similarly, structural validity does not establish semantic validity. A transformed trace may satisfy all dependency constraints without representing a coherent or realizable agent execution.

These distinctions are central to the project's verification methodology.

## Synthetic Evaluation

The [evaluation harness](https://github.com/shreya-mishra325/mutagenx/blob/main/examples/evaluate.py) compares a detector that reads structured tool-result statuses with three deliberately defective detectors. Each synthetic trace isolates a different verification problem.

| Scenario | Defective detector | Expected violation |
| --- | --- | --- |
| Invoice attachment | `message_prefix` | Rewording an error changes the verdict despite an unchanged status |
| Store inventory | `call_prefix` | Renaming opaque identifiers changes the verdict despite preserved references |
| Deployment checklist | `inverted` | Resolving the recorded error produces `(False, True)` instead of `(True, False)` |

```bash
uv run python examples/evaluate.py
```

The harness reports mutation and violation counts, detector invocations, counterexample sizes, and elapsed time for each CLI process. Timings include process startup. These hand-authored cases provide regression evidence and cannot establish real-world detection rates or comparative performance. See the [evaluation guide](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/evaluation.md) for individual commands and expected outcomes.

## Architecture

MutagenX separates trace representation, transformation, verification, and reduction into independent modules.

| Module | Responsibility |
| --- | --- |
| `trace.py` | Immutable trace representation, serialization, and dependency validation |
| `mutations.py` | Mutation operators and behavioral assumptions |
| `contracts.py` | Relation validation and [permitted verdict pairs](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/verification.md#permitted-verdict-pairs) |
| `evidence.py` | Independent reference labels for recorded tool errors |
| `engine.py` | Detector execution, result aggregation and operator coverage |
| `minimize.py` | Dependency-aware counterexample reduction |
| `isolation.py`, `_worker.py` | Worker supervision and execution |
| `limits.py` | Per-trace work budgets |
| `provenance.py` | Direct import observations and distribution metadata |
| `cli.py` | Command-line interface and report generation |

The architecture prioritizes deterministic execution, explicit behavioral assumptions, minimal runtime dependencies, and separation of concerns.

## Documentation

- [Architecture](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/architecture.md) and [architectural decision records](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/adr/README.md)
- [Trace model](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/trace-model.md) and [mutation contracts](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/mutation-contracts.md)
- [Verification](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/verification.md), [counterexample minimization](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/minimization.md) and [examples](https://github.com/shreya-mishra325/mutagenx/tree/main/examples/)
- [Reproducibility](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/reproducibility.md), [synthetic evaluation](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/evaluation.md) and [ADR 0016 on execution manifests and work accounting](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/adr/0016-execution-manifests-and-work-accounting.md)
- [Changelog](https://github.com/shreya-mishra325/mutagenx/blob/main/CHANGELOG.md) and [second engineering audit](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/audits/0002-engineering-audit.md)
- [Design notes](https://github.com/shreya-mishra325/mutagenx/blob/main/DESIGN.md), [engineering audit](https://github.com/shreya-mishra325/mutagenx/blob/main/AUDIT.md) and [development roadmap](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/roadmap.md)

## Research Direction

MutagenX explores open problems at the intersection of software verification, program analysis, and agent reliability.

| Research area | Objective |
| --- | --- |
| Directional metamorphic contracts | Establish detector verdict polarity using independently grounded evidence |
| Mutation generation | Develop composable, dependency-preserving transformation operators |
| Semantic validation | Distinguish meaningful trace transformations from merely structurally valid ones |
| Counterexample minimization | Compare greedy reduction and delta debugging with graph slicing |
| Trace interoperability | Support execution traces from AutoFA and other agent evaluation frameworks |
| Detector execution | Evaluate resource controls and stronger isolation |
| Agentic repair | Investigate counterexample-guided detector repair through validated feedback loops |
| Experimental evaluation | Establish reproducible benchmarks, baseline comparisons, and ablation studies |

A central research question is whether dependency-aware metamorphic testing can expose more detector defects than unconstrained trace mutations or conventional regression testing under comparable computational budgets.

These research directions represent planned and ongoing work rather than implemented capabilities or established experimental results.

## Roadmap

### Implemented capabilities

- [x] Immutable traces, dependency validation and deterministic mutation operators
- [x] Python API and CLI with six relations, recorded-error evidence and greedy minimization
- [x] Dependency-aware delta debugging
- [x] Opt-in process isolation, per-trace work limits, worker deadlines and ordered parallel batches
- [x] Coverage, execution diagnostics, run manifests and work statistics
- [x] Custom non-applicability reasons
- [x] Stable mutation variants and partial dependency provenance
- [x] Regression tests, property-based reference checks and three synthetic evaluations

### Initial public alpha requirements

- [x] Validate source and wheel builds, installed tests and documented examples locally
- [x] Complete independent review and hosted CI for the alpha release
- [x] Review Git history and release artifacts for private information before public access
- [x] Publish the GitHub alpha and verify installation from its tag in a clean environment
- [x] Publish [mutagnx 0.1.0a2 on PyPI](https://pypi.org/project/mutagnx/0.1.0a2/) and verify installation in a clean environment

### Post-release planned development

- [ ] Check for CLI name collisions
- [ ] Stronger resource controls and sandbox evaluation
- [ ] NVIDIA AutoFA interoperability
- [ ] OpenTelemetry interoperability
- [ ] MCP-based agentic detector repair
- [ ] Reproducible research benchmarks

See the [technical roadmap](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/roadmap.md) for scope and evaluation criteria.

## Limitations

MutagenX is currently an early-stage research implementation.

- Metamorphic consistency does not prove detector correctness.
- Structural validity does not guarantee semantic equivalence.
- Offline trace transformations are not executed counterfactuals and cannot independently establish causal effects.
- Counterexample minimization does not guarantee global minimality.
- The current implementation supports a minimal trace schema and a limited set of mutation operators.
- The optional [NVIDIA AutoFA trajectory adapter](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/integrations/autofa.md) imports a subset of native steps. A source-bound bridge supports trusted offline Python step detectors.

Detector functions execute with the host process's permissions. Optional worker deadlines provide fault containment. There is no security sandbox. Only trusted detector implementations and authorized trace data should be used. See the [security policy](https://github.com/shreya-mishra325/mutagenx/blob/main/SECURITY.md) for safe handling and private vulnerability reporting.

## Development

Clone the repository and install the development dependencies:

```bash
git clone https://github.com/shreya-mishra325/mutagenx.git
cd mutagenx
uv sync --locked --extra dev
```

Run the test suite:

```bash
uv run --locked --extra dev pytest -q
```

The [testing guide](https://github.com/shreya-mishra325/mutagenx/blob/main/docs/testing.md) describes the generated traces, exhaustive small-graph checks, independent verification models and how to replay a failing seed.

Build the Python distribution:

```bash
uv build
```

### Project Structure

```text
mutagenx/
├── .github/
│   ├── ISSUE_TEMPLATE/
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/
├── docs/
│   ├── adr/
│   ├── audits/
│   ├── execution.md
│   ├── evaluation.md
│   └── reproducibility.md
├── src/
│   └── mutagenx/
│       ├── __init__.py
│       ├── __main__.py
│       ├── trace.py
│       ├── mutations.py
│       ├── contracts.py
│       ├── evidence.py
│       ├── engine.py
│       ├── minimize.py
│       ├── limits.py
│       ├── isolation.py
│       ├── _worker.py
│       └── cli.py
├── examples/
│   ├── synthetic/
│   ├── benchmark_execution.py
│   └── evaluate.py
├── tests/
├── CHANGELOG.md
├── DESIGN.md
├── AUDIT.md
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── SECURITY.md
├── MANIFEST.in
├── pyproject.toml
├── uv.lock
└── LICENSE
```

## Contributing

MutagenX welcomes contributions from software engineers, researchers, students, and developers interested in agentic AI reliability and software verification.

Areas of particular interest include:

- Metamorphic testing and behavioral contract design.
- Graph algorithms and dependency-preserving transformations.
- Counterexample minimization and program analysis.
- Property-based testing and verification correctness.
- Agent trace interoperability.
- Execution isolation and performance optimization.
- Reproducible experiments and research benchmarks.
- Technical documentation and developer experience.

See the [contribution guide](https://github.com/shreya-mishra325/mutagenx/blob/main/CONTRIBUTING.md) for issue reporting, development setup and pull requests. Follow the [code of conduct](https://github.com/shreya-mishra325/mutagenx/blob/main/CODE_OF_CONDUCT.md) in project discussions.

For substantial features or architectural changes, please open an issue describing the problem, proposed approach, and relevant design considerations before beginning implementation.

Contributions should prioritize correctness, maintainability, reproducibility, and clearly documented assumptions.

## Acknowledgements

MutagenX is an independent open-source project inspired by [NVIDIA AutoFA](https://github.com/NVIDIA/AutoFA) and established research in metamorphic testing, mutation analysis, and automated debugging.

### Research Foundations

- Chen et al. *Metamorphic Testing: A Review of Challenges and Opportunities.*
- Jia and Harman. *An Analysis and Survey of the Development of Mutation Testing.*
- Zeller and Hildebrandt. *Simplifying and Isolating Failure-Inducing Input.*

## License

MutagenX is distributed under the [Apache License 2.0](https://github.com/shreya-mishra325/mutagenx/blob/main/LICENSE)
