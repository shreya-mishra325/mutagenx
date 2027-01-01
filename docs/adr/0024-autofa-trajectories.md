# 0024. NVIDIA AutoFA trajectory projection

**Status** Accepted for Phase 10A.

## Context

At the [tested AutoFA revision](../integrations/autofa.md#compatibility), the public step view can return an empty list on parse failure. Its normalization can decode text containers and default missing fields. In particular, message-block normalization can default an absent error flag to false. Tool results may share an agent step or appear later. MutagenX requires one explicit status and one earlier call per result. It cannot encode result chunks or reconstruct missing evidence.

## Decision

Keep the integration in an optional Python adapter. Validate a native steps envelope, ask AutoFA to parse it and compare its ordered step view with the source. Require unique explicit identifiers and consistent structured evidence. Preserve open calls and flag incompleteness. Reject unrepresentable cases before verification. Use schema-v1 construction as the final structural check.

Store the [mapping and fingerprints](../integrations/autofa.md#provenance-and-privacy) separately. Use local positional event IDs so source identifiers do not leak into detector inputs. Keep the engine, execution manifest, worker protocol and CLI unchanged.

## Alternatives and rationale

Converting only rendered text loses call identity. Accepting normalized steps alone loses the distinction between source evidence and parser defaults. Matching by proximity breaks overlapping calls. Converting unknown statuses to success changes the predicate tested by directional operators. Extending schema v1 or requiring AutoFA in core would affect existing consumers and Python 3.11 users.

## Consequences

The adapter handles a narrower domain than AutoFA. It rejects some readable histories and deliberately loses arguments, role distinctions within the trace and other context. Only explicit call dependencies survive. Verification claims apply to this projection. Upstream versions sharing metadata need independent qualification.

After parsing, event construction uses expected linear time and space in steps, calls, results and retained text, assuming bounded identifiers and ordinary dictionary operations. Snapshotting and hashing also traverse omitted input and sort object keys. Parser costs and deep copies can dominate. The adapter offers no streaming bound, authenticity check, execution sandbox or detector bridge.

## References

See the [adapter](../../src/mutagenx/adapters/autofa.py), [unit and parser tests](../../tests/test_autofa.py), [archive comparison](../../tests/test_autofa_shellbench.py) and [runnable example](../../examples/autofa_trajectory.py).
