# MutagenX

MutagenX tests Python detectors that flag failures in recorded AI agent traces. It changes one trace at a time and checks how the detector's verdict changes.

For example, an agent's file read fails. The tool reports `Error: file not found`. Change only the wording to `FileNotFoundException` and keep the structured status `error`. If a detector for recorded tool errors now returns `False`, the pair is a counterexample to its expected behavior.

**Alpha candidate · Python 3.11+ · No third-party runtime dependencies.** The checks run offline. Use trusted detectors and authorized traces. Python detector code runs with your process's permissions.

## Installation

From a source checkout, create a virtual environment and install the package. The examples below assume a POSIX shell in the repository root.

```bash
git clone https://github.com/shreya-mishra325/mutagenx.git
cd mutagenx
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

For development, use `uv sync --locked --extra dev` and prefix the commands below with `uv run --locked --extra dev`.

## Quickstart

```bash
mutagenx check examples/trace.json
mutagenx run examples/trace.json --detector examples/detector.py:robust
mutagenx run examples/trace.json --detector examples/detector.py:brittle \
  --minimize --report report.json
```

The status-based detector passes both checks. The brittle detector searches for the word `error`. Its command **exits 1** and saves a report with one pass and one violation.

```json
{
  "total": 2,
  "pass": 1,
  "violation": 1,
  "unresolved": 0,
  "pass_rate": 0.5
}
```

Inspect the smaller witness in [the example report](examples/brittle-report.json) or print it from your run.

```python
import json
from pathlib import Path

report = json.loads(Path("report.json").read_bytes())
failure = next(r for r in report["results"] if r["outcome"] == "violation")
pair = failure["minimized"]
print(pair["operator"], pair["target"], pair["before"], pair["after"])
for side in ("original", "mutant"):
    event = pair[side]["events"][-1]
    print(event["status"], event["text"])
```

```text
error-wording result True False
error Error: file not found
error FileNotFoundException
```

The reducer removed two unrelated messages. The remaining call and result show exactly which text changed. The second check, renaming identifiers, passed. This is evidence about the detector on this input. It cannot establish whether the agent completed its task.

## Run the synthetic evaluation

```bash
python examples/evaluate.py
```

The [evaluation guide](docs/evaluation.md) gives individual commands, expected outcomes and the timing method. Three synthetic cases test wording, opaque IDs and inverted verdict polarity. Each includes a status-based control. The harness reports actual work and witness sizes. These cases provide regression evidence only.

## Python API

```python
from mutagenx import ErrorWording, RenameIDs, Trace, summarize, verify

def recorded_error(trace: Trace) -> bool:
    return any(e.kind == "tool_result" and e.status == "error" for e in trace.events)

