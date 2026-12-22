# 0010. CLI failure semantics and reporting integrity

Status — Implemented in Phase 2E. [ADR 0015](0015-detector-source-integrity-and-report-destination-safety.md) adds report preflight before detector loading and a second input alias check at publication.

## Context

The [audit](../../AUDIT.md#findings-in-priority-order) identified a detector import failure that exited 1, the same status as a verification violation. Other load failures exposed exception text. The CLI printed a summary before writing a requested report, and direct writes could truncate a prior report on failure.

## Decision

Keep process status separate from the [per-call diagnostics](0009-detector-execution-diagnostics.md) and verification outcomes. Apply the following rules in order, stopping at the first matching condition.

| Condition | Exit code |
| --- | --- |
| Invalid arguments or unreadable or invalid trace | 2 |
| Successful trace validation with `check` | 0 |
| Ordinary detector-loading failure | 3 |
| Unexpected internal exception during verification, minimization or result construction | 5 |
| Failure to serialize JSON or publish a requested report | 4 |
| No cases or at least one unresolved case | 2 |
| At least one violation | 1 |
| All generated cases passed | 0 |

Validate the detector argument's shape during argument parsing. After validating the trace, catch `Exception` only around detector loading, including module execution, attribute lookup and callable validation. Emit a fixed error on stderr. An exception during an actual detector call still belongs to its verification pair.

The CLI constructs the complete result, including coverage, reduced pairs and verification status, before publication. An ordinary exception escaping this stage previously could exit 1 and look like a confirmed violation. The CLI now returns 5 with a fixed diagnostic on stderr and publishes no summary or file. The boundary applies only to the CLI so Python callers retain the original exceptions for debugging.

Serialize the stdout content and any requested report in memory before creating a temporary file in the destination directory. Check the write count and close the file before calling `os.replace`. Attempt cleanup on failure. Print the requested summary only after replacement succeeds. Report errors use a fixed diagnostic on stderr.

## Rationale and alternatives

A single failure status forces automation to infer the failed stage from text. Reusing code 1 for loader errors could send a broken detector to a counterexample workflow. Keeping code 2 for invalid input and inconclusive runs preserves existing automation. A completed inconclusive run still emits results.

Direct writes expose partial data. A temporary file in a different directory can cross filesystems and prevent atomic replacement. Closing before replacement detects buffered write failures and allows replacement where open handles would block it. Full serialization costs memory proportional to the report size and keeps serialization failures outside the filesystem update.

## Compatibility and limitations

Successful JSON formats, verification precedence and detector invocation order are unchanged. Loading failures previously handled as input errors or uncaught exceptions now exit 3. Report failures now exit 4 and suppress the CLI summary. Direct callers of `cli.main` receive an integer-compatible status for handled operational failures. Argument parsing still raises `SystemExit` on usage errors.

Atomic visibility depends on filesystem support. Under ordinary failure conditions a prior report remains available and may be stale. Replacement creates a new file at the path and can change permissions. A destination symbolic link is itself replaced by the report. Its target receives no writes. There is no file or directory `fsync`, crash recovery or writer coordination. Cleanup can fail, and abrupt termination can leave a temporary file.

Modules run with process privileges. Their own output, side effects, `SystemExit` and `KeyboardInterrupt` are outside the CLI's ordinary exception handling. A module can terminate with any status. The exit table covers handled CLI paths and assumes working standard streams. See [security guidance](../../SECURITY.md).

## Implementation references

[CLI and report writer](../../src/mutagenx/cli.py), [process entry point](../../src/mutagenx/__main__.py), [subprocess and fault-injection tests](../../tests/test_cli.py) and [verification guide](../verification.md#exit-codes-and-report-handling).
