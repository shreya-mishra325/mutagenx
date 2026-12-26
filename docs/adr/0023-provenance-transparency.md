# 0023. Dependency provenance and live builtins

**Status** Accepted for Phase 9B. Supersedes the import observer and source sampling time in [ADR 0022](0022-dependency-provenance.md).

## Context

At `76d6963`, enabling a manifest gave the detector a copy of Python's builtins. Installing a translation with `gettext.NullTranslations().install()` added `_` to the interpreter dictionary after the copy. The detector raised `NameError` on both originals and skipped both mutant calls. The same problem applied to updates and deletions. Import-time metadata inspection could also execute custom loader properties.

## Decision

Compile and execute the same snapshot with Python's ordinary builtin lookup in both modes. Leave import dispatch unchanged. For manifests, index recognizable absolute import instructions in the compiled detector and its nested code objects. Use CPython's thread-local trace facility to observe the instruction following successful import or member lookup. Require a matching module cache entry. Do not record arguments to dynamic import calls.

Limit opcode events to detector frames with pending sites. Stop on reaching or passing the last pending site in a frame. Release the observer once all sites have been recorded or on scope exit. Skip collection if tracing or profiling is already active or tracing cannot be installed. Do not remove a detector's replacement tracer.

Defer loader inspection and file sampling until after execution. Treat unfamiliar module specifications and loaders as opaque. Keep the existing sorted record format, metadata checks, execution manifest v1 and worker protocol v3. The supervisor continues to validate observations and reconstruct deterministic fields without executing the detector.

## Alternatives and rationale

A builtin proxy changes dictionary identity and lookup semantics. Replacing the process importer affects unrelated threads. Comparing module caches misses cached imports and includes unrelated activity. Static analysis alone includes branches that never ran. Rewriting the detector would change the executed code.

## Consequences

This is partial observation. CPython bytecode patterns can change. Later loop iterations, failed imports, dynamic imports, other threads and transitive dependencies can escape observation. A source sample can change between import and collection. A detector can observe tracing via `sys.gettrace()`, and tracing consumes time within worker deadlines. The [replay guide](../reproducibility.md#dependency-provenance) describes how to interpret missing records.

## Implementation references

[Observer](../../src/mutagenx/provenance.py), [lifetime in the CLI](../../src/mutagenx/cli.py), [equivalence and fault tests](../../tests/test_provenance_transparency.py).
