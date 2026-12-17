# MutagenX

**Mutation-driven verification for AI agent failure detectors.**

An early, independent research prototype inspired by NVIDIA AutoFA. AutoFA discovers failure mechanisms; this project tests whether a detector behaves consistently when traces are transformed under explicit assumptions.

MutagenX uses `mutagenx` for the repository, Python distribution, import namespace and CLI. PyPI name availability has not been checked. Nothing has been published to PyPI.

## Install locally

Python 3.11+; no runtime dependencies. From this directory:

```bash
python -m pip install -e '.[dev]'
python -m pytest -q
```

Or with uv:

```bash
uv sync --locked --extra dev
uv run --locked --extra dev pytest -q
source .venv/bin/activate  # bash or zsh, for the CLI commands below
```

## Try it

```bash
mutagenx check examples/trace.json
mutagenx run examples/trace.json --detector examples/detector.py:brittle --minimize --report report.json
mutagenx run examples/trace.json --detector examples/detector.py:robust --any-error-contract
```

The brittle detector fails the wording-invariance check. The robust example passes all three applicable checks. A detector that inverts every answer also passes these checks. Use independently labeled cases to verify which answer means failure.

For completed runs, exit code `0` means all generated checks passed, `1` means a violation with no unresolved checks, and `2` means unresolved checks or no generated cases. Handled input errors also exit with `2`. Detector import failures can exit with `1` before producing a summary. Check for a fresh report before interpreting a violation. The pass rate excludes unresolved checks.

**Trust boundary:** the CLI imports and executes the Python file you supply, with your process's permissions. Do not run untrusted detectors. There is no sandbox, timeout or process isolation. Reports contain trace text; use synthetic or authorized data.

## Python API

```python
from mutagenx import Trace, ErrorWording, RenameIDs, verify, summarize, minimize

trace = Trace.load("examples/trace.json")

def detect(trace):
    return any(event.status == "error" for event in trace.events)

results = verify(detect, trace, [ErrorWording(), RenameIDs()])
print(summarize(results))
```

Detectors return `True`, `False`, or `None` (abstain). They should be deterministic, pure functions. Exceptions and abstentions are unresolved, never successes.

## Architecture

- `trace.py`: immutable versioned trace schema, ordered DAG validation, call/result relationships and cascading dependency removal.
- `mutations.py`: three deterministic operators with explicit assumptions; each generated case carries its relation and target.
- `engine.py`: compares detector verdicts; tracks passed, violated and unresolved checks separately.
- `minimize.py`: reduces the original trace, regenerates the corresponding mutation and retains the original violation polarity. Dependencies are preserved; this is a bounded greedy algorithm, not globally minimal.
- `cli.py`: local CLI with JSON reports and exit codes for CI.

See [the design notes](DESIGN.md) for the research boundaries and [the engineering audit](AUDIT.md) for findings and the development roadmap.

## What is not implemented yet

AutoFA/OTel adapters, real evaluation datasets, cross-framework import, agentic repair, isolation, execution-backed counterfactuals, comprehensive mutation operators, benchmark claims and a dashboard. This prototype uses its own minimal JSON schema and synthetic traces.
