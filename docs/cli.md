# Command-line reference

The [execution options](execution.md) require this checkout. They are absent from the published 0.1.0a3 package.

## Commands

Run these examples from a [repository checkout](../README.md#run-the-examples-from-a-checkout). With an activated installation, omit `uv run`. The equivalent module entry point is `python -m mutagenx`.

```bash
uv run mutagenx check examples/trace.json
uv run mutagenx run examples/trace.json --detector examples/detector.py:robust
uv run mutagenx batch examples/trace.json examples/synthetic/wording.json \
    --detector examples/detector.py:robust --jobs 2
```

Use only trusted detector files. Isolated workers run with the caller's permissions. See the [security policy](../SECURITY.md).

| Command or option | Description |
| --- | --- |
| `mutagenx check` | Validate an execution trace |
| `mutagenx run` | Evaluate a detector against trace mutations |
| `mutagenx batch` | Verify traces in independent processes, returning results in input order |

## Verification options

Both `run` and `batch` require `--detector`. Only `run` accepts `--isolate`. The `batch` command always uses workers and alone accepts `--jobs`.

| Option | Description |
| --- | --- |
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

By default the CLI runs `ErrorWording` and `RenameIDs`. Choose at most one tool-error flag. Use the directional check only for the predicate “any recorded tool error”. See [mutation contracts](mutation-contracts.md).

Use `--strategy`, `--max-checks` and `--max-deletions` with `--minimize`. `--max-checks` applies to each violation and `--max-deletions` spans the trace. Neither bounds detector invocations. Use `--max-calls` for that purpose. A timeout requires `run --isolate` or `batch`. See [work limits](execution.md#work-limits).

The CLI compiles the specified `.py` file from its current source bytes. Imported dependencies follow normal Python cache rules. See [detector loading](verification.md#detector-loading) for supported formats and limitations.

Inspect the options available in your installation.

```bash
uv run mutagenx --help
uv run mutagenx run --help
uv run mutagenx batch --help
```

## Exit Codes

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

An unresolved check takes precedence over a violation. A single run interrupted by an operational failure emits no summary. Batch reports individual failures on stdout and preserves the previous file. The CLI rejects report paths that alias the trace or detector, including symbolic and hard links. Publication replaces an independent destination symlink itself and leaves its target unchanged. See [exit precedence and report handling](verification.md#exit-codes-and-report-handling).

## Execution Manifests and Reproducibility

The [quickstart experiment](../README.md#quickstart) can also record input fingerprints and measure the work required to reproduce the violation.

```bash
uv run mutagenx run examples/trace.json \
    --detector examples/detector.py:brittle \
    --minimize --max-checks 6 \
    --manifest --stats \
    --report run.json
```

The versioned manifest records SHA-256 fingerprints of the raw trace bytes, the canonical trace representation, and the exact detector source bytes compiled. It also records the MutagenX and Python versions, selected callable, ordered operator requests, configuration, verification outcome, and termination reasons. It distinguishes direct import observations from candidate distributions and explicitly requested metadata.

In this example, verification makes four detector calls. Minimization attempts six deletions, generates and evaluates two candidates, accepts both, and makes four additional calls. The final unsuccessful scan completes exactly at the budget limit. A budget of four produces the same reduced pair but stops before that scan can establish completion.

Both reporting options are independent and opt-in. The [replay procedure](reproducibility.md) compares fingerprints, settings, and observed results. Matching fingerprints cannot establish identical behavior for stateful detectors, imported dependencies, or external services.
