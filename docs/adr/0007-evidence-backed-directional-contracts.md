# 0007. Evidence-backed directional contracts

Status - Implemented in Phase 2B. Extends [ADR 0006](0006-formal-relation-semantics.md).

## Context

The relative `flip` contract accepts both directions of change. A detector and its global complement therefore agree on whether the check passes. A singleton relation distinguishes them only if its expected polarity has a basis independent of the detector.

## Decision and model

Support one predicate on a version 1 trace T. Let P(T) be true exactly when some event has both `kind == "tool_result"` and `status == "error"`. The reference labels for an ordered pair (T, U) are (P(T), P(U)).

`DirectionalResolveSingleError` uses the existing sole-error transformation. The original must have one recorded error with no recorded dependents. The edit changes that result to a synthetic success. The contract requires the singleton relation {(True, False)}. Accept this direction only if the independently computed reference labels belong to that relation. An unexpected label pair invalidates the evidence instead of changing the contract to fit it.

Before detector execution, reconstruct the canonical mutation for T, including its target, relation, assumption, transformed trace and evidence. Require the supplied mutation to match, check exact Boolean label types and validate the relation against the labels. Missing or inconsistent evidence yields `unresolved`. Only then can observed verdicts produce a pass or violation.

## Provenance and trust

The [reference oracle](../../src/mutagenx/evidence.py) depends on the trace model alone. It receives neither the detector nor its outputs. Source `trace-v1:tool_result.status` identifies the structured fields used. The operator supplies the proposed edit, and the oracle reads both traces rather than inferring the second label by negating the first.

Evidence retains the ordered immutable trace values. Equal copies represent the same input for this predicate. Changing even unrelated text makes a different pair. Reports store the metadata beside the two traces in the same row. A detached metadata object is insufficient to validate a case.

Record `evidence_status` separately from the detector outcome. The engine sets `validated` only after independently checking the evidence. A custom single-pair relation without evidence remains evaluable as `caller_asserted`. This preserves caller-defined contracts while making their provenance visible. A failed evidence check yields `rejected` and stops execution before the detector runs. Only validated rows carry the evidence payload.

Trust is limited to recorded statuses and the integrity of local Python execution. A missing observation says nothing about events outside the recording. A tool error does not establish task failure, and a synthetic success does not establish recovery. Shared assumptions or bugs in the input data can affect both implementations.

## Alternatives considered

- Using the detector's first verdict as the expected label would reproduce its own polarity errors.
- Replacing `flip` in the existing operator would change the interpretation of previous runs.
- Storing labels and a source string alone would let evidence survive unrelated edits. Keeping trace references avoids canonical serialization and digest rules.

## Consequences

The new operator and standalone CLI flag are explicit opt-ins. Existing calls, including custom Phase 2A relations, retain their semantics. Ordinary `same` and `flip` rows omit both evidence fields to preserve the serialized format. Under the CLI flag an inapplicable edit produces zero cases and exits 2.

Regenerating the case adds O(n + m) work and transient storage per check. It reuses the transformation implementation, so it checks consistency with that implementation without independently proving the edit semantically valid. Reduction repeats generation and validation on the smaller pair. A change of operator, target, predicate, relation or observed verdict pair cannot justify accepting a smaller witness.

## Implementation references

[Operators and validation](../../src/mutagenx/mutations.py), [evaluation](../../src/mutagenx/engine.py), [reduction](../../src/mutagenx/minimize.py) and [regression tests](../../tests/test_evidence.py).
