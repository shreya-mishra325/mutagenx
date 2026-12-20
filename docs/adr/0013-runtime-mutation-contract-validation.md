# 0013. Runtime mutation contract validation

Status — Implemented in Phase 4B.

## Context

Finding D3 in [Engineering Audit 0002](../audits/0002-engineering-audit.md) showed that a custom operator could attribute an edit to another producer. An unchanged trace under `flip` could manufacture a violation. A detector ignoring its input could pass a case whose mutant was `None`, leaving a result that failed to serialize. Type annotations and relation validation alone permitted all three errors.

## Decision

Enforce the [structural contract](../mutation-contracts.md#runtime-validation) at the earliest boundary with the required information.

1. Construction validates the mutation value, required strings, relation and mutant trace. Evaluation repeats these checks for supplied cases. Exact types preserve the [immutable trace boundary](0012-strict-trace-decoding-and-immutable-value-boundaries.md).
2. Verification captures the declared name once per operator request. It checks the producer of each case against that name and uses the same name in coverage. Direct pair evaluation lacks this context.
3. Given original trace T and mutant U, require T ≠ U by value for every relation. A generator with no edit should yield nothing. The target remains opaque so operators can address an event, a group or a whole trace.
4. Raise `MutationContractError` on structural failure. Stop before the detector sees that case and return no partial batch or coverage. Check [directional evidence](0007-evidence-backed-directional-contracts.md) only after the pair passes structural validation. Rejected evidence still yields an unresolved result.

## Alternatives and rationale

Skipping malformed cases would hide generator defects behind non-applicability. Counting them as unresolved would mix malformed inputs into coverage and could require serializing an invalid object. A `ValueError` subclass gives callers a specific exception while preserving existing handling of unsupported relations.

Object identity misses equal copies. A universal target lookup would exclude symbolic targets and the rename wildcard. Validating every case in advance would change the order of generator and detector side effects. Per-case checks preserve one-pass generation and repeated requests.

## Consequences and limitations

Previously accepted malformed values, identity edits and misattributed cases now raise. Valid results, report fields and CLI options are unchanged. Earlier valid detector calls are not rolled back if a later case fails.

Name equality does not authenticate a producer or identify an edit variant. The engine cannot establish the meaning of a custom target or the truth of an assumption. Caller-asserted expectations retain their provenance. The reducer uses direct pair evaluation and its existing witness selection rules. Regeneration identity and the D4 and T1 checks remain separate work.

## Implementation references

[Mutation validation](../../src/mutagenx/mutations.py), [request and pair evaluation](../../src/mutagenx/engine.py), [regressions](../../tests/test_mutation_validation.py) and [generated checks](../../tests/properties/test_mutation_validation.py).
