"""Immutable, deliberately small trace format for completed agent executions."""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

Kind = Literal["message", "tool_call", "tool_result", "final"]
Status = Literal["ok", "error"]


@dataclass(frozen=True, slots=True)
class Event:
    id: str
    kind: Kind
    text: str = ""
    depends_on: tuple[str, ...] = ()
    call_id: str | None = None
    status: Status | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("event ID must be a nonempty string")
        if self.kind not in ("message", "tool_call", "tool_result", "final"):
            raise ValueError(f"unknown event kind: {self.kind}")
        if not isinstance(self.text, str):
            raise ValueError("text must be a string")
        if not isinstance(self.depends_on, tuple) or not all(isinstance(x, str) for x in self.depends_on):
            raise ValueError("depends_on must be a tuple of IDs")
        if len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError("duplicate dependency")
        if self.kind == "tool_result":
            if not isinstance(self.call_id, str) or self.call_id not in self.depends_on:
                raise ValueError("tool result must explicitly depend on its call")
            if self.status not in ("ok", "error"):
                raise ValueError("tool result needs ok/error status")
        elif self.call_id is not None or self.status is not None:
            raise ValueError("only tool results have call_id/status")


@dataclass(frozen=True, slots=True)
class Trace:
    events: tuple[Event, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.events, tuple):
            raise ValueError("events must be a tuple")
        seen: dict[str, Event] = {}
        results: set[str] = set()
        for event in self.events:
            if not isinstance(event, Event):
                raise ValueError("expected Event")
            if event.id in seen:
                raise ValueError(f"duplicate event: {event.id}")
            for dep in event.depends_on:
                if dep not in seen:
                    raise ValueError(f"missing or forward dependency {dep!r} in {event.id}")
            if event.kind == "tool_result":
                assert event.call_id is not None
                if seen[event.call_id].kind != "tool_call":
                    raise ValueError("result references a non-call event")
                if event.call_id in results:
                    raise ValueError("multiple results for one call are unsupported")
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
        if data.get("schema_version") != 1 or not isinstance(data.get("events"), list):
            raise ValueError("expected trace schema version 1 and events list")
        events = []
        for raw in data["events"]:
            if not isinstance(raw, dict) or not isinstance(raw.get("depends_on", []), list):
                raise ValueError("expected event object with dependency list")
            events.append(Event(**{**raw, "depends_on": tuple(raw.get("depends_on", []))}))
        return cls(tuple(events))

    @classmethod
    def load(cls, path: str | Path) -> Trace:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
