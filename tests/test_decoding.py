"""Strict schema-v1 decoding and immutable constructor boundaries."""
from collections import UserString
import json
from pathlib import Path

import pytest

from mutagenx import Event, Trace

CALL = {"id": "c", "kind": "tool_call"}
RESULT = {"id": "r", "kind": "tool_result", "call_id": "c",
          "depends_on": ["c"], "status": "error"}
PAIR = ('{"schema_version":1,"events":[{"id":"c","kind":"tool_call"},'
        '{"id":"r","kind":"tool_result","depends_on":["c"],%s}]}')


@pytest.mark.parametrize("raw", [
    '{"schema_version":1,"schema_version":1,"events":[]}',
    '{"schema_version":1,"events":[{"id":"m","kind":"message"}],"events":[]}',
    '{"schema_version":1,"events":[{"id":"a","id":"b","kind":"message"}]}',
    PAIR % '"call_id":"c","status":"error","status":"ok"',
    PAIR % '"call_id":"c","status":"ok","status":"error"',
    PAIR % '"call_id":"c","status":"ok","status":"ok"',
    PAIR % r'"call_id":"c","status":"ok","st\u0061tus":"error"',
    PAIR % '"call_id":"missing","call_id":"c","status":"ok"',
    PAIR % '"call_id":"c","call_id":"missing","status":"ok"',
    '{"schema_version":1,"events":[],"extra":{"sensitive":0,"sensitive":1}}',
])
def test_duplicate_keys_detected_in_parser(tmp_path, raw):
    path = tmp_path / "trace.json"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate") as error:
        Trace.load(path)
    assert "sensitive" not in str(error.value)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_nonstandard_numbers_rejected_before_schema_validation(tmp_path, constant):
    path = tmp_path / "trace.json"
    path.write_text('{"schema_version":1,"events":[],"cost":' + constant + '}')
    with pytest.raises(ValueError, match="non-finite"):
        Trace.load(path)


@pytest.mark.parametrize("version", [True, False, 1.0, 1.5, "1", None, 0, 2, -1])
def test_exact_schema_version(tmp_path, version):
    data = {"schema_version": version, "events": []}
    path = tmp_path / "trace.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="schema_version"):
        Trace.from_dict(data)
    with pytest.raises(ValueError, match="schema_version"):
        Trace.load(path)


@pytest.mark.parametrize("data, location", [
    *[(root, "trace") for root in (None, True, 1, 1.0, "data", [])],
    ({"events": []}, "schema_version"),
    ({"schema_version": 1}, "events"),
    ({"schema_version": 1, "events": ()}, "events"),
    ({"schema_version": 1, "events": [], "sensitive": 1}, "trace"),
    ({"schema_version": 1, "events": [None]}, "events[0]"),
    ({"schema_version": 1, "events": [{}]}, "events[0].id"),
    ({"schema_version": 1, "events": [{"id": "a"}]}, "events[0].kind"),
    ({"schema_version": 1, "events": [CALL, dict(RESULT, sensitive=1)]}, "events[1]"),
    ({"schema_version": 1, "events": [CALL, CALL]}, "events[1].id"),
    ({"schema_version": 1, "events": [dict(CALL, depends_on=["sensitive"])]},
     "events[0].depends_on[0]"),
])
def test_structure_errors_locate_the_failure_without_values(data, location):
    with pytest.raises(ValueError) as error:
        Trace.from_dict(data)
    assert str(error.value).startswith(location)
    assert "sensitive" not in str(error.value)


@pytest.mark.parametrize("field, value", [
    ("id", False), ("id", "  "), ("kind", ["message"]), ("kind", "sensitive"),
    ("text", None), ("text", {}), ("depends_on", ("c",)), ("depends_on", None),
    ("depends_on", "c"), ("depends_on", {"c": 1}), ("depends_on", [1]),
    ("depends_on", ["c", "c"]), ("call_id", True), ("status", 1),
    ("status", "sensitive"), ("status", None), ("call_id", None),
])
def test_invalid_event_fields(field, value):
    event = {**RESULT, field: value}
    with pytest.raises(ValueError) as error:
        Trace.from_dict({"schema_version": 1, "events": [CALL, event]})
    assert str(error.value).startswith(f"events[1].{field}")
    assert "sensitive" not in str(error.value)


class StringSubclass(str):
    pass


class TupleSubclass(tuple):
    pass


@pytest.mark.parametrize("field, value", [
    ("kind", UserString("tool_result")), ("status", UserString("error")),
    ("id", StringSubclass("r")), ("kind", StringSubclass("tool_result")),
    ("text", StringSubclass("text")), ("depends_on", TupleSubclass(("c",))),
    ("depends_on", (StringSubclass("c"),)), ("call_id", StringSubclass("c")),
    ("status", StringSubclass("ok")),
])
def test_reject_noncanonical_retained_values(field, value):
    with pytest.raises(ValueError):
        Event(**{**RESULT, "depends_on": ("c",), field: value})


def test_reject_noncanonical_trace_members():
    class ExtendedEvent(Event):
        pass

    with pytest.raises(ValueError):
        Trace(TupleSubclass((Event(**CALL),)))
    with pytest.raises(ValueError):
        Trace((ExtendedEvent(**CALL),))


def test_mutable_kind_cannot_enter_a_trace():
    kind = UserString("message")
    with pytest.raises(ValueError, match=r"events\[0\]\.kind"):
        Trace.from_dict({"schema_version": 1, "events": [{"id": "a", "kind": kind}]})


def test_reject_noncanonical_decoding_inputs():
    class Version(int):
        pass

    class Object(dict):
        pass

    class Array(list):
        pass

    for data in [
        {"schema_version": Version(1), "events": []},
        Object(schema_version=1, events=[]),
        {"schema_version": 1, "events": Array()},
        {"schema_version": 1, "events": [Object(CALL)]},
        {"schema_version": 1, "events": [dict(CALL, depends_on=Array())]},
        {StringSubclass("schema_version"): 1, "events": []},
        {"schema_version": 1, "events": [{StringSubclass("id"): "x", "kind": "message"}]},
    ]:
        with pytest.raises(ValueError):
            Trace.from_dict(data)


def test_optional_fields_and_example(tmp_path):
    example = Path(__file__).resolve().parents[1] / "examples" / "trace.json"
    trace = Trace.load(example)
    assert trace.events[2].call_id == "call"
    assert trace.events[2].status == "error"
    path = tmp_path / "round-trip.json"
    path.write_text(json.dumps(trace.to_dict()))
    assert Trace.load(path) == trace
    raw = [dict(CALL, call_id=None, status=None), RESULT, {"id": "f", "kind": "final"}]
    decoded = Trace.from_dict({"schema_version": 1, "events": raw})
    assert decoded.events == (Event("c", "tool_call"),
                              Event("r", "tool_result", "", ("c",), "c", "error"),
                              Event("f", "final"))
    assert Trace.from_dict({"schema_version": 1, "events": []}) == Trace(())


@pytest.mark.parametrize("raw", [b"\xff", b"{", b"[]", b'{"events":[]}'])
def test_invalid_files_raise_value_error(tmp_path, raw):
    path = tmp_path / "invalid.json"
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        Trace.load(path)
