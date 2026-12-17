# MutagenX engineering audit

Snapshot of `0.1.0a1` on 2026-12-17. The working tree had no commits, so references below use file names and line numbers. The review covers all seven modules in `src/mutagenx`, `tests/test_core.py`, the example detector, trace and report, README, design notes, license, packaging metadata, lockfile, ignore rules and CI. No engine, detector, fixture or test code was changed.

**Recommendation.** Keep the ordered trace model and pairwise evaluation. Make contract validation and coverage the next milestone. MutagenX currently finds inconsistencies under stated assumptions. Passing a suite gives no guarantee that the detector answers the intended question, or even that a requested contract ran.

## Findings in priority order

| Priority | Evidence and impact | Next action |
| --- | --- | --- |
| High | On the example, negating the status detector passes all three checks. A message-only trace with the error contract requested passes just the rename check. Both runs exit 0. | Test label direction separately and record each requested operator's eligibility, generated cases and skip reasons. |
| High | A custom relation spelled `saem` can pass as a flip. Reduction can retain a different operator's output under the original target. | Validate cases at the extension boundary and bind reductions to a specific transformation. |
| High | A module that raises `RuntimeError` at import exits 1 without a summary, indistinguishable by status alone from a completed violation. | Separate run failures from findings and require a fresh, complete report in automation. |
| Medium | Schema version `true` and `1.0` pass. Unknown top-level fields disappear. Duplicate JSON keys can replace evidence. | Specify strict decoding, metadata policy and field-specific errors before supporting external traces. |
| Medium | A mutant exception discards the valid original verdict. One pass and one unresolved case yield a pass rate of 1.0. | Preserve each side's outcome and report decisive coverage alongside conditional pass rate. |
| Medium | Candidate budget exhaustion is invisible. The CLI materializes all trace pairs even without a report. | Expose termination and work counts, then measure generation, reduction and serialization separately. |

Priorities assume trusted local use with synthetic data. **Running untrusted detectors is outside the supported threat model.** Isolation is a prerequisite for any service that accepts them.

## Trace model and graph invariants

- `trace.py:13–67` uses frozen, slotted value objects. Ordinary schema values contain tuples and immutable scalars. Decoding copies dependency arrays into tuples, and serialization returns fresh containers. Unchanged events can safely be shared. Python annotations and frozen dataclasses cannot constrain a hostile in-process extension.
- Each ID must be unique. Every edge points from an earlier prerequisite to a later dependent. Strictly increasing positions rule out cycles. A result must list its call as a dependency, the call must be a tool call and it can have at most one result. This also explains why checking direct outgoing edges suffices to identify a graph sink.
- `remove` computes the exact descendant closure in one ordered scan. At each event, every affected predecessor is already marked. Surviving events keep their relative order. Unknown removal IDs are silently ignored while `replace_event` raises `KeyError` on a missing ID. Both reconstruct and validate the result. Replacing an ID alone does not update references.
- Empty traces and unfinished calls intentionally support prefixes and reduction. Multiple or nonterminal `final` events are accepted. The schema records no execution completeness, provenance or evidence that dependencies are exhaustive. A later message may still describe a removed failure. Define what constitutes a complete episode independently of DAG validity.
- `trace.py:91–104` compares the version by value, calls `.get` before validating the root, and forwards event keys into the constructor. A list root raises `AttributeError`, missing or extra event fields can raise `TypeError`, and domain checks raise `ValueError`. JSON decoding keeps the last duplicate key. Decide how to handle unknown fields, reject ambiguous input, and identify the event index and field in diagnostics.

## Contracts and validity

| Operator | What the implementation establishes | What still needs evidence |
| --- | --- | --- |
| `ErrorWording` (`mutations.py:25–34`) | One single-event substitution per exact matching error. All other fields and edges survive. | The two strings must mean the same thing for this detector. Exception type, language or exact wording may legitimately matter. No other phrasings are tested. |
| `RenameIDs` (37–54) | One injective prefix mapping on nonempty traces. The chosen prefix avoids the original ID set. All structured dependencies and call references follow the map. | IDs must be opaque, including in free text. A single prefix preserves relative ordering and suffixes, so some ID-based shortcuts survive. |
| `ResolveSingleError` (57–72) | An opt-in synthetic flip for a sole error with no recorded dependents. A sink need not be the last event. | A fixed file-success string is implausible for unrelated tools. Both status and text change. Neither recovery nor the cause of a verdict change can be inferred. |

For Boolean verdicts, both equality and inequality survive complementing both sides. This symmetry explains the inverted detector result. For the specific any-error predicate the seed should be true and the synthetic case false. Record that directional test separately from relative consistency. Require independently reviewed labels for claims about real task outcomes. A failed assumption can also explain a violation.

