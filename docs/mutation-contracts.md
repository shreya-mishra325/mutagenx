# Mutation contracts

A contract states when a transformation applies and what relation the detector should satisfy. An operator checks its structural preconditions. The caller must decide whether its assumptions hold for the detector and the trace.

## Operator interface

An `Operator` has a string `name` and a `generate(trace: Trace) -> Iterable[Mutation]` method. Each frozen `Mutation` carries the operator name, a target string, a [relation](verification.md#permitted-verdict-pairs), a transformed `trace` and an `assumption` string. The original is supplied separately to [verification](verification.md).

`Mutation` validates the relation name at construction. An unsupported value such as `saem` raises `ValueError` before the detector runs for that case. The optional final field `evidence` defaults to `None`. Only the reserved `directional-resolve-single-error` contract accepts `ToolErrorEvidence`. Custom single-pair relations without evidence are [reported as `caller_asserted`](verification.md#reading-results). The caller remains responsible for establishing those labels.

Yield no cases for an inapplicable input. Use a finite, deterministic sequence, preserve the seed, and keep targets stable when unrelated events disappear. Use the operator's own name in each case. The protocol relies on the implementer for these properties. The engine accepts duplicates and identity edits. An exception during generation propagates to the caller.

The optional [coverage report](verification.md#operator-coverage) counts actual yields. An empty custom generator receives the reason `no_mutations`. No additional method is required.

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
