# Synthetic detector evaluation

These three hand-authored traces test one predicate, the presence of any recorded tool error. The [detectors](../examples/synthetic/detectors.py) include a control that reads the structured result status and three deliberately defective alternatives. They exercise specific assumptions and provide no estimate of real-world defect rates or performance.

## Cases and expected results

| Trace | Defect | Expected behavior |
| --- | --- | --- |
| [Invoice attachment](../examples/synthetic/wording.json) | `message_prefix` recognizes only messages beginning with `Error:` | Wording changes the verdict from true to false while status remains `error`. Renaming passes. |
| [Store inventory](../examples/synthetic/identifiers.json) | `call_prefix` ignores errors whose call ID lacks the prefix `call_` | Consistent renaming changes true to false. The timeout text has no wording edit. |
| [Deployment checklist](../examples/synthetic/direction.json) | `inverted` returns the complement of the recorded-error predicate | Resolving the terminal error gives false then true. This satisfies `flip` and violates `positive_to_negative`. |

The status-based control `recorded_error` should pass each case. The third trace is a recorded prefix. Changing its final status and response is a synthetic intervention. It cannot establish that access was restored or the task succeeded.

## Individual commands

Run from the root of an installed checkout or extracted source distribution. Each defective run below should exit 1. Replace the attribute after the colon with `recorded_error` to run its passing control.

```bash
mutagenx run examples/synthetic/wording.json \
  --detector examples/synthetic/detectors.py:message_prefix --minimize --stats
mutagenx run examples/synthetic/identifiers.json \
  --detector examples/synthetic/detectors.py:call_prefix --minimize --stats
mutagenx run examples/synthetic/direction.json \
  --detector examples/synthetic/detectors.py:inverted --directional-any-error --minimize --stats
```

For a saved witness, add `--manifest --report case.json` using a distinct filename per run. See [replay](reproducibility.md).

## Measure all six runs

```bash
python examples/evaluate.py
```

The [harness](../examples/evaluate.py) starts one CLI process per trace and detector using the active interpreter. It reads `--diagnostics --stats --minimize` output with the default 1000 deletion attempts per violation. Each JSON row reports mutation and violation counts, verification and reduction calls, and the number of events in each original seed and reduced pair for violations. An empty counterexample list means the run found no violation. Unexpected statuses stop the harness.

`elapsed_ns` is a single wall-clock interval from `time.perf_counter_ns()` around process execution, including startup, source loading, verification, reduction and JSON output. It excludes parsing by the harness. Process startup, machine load and caching can dominate these small examples. Compare discrete observations using the [regression tests](../tests/test_synthetic.py). Timings are descriptive and have no pass threshold.

## Worker measurements

Run `python examples/benchmark_execution.py` with this checkout installed. The [script](../examples/benchmark_execution.py) prints individual samples and medians. These results come from one macOS 27.2 arm64 host with CPython 3.13.14. They describe synthetic workloads only.

Five fresh interpreters importing the worker and exiting took a median 25.46 ms. The table gives median elapsed milliseconds over three CLI launches per cell. The single-trace columns use a detector with zero configured delay. The batch columns use four independent traces and a 20 ms sleep per invocation to model waiting. Each trace contains independent message events and generates one rename case, giving two calls per single run and eight per batch. No minimization ran.

| Events per trace | In process | Isolated | Batch 1 job | Batch 2 jobs | Batch 4 jobs | Worker MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 26.94 | 74.11 | 411.93 | 228.22 | 134.10 | 23.53 |
| 64 | 27.20 | 74.31 | 411.41 | 229.18 | 133.16 | 23.66 |
| 512 | 28.95 | 74.56 | 421.69 | 235.25 | 138.87 | 23.89 |

Isolation added about 46–47 ms to these single runs, including startup, temporary files, JSON transfer and validation. Waiting can overlap across workers. The measurements cannot predict scaling for CPU-heavy detectors, dense graphs or large reports.

Memory is a separate single-worker sample of process peak RSS through the last detector call using `resource.getrusage`. It excludes later serialization peaks, the supervisor and concurrent workers. The script reports RSS only on macOS and Linux. On the test host `RLIMIT_RSS` and `RLIMIT_AS` shared a resource identifier, and setting a 64 MiB soft address-space limit in a disposable process raised `ValueError`. Address space, resident memory and combined process-tree memory are different quantities. No portable memory limit is claimed.

## Worker validation cost

The [validation harness](../examples/benchmark_validation.py) obtains a real worker response once per scenario. It times nine warm parent decodes and measures peak Python allocations with `tracemalloc` during a separate decode. The input is a sequence of independent file-read calls and recorded errors. The detector checks the parity of matching error messages. Runs request coverage, diagnostics, statistics and a manifest. Reduction uses greedy search with four deletion attempts per violation.

The following measurements compare merged Phase 8 (protocol 1, tree at `8d027a2`) and Phase 8B (protocol 2) on macOS 27.2 arm64 and CPython 3.13.14. Run the same script with `PYTHONPATH` pointing to each checkout's `src` directory, for example `PYTHONPATH=src python examples/benchmark_validation.py`.

| Call/result pairs | Reduction | Worker calls, verification + reduction | Median ms v1 | Median ms v2 | Peak KiB v1 | Peak KiB v2 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Off | 4 + 0 | 0.049 | 0.070 | 23 | 35 |
| 1 | On | 4 + 0 | 0.059 | 0.101 | 29 | 44 |
| 8 | Off | 18 + 0 | 0.555 | 0.654 | 221 | 310 |
| 8 | On | 18 + 56 | 1.052 | 2.309 | 414 | 619 |
| 32 | Off | 66 + 0 | 7.515 | 7.288 | 2846 | 3866 |
| 32 | On | 66 + 248 | 15.068 | 60.354 | 5619 | 7624 |

For the largest reduction the extra median time was 45.286 ms and peak allocations increased by 2005 KiB. Validation repeats deterministic generation and search, including off-target edits. It holds the decoded report and a reconstructed report concurrently. Costs depend on trace size, case count and search path. These samples exclude file capture, preallocated payload and snapshot memory, worker startup and execution, and publication. They measure local decoder costs only. Small timing differences may reflect noise.
