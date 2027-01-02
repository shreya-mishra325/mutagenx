"""Source-bound projection for trusted offline AutoFA step detectors."""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from typing import Callable

from ..trace import Event, Trace
from .autofa import Conversion, ConversionError, _check_json, convert_item


class ProjectionError(ValueError):
    """The requested trace has no supported projection onto this source."""


def _reference(value: int | str) -> str:
    return "mut_" + json.dumps(value, ensure_ascii=True)


def _rename(record: dict, *keys: str) -> None:
    for key in keys:
        if key in record:
            record[key] = _reference(record[key])


def _update_result(record: dict, event: Event, inline: bool, rename: bool, edit: bool) -> None:
    extra = record.get("extra" if inline else "metadata", {})
    details = extra.get("tool_result_metadata", {})
    original = details.get("raw_tool_result", {})
    if rename:
        _rename(record, "call_id", "source_call_id", "tool_call_id", "paired_event_idx")
        _rename(original, "tool_use_id")
    if not edit:
        return
    if "tool_use_result" in details:
        raise ProjectionError("opaque_tool_output")
    key = "content" if inline else "message" if "message" in record else "observation"
    record[key] = event.text
    if "content" in original:
        if isinstance(original["content"], list):
            original["content"][0]["text"] = event.text
        else:
            original["content"] = event.text
    for obj in (record, extra, details, original):
        if "status" in obj:
            obj["status"] = event.status
        for flag in ("is_error", "tool_result_is_error"):
            if flag in obj:
                obj[flag] = event.status == "error"


def _selection(source: Trace, trace: Trace) -> tuple[dict[str, Event], bool, str | None]:
    if not trace.events:
        raise ProjectionError("empty_projection")
    rename = trace.events[0].id.startswith("mut_")
    selected = {}
    edit = None
    originals = {e.id: e for e in source.events}
    for event in trace.events:
        key = event.id.removeprefix("mut_") if rename else event.id
        old = originals.get(key)
        if old is None:
            raise ProjectionError("unknown_event")
        if rename:
            old = replace(old, id="mut_" + old.id,
                          depends_on=tuple("mut_" + d for d in old.depends_on),
                          call_id="mut_" + old.call_id if old.call_id else None)
        if old != event:
            if (rename or edit or old.kind != "tool_result" or old.status != "error"
                    or replace(old, text=event.text, status=event.status) != event):
                raise ProjectionError("unsupported_edit")
            wording = (old.text == "Error: file not found" and event.status == "error"
                       and event.text == "FileNotFoundException")
            resolution = (event.status == "ok" and event.text == "File contents retrieved"
                          and sum(e.status == "error" for e in trace.events) == 0)
            if not (wording or resolution):
                raise ProjectionError("unsupported_edit")
            edit = key
        selected[key] = event
    if list(selected) != [key for key in originals if key in selected]:
        raise ProjectionError("event_order")
    return selected, rename, edit


def _rewrite(rows: list, selected: dict[str, Event], rename: bool, edit: str | None) -> list:
    kept = []
    offsets = {}
    changed = False
    for i, row in enumerate(rows, 1):
        prefix = f"s{i}."
        message = prefix + "message" in selected
        tool = row["source"] == "tool"
        if rename and "step_id" in row:
            _rename(row, "step_id")
            changed = True
        calls = []
        for j, call in enumerate(row.get("tool_calls", []), 1):
            key = prefix + f"call{j}"
            if key in selected:
                if rename:
                    _rename(call, "call_id", "id", "tool_call_id")
                    changed = True
                offsets[selected[key].id] = len(calls)
                calls.append(call)
        if "tool_calls" in row:
            row["tool_calls"] = calls
        results = []
        records = [row] if tool else row.get("observation", {}).get("results", [])
        for j, record in enumerate(records, 1):
            key = prefix + f"result{j}"
            if key in selected:
                event = selected[key]
                _update_result(record, event, not tool, rename, key == edit)
                if "paired_call_idx" in record:
                    record["paired_call_idx"] = offsets[event.call_id]
                results.append(record)
        if not (message or calls or results):
            continue
        if not tool:
            if not message and row.get("message"):
                row.pop("message")
            if "observation" in row:
                if results:
                    row["observation"]["results"] = results
                else:
                    row.pop("observation")
            if not calls and row.get("extra", {}).get("stop_reason") == "tool_use":
                row["extra"].pop("stop_reason")
        kept.append(row)
    if rename and not changed:
        raise ProjectionError("no_source_identifiers")
    return kept


def _shape(trace: Trace) -> list:
    positions = {e.id: i for i, e in enumerate(trace.events)}
    return [(e.kind, e.text, e.status, positions.get(e.call_id)) for e in trace.events]


@dataclass(frozen=True, slots=True)
class DetectorBridge:
    """Bind a trusted item-only callable to a checked, immutable response snapshot."""

    detect: Callable[[dict], bool | None] = field(repr=False)
    converted: Conversion = field(repr=False)
    _snapshot: str = field(init=False, repr=False)
    _encoded: bool = field(init=False, repr=False)

    def __init__(self, detect: Callable[[dict], bool | None], converted: Conversion, item: dict):
        if not callable(detect) or set(item) != {"response_text"}:
            raise ProjectionError("unsupported_detector_or_fields")
        blob = item["response_text"]
        encoded = type(blob) is str
        if not encoded:
            _check_json(blob)
        snapshot = blob if encoded else json.dumps(blob)
        bound = {"response_text": snapshot if encoded else json.loads(snapshot)}
        if convert_item(bound) != converted:
            raise ProjectionError("source_mismatch")
        object.__setattr__(self, "detect", detect)
        object.__setattr__(self, "converted", converted)
        object.__setattr__(self, "_encoded", encoded)
        object.__setattr__(self, "_snapshot", snapshot)

    def project(self, trace: Trace) -> dict:
        """Return an independent item after checking the requested event projection."""
        blob = json.loads(self._snapshot)
        if trace == self.converted.trace:
            return {"response_text": self._snapshot if self._encoded else blob}
        selected, rename, edit = _selection(self.converted.trace, trace)
        blob["steps"] = _rewrite(blob["steps"], selected, rename, edit)
        if "total_steps" in blob.get("final_metrics", {}):
            blob["final_metrics"]["total_steps"] = len(blob["steps"])
        item = {"response_text": json.dumps(blob) if self._encoded else blob}
        try:
            projected = convert_item(item)
        except ConversionError as exc:
            raise ProjectionError(exc.code) from None
        if _shape(projected.trace) != _shape(trace):
            raise ProjectionError("reparse_mismatch")
        return item

    def __call__(self, trace: Trace) -> bool | None:
        return self.detect(self.project(trace))
