# 0021. Custom applicability and variant identity

**Status** Accepted for Phase 9. Extends [ADR 0008](0008-operator-applicability-and-coverage.md) and [ADR 0014](0014-counterexample-witness-integrity.md).

## Context

An empty custom generator could only report `no_mutations`. Separately, two edits to event `a` could set its text to A or B under the same operator, target and relation. With a detector for nonempty text both yield (False, True). Starting with B and deleting an unrelated message, both reducers accepted A on the Phase 8B baseline. This reproduces [audit finding L1](../audits/0002-engineering-audit.md).

## Decision

Keep generation authoritative. An optional `non_applicability_reason(trace)` supplies a code or declines to explain. A code requires exhaustion without a yield. Check the first yield before evaluating any case. Keep counts per request and preserve the fallback for unexplained empty iterators.

Append an optional exact string `variant` to the frozen mutation. It names a revision of an edit and its fixed parameters within an operator. Require equality of (operator, target, relation, variant) before evaluating a regenerated candidate. Retain the violation, ordered verdict and evidence checks. Missing matches only missing. The [contract](../mutation-contracts.md#variant-identity) defines the built-in values and derived parameters.

## Alternatives and rationale

A separate applicability pass can consume a generator twice. An edit ordinal changes when another case disappears. Comparing entire transformed traces would reject valid deletions and recomputed rename prefixes. A generator can declare the intended rule directly without a registry or a general description language.

## Consequences

Existing custom operators work with weaker identity guarantees. The library cannot establish that a custom label describes an edit faithfully. Manifest reports include the label on both witnesses. Default serialization stays compatible. A malformed code or a contradiction is a contract error, never an unresolved detector evaluation.

## Implementation references

[Generation](../../src/mutagenx/mutations.py), [coverage](../../src/mutagenx/engine.py), [reduction](../../src/mutagenx/minimize.py), [regressions](../../tests/test_mutation_identity.py).
