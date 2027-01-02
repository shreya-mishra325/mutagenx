# Contributing to MutagenX

Read the [code of conduct](CODE_OF_CONDUCT.md) and [architecture](docs/architecture.md). For vulnerabilities, follow the [security policy](SECURITY.md).

## Reporting issues

Search existing issues before opening a new one. Use the bug report form for unexpected behavior. Include the installed version or revision, Python version, platform, exact invocation and the smallest synthetic trace and detector that reproduce the result. Explain which assumption or invariant you expected to hold.

For substantial changes, open a feature request before implementation. Describe the use case, alternatives, compatibility concerns and how a reviewer could verify the improvement. The [roadmap](docs/roadmap.md) identifies open research questions.

## Development environment

Use Python 3.11 or later. Clone the repository, install the locked development dependencies and run the tests.

```bash
git clone https://github.com/shreya-mishra325/mutagenx.git
cd mutagenx
uv sync --locked --extra dev
uv run --locked --extra dev pytest -q
```

Alternatively, in an activated virtual environment, use pip.

```bash
python -m pip install -e '.[dev]'
python -m pytest -q
```

The [CI workflow](.github/workflows/ci.yml) also runs the packaged tests against an installed wheel. For packaging changes, build with `uv build` and check that the source archive contains any required fixtures. Local pytest runs add `src` to the import path and can miss packaging omissions.

## Repository layout

Selected files and directories are shown below.

```text
mutagenx/
├── .github/
│   ├── ISSUE_TEMPLATE/
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/
├── docs/
│   ├── adr/
│   ├── audits/
│   ├── evaluation/
│   ├── integrations/
│   ├── cli.md
│   ├── python-api.md
│   ├── execution.md
│   ├── evaluation.md
│   └── reproducibility.md
├── src/
│   └── mutagenx/
│       ├── __init__.py
│       ├── __main__.py
│       ├── adapters/
│       ├── provenance.py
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

## Property tests

Run `uv run --locked --extra dev pytest -q tests/properties --hypothesis-seed=271828` to explore a second seed. Report the seed, versions and smallest failing example. Keep expected results independent of the algorithm under test. Generate valid traces and malformed inputs separately. See the [testing guide](docs/testing.md) for the default seed, input bounds and reference models.

## Preparing a change

- Work on a focused branch. Follow PEP 8, annotate public interfaces and document exceptional cases. Explain new dependencies or compatibility changes.
- For a fix, add a small regression case that fails on the affected version. For graph or operator changes, check boundaries, seed preservation and the exact fields or edges that may change.
- State the predicate and assumptions behind a verification test. Use independent evidence for expected labels. For reductions, check both verdicts and the regenerated target.
- For performance or research claims, include the baseline, inputs, environment, measurement procedure, budgets and limitations. Separate structural checks from semantic review.
- Update the relevant [guide](docs/architecture.md) and add a [decision record](docs/adr/README.md#adding-a-record) for significant architectural choices.

## AI-assisted development

MutagenX has been developed with assistance from AI coding tools, including OpenAI Codex. The maintainer retains responsibility for architectural decisions, code review, testing, licensing compliance and releases.

AI-assisted contributions are welcome, provided contributors understand, verify and take responsibility for their changes.

## Pull requests

Link the issue when applicable. Summarize the change, its limitations and the checks you ran. Identify anything you could not verify. Review the diff for unrelated edits and sensitive data. Use synthetic examples in public discussions, fixtures and reports.