## Execution, API and error handling

- `__init__.py` exports 11 symbols. The callable detector and structural `Operator` protocol keep integration small. `Detector`, `Relation` and `Outcome` live in submodules. Document which imports and report fields are stable. The exported `minimize` function shadows the same-named package attribute for the module. Keep compatibility in any redesign.
- `mutations.py:11–22` and `engine.py:30–46` rely on type hints for cases. Every relation except `same` takes the flip branch. Identity mutations, mismatched names and duplicate cases can inflate results. Generator exceptions escape evaluation. Validate the operator, relation, target, trace type, nontrivial change and uniqueness. Keep generator faults distinct from detector faults.
- Each pair runs the original again, then the mutant, before checking return types. Only exact booleans are decisive. Abstention and caught exceptions become unresolved. A first-side exception skips the second side. A second-side exception erases both verdicts. Stateful or random detectors can fabricate violations. Establish repeatability and an explicit evaluation policy before caching.
- `engine.py:49–53` computes passes divided by decisive cases, returning `None` when there are none. A trace with many matching errors contributes many more wording cases than rename cases. Report denominators by operator and trace, including skipped traces, before aggregating across a corpus.
- `__main__.py` and the console script dispatch to `cli.main`. The CLI prioritizes unresolved or empty runs over violations. It handles selected parsing, I/O and import errors using `parser.exit`, which raises `SystemExit` even for a direct Python caller. Syntax errors and arbitrary import exceptions can escape. Detector output can also contaminate standard output. Keep structured results separate from logs and test the real process boundary.

## Counterexample reduction

`minimize.py:8–41` tries reverse-order event deletion with descendant closure. Each accepted step strictly shortens the seed, regenerates the mutation and preserves target, relation and the ordered verdict pair. With deterministic, finite built-ins and a complete final unsuccessful scan, no single further closure deletion preserves that witness. This local property does not imply minimum size, semantic fidelity or causal attribution.

- On the brittle example, budgets 0, 1, 2, 3 and 4 left 4, 3, 3, 3 and 2 events respectively. Removing the result or its call consumes a candidate even when no matching mutation remains. The returned `Result` cannot distinguish exhaustion from convergence. The CLI labels even an unchanged witness `minimized`.
- The initial check compares the operator's name only. The inner loop compares target and relation only. A custom generator with the expected name emitted a different operator name, assumption and text edit that the reducer accepted in a local probe. Even built-in renaming may choose a different prefix after deletion. Define which parameters must stay fixed, assign stable variant identities and replay the final witness against the recorded detector and configuration.
- The budget counts candidate deletions. It places no bound on the length of a custom iterator, the number of matching variants examined per candidate or time spent in a detector. Record candidates, detector invocations, elapsed time and stop reason separately.

## Cost model

Let `n` count events, `m` dependency references, `k` matching wording errors, `g` generated cases, `D` the maximum cost of one terminating detector call and `S` the largest serialized trace size. Assume expected constant-time hash operations and bounded strings except where indicated. These are analytical bounds. No runtime benchmarks were performed.

| Operation | Cost and implications |
| --- | --- |
| Validation, replacement, removal | Each takes O(n + m) expected time for in-trace edits. Validation uses O(n) auxiliary space. Removal also copies the requested ID set. Loading and encoding must process the input or output bytes. |
| Built-in generation | Wording costs O(n + k(n + m)) because every replacement rebuilds and validates a trace. Sensitivity and ordinary renaming each cost O(n + m). For a chosen prefix of length p, repeated prefix searches can cost O(n p²) character work, plus constructing the mapped strings. |
| Verification and reports | Generation plus at most 2g detector calls. Wording mutants share events but retain O(kn) tuple slots. CLI dictionary construction duplicates O(g(n + m)) containers and references even without `--report`. JSON output can reach O(gS) bytes, including repeated originals. |
| Reduction per violation | At most C = min(max_checks, n(n+1)/2) candidate deletions. For wording, O(C((k+1)(n+m) + D)) is a conservative bound because regeneration can scan and rebuild unrelated variants. Each built-in yields at most one matching case per candidate. The CLI repeats reduction for every violation. |

First measure peak memory, candidate counts and detector calls on chains, wide graphs, dense DAGs and many matching errors. Prioritize targeted regeneration and avoiding report construction when unused. Compare output to the current implementation before adopting indexes, streaming or caches.

## Security and reproducibility

`cli.py:11–23,46–63` executes module top-level code and detector functions with the caller's permissions. They can access credentials, change process state, terminate the process or hang. A subprocess with a deadline helps contain accidental hangs. Untrusted execution requires a separately enforced boundary for privileges, filesystem, network and resources. Keep secrets and sensitive traces out of detector runs.

