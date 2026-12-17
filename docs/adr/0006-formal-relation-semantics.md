# 0006. Formal relation semantics

Status — Implemented in Phase 2A. Extends [ADR 0003](0003-metamorphic-verification.md).

## Context

The original evaluator tested equality for `same` and inequality for every other value. The [audit](../../AUDIT.md#findings-in-priority-order) showed that a typo such as `saem` could pass. A type annotation alone did not validate operator output. Equality and inequality also cannot distinguish a verdict pair from its Boolean complement.

## Decision

Let B = {False, True}. Each relation R is a subset of B × B. A decisive pair passes exactly when (original verdict, mutant verdict) belongs to R. The [six named relations](../verification.md#permitted-verdict-pairs) consist of the diagonal, its complement and the four singleton subsets. Abstention lies outside B.

Use a string `Literal` for the relation type and a table of frozen pair sets for runtime evaluation. Validate relation names at `Mutation` construction and when evaluating a relation directly. Unknown names raise `ValueError`. Check both verdict types before membership because Python considers `0 == False` and `1 == True`.

## Alternatives considered

An explicit conditional per relation would fix the fallback but scatter the allowed pairs across branches. An enum could constrain construction, at the cost of converting existing string inputs or supporting two representations. A predicate supplied by each operator would require a separate convention for serializing and replaying its meaning.

## Rationale

Both mutation construction and pair evaluation need the same vocabulary. A dependency-free contracts module lets them share it without importing detector execution into operators. The evaluator is a pure function that can be tested across the entire Boolean domain. The engine retains responsibility for detector calls, diagnostics and reporting.

## Consequences

Existing operators, CLI options and report fields retain their meanings. The previous `mutagenx.mutations.Relation` import remains available. Operators relying on accidental fallback now fail during construction. New relations require updating both the type and the table, with an independent truth table to check agreement.

The four singleton relations express expectations. They supply no evidence for choosing one. Phase 2A leaves the built-ins on `same` and `flip`. Establishing independent labels for directional contracts is Phase 2B work. Relation validation does not establish applicability or semantic equivalence.

## Implementation references

[Relation definitions](../../src/mutagenx/contracts.py), [mutation validation](../../src/mutagenx/mutations.py), [detector evaluation](../../src/mutagenx/engine.py) and [truth-table tests](../../tests/test_contracts.py).
