# 0005. Deterministic core

Status - Implemented, recorded retrospectively.

## Context

A failed relation is easier to investigate when the same input and operator sequence regenerate the same cases. Reduction also reruns the detector on many related pairs.

## Decision

The [README](../../README.md#architecture) identifies deterministic execution as a design priority. The built-ins use fixed edits and input order. Verification consumes operators and their cases sequentially. The reducer uses a fixed traversal. The core requires no model service or runtime dependency outside Python's standard library.

## Alternatives considered

Reconstructed alternatives include sampling edits randomly, delegating generation to an external model and evaluating cases concurrently. Sampling needs explicit random state for replay. External generation adds a versioned dependency. Concurrent evaluation can change invocation order for detectors sharing state.

## Rationale

The implementation allows generation and search order to be reproduced from small fixtures. The inferred trade-off is narrower transformation coverage in exchange for fewer uncontrolled inputs. No comparison of speed or detection rates was recorded.

## Consequences

Repeatability also depends on a stable environment, deterministic custom operators and a pure detector. The engine reruns the original for each pair and does not enforce purity, capture external state or guarantee identical reports across environments.

## Implementation references

[Built-in generators](../../src/mutagenx/mutations.py), [verify](../../src/mutagenx/engine.py), [reduction loop](../../src/mutagenx/minimize.py), and [project dependencies](../../pyproject.toml).
