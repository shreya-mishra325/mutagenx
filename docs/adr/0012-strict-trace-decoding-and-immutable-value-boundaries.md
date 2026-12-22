# 0012. Strict trace decoding and immutable value boundaries

Status - Implemented in Phase 4A.

## Context

[Engineering Audit 0002](../audits/0002-engineering-audit.md) documented four related issues. Numeric equality admitted Boolean and floating-point versions (D1). Duplicate JSON keys could overwrite a recorded tool status before evidence validation (D2). Unexpected fields and malformed input produced inconsistent errors or silent data loss (D7). A mutable string wrapper could change the kind of a frozen event after graph validation (D8).

[ADR 0001](0001-immutable-traces.md) permits sharing unchanged events. That decision requires stable field values for the lifetime of the trace.

## Decision

1. Use the standard JSON decoder's `object_pairs_hook` at every object depth. Reject a repeated decoded name before inserting a second value, even when the values agree. Reject the decoder's nonstandard numeric constants with `parse_constant`.
2. Treat schema v1 as closed. Require a plain dictionary with exactly `schema_version` and `events`, version of exact type `int` and value 1, plain lists for arrays, and plain event dictionaries with the documented names. Check required fields before calling the event constructor.
3. Copy arrays to tuples. Check exact types before equality, membership or hashing of retained fields. A trace contains exact `Event` instances. Optional values retain their existing defaults. Validate predecessor order, calls and results using the existing [ordered graph rules](0002-ordered-dependency-graphs.md).
4. Report schema and graph errors as `ValueError` with the field or containing object and available indices. Keep raw values and arbitrary key names out of these messages. Parser hooks see one object at a time and lack the enclosing event index. The CLI keeps its [sanitized input error and exit code 2](0010-cli-failure-semantics-and-reporting-integrity.md).

## Alternatives and rationale

Validating a dictionary alone loses evidence of duplicate keys. Accepting identical duplicates would require a second equality policy for input that has no unique field representation. Rejecting all duplicates avoids that ambiguity.

Coercion with `int()` or `str()` can turn an invalid observation into a different valid value. Accepting string and tuple subclasses can retain caller-defined behavior or state. Exact types give the direct constructors and the decoder the same value guarantees. Ignoring extra metadata would silently discard it on serialization. A future metadata extension needs an explicit schema decision.

## Compatibility and limitations

Valid v1 files and serialized reports retain their representation. The [trace guide](../trace-model.md#decoding-and-compatibility) lists the intentional rejections. Callers relying on implicit conversion, ignored root fields, container subclasses or leaked constructor exceptions must adapt. Malformed dictionary inputs that previously raised `AttributeError` or `TypeError` now raise `ValueError`.

Checking keys takes expected linear time in the number of object members, with temporary storage proportional to the pairs being decoded. The loader still materializes the input. Dictionary callers are responsible for preserving keys before conversion. The implementation adds no input-size limits, execution isolation or semantic guarantees about recorded events. Frozen values cannot constrain hostile Python code.

## Implementation references

[Trace implementation](../../src/mutagenx/trace.py), [decoder regressions](../../tests/test_decoding.py), [generated decoding checks](../../tests/properties/test_decoding.py) and [CLI regressions](../../tests/test_cli.py).