trace = Trace.load("examples/trace.json")
results = verify(recorded_error, trace, [ErrorWording(), RenameIDs()])
print(summarize(results))
print(sum(result.detector_calls for result in results))
```

A detector returns exactly `True`, `False` or `None` for abstention. Invalid returns and ordinary exceptions produce unresolved results. Inspect `original_execution` and `mutant_execution` for details. Keep detectors deterministic and free of side effects.

## Architecture

### 1. Trace intermediate representation

An immutable [trace](docs/trace-model.md) records ordered events, explicit dependencies and structured tool results. Operators receive the same seed independently. Structural validation alone cannot establish that a transformed trace is a feasible execution.

### 2. Metamorphic verification

Each mutation specifies a relation on the ordered pair of verdicts. Choose assumptions that fit the predicate under test.

| CLI selection | Mutation | Expected verdicts |
| --- | --- | --- |
| Default | Change an enumerated error message | Same |
| Default | Consistently rename structured IDs and references | Same |
| `--any-error-contract` | Add a synthetic resolution of a sole terminal tool error | Different |
| `--directional-any-error` | Run only that resolution with independently checked status evidence | `True` then `False` |

The last two options are mutually exclusive. An inverted detector can satisfy the relative `flip` relation. The directional check establishes polarity for the presence of **any recorded tool error**. It makes no claim about real recovery.

Custom operators follow the [mutation contract](docs/mutation-contracts.md). Verification raises `MutationContractError` for malformed cases, identity edits and misattribution. The [verification guide](docs/verification.md) defines all six relations and distinguishes validated evidence, caller assertions and rejected evidence.

### 3. Counterexample minimization

`--minimize` greedily deletes events and their recorded descendants, then regenerates the mutation. Accepted pairs preserve the operator, target, relation and ordered verdicts of the violation. The search can miss smaller witnesses. These fields cannot identify every custom edit variant. See [minimization](docs/minimization.md).

## CLI reference

`mutagenx check TRACE` validates a trace. `mutagenx run TRACE --detector file.py:function` compiles a snapshot of a trusted `.py` entry point. Imports follow ordinary Python cache rules.

| Option | Effect |
| --- | --- |
| `--report PATH` | Write full JSON including the original and transformed traces |
| `--coverage` | Count generated and unresolved cases by operator request |
| `--diagnostics` | Include per-call outcomes. Without a report file this prints full traces. |
| `--minimize` | Include a reduced pair for each violation |
| `--max-checks N` | With minimization, allow N deletion attempts per violation, default 1000 |
| `--stats` | Count verification calls, reduction calls and work per search |
| `--manifest` | Record versioned fingerprints, configuration, operators and termination reasons |

[Replay and compare runs](docs/reproducibility.md) using `--manifest --stats --report PATH`. The deletion budget does not limit total detector calls, generator work or execution time.

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Valid trace or at least one check with all generated cases passing |
| 1 | Violations with no unresolved outcomes |
| 2 | Invalid input or arguments, no generated cases, or any unresolved outcome |
| 3 | Detector loading failed |
| 4 | Unsafe report destination or serialization or publication failure |
| 5 | Internal verification, minimization or result construction failure |

An unresolved result takes precedence over a violation. The pass rate counts decisive cases only. Check coverage before interpreting a high rate. Choose a fresh report path distinct from both inputs. Reports may contain sensitive data. See [exit precedence and atomic replacement](docs/verification.md#exit-codes-and-report-handling) and the [security policy](SECURITY.md).

## Roadmap

### Implemented capabilities

- [x] Immutable traces, dependency validation and deterministic mutation operators
- [x] Python API and CLI with six relations, recorded-error evidence and greedy minimization
- [x] Coverage, execution diagnostics, run manifests and work statistics
- [x] Regression tests, property-based reference checks and three synthetic evaluations

### Initial public alpha requirements

- [x] Validate source and wheel builds, installed tests and documented examples locally
- [ ] Complete independent review and hosted CI for the release candidate
- [ ] Confirm registry name availability and publishing permissions
- [ ] PyPI release

### Post-release planned development

- [ ] Custom non-applicability reasons
- [ ] Stable mutation variants and dependency provenance
- [ ] Dependency-aware delta debugging
- [ ] Detector execution isolation
- [ ] Resource limits, hard timeouts and parallel execution
- [ ] NVIDIA AutoFA interoperability
- [ ] OpenTelemetry interoperability
- [ ] MCP-based agentic detector repair
- [ ] Reproducible research benchmarks

See the [technical roadmap](docs/roadmap.md) for scope and evaluation criteria.

## Documentation and development

- [Architecture](docs/architecture.md) and [decision records](docs/adr/README.md)
- [Testing guide](docs/testing.md), [design notes](DESIGN.md), [original audit](AUDIT.md) and [second audit](docs/audits/0002-engineering-audit.md)
- [Changelog](CHANGELOG.md), [contribution guide](CONTRIBUTING.md) and [code of conduct](CODE_OF_CONDUCT.md)

```bash
uv sync --locked --extra dev
uv run --locked --extra dev pytest -q
uv build
```

MutagenX is an independent project inspired by [NVIDIA AutoFA](https://github.com/NVIDIA/AutoFA). It does not require AutoFA or a model API. Distributed under the [Apache License 2.0](LICENSE).
