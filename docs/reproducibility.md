# Reproducing a verification run

Use `--manifest` to record which inputs and settings produced a completed run. Use `--stats` independently to measure work. Both options add fields to the CLI's JSON header and to any report file. The header omits trace contents unless full diagnostic output is requested. A report file always contains full result rows. Treat it as sensitive.

## Capture and replay

Run from the same source checkout and use a fresh output name for each run. This example intentionally returns exit code 1 for the wording violation.

```bash
mutagenx run examples/trace.json --detector examples/detector.py:brittle \
  --minimize --max-checks 6 --manifest --stats --report first.json
```

Keep the exact trace and detector files, package revision, interpreter, dependency versions and command with the report. Store any sensitive details separately. Recreate the environment and repeat the invocation.

```bash
mutagenx run examples/trace.json --detector examples/detector.py:brittle \
  --minimize --max-checks 6 --manifest --stats --report replay.json
```

Compare fingerprints first, then settings, observed outcomes, work and witnesses. Run this snippet in the directory containing the two reports.

```python
import json
from pathlib import Path

first, replay = (json.loads(Path(path).read_bytes()) for path in ("first.json", "replay.json"))
a, b = first["manifest"], replay["manifest"]
if a["schema_version"] != 1 or b["schema_version"] != 1:
    raise SystemExit("Unsupported manifest version")
changed = []
for group, key in (("trace", "raw_sha256"), ("trace", "canonical_sha256"),
                   ("detector", "source_sha256"), ("detector", "callable")):
    if a[group][key] != b[group][key]:
        changed.append(f"{group}.{key}")
if changed:
    raise SystemExit("Changed inputs - " + ", ".join(changed))
for key in ("mutagenx_version", "python_version", "configuration", "operators"):
    if a[key] != b[key]:
        raise SystemExit(f"Changed run setting - {key}")
if first != replay:
    raise SystemExit("Different execution results or work")
print("Matching inputs, settings and observations")
```

To exercise the comparison, run the replay command on a copy of the trace with a trailing newline added. Only `trace.raw_sha256` should change. A changed message also changes the canonical hash. Adding a comment to the detector changes `detector.source_sha256` even if verdicts stay the same. Review any modified code before executing it.

## Manifest version 1

| Field | Meaning |
| --- | --- |
| `schema_version` | Integer 1, independent of the trace schema |
| `mutagenx_version`, `python_version` | Package version and interpreter version |
| `trace.raw_sha256` | SHA-256 of the exact bytes decoded as UTF-8 |
| `trace.canonical_sha256` | SHA-256 of the normalized v1 encoding defined below |
| `detector.source_sha256`, `detector.callable` | SHA-256 of the exact bytes compiled and the selected attribute name |
| `operators` | Ordered requests, including those that yielded no mutations |
| `configuration` | `coverage`, `diagnostics`, `stats`, `minimize` and the per-violation `max_checks` value, inactive when minimization is disabled. Replay `strategy: "ddmin"` with `--strategy ddmin`. An absent strategy means greedy when minimizing. |
| `execution` | Verification `outcome`, `exit_code`, `stop_reason` and ordered `reductions` with zero-based `result_index` and `stop_reason` |

All digests use lowercase hexadecimal. For canonical encoding, validate with `Trace.from_bytes(raw)`, call `to_dict()` to expand defaults, then use `json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii")` with no trailing newline. This preserves Unicode code points, event order and dependency order. It ignores JSON formatting and key order. It does not infer semantic equivalence.

Run reasons are `all_passed`, `violations_found`, `unresolved_cases` and `no_cases`. Unresolved cases take precedence. Each minimized row additionally records `search_complete` or `budget_exhausted` in the manifest. No reductions are recorded when none ran. Invalid input, loading failures, internal errors and failed publication produce no new manifest. Check the [CLI status](verification.md#exit-codes-and-report-handling) before consuming an existing file.

## Work and limits

`stats.verification_detector_calls` and `stats.minimization_detector_calls` count actual invocations separately. Each entry in `stats.reductions` identifies its original result by zero-based index and contains [per-search work](minimization.md#work-accounting). Timing is deliberately excluded from stable reports. See the [synthetic evaluation](evaluation.md) for measured runs.

The CLI adds no input paths, environment variables or source contents to the manifest. Hashes can reveal equality or permit guessing low-entropy inputs. A fingerprint does not authenticate its source. The manifest omits dependency identities, service responses, random state, clock and local edits to MutagenX itself. Stateful detectors, imported dependencies and external services can change results despite matching inputs. An operator name cannot distinguish custom edit variants. Preserve external state separately where necessary and use only trusted code.

## Isolated execution and limits

The [private worker protocol](execution.md#worker-response-validation) checks both input snapshots independently of the public manifest option. Its version is separate from the execution manifest schema.

For runs using [Phase 8 options](execution.md), version 1 configuration includes each supplied `max_calls`, `max_cases` and `max_deletions` value. Isolation adds `isolate: true` and `timeout` in seconds (null for no deadline). Batch entries also record `jobs` and zero-based `batch_index`. Compare manifests per completed entry. Changing concurrency changes configuration even when the observed results agree. Workers receive independent detector state. Files and services remain shared.

Count exhaustion and worker failures produce no completed manifest for the affected trace. Record the command separately for failed attempts. Prior reports can be stale.
