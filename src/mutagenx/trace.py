"""Immutable schema-v1 traces and strict decoding of recorded events."""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, NoReturn

Kind = Literal["message", "tool_call", "tool_result", "final"]
Status = Literal["ok", "error"]

_TRACE_FIELDS = frozenset({"schema_version", "events"})
_EVENT_FIELDS = frozenset({"id", "kind", "text", "depends_on", "call_id", "status"})


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Check the decoded names before a repeated key can overwrite a value."""
    obj = {}
    for key, value in pairs:
        if key in obj:
            if key in _TRACE_FIELDS or key in _EVENT_FIELDS:
                raise ValueError(f"duplicate JSON key: {key}")
            raise ValueError("duplicate JSON key")
        obj[key] = value
    return obj


def _reject_constant(_token: str) -> NoReturn:
    raise ValueError("non-finite JSON constant")


def _check_object(data: object, fields: frozenset[str], location: str) -> None:
    if type(data) is not dict:
        raise ValueError(f"{location}: expected an object")
    if any(type(key) is not str or key not in fields for key in data):
        raise ValueError(f"{location}: unexpected field")


@dataclass(frozen=True, slots=True)
class Event:
    id: str
    kind: Kind
    text: str = ""
    depends_on: tuple[str, ...] = ()
    call_id: str | None = None
    status: Status | None = None

    def __post_init__(self) -> None:
        if type(self.id) is not str or not self.id.strip():
            raise ValueError("id: expected a nonblank string")
        if type(self.kind) is not str or self.kind not in (
            "message", "tool_call", "tool_result", "final"
        ):
            raise ValueError("kind: expected a supported event kind")
        if type(self.text) is not str:
            raise ValueError("text: expected a string")
        if type(self.depends_on) is not tuple:
            raise ValueError("depends_on: expected a tuple of IDs")
        for i, dep in enumerate(self.depends_on):
            if type(dep) is not str:
                raise ValueError(f"depends_on[{i}]: expected a string")
        if len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError("depends_on: duplicate dependency")
        if self.kind == "tool_result":
            if type(self.call_id) is not str or self.call_id not in self.depends_on:
                raise ValueError("call_id: expected a string listed in depends_on")
            if type(self.status) is not str or self.status not in ("ok", "error"):
                raise ValueError("status: expected ok or error")
        elif self.call_id is not None:
            raise ValueError("call_id: only tool results can reference a call")
        elif self.status is not None:
            raise ValueError("status: only tool results can have a status")


def _decode_event(raw: dict, index: int) -> Event:
    location = f"events[{index}]"
    _check_object(raw, _EVENT_FIELDS, location)
    for key in ("id", "kind"):
        if key not in raw:
            raise ValueError(f"{location}.{key}: missing required field")
    dependencies = raw.get("depends_on", [])
    if type(dependencies) is not list:
        raise ValueError(f"{location}.depends_on: expected an array")
    try:
        return Event(**{**raw, "depends_on": tuple(dependencies)})
    except ValueError as exc:
        raise ValueError(f"{location}.{exc}") from None


@dataclass(frozen=True, slots=True)
class Trace:
    events: tuple[Event, ...]

    def __post_init__(self) -> None:
        if type(self.events) is not tuple:
            raise ValueError("events: expected a tuple")
        seen: dict[str, Event] = {}
        results: set[str] = set()
        for i, event in enumerate(self.events):
            if type(event) is not Event:
                raise ValueError(f"events[{i}]: expected an Event")
            if event.id in seen:
                raise ValueError(f"events[{i}].id: duplicate event ID")
            for j, dep in enumerate(event.depends_on):
                if dep not in seen:
                    raise ValueError(f"events[{i}].depends_on[{j}]: missing or forward dependency")
            if event.kind == "tool_result":
                assert event.call_id is not None
                if seen[event.call_id].kind != "tool_call":
                    raise ValueError(f"events[{i}].call_id: expected an earlier tool call")
                if event.call_id in results:
                    raise ValueError(f"events[{i}].call_id: call already has a result")
                results.add(event.call_id)
            seen[event.id] = event
        # Recorded prefix and minimized traces may have unfinished calls.

    def replace_event(self, event_id: str, **changes: object) -> Trace:
        if not any(e.id == event_id for e in self.events):
            raise KeyError(event_id)
        return Trace(tuple(replace(e, **changes) if e.id == event_id else e for e in self.events))

    def remove(self, ids: set[str]) -> Trace:
        """Remove requested events and their transitive dependants."""
        removed = set(ids)
        kept = []
        for event in self.events:
            if event.id in removed or any(d in removed for d in event.depends_on):
                removed.add(event.id)
            else:
                kept.append(event)
        return Trace(tuple(kept))

    def to_dict(self) -> dict:
        return {"schema_version": 1, "events": [
            {"id": e.id, "kind": e.kind, "text": e.text,
             "depends_on": list(e.depends_on), "call_id": e.call_id, "status": e.status}
            for e in self.events]}

    @classmethod
    def from_dict(cls, data: dict) -> Trace:
        """Validate a decoded v1 object and copy its arrays into immutable tuples."""
        _check_object(data, _TRACE_FIELDS, "trace")
        version = data.get("schema_version")
        if type(version) is not int or version != 1:
            raise ValueError("schema_version: expected integer 1")
        events = data.get("events")
        if type(events) is not list:
            raise ValueError("events: expected an array")
        return cls(tuple(_decode_event(raw, i) for i, raw in enumerate(events)))

    @classmethod
    def load(cls, path: str | Path) -> Trace:
        """Decode UTF-8 JSON, rejecting duplicate keys at every object depth."""
        return cls.from_bytes(Path(path).read_bytes())

    @classmethod
    def from_bytes(cls, raw: bytes) -> Trace:
        """Decode a captured trace using the same strict rules as file loading."""
        source = raw.decode("utf-8")
        data = json.loads(source, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
        return cls.from_dict(data)
