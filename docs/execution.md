# Isolated runs, limits and batches

Phase 8 applies to the CLI in this checkout. The published 0.1.0a3 predates these options. Use trusted Python detectors and bounded inputs. A subprocess contains some accidental faults. It has the caller's filesystem, environment and network access.

## One trace

```bash
mutagenx run examples/trace.json --detector examples/detector.py:brittle \
  --isolate --timeout 10 --max-calls 8 --max-cases 4 --minimize \
  --max-deletions 6 --stats --manifest --report isolated.json
```

This example exits 1. Verification uses two cases and four calls. Greedy reduction needs six deletion attempts, two generated cases and four more calls. Lowering any of the three count limits by one stops the run with code 6 and preserves any old report.

By default `run` executes in the caller. With `--isolate`, one fresh interpreter loads the detector once and retains its state through verification and reduction. Detector stdout and stderr are discarded and stdin reads EOF. Ordinary detector exceptions still produce [unresolved evaluations](verification.md). An abnormal exit, including a detector exiting with status 1, is a worker failure. Even a zero exit without a valid reply fails.

## Worker response validation

The supervisor captures the trace and detector source per input position. The worker receives private byte copies and compiles the source using the original filename and encoding rules. The supervisor never imports or invokes the detector. Keep the inputs stable across the batch. Later items can capture different bytes if a file changes.

Private protocol version 3 requires an integer version and index, input identities, an ordered invocation list, sorted direct import observations and one result. The binding covers both raw SHA-256 digests, callable, ordered operator requests and configuration even when `--manifest` is absent. Public reports omit this private envelope. When requested, the supervisor checks the entire version 1 execution manifest, including the canonical trace digest.

The supervisor checks requested and regenerated variants, including both witnesses. The private import list must be empty without a completed manifest. For completed manifests it validates names, ordering, uniqueness, origin categories and digest syntax before rederiving standard-library names, distribution candidates and installed versions. Divergent metadata views can cause exit 5. Import occurrence, loader origin and source samples remain worker observations. See [dependency provenance](reproducibility.md#dependency-provenance).

Each invocation contributes a Boolean verdict, abstention or the type name for an exception or invalid return. The supervisor derives prevented calls and applies the [execution policy](verification.md#execution-diagnostics), including cases where a successful verdict remains visible only in diagnostics. It generates every expected built-in edit from the captured seed in order and recomputes labels, results and operator coverage. It checks count failures and completed searches against the same [work limits](#work-limits). The validation counters describe expected work and add no detector invocations.

For each minimized violation the supervisor follows the requested deletion schedule from the original trace, removes recorded descendants, regenerates candidates and checks acceptance against the observed ordered verdicts. Dynamic edits such as an identifier prefix are recomputed on each smaller trace. A different valid trace or a valid subset inconsistent with the search is rejected.

A mismatched response, missing or extra observation, or inconsistent result yields code 5 and preserves any existing report. Loading and internal failure records cannot establish a successful verification. A worker can still invent a consistent observation sequence. See [ADR 0020](adr/0020-worker-protocol-integrity.md) for assumptions and costs.

## Work limits

Each trace starts with independent counters. Count limits accept nonnegative decimal integers. The three new counters are optional in either mode. An omitted counter is unrestricted. Zero allows work requiring no units. Finishing exactly at a limit is valid.

| Option | Charge and scope |
| --- | --- |
| `--max-cases N` | Reserve a case before constructing each applicable built-in edit during verification and regeneration. Include off-target cases. Count a directional edit once. Inapplicable operators and internal evidence checks are free. |
| `--max-calls N` | Charge immediately before calling the detector, including calls that raise, abstain or return invalid values. Prevented calls are free. Calls made internally by detector code are outside this counter. |
| `--max-deletions N` | Charge before each dependency-closed removal across all violations, including duplicate ddmin attempts. Requires `--minimize`. |
| `--max-checks N` | Existing soft search limit per violation, default 1000. Requires `--minimize`. Reaching it retains the best witness and can record `budget_exhausted`. |
| `--timeout S` | Finite nonnegative wall seconds per isolated worker. Requires `--isolate` or `batch`. Omitted means no deadline. Zero prevents launch. |

Only the next requested operation can exhaust a count limit. For example, if both case and call allowances are zero, an applicable edit fails first on cases. In reduction the local search limit is checked first, then total deletions, then cases and calls as needed. A count failure reports the exhausted setting and consumed totals (`calls`, `cases`, `deletions`). No partial summary is emitted. A crash or timeout can lose observations, so counts are unavailable for those items.

A monotonic deadline starts before spawning the interpreter and covers startup, detector initialization, verification, reduction, response writing and interpreter exit. The supervisor rejects completion observed at or after the deadline. Queueing, parent-side input capture and copying, response validation including search reconstruction, cleanup and final publication are outside it. Process creation, OS scheduling and uninterruptible I/O can delay return. The deadline is not a real-time bound on the CLI.

## Multiple traces

```bash
mutagenx batch examples/trace.json examples/synthetic/identifiers.json \
  --detector examples/detector.py:robust --jobs 2 --timeout 10 \
  --stats --coverage --manifest --report batch.json
```

Batch always isolates each input position, even with one worker (the default). `--jobs` must be positive. The maximum number of simultaneous workers is the smaller of the job count and the number of paths. Keep source and trace files stable. The supervisor snapshots inputs separately for each item, and concurrent access to files, services, clocks or randomness can change detector behavior.

The `runs` array follows input order. Each entry has a zero-based `index`, `exit_code` and either `report` or `error`. Count failures additionally include `used`. On stdout each completed report uses the usual [single-run output selection](verification.md#cli-and-cost). The file contains complete reports. With `--stats`, sum the verification and minimization call counts across completed entries, adding consumed calls from count failures if present. If worker observations were lost, a complete total is unknown.

The parent checks the destination against every trace and the detector before starting workers and immediately before replacement. For batch input the supervisor validates each trace before starting its worker. Batch trace files and isolated detector sources must be regular files. A failed item does not cancel peers. Invalid input, loading failures, exhausted limits and worker or internal failures suppress replacement of the entire batch file. Inspect individual entries on stdout. Completed unresolved checks and violations can be published.

## Termination and cancellation

Argument errors exit 2. Single-run invalid trace input exits 2 before preflight. A failed report preflight exits 4 before detector loading. For each worker, deadline expiry takes priority over interpreting its response. An abnormal exit or invalid reply yields 5. Otherwise use the recorded error or the completed verification outcome.

| Aggregate priority, highest first | Meaning |
| --- | --- |
| 5 | Worker launch or exit failure, malformed response or internal failure |
| 6 | Timeout or hard count limit |
| 3 | Detector loading failure |
| 2 | Invalid trace, any unresolved case or no cases |
| 1 | At least one violation |
| 0 | All traces passed |

A failure to serialize or publish a requested complete result exits 4 before printing the summary. No completed batch file is produced on cancellation. During main-thread supervision the CLI handles SIGINT and SIGTERM by cancelling queued work, stopping active workers, waiting for cleanup and returning 130. A worker's own interrupt is a worker failure.

On POSIX each worker starts a new session. The supervisor kills its process group on timeout, cancellation and ordinary exit, and waits for the direct child. On Windows it terminates and waits for the direct child only. Escaped descendants, abrupt parent death, external side effects and cleanup after a system crash are outside these guarantees. Temporary directories may contain trace, detector source and report bytes. See [security guidance](../SECURITY.md).
