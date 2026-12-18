# 0008. Operator applicability and coverage

Status — Implemented in Phase 2C.

## Context

The [audit](../../AUDIT.md#findings-in-priority-order) found that a message-only trace could pass a run that requested error resolution. Renaming generated a passing case, but the requested resolution generated none. A flat result list cannot identify missing requests. It also cannot distinguish two requests with the same operator name.

## Decision

For a completed run on one trace, record one coverage row per request in input order. An operator is **applicable** if its generator yields at least one mutation. Count every yield once, including duplicate cases. The row belongs to the requested operator even if a custom mutation reports a different name.

An empty generator produces zero outcomes and a [reason code](../verification.md#non-applicability-reasons). A generator exception still aborts verification. A yielded case whose evidence is rejected, or whose detector abstains or fails, counts as generated and unresolved. This preserves the [evidence rules](0007-evidence-backed-directional-contracts.md).

### Metrics

Let R count requests, A count requests with at least one yield, G count all generated mutations, and P, V and U count passes, violations and unresolved results. The per-request and aggregate counts satisfy G = P + V + U. There are R − A non-applicable requests.

| Rate | Formula | Unit of observation |
| --- | --- | --- |
| Operator applicability | A / R | Requested operator |
| Decisive evaluation | (P + V) / G | Generated mutation |
| Existing pass rate | P / (P + V) | Decisive mutation |

A zero denominator gives Python `None` and JSON `null`. Compute rates from the totals. Averaging per-operator rates would give a single case the same weight as many cases.

## Rationale and alternatives

Counting actual yields works with the existing `Operator` protocol, including one-shot iterators. A separate generation pass could repeat side effects or produce different cases. Grouping results by mutation name would lose empty requests and merge repeated names. Creating an unresolved result for an empty request would invent a trace pair and change exit codes.

## Compatibility and limitations

`verify_with_coverage` reuses `verify` once per request. The CLI adds coverage only with `--coverage`. Summary fields, exit rules and ordinary result rows are unchanged. Neither evidence reconstruction nor minimization contributes additional cases.

Built-ins can inspect the trace again after an empty generation to explain it. Custom operators need no new methods and receive a generic reason. Coverage measures generated cases on the supplied trace. It cannot establish semantic validity, completeness of an operator's search or detector accuracy. A successful run can still have partial applicability.

## Implementation references

[Coverage accounting](../../src/mutagenx/engine.py), [reason codes and resolution eligibility](../../src/mutagenx/mutations.py), [CLI reporting](../../src/mutagenx/cli.py) and [regression tests](../../tests/test_coverage.py).
