# Changelog

## 0.1.0a3

- Add dependency-aware delta debugging with `--minimize --strategy ddmin` and `strategy="ddmin"` in Python. Greedy reduction remains the default.
- Update the packaged README with PyPI installation instructions, the completed publication milestone and links that work outside GitHub.

## 0.1.0a2 - 2026-12-23

- Published the first PyPI alpha as [mutagnx 0.1.0a2](https://pypi.org/project/mutagnx/0.1.0a2/). The Python namespace and CLI remain `mutagenx`.
- Use a fresh environment when [migrating from the GitHub alpha](README.md#installation) to avoid overlapping package files.
- Add manual Trusted Publishing jobs for TestPyPI and PyPI with separate environments.

## 0.1.0a1 - 2026-12-22

Initial public alpha release [v0.1.0a1](https://github.com/shreya-mishra325/mutagenx/releases/tag/v0.1.0a1) for Python 3.11 and later.

- Validate immutable schema-v1 agent traces and recorded dependencies.
- Check detector behavior under error rewording, identifier renaming and synthetic error resolution, including an opt-in directional contract.
- Reduce violations while preserving the recorded witness. Report coverage, execution diagnostics, input fingerprints and work on request.
- Load trusted Python source detectors, including modules that define dataclasses with postponed annotations.
- Write JSON reports atomically and reject destinations that alias the trace or detector source.
- Include three runnable synthetic evaluations and a [replay procedure](docs/reproducibility.md).

For prototype users, `max_checks` now requires an exact nonnegative integer. The default remains 1000 per violation. Existing successful CLI report formats are preserved unless new output options are selected.
