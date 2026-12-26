# Mutation contracts

A contract states when a transformation applies and what relation the detector should satisfy. An operator checks its structural preconditions. The caller must decide whether its assumptions hold for the detector and the trace.

## Operator interface

An `Operator` has a string `name` and a `generate(trace: Trace) -> Iterable[Mutation]` method. Each frozen `Mutation` carries the operator name, a target string, a [relation](verification.md#permitted-verdict-pairs), a transformed `trace` and an `assumption` string. The original is supplied separately to [verification](verification.md).

Yield a finite, deterministic sequence and keep targets stable when unrelated events disappear. Yield nothing for an inapplicable input. Duplicate cases and repeated requests remain separate. Without a specific explanation, an empty custom generator receives the [coverage reason](verification.md#operator-coverage) `no_mutations`.

### Optional custom reasons

Implement `non_applicability_reason(trace: Trace) -> str | None` alongside `generate`. Return a machine-readable code when an input precondition fails. Use a plain ASCII string of up to 64 characters matching `[a-z][a-z0-9]*(?:_[a-z0-9]+)*`. Return `None` to leave the reason unspecified.

The engine calls the hook once before generation on each request, including during reduction. Keep it pure and avoid calling the generator. A declared reason requires an empty iterator. Even one yield contradicts it and raises `MutationContractError` before that request reaches the detector. An exception from the hook or generator aborts the operation.

### Variant identity

The optional final field `Mutation.variant` is a case-sensitive, plain ASCII string of at most 128 characters matching `[A-Za-z0-9]+(?:[._:-][A-Za-z0-9]+)*`. Choose a stable label for the edit revision, predicate and fixed parameters within an operator. Change it when those semantics change. Never use position, object identity, a process hash or the reduced trace as the label.

```python
from mutagenx import Mutation

class ReplaceGreeting:
    name = "greeting"

    def non_applicability_reason(self, trace):
        return None if any(e.text == "Hello" for e in trace.events) else "no_greeting"

    def generate(self, trace):
        for event in trace.events:
            if event.text == "Hello":
                for variant, text in (("informal.v1", "Hi"), ("formal.v1", "Greetings")):
                    yield Mutation(self.name, event.id, "same",
                                   trace.replace_event(event.id, text=text),
                                   "Greeting style is irrelevant.", variant=variant)
```

| Built-in | Variant | Fixed rule |
| --- | --- | --- |
| Wording | `file-not-found-exception.v1` | Exact substitution below |
| ID renaming | `fresh-prefix.v1` | Recompute a disjoint prefix for each seed |
| Both resolution operators | `any-error.file-retrieved.v1` | Same status and text replacement, distinct operators and relations |

The [reducer](minimization.md#search-algorithm) compares the declared variant literally, including `None`. Omission retains legacy matching between unlabelled cases. Reusing a label for different edits forfeits the guarantee. A label cannot establish semantic equivalence. Use `result.to_dict(include_variant=True)` to include the field in Python reports. See [ADR 0021](adr/0021-custom-applicability-and-variant-identity.md).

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
