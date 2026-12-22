# 0016. Execution manifests and work accounting

Status - Implemented for the initial alpha candidate.

## Context

[Audit 0002](../audits/0002-engineering-audit.md) identified two reproducibility gaps. Distinct requests could produce identical empty reports (L2), and a single deletion could trigger many detector calls (L3). Saving a result does not capture the inputs that produced it.

## Decision

Add independent `--manifest` and `--stats` fields to CLI output. Version the manifest separately from the trace schema. Hash the trace bytes consumed by the decoder, the canonical form of its validated value and the [source snapshot](0015-detector-source-integrity-and-report-destination-safety.md) compiled by the loader. Record ordered requests, settings, versions, outcome and search termination. Omit paths, environment state and timing.

Derive invocation counts from execution records. Count attempts, generated cases, evaluations and acceptances at their existing points in the [greedy search](0014-counterexample-witness-integrity.md). Require an exact nonnegative integer deletion budget per witness. A scan ending naturally at the limit counts as complete. A pending deletion at the limit means exhaustion.

## Alternatives and rationale

Hashing files after detector execution risks identifying different bytes. Hashing only decoded data loses representation changes. Estimating calls as twice the number of results misses prevented calls and unsuccessful reductions. Replaying cases to measure work can change a stateful detector's behavior. Separate opt-ins preserve existing consumers and allow comparing deterministic reports independently of elapsed time.

## Consequences and limitations

Hashing and canonical encoding require linear work in the input and normalized representation and transient storage for the encoded trace. Per-search counters use constant space, with one record retained per minimized violation when requested. The deletion budget imposes no deadline or call ceiling. Fingerprints identify observed inputs without authenticating them. They cannot identify a complete dependency environment, detector state or every custom edit variant.

## Implementation references

[CLI](../../src/mutagenx/cli.py), [execution records](../../src/mutagenx/engine.py), [reducer](../../src/mutagenx/minimize.py), [manifest tests](../../tests/test_manifest.py), [accounting tests](../../tests/test_accounting.py) and [replay procedure](../reproducibility.md).
