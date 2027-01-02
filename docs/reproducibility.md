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
for key in ("operator_variants", "dependencies"):
    if key not in a or key not in b:
        raise SystemExit(f"Insufficient replay data - {key}")
    if a[key] != b[key]:
        raise SystemExit(f"Changed replay data - {key}")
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
| `operator_variants` | Ordered built-in rule identifiers, one per request |
| `dependencies` | [Partial dependency provenance](#dependency-provenance), independently versioned |
| `configuration` | `coverage`, `diagnostics`, `stats`, `minimize` and the per-violation `max_checks` value, inactive when minimization is disabled. Replay `strategy: "ddmin"` with `--strategy ddmin`. An absent strategy means greedy when minimizing. |
| `execution` | Verification `outcome`, `exit_code`, `stop_reason` and ordered `reductions` with zero-based `result_index` and `stop_reason` |

All digests use lowercase hexadecimal. For canonical encoding, validate with `Trace.from_bytes(raw)`, call `to_dict()` to expand defaults, then use `json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii")` with no trailing newline. This preserves Unicode code points, event order and dependency order. It ignores JSON formatting and key order. It does not infer semantic equivalence.

Run reasons are `all_passed`, `violations_found`, `unresolved_cases` and `no_cases`. Unresolved cases take precedence. Each minimized row additionally records `search_complete` or `budget_exhausted` in the manifest. No reductions are recorded when none ran. Invalid input, loading failures, internal errors and failed publication produce no new manifest. Check the [CLI status](verification.md#exit-codes-and-report-handling) before consuming an existing file.

## Dependency provenance

Phase 9 adds `operator_variants` and `dependencies` to manifest version 1. With `--manifest`, full report rows and their minimized witnesses include `variant`. Earlier manifests lack these fields. Treat absent data as unknown. Without the option, the CLI retains the earlier report layout.

```bash
mutagenx run examples/trace.json --detector examples/synthetic/detectors.py:recorded_error \
  --manifest --dependency mutagnx --isolate
```

`dependencies.schema_version` is 1. Interpret its fields separately.

| Field | Meaning |
| --- | --- |
| `observed_imports` | First successful direct observation per module name, sorted by name. Each record has `module`, `origin` and nullable `source_sha256`. |
| `stdlib_names` | Sorted top-level names in the interpreter's standard-library name set. A name match alone cannot rule out shadowing. |
| `distribution_candidates` | Other observed roots mapped to sorted candidate names from installed metadata. An empty list indicates no usable mapping. Multiple entries are ambiguous. Even one candidate does not establish ownership of a local module. |
| `declared_distributions` | Explicit, deduplicated distribution requests. Repeat `--dependency NAME` with `--manifest`. The same requests are bound in `configuration` when supplied. A request does not establish import or installation. |
| `installed_versions` | Metadata version for each candidate or declared name, or `null` if unavailable or outside the accepted syntax. |

Use bare distribution names of up to 128 ASCII characters with alphanumeric ends and internal letters, digits, dots, underscores or hyphens. Names are lowercased, with runs of separators normalized to a hyphen. Do not pass URLs, paths, credentials, versions or requirement expressions. The lookup uses `importlib.metadata` without importing candidate packages. Metadata discovery can scan the environment once per completed item with non-standard imports, and again in the supervisor for isolated runs.

The detector uses Python's live builtins and normal import dispatch. With a manifest, MutagenX observes recognized absolute import statements in the compiled detector, including nested functions on the executing thread. A cached import can be observed. A `from package import member` statement records the package after successful member lookup. Only dotted ASCII identifiers up to 256 characters with module cache entries are eligible.

Observation is **partial**. An empty list can mean that observation was unavailable. MutagenX skips observation outside CPython, with an existing thread tracer or profiler, or when installation fails. Dynamic calls such as `__import__(name)`, relative imports, unrecognized bytecode, transitive imports and other threads can be missed. Execution beyond the last indexed import in a frame stops opcode observation there, so an earlier skipped branch reached on a later loop iteration can be missed. Use `--dependency` for known distributions requiring explicit tracking.

The thread-local observer is visible through `sys.gettrace()` while active. It can affect timing, especially in loops before pending import sites. Detector code that depends on tracing state or timing may behave differently. Observation and disk sampling count toward an isolated worker's deadline.

Origins are `source`, `extension`, `built-in`, `frozen` or `unknown`. For a non-standard-library name backed by an ordinary Python source loader, the digest samples a readable regular `.py` file after verification and minimization. The source loader and module paths must agree. A module removed or replaced in the cache may have missing or changed metadata. A local module may have a digest and no candidate distribution. Cache reuse, concurrent edits or module initialization can make the file differ from the code executed. Native binaries and their linked libraries are not fingerprinted. Preserve an environment specification separately. See [ADR 0022](adr/0022-dependency-provenance.md) and [ADR 0023](adr/0023-provenance-transparency.md).

## Work and limits

`stats.verification_detector_calls` and `stats.minimization_detector_calls` count actual invocations separately. Each entry in `stats.reductions` identifies its original result by zero-based index and contains [per-search work](minimization.md#work-accounting). Timing is deliberately excluded from stable reports. See the [synthetic evaluation](evaluation.md) for measured runs.

The CLI adds no input paths, environment variables or source contents to the manifest. Hashes can reveal equality or permit guessing low-entropy inputs. A fingerprint does not authenticate its source. The manifest omits service responses, random state, clock and a complete inventory of local edits. Stateful detectors, imported dependencies and external services can change results despite matching inputs. Unlabelled custom edits can share an operator name, target and relation. Preserve external state separately where necessary and use only trusted code.

## Isolated execution and limits

The [private worker protocol](execution.md#worker-response-validation) checks both input snapshots independently of the public manifest option. Its version is separate from the execution manifest schema.

For runs using [Phase 8 options](execution.md), version 1 configuration includes each supplied `max_calls`, `max_cases` and `max_deletions` value. Isolation adds `isolate: true` and `timeout` in seconds (null for no deadline). Batch entries also record `jobs` and zero-based `batch_index`. Compare manifests per completed entry. Changing concurrency changes configuration even when the observed results agree. Workers receive independent detector state. Files and services remain shared.

Count exhaustion and worker failures produce no completed manifest for the affected trace. Record the command separately for failed attempts. Prior reports can be stale.

## AutoFA bridge replay

Retain the original authorized envelope, conversion fingerprints, trusted callable source, pinned checkout, operator variant and reduction budget separately. Rebind the matching item and compare identity verdicts before replay. Ordinary reports omit the source snapshot. See [projection limits](integrations/autofa.md#trusted-detector-bridge).
