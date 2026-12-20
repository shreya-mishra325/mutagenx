# 0011. Property-based testing and independent reference models

Status — Implemented in Phase 3.

## Context

The [audit](../../AUDIT.md#development-roadmap) called for independent checks of dependency reachability, mutation footprints and reduction quality. Fixed regressions capture known failures. They cover few combinations of event order, graph topology, repeated requests and detector polarity.

## Decision

Use Hypothesis in the development extra with bounded strategies and a configurable seed. Retain the existing regressions. Generate valid values by construction and malformed inputs separately. Keep all reference code under [tests/properties](../../tests/properties/) and include it in the source distribution.

Use outgoing graph traversal to predict cascading deletion, a Boolean table to predict verification outcomes and request-level counts to predict coverage. Independently derive expected mutations and evidence from event fields. On small inputs enumerate valid subsets before comparing the greedy candidate sequence, ordered witness, budget and size gap. The [testing guide](../testing.md) specifies the finite bounds and replay procedure.

## Alternatives and rationale

Random examples alone can miss a small graph or a rare verdict pair. Exhaustive enumeration alone becomes impractical as edge choices grow. Combining them gives complete coverage of explicitly bounded domains and broader samples of typed traces. Reusing production removal, generation or relation helpers to compute expectations could reproduce the same defect on both sides of a comparison.

A general graph dependency would add installation and versioning costs. A small traversal suffices for the required reachability query. Enumerating the witness set also separates an invalid reduction from a valid greedy result that exceeds the optimum.

## Consequences and limitations

The production API and runtime dependencies remain unchanged. Development and packaged-test environments need Hypothesis. Reproducibility depends on the revision, interpreter, locked dependencies and seed. Structural models share the public event and trace representation and cannot validate missing observations or detector semantics. The finite search establishes no general optimality or execution-time guarantee.

## Implementation references

[Strategies](../../tests/properties/strategies.py), [reference models](../../tests/properties/reference.py), [graph tests](../../tests/properties/test_graph.py), [mutation checks](../../tests/properties/test_operators.py), [verification and coverage](../../tests/properties/test_verification.py) and [reduction checks](../../tests/properties/test_minimization.py).
