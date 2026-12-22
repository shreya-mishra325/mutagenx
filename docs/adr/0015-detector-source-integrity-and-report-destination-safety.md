# 0015. Detector source integrity and report destination safety

Status — Implemented in Phase 4D. Extends [ADR 0010](0010-cli-failure-semantics-and-reporting-integrity.md).

## Context

[Engineering Audit 0002](../audits/0002-engineering-audit.md) reproduced a false pass after a detector edit retained the size and timestamp of a cached source file (D5). The audit also demonstrated that atomic replacement could successfully replace the input trace with a report (D6). The detector source was equally exposed.

## Decision

Accept `file.py:function` with the literal `.py` suffix. Create the module from a file-location spec to retain its name, source filename, loader and package context. Read the source once as bytes. Compile that snapshot in `exec` mode with `dont_inherit=True` so Python honors the file's declared encoding and future statements independently of the CLI's compiler flags. Execute the code in the module namespace, then look up the requested attribute and require a callable.

After validating the trace, anchor relative paths before module initialization. Compare the requested report with both inputs using resolved paths for aliases and file identity for hard links. An absent report can be created. Repeat both checks after closing the temporary file and immediately before replacement. Use the original, anchored destination for replacement so an independent final symlink is replaced without writing to its target.

## Alternatives and rationale

Invalidating import discovery caches leaves timestamp-based bytecode validation in effect. Disabling bytecode writes alone still permits reading an existing cache. Deleting caches modifies shared state. Direct compilation avoids these dependencies at the cost of compiling the entry point on every load.

String equality misses aliases. Resolved path comparison alone misses hard links. A single early check misses changes during verification, while a publication-only check permits unnecessary execution of detector code on a known collision.

## Consequences and limitations

An unsupported file format or ordinary loading failure exits 3. Direct loading of compiled bytecode and native extensions is no longer supported. A destination collision exits 4 with the existing sanitized report diagnostic and no CLI summary. Preflight failure prevents detector initialization. Failure of the second check prevents publication and triggers temporary-file cleanup. Valid report formats and verification outcomes are unchanged.

The guarantee concerns bytes read for the entry point. Dependencies retain normal import and caching behavior. No signature, dependency identity or stable read during concurrent edits is guaranteed. Detector code runs with process permissions. The two filesystem checks prevent accidental overwrites in trusted directories. They cannot exclude a race between checking and replacing, or protect against code that modifies files directly. Atomic visibility remains filesystem-dependent and does not guarantee crash durability.

## Implementation references

[CLI](../../src/mutagenx/cli.py), [subprocess and publication tests](../../tests/test_cli.py), [exit precedence](../verification.md#exit-codes-and-report-handling) and [security guidance](../../SECURITY.md).
