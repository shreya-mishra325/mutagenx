# Design notes

## Problem
A failure detector can be correlated with benchmark failure while relying on superficial cues. Metamorphic testing specifies expected relations across inputs, allowing a detector to be checked without requiring a separate absolute label for every generated example.

## Model
The trace is an ordered sequence of events with explicit dependency edges. Dependencies must refer to preceding events; this ensures a DAG. A result references one earlier tool call. At most one result per call is supported in this initial schema; streaming and multi-part results are future work. Unfinished calls and empty traces are allowed for prefixes and reduction. Events contain text, not executable instructions.

## Operator contracts

| Operator | Relation | Scope and limitations |
| --- | --- | --- |
| error-wording | same | Only the enumerated file-not-found error phrasing is transformed. Assumes the detector is independent of exact wording. |
| rename-ids | same | Renames structured IDs and references. Assumes opaque IDs and no semantic ID references inside text. |
| resolve-single-error | flip | Explicit opt-in for the `any recorded tool error` predicate only. A sole terminal error result becomes a synthetic success. Cannot establish that a real agent would have recovered. |

The CLI defaults to the first two contracts. Use the Python API to select operators appropriate to a detector. Structure is checked, but semantic equivalence is not guaranteed. The detector itself is not an oracle for correctness: invariance tests can miss a constant detector; sensitivity relations or independently labeled cases are necessary too.

## Minimization
Given a violating pair, attempt removing one event and its transitive dependants, regenerate the same operator/target on the reduced trace, and keep the candidate only when the same verdict pair and violation persist. Repeat within a candidate-check budget. The resulting pair remains structurally valid. This method does not guarantee global minimality, semantic fidelity or causal attribution; missing dependency edges can hide real dependencies.

## Next milestone
1. Specify detector-specific contracts, label polarity and operator applicability. Add property-based tests and report the coverage of each contract.
2. Establish real trace format and provenance requirements by inspecting authorized AutoFA examples. Build an adapter with explicit version and missing-evidence handling.
3. Add subprocess isolation and timeouts for trusted-but-buggy functions; use genuine external sandboxing before accepting untrusted code.
4. Evaluate manually labeled detectors and traces; compare against random mutation and ordinary regression testing. Measure structural validity, contract validity, defect detection, reduction size and runtime separately.
5. Only after reproducible baseline results, build optional MCP/agent-assisted repair with held-out regression tests.

See the [engineering roadmap](AUDIT.md#development-roadmap) for dependencies and acceptance criteria.

## Naming and release
The brand is MutagenX. The repository, Python distribution, import namespace and CLI all use `mutagenx`. Verify registry names and CLI collisions before publishing. No external data or NVIDIA code was copied into this prototype.
