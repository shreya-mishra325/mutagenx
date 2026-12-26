# 0022. Partial detector dependency provenance

**Status** Accepted for Phase 9. [ADR 0023](0023-provenance-transparency.md) revises observation and sampling. Extends [ADR 0016](0016-execution-manifests-and-work-accounting.md) and supersedes the protocol version in [ADR 0020](0020-worker-protocol-integrity.md).

## Context

An unchanged detector entry point can use different helper files or installed packages. Distribution names can differ from import names and several distributions may claim the same top-level name. An environment inventory alone cannot show which imports occurred.

## Decision

With `--manifest`, observe successful absolute imports through a copy of the detector module's builtins. Record first observations by name, including imports of cached modules. Sample non-standard-library Python source on disk when supported. Keep paths and source bytes private. Separately resolve distribution candidates and installed versions with standard-library metadata. Accept explicit distribution names for dependencies outside the observed set.

Add a [versioned dependency section](../reproducibility.md#dependency-provenance) to manifest v1. Private protocol v3 carries the import observations separately. The supervisor validates record shape and order, derives standard-library membership and installed metadata independently and compares the full expected report. It never opens a worker-supplied path. A conflicting metadata view can therefore cause rejection.

## Alternatives and rationale

A global import hook changes unrelated modules. A difference of module caches misses warm imports and can include unrelated work. Static imports include unexecuted branches. Importing candidates for inspection can run code and change state. Per-module observation limits that interference and keeps metadata lookup separate from execution.

## Consequences

The import wrapper is observable by introspection. Discovery and file hashing add work, especially in large environments. Imported bytes may differ from a disk sample. Neither matching metadata nor a consistent worker observation authenticates execution. Native code, dynamic loaders, transitive imports, services and hidden state can escape observation. Retain a separate environment specification for replay.

## Implementation references

[Provenance](../../src/mutagenx/provenance.py), [loader and CLI](../../src/mutagenx/cli.py), [worker](../../src/mutagenx/_worker.py), [supervisor](../../src/mutagenx/isolation.py), [tests](../../tests/test_provenance.py).
