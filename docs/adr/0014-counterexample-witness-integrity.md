# 0014. Counterexample witness integrity

Status — Implemented in Phase 4C.

## Context

[Engineering Audit 0002](../audits/0002-engineering-audit.md) showed that ordinary reduction could switch from one operator to another while preserving the target, relation and verdicts (D4). Two tests of the suite itself also exposed a gap. Removing either the target or relation comparison left every test passing (T1). The existing generated examples offered a single matching target and a fixed relation.

## Decision

For an initial violation with operator name O, target T, relation R and ordered Boolean pair (b, a), require every accepted reduction to preserve (O, T, R, b, a). Both traces must satisfy the [structural contract](0013-runtime-mutation-contract-validation.md), differ by value and yield a violation. The reduced original must be strictly shorter.

Validate the supplied result once, including when the deletion budget is zero. Check that the recorded pair falls outside the [permitted pairs](../verification.md#permitted-verdict-pairs) for R. Check any supplied execution and provenance records for consistency. This validates the recorded claim without replaying the detector.

Capture the requested name at entry. Validate every visited regenerated pair before comparing its operator, target and relation with the initial witness. Malformed pairs raise `MutationContractError`. A well-formed mismatch is ineligible and search continues within the same deletion. Only matching cases enter evidence validation and detector evaluation. [Directional evidence](0007-evidence-backed-directional-contracts.md) must be established for the reduced pair.

## Alternatives and rationale

Aborting on the first mismatch could hide a later valid case. Evaluating every candidate before filtering would expose unrelated inputs to the detector and change call counts. Accepting any violation would allow reversed polarity under `same`. Replaying the initial pair would add calls and could change the behavior of a stateful detector.

## Consequences and limitations

The [greedy search and deletion budget](../minimization.md#search-algorithm) are unchanged. Invalid starting results can now raise even when no deletion is attempted. Valid results keep their report format. Initial records cannot establish detector identity or determinism.

The witness describes an observable failure. A custom operator can change a parameter or edit while retaining all five fields. Exact variant identity and globally minimum counterexamples remain outside this decision.

## Implementation references

[Reducer](../../src/mutagenx/minimize.py), [pair validation](../../src/mutagenx/mutations.py), [evaluation](../../src/mutagenx/engine.py), [witness regressions](../../tests/test_witness_integrity.py) and [fault-injection results](../testing.md#test-effectiveness-and-packaging).
