# 0003. Metamorphic verification

Status - Implemented, recorded retrospectively.

## Context

The [problem statement](../../DESIGN.md#problem) describes detectors that correlate with failure through superficial cues. An independent label may be unavailable for each generated example.

## Decision

Associate each transformation with an assumption and a relation between two detector verdicts. Compare decisive Boolean verdicts for equality or inequality. Preserve abstentions and caught detector errors as unresolved outcomes. The [operator contracts](../../DESIGN.md#operator-contracts) document the intended scope of each relation.

## Alternatives considered

Reconstructed alternatives include labeling every transformed trace and treating the detector's original prediction as the expected answer for every mutant. Independent labels support absolute evaluation but require separate evidence. Reusing the seed prediction assumes invariance even for a change intended to remove the target behavior.

## Rationale

The documented motivation is to test relations without individually labeling every input. Separating unresolved outcomes also avoids treating missing evidence as a negative prediction. This second rationale is inferred from the evaluator.

## Consequences

A violation can expose reliance on wording or an invalid assumption. Complementing both verdicts preserves either relation. A passing suite therefore leaves label direction open. Decisive counts and operator applicability matter when interpreting pass rates.

## Implementation references

[Mutation and Operator](../../src/mutagenx/mutations.py), [evaluate and summarize](../../src/mutagenx/engine.py), and [tests for abstentions and constant detectors](../../tests/test_core.py).
