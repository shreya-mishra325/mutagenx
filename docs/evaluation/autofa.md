# Phase 10C. AutoFA interoperability and paired reduction

## Questions and design

Can a source-bound bridge preserve the verdict and abstention behavior of real AutoFA examples? Does ddmin's advantage at 12 deletion checks persist with more checks or with equal detector-call allowances? The hypotheses were identity equivalence for the supported profile and a larger early reduction from partition search. We did not assume either algorithm finds a global minimum.

Base revision `1c117d6`, with the snapshot repair described below. The licensed [ShellBench archives](https://github.com/NVIDIA/AutoFA/blob/1f5fe5ef9f8ba1348cfa687bf583cd006f4f446f/eval_data/LICENSE-shellbench-traces.txt) came from NVIDIA AutoFA `1f5fe5ef9f8ba1348cfa687bf583cd006f4f446f`. SHA-256 digests of compressed inputs follow.

| Archive | SHA-256 | Disposition |
|---|---|---|
| shellbench-fable.tar.zst | `97ff1c4bab356f9466e739510f55008250dde64530298bc31e3a725b10b850c2` | 103 accepted, 77 missing status |
| shellbench-astra.tar.zst | `c81e7eca47912a2bf040c6e1601fd20db512f9e024fdfaa09dd3e155b97fdf92` | All 180 rejected at unsupported role |

We streamed regular `agent/trajectory.json` records in archive order. No sampling was applied. Fable's 303 missing statuses include 189 absent raw records and 114 file operations without authoritative outcomes. This excludes 42.8% of trajectories and can bias the sample toward particular tools. Rejection describes evidence coverage. It supplies no detector verdict. Astra cannot support a second comparison under this profile.

## Binding and compatibility review

The previous bridge validated a mutable item and subsequently read its response again. A controlled change to arguments between those operations replaced the detector-visible value despite the validated conversion. The bridge now validates the exact serialized snapshot it retains. It requires ordinary JSON data and a trusted callable. Concurrent writers can still disrupt snapshot acquisition. The conversion fingerprint does not authenticate the caller.

The [reference tests](../../tests/test_autofa_reference.py) independently construct expected paired offsets, identifiers, retained arguments and metadata after deletion and renaming. The archive gate compares text, status and dependency positions against raw fields. The [projection rules](../integrations/autofa.md#trusted-detector-bridge) still exclude stale top-level derived surfaces, contradictory renderings and unrepresentable histories. A projection exception consumes a bridge invocation but prevents the underlying detector call. Bare trace values cannot identify which original artifact supplied identical values.

### Native experiment

The [test-only runner](../../tests/autofa_native.py) checks the exact source digests of two reviewed snippets in the local upstream checkout. It passes only those snippets to AutoFA's native `run_detector` with default validation, derivation and sentinel policies. It catches only `DetectorAbstained` and returns `None` to MutagenX. Other exceptions remain exceptions. No upstream source or data is distributed.

| Unmodified upstream source | Control | Fable identity and rename |
|---|---|---|
| [NVIDIA test fixture](https://github.com/NVIDIA/AutoFA/blob/1f5fe5ef9f8ba1348cfa687bf583cd006f4f446f/tests/test_trajectory.py), observation containing AssertionError | Positive before and after rename | 103 negative pairs |
| [NVIDIA documentation](https://github.com/NVIDIA/AutoFA/blob/1f5fe5ef9f8ba1348cfa687bf583cd006f4f446f/docs/detectors.md), final-message test-success regex | Positive pair and missing-message abstention | 103 negative pairs |

All 206 original native verdicts matched bridge identity. The documentation detector is a candidate finder. Its abstention is preserved through the native wrapper, including an unresolved verification on missing final content. The exclusively negative archive results give limited evidence about sensitivity. Neither snippet is a deployed failure library. The separate source-loss fixture requires a model client and was excluded. No modified detector source, remote evaluator or arbitrary library loading was tested. The public bridge still invokes trusted callables directly.

## Paired Fable study

The [original harness](../../examples/evaluate_autofa.py) reproduced the [detector-specific results](../integrations/autofa.md#offline-evaluation). Five independently authored functions matched all 515 identity checks. RenameIDs generated 103 cases, each resolution generated 63 and ErrorWording generated zero. All 229 projections were supported. The 767 decisive evaluations used 1,534 detector calls, with 626 passes and 141 violations. Identifier sensitivity yielded 103 violations. Wording sensitivity yielded 19 each under relative and directional resolution. These artificial defects are separate from the native experiment.

The 141 witnesses span 103 trajectories and 2,267 events counted with multiplicity. We compared strategies on each identical witness, preserving variant, operator, target, relation, polarity and violation. Directional reductions regenerate evidence through the existing evaluator. The [study](../../tests/autofa_study.py) observes the deterministic reducer's deletion sequence in a single process and records budget prefixes. Higher budgets reuse a completed search. Public fixed-budget calls independently check prefixes on a small case. Three runs per strategy randomized strategy order with seed 42 and checked deterministic counts. Counters exclude initial verification.

Greedy scans individual events in reverse order and restarts after an accepted deletion. ddmin first keeps partitions, then tries complements at finer granularities. Dependency cascades can produce identical survivors. ddmin charges those deletion attempts but skips repeated evaluations within a scan. Some deletions remove the target or all applicable cases. Each operator generated at most one matching variant here, so generated and evaluated counts coincide. Every evaluated pair was decisive with two bridge calls and two actual executions. Projection failures therefore cannot explain this archive's observed gap.

Each cell gives **greedy / ddmin** totals. Exhaustion counts refer to witnesses. The last column uses the row's budget as an alternative per-witness ceiling on actual detector executions, retaining the smallest accepted witness after complete affordable pairs. This is retrospective accounting over the observed search, not a runtime limit. Unused allowance is possible.

| Budget | Retained events | Attempted deletions | Generated and evaluated | Bridge and actual calls | Exhausted | Events under call ceiling |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 2126 / 1273 | 141 / 141 | 141 / 131 | 282 / 262 | 141 / 141 | 2267 / 2267 |
| 5 | 1578 / 620 | 705 / 705 | 705 / 546 | 1410 / 1092 | 141 / 132 | 1985 / 790 |
| 12 | 794 / 425 | 1692 / 1136 | 1651 / 685 | 3302 / 1370 | 140 / 38 | 1449 / 341 |
| 25 | 320 / 327 | 2778 / 1586 | 2492 / 797 | 4984 / 1594 | 35 / 28 | 782 / 269 |
| 50 | 255 / 267 | 3051 / 2110 | 2652 / 913 | 5304 / 1826 | 0 / 14 | 304 / 255 |
| 100 | 255 / 255 | 3051 / 2276 | 2652 / 967 | 5304 / 1934 | 0 / 0 | 255 / 255 |
| 250 | 255 / 255 | 3051 / 2276 | 2652 / 967 | 5304 / 1934 | 0 / 0 | 255 / 255 |
| 500 | 255 / 255 | 3051 / 2276 | 2652 / 967 | 5304 / 1934 | 0 / 0 | 255 / 255 |
| 1000 | 255 / 255 | 3051 / 2276 | 2652 / 967 | 5304 / 1934 | 0 / 0 | 255 / 255 |

At 12 checks the original published totals reproduced exactly in both the prefix study and standalone harness. Greedy removed 65.0% and ddmin 81.3%. At 25 checks greedy retained seven fewer events in aggregate. Weighting each trajectory equally by averaging its witness differences first reverses that small advantage, with ddmin saving 0.20 events per trajectory. At 12 checks this paired mean favored ddmin by 3.61 events (83 trajectory wins, 9 losses, 11 ties). At 50 checks greedy won five trajectories with 98 ties. By 100 both removed 88.8% and tied on every witness. Identifier witnesses reached one call. Wording witnesses retained four events. Search order, budget and grouping matter. These observations do not isolate a causal effect of dependencies.

### Exact bounded reference

The independent flat-profile test enumerates all 256 masks for four adjacent call/result pairs, excluding the empty set and dangling results. Each pair permits absent, call-only or complete states. For each of the 80 nonempty valid subsets, it constructs the corresponding source item and typed rename independently and checks the ordered true/false witness of the fixed wildcard same-relation variant. The detector fires for a designated original result ID or both members of a disjoint pair. The grid covers all 12 singleton/pair choices. Each optimum is two events. The oracle uses 160 detector executions per choice.

At 1,000 checks greedy reached 8/12 optima and ddmin 10/12, with mean excess 0.67 and 0.33 events. With singleton 4 and pair (1,3), ddmin reached two and greedy four. With singleton 4 and pair (1,2), both retained four. No greedy win occurred in this grid. Fable did exhibit greedy wins at finite budgets. Its witnesses have 10 to 37 events and fall outside the eight-event exhaustive bound. No global minimum is claimed for them.

### Timing and validity

Local Python 3.13.14, with instrumentation and source revalidation. Across witnesses the median and linearly interpolated p95 of three-run median complete search times were 146/400 ms for greedy and 29/102 ms for ddmin. Summed timed intervals ranged from 25.18 to 25.29 seconds and 5.58 to 5.64 seconds respectively. These are full-search observations, not separate timing trials at each checkpoint. Other local processes, caching and data size affect timing. The ranges describe repeats, not confidence intervals. Correlated witnesses, a single selected archive and deliberately brittle predicates preclude general population claims.

## Reproduction

Follow the [pinned installation](../integrations/autofa.md#compatibility) and install `.[dev]`. From the repository root run the following in the isolated environment.

```sh
export AUTOFA_FABLE=../AutoFA/eval_data/shellbench-fable.tar.zst
python tests/run_autofa.py ../AutoFA
python tests/autofa_native.py ../AutoFA
python examples/evaluate_autofa.py "$AUTOFA_FABLE"
python tests/autofa_study.py "$AUTOFA_FABLE" --repeat 3 --seed 42 > /tmp/autofa-study.jsonl
python tests/autofa_study.py --summarize /tmp/autofa-study.jsonl
python -m pytest -q tests/test_autofa_reference.py
```

Use `--sample 10 --seed 42 --strategies greedy ddmin --budgets 1 5 12` for a shorter run. A shortened search limits retrospective call comparisons to its observed horizon. The JSONL stores archive indices, budget counters and timing samples separately, without source text. To repeat the Astra screen, iterate regular `agent/trajectory.json` members of the checksum-verified Astra archive and count the first conversion error per item.
