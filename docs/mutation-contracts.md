# Mutation contracts

A contract states when a transformation applies and what relation the detector should satisfy. An operator checks its structural preconditions. The caller must decide whether its assumptions hold for the detector and the trace.

## Operator interface

An `Operator` has a string `name` and a `generate(trace: Trace) -> Iterable[Mutation]` method. Each frozen `Mutation` carries the operator name, a target string, a [relation](verification.md#permitted-verdict-pairs), a transformed `trace` and an `assumption` string. The original is supplied separately to [verification](verification.md).

Yield a finite, deterministic sequence and keep targets stable when unrelated events disappear. Yield nothing for an inapplicable input. Duplicate cases and repeated requests remain separate. An empty custom generator receives the [coverage reason](verification.md#operator-coverage) `no_mutations`.

## Runtime validation

Phase 4B rejects malformed cases with `mutagenx.MutationContractError`, a subclass of `ValueError`. The following rules apply to built-in and custom operators.

- Use exact `Mutation` and `Trace` values. Extend the operator protocol through a custom generator. Subclasses of the value types and objects with similar attributes are rejected.
- Use plain, nonblank `str` values for the operator name, target and assumption. Whitespace-only values fail. Matching is literal, with no trimming or case folding. The relation must be a plain string naming one of the [six supported relations](verification.md#permitted-verdict-pairs).
- Each case must name the producer as declared at the start of the request. Verification raises on a mismatch. During [reduction](minimization.md#search-algorithm), a structurally valid case under another name is skipped so later cases remain eligible. Targets are operator-defined. Event IDs, the rename wildcard `*` and symbolic targets such as `section:summary` are valid.
- Every mutant must differ from its original by trace value, even for `same`. That relation concerns verdicts. A freshly decoded copy of the original is an identity transformation and raises the same error as returning the original object.

Construction validates the case fields. [Evaluation](verification.md#evaluating-a-pair) rechecks them and compares the traces. The optional `evidence` field defaults to `None` and has a separate policy. Only the reserved `directional-resolve-single-error` contract accepts `ToolErrorEvidence`. Custom single-pair relations without evidence are [reported as `caller_asserted`](verification.md#reading-results). The caller remains responsible for the expected labels, the meaning of the target and the relevance of the edit. See [ADR 0013](adr/0013-runtime-mutation-contract-validation.md).

## Built-in operators

### ErrorWording

`error-wording` yields one `same` case per `tool_result` with status `error` and exact text `Error: file not found`. Each case targets that result's ID and changes only its text to `FileNotFoundException`. Matches are processed in event order, each on the original trace.

Use this when the predicate concerns the failure independently of its wording. A detector that identifies a particular exception syntax may legitimately change its answer. With k matches, generation takes O(n + k(n + m)) time because each replacement revalidates the trace.

### RenameIDs

`rename-ids` yields one `same` case with target `*` for a nonempty trace. Start with `mut_` and append underscores until no input ID starts with the prefix. Prepending this common prefix is injective and makes the new ID set disjoint from the old one. The operator applies the same mapping to each dependency and call reference.

Text is untouched. Use this when IDs are opaque and text contains no meaningful ID references. Relative lexicographic order and suffixes survive, so a detector can depend on either and still pass. With bounded IDs, generation takes expected O(n + m) time. For a prefix of length p, repeated searches can require O(n p²) character comparisons in addition to building the mapped strings.

### ResolveSingleError

`resolve-single-error` yields one `flip` case if exactly one result has status `error` and no event lists that result as a dependency. Any path out of the result must start with a direct edge, so this check establishes that it is a graph sink. The independent trailing note in the [example](../examples/trace.json) is permitted.

The operator targets the result ID, sets status to `ok` and text to `File contents retrieved`, and leaves the call intact. It takes O(n + m) time. The intended predicate is “any recorded tool error.” The fixed text may be implausible for the tool. Changing both fields prevents attribution of a verdict change to either field alone.

### DirectionalResolveSingleError

`directional-resolve-single-error` uses the same eligibility and edit as `ResolveSingleError`. It requires `positive_to_negative` and [evidence for both recorded statuses](verification.md#recorded-tool-error-evidence). A reversed pair violates this contract even though it satisfies `flip`.

The CLI enables the first two operators by default and appends the relative check with `--any-error-contract`. The mutually exclusive `--directional-any-error` runs only the directional operator. The Python API uses exactly the supplied operators. See [mutations.py](../src/mutagenx/mutations.py) and [the evidence tests](../tests/test_evidence.py).
