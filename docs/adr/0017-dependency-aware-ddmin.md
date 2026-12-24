# 0017. Dependency-aware delta debugging

**Status** Accepted

## Context

In the four-event [regression case](../../tests/properties/test_minimization.py), deleting either context message reverses the ordered verdicts. Deleting both preserves the original failure. Greedy deletion cannot reach the two-event witness.

## Decision

Offer `ddmin` alongside the default `greedy` strategy. Both use the [same witness checks](0014-counterexample-witness-integrity.md). Only the selection of deletion roots and detection of duplicate traces differ. Apply dependency closure on deletion, even when this removes events inside a chunk selected for retention.

Keep the [deletion budget](0016-execution-manifests-and-work-accounting.md). Count duplicate attempts but skip repeated regeneration within a scan. Record the nondefault strategy in manifests and CLI statistics. Omission preserves earlier reports and means greedy when reduction is enabled.

## Alternatives and consequences

Exhaustive subset search can find a global optimum on small inputs but grows exponentially. Replacing greedy by default would change existing reports, work counts and the witness selected under a fixed budget. Group deletion can improve some witnesses and spend more checks on others. Neither heuristic guarantees global minimality.

See the [algorithm and cost model](../minimization.md#dependency-aware-delta-debugging) and [implementation](../../src/mutagenx/minimize.py).
