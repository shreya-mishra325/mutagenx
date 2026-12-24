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

A monotonic deadline starts before spawning the interpreter and covers startup, detector initialization, verification, reduction, response writing and interpreter exit. The supervisor rejects completion observed at or after the deadline. Queueing, parent-side single-trace validation and copying, response validation, cleanup and final publication are outside it. Process creation, OS scheduling and uninterruptible I/O can delay return. The deadline is not a real-time bound on the CLI.

## Multiple traces

```bash
mutagenx batch examples/trace.json examples/synthetic/identifiers.json \
  --detector examples/detector.py:robust --jobs 2 --timeout 10 \
  --stats --coverage --manifest --report batch.json
```

Batch always isolates each input position, even with one worker (the default). `--jobs` must be positive. The maximum number of simultaneous workers is the smaller of the job count and the number of paths. Keep source and trace files stable. Workers read independently, and concurrent access to files, services, clocks or randomness can change detector behavior.

The `runs` array follows input order. Each entry has a zero-based `index`, `exit_code` and either `report` or `error`. Count failures additionally include `used`. On stdout each completed report uses the usual [single-run output selection](verification.md#cli-and-cost). The file contains complete reports. With `--stats`, sum the verification and minimization call counts across completed entries, adding consumed calls from count failures if present. If worker observations were lost, a complete total is unknown.

The parent checks the destination against every trace and the detector before starting workers and immediately before replacement. Batch validates individual traces inside their workers. A failed item does not cancel peers. Invalid input, loading failures, exhausted limits and worker or internal failures suppress replacement of the entire batch file. Inspect individual entries on stdout. Completed unresolved checks and violations can be published.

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

On POSIX each worker starts a new session. The supervisor kills its process group on timeout, cancellation and ordinary exit, and waits for the direct child. On Windows it terminates and waits for the direct child only. Escaped descendants, abrupt parent death, external side effects and cleanup after a system crash are outside these guarantees. Temporary directories may contain trace and report bytes. See [security guidance](../SECURITY.md).
