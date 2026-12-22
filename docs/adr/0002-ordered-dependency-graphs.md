# 0002. Ordered dependency graphs

Status - Implemented, recorded retrospectively.

## Context

A detector can observe event order. A reducer also needs to know which later observations require a removed event. Adjacent events can be independent.

## Decision

Keep the supplied order and require every recorded dependency to refer to a preceding event. Require each result to depend explicitly on its call. The [design model](../../DESIGN.md#model) documents both constraints and permits incomplete prefixes.

## Alternatives considered

A general DAG could accept out-of-order references and validate cycles separately. A sequence without edges could remove a suffix at each deletion. These reconstructed alternatives would respectively require additional graph processing or discard unrelated events.

## Rationale

The design notes identify acyclicity as a consequence of the order constraint. Reconstructing the deletion algorithm explains another benefit. The input is already a topological order, so the removal status of every prerequisite is known when visiting a dependent.

## Consequences

Validation takes one forward traversal. Removal scans the events once and then validates the survivors. Producers must resolve forward references before construction. Omitting a real dependency can leave contradictory text in a structurally valid reduction.

## Implementation references

[Trace.__post_init__ and Trace.remove](../../src/mutagenx/trace.py), [test_invalid and test_removal_cascades](../../tests/test_core.py), and the [graph invariant](../trace-model.md#validation-and-deletion).
