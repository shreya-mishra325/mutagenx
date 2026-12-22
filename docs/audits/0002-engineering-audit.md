# MutagenX engineering audit 0002

**Decision recommendation - defer a general release.** A run can silently use different evidence, detector code or transformations from those the caller intended. A report can also replace its input. Address the release gates below before relying on results in unattended pipelines. The bounded graph and Boolean checks found no discrepancy in their tested domains.

## Scope and baseline

Audited [`4621e54598f632b7397e0aeb19bb711115e0fb72`](https://github.com/shreya-mishra325/mutagenx/commit/4621e54598f632b7397e0aeb19bb711115e0fb72), version `0.1.0a1`. GitHub reported tree `d1286065ffc7526c52fb81034ed10cc46bdba464`. The local second parent `c049bd0` has the identical tree. Tests and builds used clean archives of that tree, excluding the working copy's local design edit. Source locations below refer to that revision. Unqualified module paths are under [src/mutagenx](../../src/mutagenx/).

This review covers the engine, built-ins, Python extension points, CLI, test models, CI and distribution artifacts. The [first audit](../../AUDIT.md) remains a historical snapshot. Since then the engine has gained explicit relations, pair-bound evidence, coverage, execution records, distinct CLI failures and atomic replacement. The findings below account for those changes.

High severity means a plausible incorrect finding, silent loss of evidence or data loss. Medium means a material validation, interpretation, replay or operational risk. Low means a bounded usability or distribution issue. Release priority is a recommendation for the documented trusted, local workflow. Each finding identifies its evidence, proposed change and completion test.

## Prioritized roadmap

| Priority | Scope | Release criterion |
| --- | --- | --- |
| P0 · release gate | D1–D2, input integrity | Ambiguous versions and duplicate evidence fields fail before evaluation. |
| P0 · release gate | D3–D4, case and witness integrity | Invalid cases cannot receive a verdict. Regeneration cannot silently change the operation. Add the two discriminating tests in T1. |
| P0 · release gate | D5–D6, CLI integrity | A source edit is honored or explicitly rejected. An output path cannot destroy the trace or detector. |
| P1 · next hardening cycle | D7–D8, L1–L3, T2 | Define remaining input contracts, stable variants and replay metadata. Expose search accounting and strengthen independent checks. Bring variant identity forward before claiming general custom-operator replay. |
| P1 · before shared or batch use | L4–L6 | Enforce execution and storage limits appropriate to the deployment. Keep untrusted code outside the supported model until separately assessed. |
| P2 · post-release | E1, R1 | Improve distribution navigation and evaluate reduction quality against a declared reference corpus. |

## Verified defects and validation gaps

Python examples assume the following imports and fixtures, run from the repository root with the baseline installed.

```python
from dataclasses import replace
from pathlib import Path
from mutagenx import (
    Event, Trace, Mutation, ErrorWording, RenameIDs, verify,
    verify_with_coverage, minimize,
)

seed = Trace((Event("a", "message"), Event("b", "message")))
sample = Trace.load("examples/trace.json")
```

### D1 · Medium · Boolean and floating-point schema versions pass

**Location** - `trace.py:92–100`, [schema contract](../trace-model.md#schema-version-1).

The decoder compares by value with 1. Both JSON `true` and `1.0` compare equal to the required integer. Re-encoding erases the distinction. The probe rejected `false`, `"1"` and `null`.

```python
for version in (True, 1.0):
    t = Trace.from_dict({"schema_version": version, "events": []})
    assert type(t.to_dict()["schema_version"]) is int
```

**Recommendation** - Require exact integer type before checking the supported version.

**Acceptance** - Test both JSON loading and direct dictionaries. Accept integer 1. Reject Boolean, float, string, null, missing and unsupported versions. The CLI must exit 2 before loading a detector.

### D2 · High · Duplicate JSON fields silently replace recorded evidence

**Location** - `trace.py:92–104`, `evidence.py:31–39`, `mutations.py:71–80`.

In a temporary copy of the example, replace `"status": "error"` with `"status": "error", "status": "ok"` in the same result. Loading succeeded, the retained status was `ok` and resolution generated zero mutations. A repeated root `events` key ending in `[]` also erased the entire recording. The oracle then faithfully evaluates the surviving data. It cannot recover the discarded fields.

**Recommendation** - Reject repeated keys at every object depth during parsing, before dictionary construction. Reject nonstandard numeric constants at this boundary. A file containing `{"schema_version":1,"events":[],"cost":NaN}` was accepted. Ordinary broken syntax such as a lone opening brace raised `JSONDecodeError`.

**Acceptance** - Duplicate root, event and status fields fail in either order, including identical values. Reject non-finite constants. Valid examples still load. A dictionary API cannot detect keys lost by an upstream parser, which should be explicit in its contract.

### D3 · High · Invalid custom cases can receive decisive outcomes

**Location** - `mutations.py:21–36,129–146`, `engine.py:50–65,69–85,111–112,129–144`.

Only the relation is checked at mutation construction. A custom producer can emit another operator's name, an unrelated target, a no-op or an invalid trace. Coverage names the request while result rows name the emitted case. This probe deliberately violates the extension contract to test enforcement.

```python
class Broken:
    name = "requested"

    def generate(self, t):
        yield Mutation("error-wording", "ghost", "flip", t, "identity")
        yield Mutation("other", "a", "same", None, "invalid")

rows, coverage = verify_with_coverage(lambda _: False, seed, [Broken()])
assert [r.outcome for r in rows] == ["violation", "pass"]
assert coverage["operators"][0]["operator"] == "requested"
# rows[1].to_dict() raises AttributeError
```

The first case manufactures a violation without an edit. The second passes because the detector ignores its input. The reserved directional case has additional evidence checks. This probe does not bypass those checks.

**Recommendation** - Validate producer identity, trace type and required metadata before either call. Define target semantics and permitted identity edits per operator. The built-in rename target is a wildcard and custom targets need not be event IDs. Preserve caller-asserted expectations with their provenance.

**Acceptance** - Invalid cases cause an explicit generation error or a documented rejected case with zero detector calls and no decisive count. Valid custom cases still work. Request and case attribution are unambiguous, including duplicate requests.

### D4 · High · Ordinary reduction can switch operators

**Location** - `minimize.py:14–20,33–44`, [documented matching rule](../minimization.md#guarantees-and-bounds).

The entry check compares the operator name. Candidate name equality is enforced only when initial evidence is present. The following two-message example changes the operator and edit while preserving the target, relation and observed polarity.

```python
class Drift:
    name = "op"

    def generate(self, t):
        if t.events and t.events[0].id == "a":
            small = len(t.events) == 1
            yield Mutation("other" if small else "op", "a", "same",
                           t.replace_event("a", text="v2" if small else "v1"), "test")

def detects_text(t):
    return bool(t.events[0].text)

original, = verify(detects_text, seed, [Drift()])
reduced = minimize(detects_text, original, Drift())
assert reduced.mutation.operator == "other"
assert (reduced.before, reduced.after) == (False, True)
```

**Recommendation** - Enforce operator, target and relation equality on every regenerated candidate before evaluation. Apply the extension checks from D3 in both paths. Separate the same-name variant problem in L1.

**Acceptance** - A mismatched candidate cannot replace the witness or reach the detector. A later valid candidate remains eligible. Test ordinary and evidence-backed reductions, including the independent target and relation cases in T1.

### D5 · High · A changed detector source can execute stale bytecode

**Location** - `cli.py:37–50,139–143`. Verified with CPython 3.13.14, a writable cache and timestamp-based bytecode validation.

The loader delegates execution to the import machinery. A same-size source edit preserving the cached timestamp produced a false pass. Use a fresh temporary directory for this probe.

```python
import os
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as directory:
    module = Path(directory) / "local.py"
    cmd = [sys.executable, "-m", "mutagenx", "run", "examples/trace.json",
           "--detector", f"{module}:detect", "--directional-any-error"]
    for tag in ("error", "okay!"):
        module.write_text(f'def detect(t): return any(e.status=="{tag}" for e in t.events)\n')
        os.utime(module, (1700000000, 1700000000))
        print(subprocess.run(cmd, capture_output=True).returncode)
    os.utime(module, (1700000002, 1700000002))
    print(subprocess.run(cmd, capture_output=True).returncode)
```

Observed `0, 0, 1`. The second source returns false for both traces and should violate the directional contract. Changing only the timestamp exposed the violation. This result depends on cache policy and does not imply every import is stale.

**Recommendation** - Define source-file loading semantics. For the documented Python source entry point, read a single snapshot and execute code compiled from those bytes with appropriate module metadata, or guarantee equivalent content validation. Bind any recorded identity to the executed input. Imported dependencies require separate provenance.

**Acceptance** - The example yields `0, 1, 1` or explicitly rejects the changed source before evaluation. Exercise warm and cold caches, syntax errors, file encodings and unchanged import failure semantics.

### D6 · High · Atomic report replacement can destroy an input

**Location** - `cli.py:53–67,129–158`, `SECURITY.md:15–21`.

Copy the example trace to a disposable path `t.json`. Run `mutagenx run t.json --detector examples/detector.py:robust --report t.json`. The command exited 0, replaced the trace with a report and left `mutagenx check t.json` exiting 2. A detector path is also an eligible destination by inspection. The current security guidance warns users to choose distinct paths.

**Recommendation** - Check the destination against both inputs before import and publication. Specify how aliases and symlinks are treated. A preflight path check is an accidental-overwrite safeguard in a trusted directory, not a defense against concurrent attackers.

**Acceptance** - Identical paths and supported aliases fail before destructive work, with unchanged bytes and no success summary. Test relative and absolute names, hard links and symlink policy. Preserve ordinary replacement of an independent old report.

### D7 · Medium · Decoder errors and unknown fields have inconsistent semantics

**Location** - `trace.py:85–104`, `cli.py:130–134`.

`Trace.from_dict([])` raised `AttributeError`. A missing version raised `ValueError`. An empty event dictionary or an unknown event key raised `TypeError`. A root `meta` key vanished on serialization. The CLI correctly returned a generic input error for malformed inputs, but Python callers cannot consistently distinguish validation failures from programming errors.

**Recommendation** - Specify a closed schema or an explicit metadata extension point. Check container and field types before constructor dispatch. Expose stable, field-indexed validation errors without echoing sensitive values.

**Acceptance** - Exercise each root type, missing and extra fields, invalid UTF-8 and malformed dependencies. Each invalid domain input yields a documented exception family and location. Accepted metadata either round-trips or has an explicit loss policy.

### D8 · Medium · Equality-based enum checks admit mutable Python values

**Location** - `trace.py:13–39,43–66,85–89`.

```python
from collections import UserString
kind = UserString("message")
t = Trace((Event("a", kind),))
kind.data = "tool_result"
assert t.events[0].kind == "tool_result" and t.events[0].call_id is None
```

The non-string wrapper compares equal to an allowed literal. The frozen event changes meaning through its retained reference and JSON serialization raises `TypeError`. Status uses the same membership pattern. Standard JSON decoding does not create these wrappers. The probe supplies an out-of-contract Python argument.

**Recommendation** - Require supported scalar types before literal membership or normalize explicitly supported wrappers to immutable primitives. Review string subclasses and tuple inputs under the same policy.

**Acceptance** - Mutable lookalikes for kind and status are rejected or copied. Mutating caller-owned objects cannot change accepted values. Supported values remain serializable, hashable and equal after a round trip.

## Architectural limitations

### L1 · High · Name, target and relation do not identify an edit

**Location** - `mutations.py:22–31,55–68`, `minimize.py:14–44`, `engine.py:39–60`.

Repeat D4 with `self.name` on both branches. The smaller trace still replaces `v1` with `v2`. Even a legitimate rename can recompute a different prefix when an ID beginning with `mut_` disappears. Some changes are parameter drift, others are necessary to apply the same rule to a new seed. Comparing the entire mutant with the old trace cannot resolve that distinction.

The reducer trusts the supplied result's outcome and observations. For example, use `replace(passing_result, outcome="violation")` on a constant-false wording pass. With no acceptable candidate, minimization returned the inconsistent input. This requires a caller-constructed result outside the normal engine path.

**Recommendation** - Specify a stable variant key covering operator revision, target semantics, predicate and fixed parameters. Declare which parameters may be recomputed. Validate initial verdict and relation consistency without silently executing the detector again. Offer explicit replay when the caller needs to check detector identity.

**Acceptance** - Different edits on the same target cannot substitute for one another. A permitted dynamic prefix remains valid. Inconsistent supplied outcomes are rejected. Both the initial and reduced cases carry the same declared variant and predicate.

### L2 · Medium · Report determinism does not establish replay identity

**Location** - `engine.py:39–66`, `cli.py:70–104`, `trace.py:85–104`, `evidence.py:9–28`.

Two runs of the brittle example with minimization produced byte-identical reports matching [the fixture](../../examples/brittle-report.json). Adding coverage and diagnostics also gave repeatable bytes across runs. Yet default operators and `--directional-any-error` on an empty trace produced the same default report and exit 2. Neither report records the requested operators or the seed. Nonempty reports include trace values but omit the executed detector revision, environment, configuration and search stop reason. Normalized trace values cannot reconstruct original bytes or dropped metadata.

**Recommendation** - Design an opt-in, versioned run manifest. Separate raw input identity from normalized trace identity. Include the detector artifact actually loaded, callable, package and interpreter versions, ordered operator requests with variants, flags, budget, termination state and references to both witnesses. Keep sensitive paths and environment values out by default.

**Acceptance** - The two empty runs are distinguishable. A deterministic saved case replays with the same ordered observations. A changed detector or input is flagged. Existing JSON remains readable. A manifest alone cannot capture hidden external state.

### L3 · Medium · A candidate budget does not bound detector work

**Location** - `minimize.py:19–47`, `cli.py:89–95`, [budget contract](../minimization.md#guarantees-and-bounds).

On the example, budgets 0, 1, 2, 3 and 4 produced original sizes 4, 3, 3, 3 and 2. Additional detector calls were 0, 2, 2, 2 and 4. Removing a required call or result consumed a check even when no mutation applied.

In a second probe, an operator yielded eight `same` variants with target `a`, setting its text to each digit from 0 through 7. The detector returned true exactly for `"7"`. Starting with the eighth violation on `seed`, deletion of `b` regenerated all eight variants. With `max_checks=1`, **16 detector calls** occurred during reduction. A nonterminating generator could keep that single check open. Also, `True` and `0.5` each permitted one attempt on the example, while NaN permitted none. Those inputs violate the integer annotation but are unchecked.

**Recommendation** - Validate nonnegative exact integer budgets. Expose attempts, yielded variants, calls, accepted steps and stop reason. Define separate call and generator limits before promising bounded evaluation.

**Acceptance** - Reproduce the above counts, distinguish exhaustion from a completed scan, reject invalid budgets and test multi-yield generators. Any future call cap must be checked before issuing each call.

### L4 · Medium · Report materialization and repeated work limit scale

**Location** - `engine.py:84–112,122–155`, `mutations.py:43–68,101–108,129–146`, `cli.py:53–68,79–98`, `minimize.py:29–44`.

For k independent call/error pairs, use IDs `c0`, `r0`, etc., the exact matching wording and one call dependency per result. Run wording and rename with a constant-false detector and coverage. Count original calls by object identity. Measure the UTF-8 length of the indented report with a final newline.

| k | Total detector calls | Original calls | Report bytes |
| ---: | ---: | ---: | ---: |
| 1 | 4 | 2 | 3,464 |
| 4 | 10 | 5 | 20,744 |
| 16 | 34 | 17 | 249,811 |
| 64 | 130 | 65 | 3,736,003 |

The engine recomputes the seed verdict for every pair. The CLI builds full dictionaries even when only a summary is requested. Wording reduction can construct many off-target mutants per deletion. Evidence validation deliberately reconstructs the canonical edit. Caching a detector by default would change call order and results for stateful functions.

**Recommendation** - Measure peak memory and calls separately. First avoid building unrequested row dictionaries and evaluate targeted regeneration against the full generator. Preserve minimization behavior. Consider reuse only under an explicit pure-detector contract with a defined cache key.

**Acceptance** - Keep default detector order and counts, verdicts, case ordering, coverage and legacy bytes identical. Demonstrate reduced allocation or generation counts on the same fixtures. Validate external evidence even if internal work is optimized.

### L5 · High for untrusted use · Module execution and resource consumption are unrestricted

**Location** - `cli.py:37–50,139–158`, `engine.py:26–35,111–112`, `trace.py:103–104`, `SECURITY.md:7–13`.

A module starting with `print("marker")` wrote ahead of JSON. A module containing `raise SystemExit(1)` exited 1 without a verification summary. An ordinary import-time `RuntimeError` instead exited 3 with a fixed message. The distinction is intentional. Imported code can act before evidence validation. Custom generators and detector calls also run in process. Trace loading reads the entire file, with no application-level byte, count or time limit. No exhaustion attack was run.

**Recommendation** - Keep trusted-code and bounded-input requirements explicit. Before batch use, define input, generated-case, output and time limits. Separate machine results from module output. A worker can contain accidental failures. Executing untrusted code would additionally require a separately reviewed security boundary.

**Acceptance** - Before advertising batch support, exercise noisy imports, process exits, oversized inputs, a stalled generator and a stalled detector in a controlled harness. None may be counted as a completed violation solely from its exit code.

### L6 · Medium · Reports and diagnostics can expose sensitive data

**Location** - `engine.py:26–35,50–66`, `cli.py:53–68,96–98,151–158`, `SECURITY.md:13–21`.

An exception with class name `case_123` and message `private` produced a generic default reason. Diagnostics exposed the class name and omitted the message. Full reports include event text and `--diagnostics` without a file prints it. A failure can leave an older destination intact. A symlink destination is replaced at the link itself. Atomic visibility on supporting filesystems does not guarantee crash durability, writer coordination or preservation of old permissions.

**Recommendation** - Use distinct private paths per run, check completion before consuming reports and keep synthetic traces in CI. Define a minimal export policy before sharing real traces, including whether type names, text and identifiers are retained.

**Acceptance** - Synthetic sentinel values in text, class names and exception messages appear only in explicitly permitted fields. Failed runs cannot be confused with an earlier success by the consuming workflow. Retain existing preservation, cleanup and symlink tests.

## Complexity and performance model

Let n be events, m dependency references, r removal roots, k matching wording results, q operator requests, g generated cases, D the cost of one terminating detector call, S the largest serialized trace and B a nonnegative integer candidate budget. Bounds assume ordinary constant-time hashing, bounded identifiers and scalar comparisons unless stated. Auxiliary space excludes caller-owned inputs and detector internals.

| Operation and location | Time | Space and interpretation |
| --- | --- | --- |
| Validation and deletion, `trace.py:46–83` | O(n + m) validation, O(n + m + r) deletion | O(n + r) auxiliary including root set and survivor references. Earlier-only edges make one forward pass sufficient. |
| Replacement and decoding, `trace.py:69–72,85–104` | O(n + m) replacement. Parsing also processes all input bytes. | Replacement shares unchanged events. Decoding holds text, decoded containers and reconstructed values during conversion. |
| Wording, `mutations.py:39–48` | O(n + k(n + m)) | O(n) temporary references per yield. Retaining all k mutants costs O(kn) tuple slots. |
| Rename, `mutations.py:51–68` | O(n + m) for bounded IDs. Repeated prefix scans can add O(n p²) character work for final prefix length p. | O(n + m) structures plus new identifier strings. |
| Resolution and evidence, `mutations.py:71–108,129–146` | O(n + m) per built-in check, including a constant number of scans and canonical regeneration | O(n) additional event references and validation indexes, with trace references retained by evidence. |
| Verification and coverage, `engine.py:69–155` | Generation plus at most 2g calls before reduction. O(q + g) counting plus evidence work and up to O(n + m) for each empty built-in diagnosis. | O(q + g) records plus retained mutants. Report dictionaries add O(g(n + m)) containers and references. Full JSON can require O(gS) bytes. |
| Greedy search, `minimize.py:21–47` | At most C = min(B, n(n + 1)/2) candidate deletions. Wording costs O(C((k + 1)(n + m) + D)) per violation. Other bounded-ID built-ins cost O(C(n + m + D)). | Current and candidate traces plus generator state, O(n + m) extra for built-ins. At most two calls per candidate **only** for the current built-ins with at most one matching case. Custom work depends on iterator length and matching variants. |

The triangular bound follows because each accepted deletion decreases the remaining length by at least one and restarts the scan. The CLI applies reduction separately per violation. Coverage counts the initial generated cases and excludes reduction. The size measurements above are observations on synthetic data, not latency or peak-memory benchmarks.

## Testing quality

### T1 · High · Two witness-selection regressions survive the suite

**Location** - `minimize.py:33–44`, `tests/properties/strategies.py:61–71`, `tests/properties/test_minimization.py:29–54,81–119`.

I substituted one function body at a time in a disposable Python process, leaving files unchanged. The four previously described injections were rerun against their focused tests. Two additional changes were run against all 225 tests with seed `314159`. Process-local mutations affect calls in the pytest interpreter, not fresh CLI subprocesses.

| Injected change | Observed result |
| --- | --- |
| Check only deletion roots when processing dependents | Exhaustive graph test failed on a dangling dependency. |
| Reverse the Boolean pair in the relation lookup | Coverage and relation test failed on directional polarity. |
| Count unique operator names instead of requests | Coverage test failed on repeated names. |
| Accept a violation with the opposite ordered pair | Fixed greedy-gap test failed. |
| Compare only relation at candidate selection | All 225 passed. A separate probe switched the target from `r2` to `r1`. |
| Compare only target at candidate selection | All 225 passed. A separate probe switched `same` to `always_positive`. |

The last two changes are deliberately induced failures. The unmodified reducer preserved both fields on the same probes. The property asserts target and relation but supplies a single matching sink and operators with fixed relations. Such a fixture can pass without the selection guard.

**Recommendation and acceptance** - Add both controls below as permanent regressions. Each must pass on the baseline and fail when its corresponding comparison alone is removed.

- Construct two independent call/error pairs `c1,r1,c2,r2` matching the wording edit. Detect presence of `FileNotFoundException`. Minimize the second violation. Its target must remain `r2` even after deleting an event that would leave only `r1`.
- Use D4 with constant operator name, fixed edit `"X"`, relation `same` on two messages and `always_positive` on one. Both edits produce `(False, True)`. The smaller candidate must be rejected because the relation changed.

### T2 · Medium · Model independence varies by layer

**Location** - `tests/properties/strategies.py:7–91`, `reference.py:11–81`, `test_graph.py:14–67`, `test_operators.py:16–92`, `test_verification.py:18–75`, `test_minimization.py:29–119` under [tests/properties](../../tests/properties/).

The reachability oracle traverses outgoing edges independently. The rename oracle derives a prefix from the longest underscore run. The Boolean model indexes four columns for each relation. These are useful independent checks. Other comparisons share production event construction and equality. Valid generators cannot show which intended values the constructor rejects. Malformed tests start with dictionaries and cannot represent duplicate keys. The reference greedy traversal mirrors reverse order and restart policy, while the subset optimum is independent of that ordering. Scripted coverage uses one repeated name, Boolean returns and abstentions. Fixed regressions separately cover exceptions and rejected evidence.

**Recommendation** - Add raw JSON cases, independent field comparisons and mixed request streams with empty, invalid, exceptional and rejected cases. Expand the reduction inputs as in T1. Retain separate tests for policy conformance and optimum size.

**Acceptance** - A decoder accepting duplicate status fields, a serializer dropping a field, and coverage merging different request identities each trigger a targeted failure. Record the seed and minimized counterexample. Finite checks should retain their stated bounds.

## Research question and optional enhancement

### R1 · Medium · How much does deletion order cost?

**Location** - `minimize.py:24–47`, `tests/properties/test_minimization.py:109–127`.

A completed scan establishes a local property for a deterministic finite operator and detector. It does not optimize over all dependency-closed subsets. The fixed suite case returns four events where two suffice. The following independent construction returns seven where two suffice.

```python
context = tuple(Event(str(i), "message") for i in range(5))
pair = (Event("call", "tool_call"),
        Event("result", "tool_result", "Error: file not found", ("call",), "call", "error"))

def size_sensitive(t):
    wording = any(e.text == "Error: file not found" for e in t.events)
    return wording != (3 <= len(t.events) <= 6)

for events in (context + pair, pair):
    failure, = verify(size_sensitive, Trace(events), [ErrorWording()])
    assert (failure.before, failure.after) == (True, False)
    assert len(minimize(size_sensitive, failure, ErrorWording()).original.events) == len(events)
```

Every one-message deletion reverses the polarity. Removing the call or result destroys the target. Removing all five messages preserves the witness. Two events are necessary because the target requires its call.

**Recommendation** - Compare alternative deletion orders against exhaustive dependency-closed subsets on small inputs before adopting a more complex reducer.

**Acceptance** - Keep target, variant, evidence and polarity fixed. Report completed-search gaps separately from budget exhaustion, with candidate and detector counts per input. Include zero-gap controls. Do not infer deployment frequencies from generated samples.

### E1 · Low · Published metadata has few navigation paths

**Location** - `pyproject.toml:5–23`, `MANIFEST.in:1–3`, `README.md:360–368,423–441`.

The built wheel metadata has no `Project-URL`. In the extracted source archive, 11 distinct local README targets were absent. These included the architecture, testing, security, contribution and conduct guides. Reproduce by stripping fragments from local Markdown links in the archived README and checking the resulting paths relative to it. The code, examples, tests, lockfile and license were present. This is an artifact navigation issue, not a failed installation.

**Recommendation** - Before publishing, add source and issue URLs, and either package the linked guides or use stable versioned links in the distribution description.

**Acceptance** - Check local link targets against the extracted archive and inspect the built metadata for working project links. Retain the existing license and installed-wheel checks.

## Results supporting the assessment

### What passed and what those results mean

- **Graph and trace model** - `trace.py:22–89`. Exact ID uniqueness, prior dependencies and explicit call references give an ordered DAG for ordinary schema values. A call can remain unfinished. Empty traces and multiple or nonterminal final events are allowed. The property suite checks 1,100 ordered message graphs through five vertices and 33,867 root sets. An additional six-vertex probe encoded each vertex's reachable set in a bit row, initialized the diagonal and edges, and propagated reachability through each intermediate vertex. All 196,608 singleton removals on all 32,768 forward-edge graphs matched the survivors. Neither check can reveal missing real-world dependencies.
- **Built-in contracts** - `mutations.py:39–108`. Wording edits a single exact error phrase at a time. Rename maps each ID, call and dependency consistently. Relative resolution requires exactly one error sink and changes text and status. Directional resolution uses the same edit with an anchored expectation. Generated event-tuple comparisons passed. A synthetic success does not establish recovery.
- **Relations and evidence** - `contracts.py:24–41`, `mutations.py:129–146`, `evidence.py:31–39`. All 24 Boolean entries matched an independent column check. Integers are invalid verdicts. Four probes using missing evidence, integer label 0, a foreign original or a different predicate each returned rejected and unresolved with zero detector calls. Recalculation uses recorded statuses independently of the detector. It shares the production edit generator, so independent edit tests remain important. A caller-asserted expectation carries no such validation.
- **Execution and coverage** - `engine.py:26–35,69–155`. Original exception prevented the second call. Original abstention and integer return allowed it. A mutant exception preserved the successful original verdict in its execution record. With requests rename, wording, wording and a detector abstaining only on renamed IDs, there were six calls, two passes and one unresolved result. Pass rate was 1 and decisive rate was 2/3. Pass rate alone omits inconclusive cases. The suite checked empty denominators and repeated requests.
- **Determinism assumption** - `engine.py:84–107`, `docs/adr/0005-deterministic-core.md`. A detector returning successive values of `cycle([True, False])` while ignoring its input violated rename on `seed`. This follows the specified relation. A violation alone cannot distinguish trace sensitivity from detector state. Keep fixtures deterministic and compare repeated identical inputs before attributing causality. A controlled replay should reproduce the same pair or explicitly flag instability.
- **CLI** - `cli.py:20–28,129–159`. Subprocess regressions and probes distinguish validation and inconclusive runs (2), violations (1), ordinary loading errors (3), report failures (4) and internal failures (5). An exception during a call yielded 2. A successful directional smoke test yielded 0. The distinction assumes working standard streams and trusted code that does not terminate the process itself.

### Reproduction record

Local macOS arm64, uv 0.11.29, pytest 9.2.0, Hypothesis 6.177.1, setuptools 84.2.1 build constraint. Timings are single pytest reports, excluding installation. These are local results. The [workflow](../../.github/workflows/ci.yml) also targets Python 3.11 and 3.14, which were not exercised here.

| Check | Observed result |
| --- | --- |
| Full suite from clean baseline, Python 3.13.14 | 225 passed in 1.50 s |
| Property suite, seeds 314159, 271828, 462154, 8128 | 10 passed each in 0.35, 0.34, 0.35, 0.35 s respectively |
| Extracted tests against installed wheel, Python 3.12.15 | 225 passed in 1.77 s |
| Same, Python 3.13.14 | 225 passed in 1.53 s |
| Same, Python 3.15.2 | 225 passed in 1.79 s |

Each property run recorded 80 successful examples for each of eight generated properties, plus explicit and exhaustive checks. The four runs represent 2,560 generated executions, not necessarily distinct inputs. The generated domains include up to 12 graph vertices, one to three overlapping calls, up to six scripted requests with four cases each, and up to seven events in the subset comparisons. Completed reduction gaps included five for seeds 462154 and 8128. Rejections during data generation did not count as successful examples.

From a clean copy of the baseline, the following commands reproduce the primary checks. Run the build in a disposable checkout. Use a fresh environment for each interpreter and extract the source distribution outside the checkout.

```bash
uv lock --check
uv sync --locked --extra dev --no-install-project
.venv/bin/python -m pytest -q
for seed in 314159 271828 462154 8128; do
    .venv/bin/python -m pytest -q tests/properties --hypothesis-seed="$seed" --hypothesis-show-statistics
done
tmp=$(mktemp -d)
echo 'setuptools==84.2.1' > "$tmp/constraints.txt"
uv build --python .venv/bin/python --build-constraints "$tmp/constraints.txt"
uv pip install --no-deps dist/*.whl
uv pip check
tar -xzf dist/*.tar.gz -C "$tmp" --strip-components=1
source .venv/bin/activate
(cd "$tmp" && python -m pytest -q -o pythonpath=)
```

**Distribution and licensing checks** - `pyproject.toml:1–27`, `uv.lock:117–132`, `LICENSE`, `MANIFEST.in`. Lock consistency, both builds and dependency checks passed. The archived test sources matched the baseline. The wheel contained the nine package modules and distribution metadata. Its Python requirement was `>=3.11`. The only dependency declarations were pytest and Hypothesis conditional on the development extra. A separate empty Python 3.13 environment installed just MutagenX, imported it without either testing package and ran validation and directional verification. The wheel declared `Apache-2.0` and included license text byte-identical to the source archive and repository. This check concerns artifact contents and declarations. It does not establish third-party rights, legal compliance or absence of dependency vulnerabilities.

No production files or tests were edited for the audit. The fault probes substituted function code objects in isolated interpreter processes. The [testing guide](../testing.md), [decision records](../adr/README.md) and [security policy](../../SECURITY.md) describe the intended boundaries.
