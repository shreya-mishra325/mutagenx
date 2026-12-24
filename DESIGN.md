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
| directional-resolve-single-error | positive_to_negative | Opt-in for the same edit. Requires [independent status evidence](docs/verification.md#recorded-tool-error-evidence) for the exact trace pair. |

The CLI defaults to the first two contracts. `--any-error-contract` adds the relative check. `--directional-any-error` runs the evidence-backed check alone. The Python API allows explicit operator selection. Structural validation cannot establish semantic equivalence. A constant detector can satisfy invariance checks, and an inverted detector can satisfy `flip`. The directional check derives its labels from recorded tool-result statuses independently of the detector.

## Minimization
For each attempted deletion, remove an event and its recorded transitive dependants, then regenerate mutations on the smaller trace. Accept a structurally valid pair only when the operator name, target, relation, ordered verdicts and violation persist. Recompute required evidence for each pair. The [greedy search](docs/minimization.md) bounds deletion attempts. Each attempt may require multiple detector calls. The result carries no guarantee of global minimality, semantic fidelity or causal attribution.

## Next milestone
1. Extend the existing contracts, applicability rules, property tests and coverage reporting to additional independently labeled predicates.
2. Establish real trace format and provenance requirements by inspecting authorized AutoFA examples. Build an adapter with explicit version and missing-evidence handling.
3. Evaluate stronger resource controls beyond [worker fault containment](docs/execution.md). Require separately enforced sandboxing before accepting untrusted code.
4. Evaluate manually labeled detectors and traces; compare against random mutation and ordinary regression testing. Measure structural validity, contract validity, defect detection, reduction size and runtime separately.
5. Only after reproducible baseline results, build optional MCP/agent-assisted repair with held-out regression tests.

See the [current roadmap](docs/roadmap.md) for release requirements and the [original audit](AUDIT.md#development-roadmap) for historical priorities.

## Naming and release
The brand is MutagenX. The repository, import namespace and CLI use `mutagenx`. The [GitHub alpha](README.md#installation) used the same distribution name. From `0.1.0a2`, distribution metadata uses `mutagnx` because an unrelated PyPI project occupies `mutagenx`. No external data or NVIDIA code was copied into this prototype.
