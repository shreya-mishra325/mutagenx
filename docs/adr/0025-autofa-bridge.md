# 0025. Source-bound AutoFA detector bridge

**Status** Accepted for Phase 10B. Extends [0024](0024-autofa-trajectories.md).

## Context

Schema v1 omits arguments, source identifiers and redundant representations. Recreating an item from events would change detector input even without a mutation. The pinned parser also preserves contradictory nested content without diagnosing it.

## Decision

Validate redundant content before conversion. Bind an existing conversion to a matching immutable response snapshot and a trusted item-only function. Project ordered event subsets and supported built-in edits onto fresh source copies. Update references, status aliases and text together. Reparse edited inputs and compare event semantics and dependency positions. Fail unsupported cases before detector invocation.

## Alternatives and rationale

Forwarding the original item would conceal mutations. Rebuilding from events would lose arguments. Accepting precomputed surfaces would risk stale evidence. Executing external detector source would require native security and execution policies outside this integration.

## Consequences

The core keeps responsibility for contracts, budgets and reduction identity. A bridge invocation may fail before a detector call. Every projection traverses the snapshot and edited cases incur parser and conversion costs. Detectors depending on unavailable runtime services or inferred causal relationships remain outside scope.

## References

See the [implementation](../../src/mutagenx/adapters/autofa_bridge.py), [projection tests](../../tests/test_autofa_bridge.py) and [compatibility and measurements](../integrations/autofa.md#trusted-detector-bridge).
