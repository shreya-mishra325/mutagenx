# 0001. Immutable traces

Status — Implemented, recorded retrospectively.

## Context

Verification passes the same original to several operators and retains it in each result. An in-place edit could change the evidence attached to an earlier comparison.

## Decision

Represent events and traces as frozen, slotted dataclasses. Use tuples for dependencies and events. Construct new validated trace values for edits. The [README](../../README.md#1-trace-intermediate-representation) documents the immutability goal. The concrete representation is visible in the implementation.

## Alternatives considered

Reconstructed alternatives include copying a mutable event tree for each case and applying edits in place with an undo log. Copying duplicates unchanged data. Undo requires reliable restoration after exceptional exits and protection of previously returned results.

## Rationale

The documented aim is to avoid accidental cross-case changes. A further benefit inferred from the code is that unchanged events can be shared without tracking ownership or rollback state.

## Consequences

Edits rebuild the event tuple and validate the graph. A single text substitution therefore has a cost proportional to the trace and its edges. Serialization produces editable containers independently of the stored tuples. Frozen objects provide no protection from hostile Python code.

## Implementation references

[Event, Trace and replace_event](../../src/mutagenx/trace.py) and [test_round_trip and test_mutations_and_minimization](../../tests/test_core.py).
