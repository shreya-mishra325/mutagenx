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
