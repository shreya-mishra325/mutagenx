"""Exercise raw JSON separately from already-decoded dictionaries."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from hypothesis import given, strategies as st
import pytest

from mutagenx import Trace
from .strategies import bounded, tool_pairs, traces


@bounded
@given(tool_pairs(), st.sampled_from(["id", "kind", "text", "depends_on", "call_id", "status"]),
       st.one_of(st.none(), st.booleans(), st.integers(), st.floats(), st.just({})))
def test_wrong_field_types_on_valid_results(trace, field, invalid):
    data = trace.to_dict()
    index = len(trace.events) - 1
    data["events"][index][field] = invalid
    with pytest.raises(ValueError) as error:
        Trace.from_dict(data)
    assert str(error.value).startswith(f"events[{index}].{field}")


@bounded
@given(tool_pairs(), st.data())
def test_duplicate_field_in_valid_event(trace, data):
    events = trace.to_dict()["events"]
    index = data.draw(st.integers(0, len(events) - 1))
    key = data.draw(st.sampled_from(tuple(events[index])))
    objects = [json.dumps(event) for event in events]
    extra = json.dumps(key) + ":" + json.dumps(events[index][key])
    objects[index] = "{" + extra + "," + objects[index][1:]
    raw = '{"schema_version":1,"events":[' + ",".join(objects) + "]}"
    assert json.loads(raw) == trace.to_dict()
    with TemporaryDirectory() as directory:
        path = Path(directory) / "duplicate.json"
        path.write_text(raw)
        with pytest.raises(ValueError, match="duplicate"):
            Trace.load(path)


@bounded
@given(traces() | tool_pairs())
def test_round_trip_with_omitted_defaults(trace):
    raw = trace.to_dict()
    for event in raw["events"]:
        for field, default in (("depends_on", []), ("text", ""), ("status", None),
                               ("call_id", None)):
            if event[field] == default:
                del event[field]
    decoded = Trace.from_dict(raw)
    assert decoded == trace
    old_hash = hash(decoded)
    for event in raw["events"]:
        event.get("depends_on", []).clear()
    raw["events"].clear()
    assert hash(decoded) == old_hash == hash(trace)
    assert json.loads(json.dumps(decoded.to_dict())) == trace.to_dict()
