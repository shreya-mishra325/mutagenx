# NVIDIA AutoFA trajectory import

Phase 10A converts a restricted set of local rollouts into [schema-v1 traces](../trace-model.md). This is an independent, one-way Python integration. Phase 10B adds a [trusted detector bridge](#trusted-detector-bridge). Neither phase reproduces actions or establishes task failure. See [ADR 0024](../adr/0024-autofa-trajectories.md).

## Compatibility

| Component | Scope |
|---|---|
| MutagenX core | Python 3.11 or newer. No AutoFA import on core or adapter module import. |
| Conversion | Python 3.12 or newer, tested on 3.13 with NVIDIA AutoFA 0.1.0 at [1f5fe5ef9f8ba1348cfa687bf583cd006f4f446f](https://github.com/NVIDIA/AutoFA/tree/1f5fe5ef9f8ba1348cfa687bf583cd006f4f446f). |
| Supported input | Native, nonempty steps envelope with no schema label or with `schema_version` equal to `ATIF-v1.7`, subject to the profile below. |
| Outside this profile | Other dialects, bare step lists, message block conversions, execution resource bundles, native detector execution and export. |

Use a separate environment. From the MutagenX checkout, with Python 3.13 and Git available, run the following commands.

```sh
python3.13 -m venv .venv-autofa
. .venv-autofa/bin/activate
git clone https://github.com/NVIDIA/AutoFA.git ../AutoFA
git -C ../AutoFA checkout --detach 1f5fe5ef9f8ba1348cfa687bf583cd006f4f446f
python -m pip install . ../AutoFA
python examples/autofa_trajectory.py
```

The example uses an independently authored rollout. It validates four events, verifies a deliberately ID-sensitive detector under `rename-ids` and reports one violation with a two-event witness. To use a local native JSON envelope, run `python examples/autofa_trajectory.py --stdin < trajectory.json`. The example prints only summary counts, verdicts, operator and witness kinds.

Conversion checks installed distribution metadata for `autofa`, version 0.1.0 and NVIDIA's project homepage. An unavailable or incompatible installation raises `ImportError`. These checks cannot authenticate the installed code or distinguish commits sharing a version. Use the pinned checkout and a trusted import path.

## Python API

```python
from mutagenx.adapters.autofa import convert_item

converted = convert_item({"response_text": {"steps": [
    {"source": "agent", "tool_calls": [{"id": "x", "name": "search"}]},
    {"source": "tool", "call_id": "x", "status": "ok", "observation": "No matches"},
]}})
trace = converted.trace
assert trace.events[1].depends_on == (trace.events[0].id,)
```

Supply one populated response field from AutoFA's `response_text`, `generation`, `trace`, `messages` or `conversation`. The value must be a JSON object or its JSON text. The adapter snapshots the envelope and passes it through [AutoFA's parse and steps interfaces](https://github.com/NVIDIA/AutoFA/blob/1f5fe5ef9f8ba1348cfa687bf583cd006f4f446f/src/autofa/trace.py). It checks the returned steps against the source. A `ConversionError` carries a stable `code` and, when localized, one-based `step_index`. Conversion fails as a unit.

## Field mapping

| Recorded field | Projection |
|---|---|
| Step position, optional unique `step_id` | Preserve input order. Use one-based position N in event IDs and record the source role and hashed step ID separately. |
| `user`, `agent`, `assistant` with text `message` | Emit `sN.message` before any calls. An empty or absent agent message with calls adds no message. |
| Last agent or assistant message with `extra.stop_reason = end_turn` | Emit `final`. Earlier turns and unmarked last messages remain messages. A turn ending says nothing about task success. |
| `tool_calls[j]` | Emit `sN.callJ` in list order, with the function name from `name`, `function_name` or `function.name`. Match by explicit `call_id`, `tool_call_id` or `id`. |
| Separate `tool` step | Require a single text field, `message` or `observation`, and `call_id`, `tool_call_id` or `source_call_id`. Explicit `paired_event_idx` and zero-based `paired_call_idx` must agree with the call's step ID and offset. |
| Agent `observation.results` | After all calls, emit one result per entry in recorded order. Require `source_call_id` and text `content`. Preserve original text even if AutoFA decoded a JSON container. |
| Result J | Emit `sN.resultJ` with the matched call event ID as both `call_id` and the sole dependency. J starts at one for calls and results separately. No adjacency or message edges. |
| Result status | Require exact `status` of `ok` or `error`, or Boolean `is_error` or `tool_result_is_error` (true means error). Read separate tool fields and their `metadata`, or inline result fields, `extra`, `extra.tool_result_metadata` and its `raw_tool_result`. All signals must agree, including any raw `tool_use_id` reference. |

Identifiers are exact integers or nonblank strings. Integer 1 and string "1" are distinct. Aliases must agree. Calls can overlap and results can arrive in any order after their call. Duplicate calls, missing or ambiguous references, repeated results, forward references, and step-only links are rejected. Unanswered calls remain in the trace with an `open_calls` warning and `incomplete` completeness. Otherwise completeness is `unknown`. A matching step count or a final response cannot prove that the entire history was captured.

The profile rejects absent or empty steps, duplicate JSON keys in text, parser limitations, count discrepancies, unsupported roles, sidechains, unsupported fields in the envelope or step structures, multipart or streamed results and explicit truncation or unavailable evidence. It cannot discover unmarked omissions. Free text, embedded JSON stdout, rollout reward and missing flags never supply a status. In particular a textual observation containing “error” can have status `ok`.

## Provenance and privacy

`converted.to_dict()` contains the schema-v1 trace alongside adapter version 1, format, installed version, mapping, warnings, open calls, completeness, omitted categories and SHA-256 fingerprints. Use only `trace.to_dict()` as input to MutagenX trace decoding. The mapping applies to the original projection, before mutation or reduction.

`source_sha256` covers the selected envelope, including omitted fields, serialized by Python JSON with sorted keys, compact separators, ASCII escapes and finite numbers. Step and call identifiers use the same encoding. `raw_text_sha256` covers the UTF-8 input string when supplied. Neither identifies the entire rollout item or original file bytes. Hashes can reveal equality and low-entropy values may be guessable.

Arguments, reasoning, timing, metrics, reward, working directories and unrelated metadata are omitted. Messages, function names and results are copied verbatim and may contain secrets. Use authorized, appropriately redacted input and protect traces and reports. Parsing runs locally in-process without size limits. No model, service credentials or detector execution is needed for conversion.

## Reproducing the archive check

The pinned checkout includes the ShellBench Fable archive contributed in [AutoFA PR 23](https://github.com/NVIDIA/AutoFA/pull/23). Parsewave and OpenClaw Foundation license these trajectories, including revisions in that PR, under the [archive-specific Apache 2.0 grant](https://github.com/NVIDIA/AutoFA/blob/1f5fe5ef9f8ba1348cfa687bf583cd006f4f446f/eval_data/LICENSE-shellbench-traces.txt). No upstream data is included here.

```sh
python -m pip install '.[dev]'
AUTOFA_FABLE=../AutoFA/eval_data/shellbench-fable.tar.zst \
  python -m pytest -q tests/test_autofa.py tests/test_autofa_shellbench.py
```

The optional test verifies the pinned archive digest and streams regular trajectory entries without extracting files. It independently compares source text, event order, status and call positions. Of 180 trajectories, 103 converted to 1,709 events including 592 successful and 99 failed tool results. The other 77 lacked explicit status for at least one result. Each accepted trace reduced to a tool call and result for the example's artificial identifier defect. This checks parser interoperability and witness retention. It provides no estimate of real detector accuracy.

## Result content and missing evidence

AutoFA's structured decoder can retain original JSON text in `content_raw`. The adapter uses that text and checks a second recorded `raw_tool_result.content` if present. It accepts equal text, a single text block, and two verified ShellBench renderings. An explicit failure may append a blank line and `[error] tool reported failure`. For non-image, uninterrupted successful shell results, reconstruct the body from raw text, a blank line and nonempty labelled stdout and stderr streams in order. Ignore outer body whitespace and compare the trailing `[metadata]` JSON against all remaining output fields after excluding the streams, interruption and image flags. Preserve the displayed string unchanged. Other discrepancies and multipart results fail conversion. These rules describe the pinned archive, not a universal AutoFA renderer.

The 303 missing statuses comprise 189 results without raw records and 114 with file-operation metadata. Neither file contents nor patch fields establish a Boolean outcome. All 77 affected trajectories remain rejected. The 1,030 explicit successes and 164 explicit failures across the full archive matched the supported rendering rules.

## Trusted detector bridge

Use the same environment and checkout as above. This example accepts native steps with a separate tool response.

```python
from autofa import trace
from mutagenx import DirectionalResolveSingleError, verify
from mutagenx.adapters.autofa import convert_item
from mutagenx.adapters.autofa_bridge import DetectorBridge

def detect(item):
    return any(s.metadata.get("status") == "error" for s in trace.steps(item))

item = {"response_text": {"steps": [
    {"source": "agent", "tool_calls": [{"id": "a", "name": "read"}]},
    {"source": "tool", "call_id": "a", "status": "error", "observation": "missing"},
]}}
source = convert_item(item)
bridge = DetectorBridge(detect, source, item)
result, = verify(bridge, source.trace, [DirectionalResolveSingleError()])
assert (result.before, result.after, result.outcome) == (True, False, "pass")
report = result.to_dict(diagnostics=True, include_variant=True)
```

| Detector family | Compatibility |
|---|---|
| Trusted deterministic Python `detect(item)` | Direct execution for detectors reading supported steps, names, arguments, explicit IDs and result fields. Optional parameters must work with their defaults. |
| Python pattern matching | Only self-contained trusted functions. Native regex timeout and evidence capture are unavailable. |
| Native library, bundled helpers and sandbox policies | Unsupported. Never load library source into the bridge. |
| Model clients, rubric evaluation, artifact readers | Unsupported. No remote execution or model requests. |

The pinned [sandbox implementation](https://github.com/NVIDIA/AutoFA/blob/1f5fe5ef9f8ba1348cfa687bf583cd006f4f446f/src/autofa/core/sandbox.py) validates source and field policy, derives fields, wraps items and dispatches compatible signatures including optional clients. AutoFA can cache derived surfaces and keep existing values. A separate [Phase 10C experiment](../evaluation/autofa.md) exercised two reviewed upstream snippets through the native sandbox, including final-message abstention. The bridge accepts already trusted callables only. It does not implement any of those runtime services. Never use it for code requiring sandbox restrictions.

Supply only `response_text` with a supported envelope or JSON text. Top-level derived fields, prompts, labels and other aliases are rejected. Identity preserves the original representation. Each call gets an independent copy. For edits, the bridge starts from the immutable snapshot, retains arguments and unaffected fields, and reparses a fresh response. It compares ordered kinds, text, statuses and dependency positions. AutoFA's thread-local parser cache keys on response content. Detectors must ignore raw formatting, global metrics, timestamps, reasoning, embedded references in free text and opaque metadata. These remain historical values. Only the step count is recomputed.

| Operator | Source edit |
|---|---|
| RenameIDs | Rewrite explicit step and call identifiers and references using `mut_` plus JSON-encoded typed identity. A trace without any source identifiers is unsupported. Synthetic event IDs alone cannot exercise detector sensitivity. |
| ErrorWording | Replace the exact enumerated file error in displayed and recorded content. |
| ResolveSingleError | Replace the sole recorded error and all supported Boolean and status aliases. |
| DirectionalResolveSingleError | Same edit with independent recorded-error evidence checked by MutagenX. |

Opaque structured output cannot be edited. Unsupported projections raise `ProjectionError` before the wrapped callable runs. The engine records an unresolved exception with its type. Engine budgets charge bridge calls, including projection attempts. Detector exceptions keep their ordinary types. Only exact Booleans are decisive. Use `None` to abstain. No changes to worker protocols or CLI loading are required.

Use the same bridge for verification and minimization. Deletions select an ordered subset of original event IDs, remove associated source records and remap paired call offsets. Empty or nonrepresentable histories are rejected, including deletions that change an earlier message into a final response. A bare schema-v1 trace carries no source fingerprint. Value-identical traces from different origins cannot be distinguished after binding. Keep the conversion and original item together.

## Offline evaluation

From the MutagenX checkout after installing both projects and development dependencies, run the integration gate and evaluation separately.

```sh
python tests/run_autofa.py ../AutoFA
python examples/evaluate_autofa.py ../AutoFA/eval_data/shellbench-fable.tar.zst
```

The gate checks the revision, archive checksum and required tests and rejects skips. The harness measures independently authored detectors. Repetition means reuse of a tool name. Retry means a later same-name invocation following explicit failure in an earlier step. Neither implies recovery.

| Detector | RenameIDs | Relative resolution | Directional resolution |
|---|---:|---:|---:|
| Structured errors | 103 passes | 63 passes | 63 passes |
| Display wording | 103 passes | 44 passes, 19 violations | 44 passes, 19 violations |
| ID prefix | 103 violations | Outside predicate | Outside predicate |
| Repetition | 103 passes | Outside predicate | Outside predicate |
| Retry | 103 passes | Outside predicate | Outside predicate |

No archive result matched ErrorWording's exact source message. All 229 generated projections were supported. All 515 identity comparisons matched. Verification produced 767 decisive cases, zero unresolved and 1,534 calls. Across 141 violations, 2,267 original events reduced to 794 with greedy and 425 with ddmin, using 3,302 and 1,370 detector calls respectively. With 12 checks per witness, 140 greedy and 38 ddmin searches exhausted their budgets. These are aggregate sizes, without a minimality guarantee.

One local Python 3.13 run measured 1.56 seconds converting 180 inputs, 3.10 seconds binding and projecting 229 edits, 8.12 seconds verifying, 18.93 seconds reducing with greedy and 3.78 seconds with ddmin. Median peak Python allocation for one rename projection was 1,569 KiB across 103 inputs. Results depend on the machine and detector profile. No NVIDIA detector defect is inferred.
