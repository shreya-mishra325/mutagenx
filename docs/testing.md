# Testing and independent reference models

The [regression suite](../tests/) checks specific contracts and failure modes. The [property suite](../tests/properties/) compares production behavior with test-only models on generated inputs and finite domains. Hypothesis is a development dependency.

## Running and replaying tests

From the repository root, use the locked environment.

```bash
uv sync --locked --extra dev
uv run --locked --extra dev pytest -q
uv run --locked --extra dev pytest -q tests/properties --hypothesis-seed=271828 --hypothesis-show-statistics
```

The [pytest configuration](../pyproject.toml) supplies seed `314159` by default. Override it to explore another sample. Each generated property requests up to 80 successful examples, in addition to explicit examples. Retries during generation and shrinking can increase the number of executions. Tests disable the example database and timing deadlines. Explicit seeds also apply under the Hypothesis CI profile.

For a failure, record the revision, Python and Hypothesis versions, platform, seed, test identifier and shrunk example. Replay with the same lockfile and test selection. Strategy changes and dependency updates can change the sample. Preserve a confirmed defect with a small explicit regression case. Use the printed falsifying example even when a seed is available.

## Input domains

[Strategies](../tests/properties/strategies.py) construct valid inputs directly. IDs include Unicode, opaque strings and identifiers beginning with `mut_`. Ordered DAGs contain up to 12 vertices. Each vertex selects a subset of earlier vertices as prerequisites. Pending tool calls may remain unfinished. Results select one pending call, record its dependency and carry an explicit `ok` or `error` status. A second family opens one to three calls before generating their results in a permutation. Text and status vary independently.

Malformed dictionaries are generated separately. They exercise duplicate IDs and dependencies, missing, forward, cyclic and self references, invalid call links, repeated results and invalid statuses. Round trips cover schema-v1 values produced by the serializer. They do not establish a strict decoding policy for arbitrary JSON. For example, the decoder currently accepts `true` as version 1. See the [audit](../AUDIT.md#trace-model-and-graph-invariants).

## Graph and mutation checks

The [graph reference](../tests/properties/reference.py) builds outgoing adjacency lists and traverses from all requested roots. It filters the original sequence by the reached set. This costs O(n + m + r) expected time for n events, m references and r roots. It does not call the production removal routine. A separate position map checks dependency order, call identity and result uniqueness on survivors.

[Graph tests](../tests/properties/test_graph.py) enumerate every subset of forward edges and every set of deletion roots for each fixed order of zero through five message vertices. This gives 1,100 graphs and 33,867 comparisons, including isolated vertices, chains, forks and joins. Typed tool graphs are sampled separately. Tests also check frozen fields, independent serialization containers and preservation of the seed.

[Operator tests](../tests/properties/test_operators.py) predict the ordered targets, relations, entire edited event tuples and reasons for empty requests. The rename model derives the prefix from the longest initial underscore run following `mut`. The resolution model checks reachability from the sole error. Independent evidence checks read both sides' structured result statuses and compare the bound traces, source and predicate. Rejected evidence must cause zero detector calls.

These checks establish properties of recorded structure and specified edits. They cannot establish that the trace was feasible, that dependencies are complete or that a synthetic tool success demonstrates recovery.

## Verification and coverage

The reference uses four truth-table columns per relation in the order FF, FT, TF, TT. One explicit batch covers all 24 combinations. [Generated batches](../tests/properties/test_verification.py) contain up to six requests of up to four cases each, including empty generators, repeated names and abstentions. A scripted detector supplies ordered returns. Its invocation log is compared to the expected original and mutant sequence.

The model predicts each outcome before calling the engine. It counts outcomes per request, concatenates the predicted results and computes the [aggregate denominators](verification.md#operator-coverage) independently. A zero denominator yields `None`. The script tests orchestration and accounting. It is intentionally stateful and is unsuitable as a detector of agent behavior.

## Reduction and optimality

[Reduction tests](../tests/properties/test_minimization.py) use zero to five context events, a call with variable prerequisites and a single matching error sink. Each built-in is paired with a deterministic detector whose polarity can depend on the retained size. This creates cases in which a smaller trace still violates the relation but reverses the ordered verdict pair.

For each input, enumerate up to 128 subsets in original order. Exclude missing prerequisites and inapplicable targets, independently construct the expected edit, and retain only witnesses with the original verdict pair. The smallest retained size is the optimum for that finite input, transformation and detector. Search over subsets grows exponentially.

The reference simulates reverse-order deletions using graph reachability and membership in this witness set. Compare its attempted candidates with the production generator's inputs, including attempts with no matching mutation. Check budgets from 0 to 10 and a separate complete run with n(n + 1)/2 attempts available. Each successful deletion strictly decreases n. The budget counts candidate deletions and imposes no general limit on detector calls or generator work.

Only the complete run contributes to the reported size gap. In a fixed case, removing either independent context message reverses the verdicts, while removing both preserves them. Greedy search retains four events and the optimum has two. Witness checks cover built-ins. An ordinary custom generator can still change its emitted operator name or edit during reduction, as described in [minimization](minimization.md#guarantees-and-bounds).

## Test effectiveness and packaging

During Phase 3, four defects were injected separately in disposable source copies. Restricting removal to direct dependents, swapping verdict order, counting distinct operator names and accepting reversed witnesses each caused its targeted test to fail. Each test passed again after restoration. These checks establish sensitivity to those particular changes only.

The [source manifest](../MANIFEST.in) includes Python tests and their support modules. [CI](../.github/workflows/ci.yml) unpacks the source distribution and runs `python -m pytest -q -o pythonpath=` with the wheel installed. This prevents the checkout's `src` path from masking a missing package module. See [ADR 0011](adr/0011-property-based-testing-and-independent-reference-models.md).
