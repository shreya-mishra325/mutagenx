# 0004. Dependency-aware reduction

Status - Implemented, recorded retrospectively.

## Context

A metamorphic failure involves two related traces. Reducing them independently can change the edit being tested or leave a result without its call.

## Decision

The [design notes](../../DESIGN.md#minimization) specify deletion with transitive dependants, regeneration on the smaller seed and preservation of the ordered verdict pair. The implementation searches in reverse event order and restarts after the first acceptable deletion, subject to a candidate budget.

## Alternatives considered

Reconstructed alternatives include exhaustive enumeration of dependency-closed subsets and independent reduction of each side. Enumeration can certify minimum size for finite deterministic cases but has exponentially many subsets on independent events. Separate searches need an additional check that the two outputs still form a permitted pair.

## Rationale

Regeneration ties the mutant to the reduced seed. Preserving verdict order excludes a reversal of the failure. A greedy scan provides an explicit limit on deletion attempts and a usable witness when interrupted by that budget. These trade-offs are reconstructed from the algorithm.

## Consequences

The result can depend on deletion order. Budget exhaustion can leave removable events. Target and relation alone do not identify every custom edit, and missing edges can compromise semantic validity. The procedure establishes neither global minimality nor causal attribution.

## Implementation references

[minimize](../../src/mutagenx/minimize.py), [Trace.remove](../../src/mutagenx/trace.py), [test_mutations_and_minimization](../../tests/test_core.py), and the [worked reduction](../minimization.md#worked-example).
