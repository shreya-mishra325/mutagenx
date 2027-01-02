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

Malformed dictionaries are generated separately. They exercise duplicate IDs and dependencies, missing, forward, cyclic and self references, invalid call links, repeated results and invalid statuses.

## Strict trace decoding

The [decoder regressions](../tests/test_decoding.py) exercise raw JSON, decoded objects and direct value construction. They cover repeated keys, nonstandard numbers, exact schema versions, malformed containers, field locations and mutable lookalikes. The [CLI tests](../tests/test_cli.py) use a module that exits 17 on import. Invalid input must exit 2 with the fixed diagnostic before that module runs.

The [decoding properties](../tests/properties/test_decoding.py) insert a duplicate field into a generated event. Ordinary JSON decoding would produce the original dictionary, so the test sends the raw text through `Trace.load`. Other properties change one result field to an invalid type and omit supported defaults from valid traces. Mutating the input arrays after decoding must leave the trace value and its hash unchanged. See the [v1 compatibility policy](trace-model.md#decoding-and-compatibility).

## Graph and mutation checks

The [graph reference](../tests/properties/reference.py) builds outgoing adjacency lists and traverses from all requested roots. It filters the original sequence by the reached set. This costs O(n + m + r) expected time for n events, m references and r roots. It does not call the production removal routine. A separate position map checks dependency order, call identity and result uniqueness on survivors.

[Graph tests](../tests/properties/test_graph.py) enumerate every subset of forward edges and every set of deletion roots for each fixed order of zero through five message vertices. This gives 1,100 graphs and 33,867 comparisons, including isolated vertices, chains, forks and joins. Typed tool graphs are sampled separately. Tests also check frozen fields, independent serialization containers and preservation of the seed.

[Operator tests](../tests/properties/test_operators.py) predict the ordered targets, relations, entire edited event tuples and reasons for empty requests. The rename model derives the prefix from the longest initial underscore run following `mut`. The resolution model checks reachability from the sole error. Independent evidence checks read both sides' structured result statuses and compare the bound traces, source and predicate. Rejected evidence must cause zero detector calls.

[Custom case regressions](../tests/test_mutation_validation.py) check malformed values, request attribution, call order, evidence handling and serialized rows. The [generated checks](../tests/properties/test_mutation_validation.py) compare each seed with a separately decoded equal copy. They then append a message and vary only the producer name. Both invalid cases must cause zero calls. Repeating the valid request must preserve its symbolic target, call sequence and coverage rows.

These checks establish properties of recorded structure and specified edits. They cannot establish that the trace was feasible, that dependencies are complete or that a synthetic tool success demonstrates recovery.

## Verification and coverage

The reference uses four truth-table columns per relation in the order FF, FT, TF, TT. One explicit batch covers all 24 combinations. [Generated batches](../tests/properties/test_verification.py) contain up to six requests of up to four cases each, including empty generators, repeated names and abstentions. A scripted detector supplies ordered returns. Its invocation log is compared to the expected original and mutant sequence.

The model predicts each outcome before calling the engine. It counts outcomes per request, concatenates the predicted results and computes the [aggregate denominators](verification.md#operator-coverage) independently. A zero denominator yields `None`. The script tests orchestration and accounting. It is intentionally stateful and is unsuitable as a detector of agent behavior.

## Reduction and optimality

[Reduction tests](../tests/properties/test_minimization.py) use zero to five context events, a call with variable prerequisites and a single matching error sink. Each built-in is paired with a deterministic detector whose polarity can depend on the retained size. This creates cases in which a smaller trace still violates the relation but reverses the ordered verdict pair.

For each input, enumerate up to 128 subsets in original order. Exclude missing prerequisites and inapplicable targets, independently construct the expected edit, and retain only witnesses with the original verdict pair. The smallest retained size is the optimum for that finite input, transformation and detector. Search over subsets grows exponentially.

The reference simulates reverse-order deletions using graph reachability and membership in this witness set. Compare its attempted candidates with the production generator's inputs, including attempts with no matching mutation. Check budgets from 0 to 10 and a separate complete run with n(n + 1)/2 attempts available. Each successful deletion strictly decreases n. The budget counts candidate deletions and imposes no general limit on detector calls or generator work.

Only the complete run contributes to the reported size gap. In a fixed case, removing either independent context message reverses the verdicts, while removing both preserves them. Greedy search retains four events and the optimum has two. The [CLI tests](../tests/test_cli.py) run this example with both strategies and inspect the reduced event IDs with and without statistics and manifests. They verify that delta debugging reaches two events.

The [accounting tests](../tests/test_accounting.py) also use eight events with only three admissible sequences of IDs. Checks 1 through 6 try keeping each half and each quarter. Check 7 drops the first quarter, leaving six events. The next scan uses three partitions and drops the middle pair on check 12. Budgets immediately before and after each acceptance distinguish this search from skipping group deletions or always restarting with two partitions.

[Witness regressions](../tests/test_witness_integrity.py) vary the operator, target and relation independently. Each altered case would still violate its relation with the same ordered verdicts. A call log checks that the reducer skips it before execution. A separate case reverses the verdicts while retaining a violation. Other checks cover malformed inputs, legacy results, repeated matches within one deletion and fresh evidence after a stale case.

## CLI source and destination checks

The [CLI tests](../tests/test_cli.py) edit a detector without changing its byte length or timestamp. They cover an initially empty cache and an explicitly compiled timestamp-based cache. A valid cached function must never mask a changed verdict, syntax error or missing callable. A separate test changes the file immediately after the read and checks the captured bytes, encoding declaration, annotations and module metadata.

Disposable copies of both inputs exercise identical, relative, normalized, symbolic-link and hard-link destinations. Marker files reveal module initialization or detector calls. Another test introduces a hard link after the temporary report closes and checks rejection and cleanup. The independent report, symlink replacement and injected write failures remain controls for atomic publication. These tests do not simulate hostile concurrent filesystem access.

## Alpha release checks

[Manifest regressions](../tests/test_manifest.py) change both files during detector initialization and compare digests against the bytes supplied before execution. They also distinguish equivalent trace encodings, empty requests and changed inputs. [Accounting checks](../tests/test_accounting.py) compare observed invocations with reported counts, including eight evaluated variants under one deletion and a final scan that exactly consumes the budget. [Synthetic cases](../tests/test_synthetic.py) fix expected verdicts and sizes independently of measured durations.

## Test effectiveness and packaging

During Phase 3, four defects were injected separately in disposable source copies. Restricting removal to direct dependents, swapping verdict order, counting distinct operator names and accepting reversed witnesses each caused its targeted test to fail. Each test passed again after restoration. These checks establish sensitivity to those particular changes only.

In Phase 4C, removing each candidate comparison independently produced the following failures. The target and relation omissions previously survived the suite in [Audit 0002, T1](audits/0002-engineering-audit.md). All five controls passed after each restoration.

| Omitted comparison | Failing controls |
| --- | --- |
| Operator | Changed operator with a fixed edit |
| Target | Changed symbolic target and reduction of the second of two matching wording errors |
| Relation | `same` changed to `always_positive` on the pair `(False, True)` |
| Ordered verdicts | Reversed polarity under `same` |

The [source manifest](../MANIFEST.in) includes Python tests and their support modules. [CI](../.github/workflows/ci.yml) unpacks the source distribution and runs `python -m pytest -q -o pythonpath=` with the wheel installed. This prevents the checkout's `src` path from masking a missing package module. See [ADR 0011](adr/0011-property-based-testing-and-independent-reference-models.md).

## Publishing distributions

The manual [publishing workflow](../.github/workflows/publish.yml) accepts only a tag matching the package version, such as `v0.1.0a3`. Configure separate GitHub environments named `testpypi` and `pypi`. Restrict deployments to protected release tags and require independent approval for production.

Register a [pending Trusted Publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) for `mutagnx` on each index separately. Use owner `shreya-mishra325`, repository `mutagenx`, workflow filename `publish.yml` and the corresponding environment name. Only publishing jobs can request an OIDC token. No stored API token is needed.

After review and passing CI, dispatch against the release tag with `testpypi` selected. Verify installation in a fresh environment using `python -m pip install --index-url https://test.pypi.org/simple/ --no-deps mutagnx==0.1.0a3`. Confirm that `python -c "import mutagenx; print(mutagenx.__version__)"` prints the selected tag's version without its leading `v`. Check `mutagenx --help` and the rendered README on TestPyPI. Production requires a separate dispatch selecting `pypi`. Each dispatch rebuilds and tests the selected tag. Confirm the commit matches the tested revision before approval.

## Worker and budget regressions

Run `python -m pytest -q tests/test_isolation.py`. The subprocess tests impose an external timeout on probes that hang during loading, generation, detection or reduction. They exercise raw file descriptor output, abnormal exits, corrupted responses, a million-character event, report preservation, deterministic ordering and shared budgets. A barrier checks concurrent scheduling without a speed threshold. POSIX tests check signal cancellation and child cleanup. A simulated non-POSIX process checks the direct-child fallback. Windows process behavior still needs native validation.

In disposable source copies, each of eight independent faults failed its targeted test. Removing call, case or deletion charging failed the count, zero-construction or shared-budget tests. Accepting a Boolean protocol version failed the corrupt-response test. Reversing collection order, inheriting stdout, misclassifying a zero deadline and killing only the POSIX leader failed their respective controls. The [measurement harness](evaluation.md#worker-measurements) has no performance threshold.

## Worker protocol fault injection

Run `python -m pytest -q tests/test_worker_integrity.py`. The [tests](../tests/test_worker_integrity.py) inject faults at worker shutdown after a real run and check that the altered packet was written. The six review controls change a diagnostic verdict, substitute an operator, delete fingerprints, set applicability to 500, replace event content in a reduced witness or drop a violation and revise the summary. All six were accepted before Phase 8B. The last returned success. All six must now exit 5 and leave an earlier report untouched.

Separate disposable copies deliberately ignored one discrepancy at a time. Each corresponding control failed. Further tests remove observations along with cases, exercise legitimate short-circuit and abstention paths, change files before worker launch, check the actual invocation count and allow dynamic renaming after deletion.

## Custom operators, variants and provenance

Run the [custom contract regressions](../tests/test_mutation_identity.py), [permutation property](../tests/properties/test_variants.py), [provenance tests](../tests/test_provenance.py) and [worker checks](../tests/test_worker_integrity.py) with the same installed-wheel procedure. The property varies regeneration order and checks the selected edit text and call count independently of the variant label. The two-message regression reproduces the unlabelled A/B substitution from [ADR 0021](adr/0021-custom-applicability-and-variant-identity.md).

Independent faults in disposable copies removed the variant comparison, allowed contradictory reasons, omitted local source hashes, suppressed installed versions or bypassed import-record validation. Each triggered targeted failures. Removing the comparison failed eight tests across greedy and ddmin, including cases with missing identifiers. Worker tests also corrupt the private observations and the public manifest together, require exit 5 and check preservation of the earlier report.

On macOS arm64 with CPython 3.13.14, a local comparison against `93bb4ab` used the four-event example and brittle detector, with coverage, statistics and greedy minimization. Each in-process measurement timed 51 warm `_run_trace` calls after four warmups, excluding trace parsing and publication. Peak Python allocations came from a separate `tracemalloc` sample. The local import case prepended a direct import of a one-line helper containing `FLAG=True`.

| Configuration | Median ms before / after | Peak KiB before / after |
| --- | ---: | ---: |
| No manifest | 0.097 / 0.099 | 56.4 / 56.4 |
| Manifest without imports | 0.102 / 0.112 | 56.4 / 60.0 |
| Manifest with local helper | 0.105 / 4.793 | 56.5 / 398.5 |

The [worker validation harness](evaluation.md#worker-validation-cost) with 32 pairs and reduction measured 59.635 / 63.531 ms and 7624 / 7630 KiB for protocol v2 / v3. Both runs recorded 66 verification and 248 reduction calls. These are local samples. Metadata discovery varies with installed distributions, small timing differences can reflect noise and allocation peaks exclude native and child-process memory.

The [Phase 9B regressions](../tests/test_provenance_transparency.py) compare complete reports after removing only the opt-in manifest and variant fields. They exercise live builtin additions, replacements and deletions, gettext installation, import failures, nested and cached imports, existing tracing tools and observation in a second thread. Normal, isolated and two-worker batch runs cover greedy and ddmin. On `76d6963`, the gettext case changed from one pass and one violation to two unresolved originals. Injecting a frozen builtins dictionary into a disposable copy failed all six gettext cases and both existing-builtin checks.

Repeating the 51-sample measurement above against `76d6963` on CPython 3.13.14 gave these local results. The cached case adds `import json` at module scope. The runtime case adds `import math` inside the detector. The branch case guards that import with `if not trace.events` and follows it with a 1,000-iteration empty loop per call.

| Configuration | Median ms before / after | Peak KiB before / after |
| --- | ---: | ---: |
| No manifest | 0.103 / 0.104 | 56.4 / 57.7 |
| Manifest without imports | 0.112 / 0.118 | 60.0 / 58.0 |
| Cached import | 0.116 / 0.170 | 60.1 / 58.1 |
| Local helper | 4.955 / 4.972 | 398.5 / 397.8 |
| Runtime import | 0.121 / 0.222 | 60.3 / 58.2 |
| Untaken branch and loop | 0.161 / 0.422 | 69.8 / 67.8 |

These samples exclude startup and publication. Pending import sites can keep tracing active across calls. The [observation policy](reproducibility.md#dependency-provenance) describes the trade-off.

## AutoFA integration

The separate [integration workflow](../.github/workflows/autofa.yml) uses Python 3.13, pinned source and a checksum-verified archive. Follow the [local gate and evaluation instructions](integrations/autofa.md#offline-evaluation). A skipped integration test fails the gate.