Input size, nesting, case count and report size have no explicit limits. Reports include full trace text and raw exception strings. Report writes can overwrite the input or an existing file and are non-atomic. Use a fresh private output path and synthetic data. Ignore rules only cover selected paths. Future runs should record schema and contract versions, detector and input digests, dependency versions, configuration, seeds when relevant and reduction budgets. Define redaction and retention before collecting real traces.

## Test evidence and gaps

The original suite has 11 test functions and 14 collected cases including the four graph rejection examples. Local baseline on CPython 3.13.14 with pytest 9.2.0 passed all 14. The example trace validated with four events. The brittle run exited 1 with one violation and one pass. Its minimized JSON matched `examples/brittle-report.json` byte for byte. The robust opt-in run exited 0 with three passes. Separate probes returned 2 for an empty trace, all abstentions and a mixed pass/violation/unresolved run.

| Area | Existing suite | Missing regression cases |
| --- | --- | --- |
| Schema and graph | Round trip, duplicate ID, forward/self edge, non-call reference, missing call edge, direct cascade | Duplicate results and edges, invalid field types, version coercion, malformed roots, serialized copy independence, chains, diamonds, multiple removals |
| Operators | Sample outcomes, one renamed call edge, dependent error skipped, constant detector caught by flip | Zero or multiple errors, unrelated tools, prefix collisions, embedded IDs, exact edit footprint, inverted predicate, invalid custom cases |
| Execution and CLI | Abstention, exception, integer return, direct CLI check and violation report | One-sided faults, intermittent verdicts, empty and mixed results, loader errors, malformed files, report failures, subprocess exit codes |
| Reduction | Sample shrink, original text preserved, zero budget | Wrong operator, negative or exhausted budget, polarity reversal, variant drift, irreducible examples, exhaustive small-instance comparison |

Line tracing of the original tests showed no execution of `__main__.py`, the CLI's unresolved exit or its handled-error block. The additional probes below are audit evidence, outside the 14 tests. No branch coverage percentage or real-world detection rate was measured.

## Repository and distribution checks

