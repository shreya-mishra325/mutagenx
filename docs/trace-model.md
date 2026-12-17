# Trace model

A `Trace` holds a tuple of `Event` values in recorded order. Both are frozen, slotted dataclasses. A trace can represent a prefix, a complete recording or a reduced example. The model carries no completeness flag.

## Schema version 1

`Trace.load(path)` reads UTF-8 JSON and passes the decoded object to `Trace.from_dict`. Supply an integer `schema_version` of `1` and an `events` array. See the [example input](../examples/trace.json).

| Event field | Rule |
| --- | --- |
| `id` | Required string containing a non-whitespace character. Unique within the trace. Stored without normalization. |
| `kind` | Required. One of `message`, `tool_call`, `tool_result`, `final`. |
| `text` | String, default `""`. The engine treats this as data. |
| `depends_on` | Array of distinct predecessor IDs, empty by default. The Python constructor takes a tuple. |
| `call_id` | A result must name a preceding tool call and include its ID in `depends_on`. Otherwise absent or null. |
| `status` | Required for results, either `ok` or `error`. Otherwise absent or null. |

A call can have zero or one result. Additional dependencies on a result are allowed. Empty traces, unfinished calls and multiple or nonterminal `final` events are valid. Streaming results for a single call are unsupported.

`to_dict()` creates fresh dictionaries and lists with all defaults filled in. A round trip preserves a valid trace value. It can change the original JSON representation.

## Validation and deletion

Draw an edge from each prerequisite to its dependent. During construction, `Trace` indexes events by ID as it scans from left to right. Each dependency must already be indexed. A second set records calls that already have results. Strictly increasing event positions along edges rule out cycles without a separate graph traversal.

`remove(ids)` copies the requested IDs into a set. It scans in the same order, adding any event with a removed predecessor to the set and retaining all others. When an event is reached, every predecessor has already been classified. By induction, the removed events are exactly the requested vertices and their reachable descendants. Surviving events keep their relative order.

```python
from mutagenx import Trace

trace = Trace.load("examples/trace.json")
remaining = trace.remove({"call"})
assert [event.id for event in remaining.events] == ["context", "note"]
assert Trace.from_dict(trace.to_dict()) == trace
```

Unknown removal IDs have no effect. `replace_event(event_id, **changes)` raises `KeyError` for an unknown ID. It changes one event without rewriting references elsewhere. Both edits construct and validate a new trace and can share unchanged events.

Validation and either edit take expected O(n + m) time for edits within the trace. Validation uses O(n) auxiliary space. Removal also copies the input ID set. Encoding and decoding must process the serialized bytes.

## Limits of validation

A missing edge can leave a later message referring to a removed result. The validator cannot infer this dependency from text. Order alone also does not imply causality.

The decoder accepts `true` and `1.0` as versions because they compare equal to 1. It ignores extra root fields and keeps the last duplicate JSON key. Event constructor errors can raise `TypeError`, a non-object root can raise `AttributeError`, and invariant violations raise `ValueError`. Preserve original inputs separately when provenance matters.

See [trace.py](../src/mutagenx/trace.py) and the [independent graph check](../AUDIT.md#reproducing-the-probes).