- The brand is MutagenX. The directory, Git origin basename, distribution, package, entry point and lockfile use `mutagenx`. No registry lookup or remote change was needed. The README and design notes now use that convention consistently.
- The original source archive shipped tests without their fixtures. An isolated run from that archive produced nine failures and five passes. `MANIFEST.in` now lists the synthetic examples explicitly to avoid bundling unrelated trace files. It includes the design and audit documents and lockfile. The wheel contains the seven modules and distribution metadata including the Apache license. There are no required runtime dependencies.
- `pyproject.toml` now limits discovery to the package, declares the license file and raises the setuptools floor from 68 to 77.0.3 for the SPDX license string, following the [Python Packaging User Guide](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/#license-and-license-files). `uv lock --check` passed without changing the lock. CI constrains the build backend separately from the test dependency lock.
- `.gitignore` covers Python caches, virtual environments, build products, coverage files, local environment variants and the root example output `report.json`. The synthetic report, example environment template path, workflow and lockfile remain eligible for version control. Arbitrary output paths may still be tracked.
- No workflow existed. The new GitHub Actions job uses read-only repository access and pinned [checkout](https://github.com/actions/checkout/releases/tag/v6.0.2) and [setup-python](https://github.com/actions/setup-python/releases/tag/v6.2.0) commits following [GitHub's guidance](https://docs.github.com/en/actions/reference/security/secure-use). It targets CPython 3.11 through 3.15 on Linux, installs locked test dependencies, builds the wheel from the source archive and disables pytest's local source override for wheel tests.
- Local verification used macOS, CPython 3.13.14, uv 0.11.29, setuptools 84.2.1 and cached dependencies. In a fresh environment the packaged tests passed against the installed wheel and from the rebuilt source tree (14 each). `uv pip check`, the module check and the console run passed. Hosted Actions, other Python versions and clean network resolution were not exercised. Runner images and Python patch releases can change.

## Development roadmap

| Stage | Work | Acceptance criterion |
| --- | --- | --- |
| 1. Specify verification semantics | Define versioned contracts, validity preconditions, stable case keys, expected label direction and coverage accounting. Separate input, generation, execution and reporting failures. | Reject unknown relations and mismatched cases. An inverted detector fails an anchored test. A requested but inapplicable operator is visible. No loader failure is classified as a detector violation. |
| 2. Establish reference tests | Specify the schema, completion rules and metadata policy. Add malformed fixtures, property-based DAG generation, independent closure checks and edit-footprint tests. Test installed CLI exits in subprocesses. | Round trips preserve accepted evidence. Rejected inputs identify the faulty field. Every built-in preserves its declared structural invariants and leaves its seed unchanged. |
| 3. Make witnesses reproducible | Record per-side diagnostics, detector identity, operator parameters, run environment and stop reasons. Replay reductions. Compare greedy reduction to exhaustive valid subsets on small inputs. | The same manifest reproduces each deterministic witness and polarity. Completed greedy runs pass single-deletion checks. Report the size gap to the optimum separately from budget exhaustion. |
| 4. Bound cost and execution | Benchmark the graph families above. Compare targeted regeneration and streamed reporting to the reference. Add resource limits and a worker boundary for trusted code before batch use. | Publish raw measurements, input generators and environment. Verify case equivalence, controlled timeout and crash outcomes, and complete or explicitly failed report writes. Review isolation separately before accepting untrusted code. |
| 5. Evaluate external validity | Inspect authorized traces before defining an adapter. Preserve provenance and distinguish missing from negative evidence. Independently label trace pairs and detector defects. Freeze train and held-out splits by task or trace family. | Publish adapter loss cases and compare to ordinary regression and random mutation under equal detector-call budgets. Report applicability, structural and reviewed semantic validity, defect recall, false alarms, abstentions, reduction size and runtime with denominators and uncertainty by independent trace family. |

Keep automated repair optional until held-out evaluation shows that it improves detector behavior without changing the evaluation contracts.

## Reproducing the probes

Run the following from the repository root in an activated development environment. The assertions describe this snapshot, including undesirable behavior. Convert those assertions to the required behavior when adding regression tests.

```python
from dataclasses import replace
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
import sys

from examples.detector import brittle, robust
from mutagenx import (
    ErrorWording, Mutation, RenameIDs, ResolveSingleError, Trace, minimize, verify,
)

trace = Trace.load("examples/trace.json")
ops = [ErrorWording(), RenameIDs(), ResolveSingleError()]
inverse = verify(lambda t: not robust(t), trace, ops)
assert [r.outcome for r in inverse] == ["pass"] * 3
assert Trace.from_dict({"schema_version": True, "events": []}) == Trace(())

class Typo:
    name = "typo"

    def generate(self, t):
        yield Mutation(self.name, "result", "saem", t.replace_event("result", status="ok"), "test")

assert verify(robust, trace, [Typo()])[0].outcome == "pass"
failure = verify(brittle, trace, [ops[0]])[0]
sizes = [len(minimize(brittle, failure, ops[0], max_checks=i).original.events) for i in range(5)]
assert sizes == [4, 3, 3, 3, 2]

class DifferentEdit:
    name = ops[0].name

    def generate(self, t):
        for m in ops[0].generate(t):
            yield replace(m, operator="other", assumption="other", trace=t.replace_event(m.target, text=""))

assert minimize(brittle, failure, DifferentEdit()).mutation.operator == "other"
with TemporaryDirectory() as tmp:
    detector = Path(tmp) / "detector.py"
    detector.write_text('raise RuntimeError("import")', encoding="utf-8")
    proc = run([sys.executable, "-m", "mutagenx", "run", "examples/trace.json",
                "--detector", f"{detector}:detect"], capture_output=True)
    assert proc.returncode == 1 and not proc.stdout and b"RuntimeError: import" in proc.stderr
```

The graph probe enumerates all 1,024 subsets of the ten possible forward edges on five ordered message events. It checks round trips and renamed edges, then compares all 32 deletion sets per graph against an independent fixed-point computation. All 32,768 comparisons matched. The finite check excludes call/result constraints and larger inputs.

```python
from itertools import combinations
from mutagenx import Event, Trace, RenameIDs

ids = ("a", "mut_a", "mut__a", "d", "e")
pairs = list(combinations(ids, 2))
checks = 0
for mask in range(1 << len(pairs)):
    edges = {p for i, p in enumerate(pairs) if mask & (1 << i)}
    trace = Trace(tuple(Event(v, "message", depends_on=tuple(u for u in ids if (u,v) in edges)) for v in ids))
    assert Trace.from_dict(trace.to_dict()) == trace
    mutant, = RenameIDs().generate(trace)
    rename = dict(zip(ids, (e.id for e in mutant.trace.events), strict=True))
    assert set(ids).isdisjoint(rename.values())
    assert {(u, e.id) for e in mutant.trace.events for u in e.depends_on} == {(rename[u], rename[v]) for u,v in edges}
    for subset in range(1 << len(ids)):
        seed = {v for i, v in enumerate(ids) if subset & (1 << i)}
        removed = seed.copy()
        while (more := {v for u,v in edges if u in removed} - removed):
            removed.update(more)
        assert [e.id for e in trace.remove(seed).events] == [v for v in ids if v not in removed]
        checks += 1
print(checks, "removals verified")
```
