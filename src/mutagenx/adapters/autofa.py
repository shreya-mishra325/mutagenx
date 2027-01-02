"""Project a checked subset of NVIDIA AutoFA native steps into schema v1."""
from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from importlib import metadata
from types import ModuleType
from typing import Any

from ..trace import Event, Status, Trace


class ConversionError(ValueError):
    """A sanitized reason code and optional one-based source step index."""

    def __init__(self, code: str, step_index: int | None = None):
        self.code = code
        self.step_index = step_index
        super().__init__(code if step_index is None else f"{code} at step {step_index}")


@dataclass(frozen=True, slots=True)
class SourceEvent:
    """Locate one event without copying opaque source identifiers."""

    event_id: str
    step_index: int
    source: str
    step_id_sha256: str | None
    call_id_sha256: str | None


@dataclass(frozen=True, slots=True)
class Conversion:
    """A validated trace and separate provenance for its recorded projection."""

    trace: Trace
    upstream_version: str
    source_sha256: str
    raw_text_sha256: str | None
    mapping: tuple[SourceEvent, ...]
    open_calls: tuple[str, ...]
    warnings: tuple[str, ...]
    completeness: str
    adapter_version: int = 1
    source_format: str = "autofa.steps"
    omitted: tuple[str, ...] = (
        "arguments", "reasoning", "timing", "metrics", "reward", "other_metadata",
    )

    def to_dict(self) -> dict:
        """Serialize the trace alongside its conversion metadata."""
        return asdict(self) | {"trace": self.trace.to_dict()}


def _parser() -> tuple[ModuleType, str]:
    if sys.version_info < (3, 12):
        raise ImportError("NVIDIA AutoFA requires Python 3.12 or newer")
    try:
        dist = metadata.distribution("autofa")
    except metadata.PackageNotFoundError:
        raise ImportError("Install NVIDIA AutoFA from the documented checkout") from None
    if (dist.version != "0.1.0" or "Homepage, https://github.com/NVIDIA/AutoFA"
            not in dist.metadata.get_all("Project-URL", [])):
        raise ImportError("Unsupported AutoFA distribution or version")
    try:
        from autofa import trace
    except ImportError:
        raise ImportError("Cannot import NVIDIA AutoFA trace parser") from None
    return trace, dist.version


def _digest(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _check_json(value: object) -> None:
    if type(value) is dict and all(type(key) is str for key in value):
        for child in value.values():
            _check_json(child)
    elif type(value) is list:
        for child in value:
            _check_json(child)
    elif value is not None and type(value) not in (int, float, str, bool):
        raise ConversionError("invalid_json_value")


def _unique(pairs: list[tuple[str, Any]]) -> dict:
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ConversionError("duplicate_key")
    return obj


def _fields(obj: dict, allowed: set[str], i: int | None = None) -> None:
    if type(obj) is not dict or obj.keys() - allowed:
        raise ConversionError("unsupported_structure", i)


def _identity(obj: dict, keys: tuple[str, ...], i: int) -> int | str:
    values = [obj[k] for k in keys if k in obj]
    if not values or any(
        type(v) is not int and (type(v) is not str or not v.strip()) for v in values
    ):
        raise ConversionError("invalid_identifier", i)
    if len(set(values)) != 1:
        raise ConversionError("conflicting_identifiers", i)
    return values[0]


def _status(i: int, *records: dict) -> Status:
    evidence = set()
    for record in records:
        if "status" in record:
            if record["status"] not in ("ok", "error"):
                raise ConversionError("unknown_status", i)
            evidence.add(record["status"])
        for key in ("is_error", "tool_result_is_error"):
            if key in record:
                if type(record[key]) is not bool:
                    raise ConversionError("unknown_status", i)
                evidence.add("error" if record[key] else "ok")
    if len(evidence) != 1:
        raise ConversionError("conflicting_status" if evidence else "missing_status", i)
    return evidence.pop()


_STATUS = {"status", "is_error", "tool_result_is_error"}
_RESULT_IDS = ("call_id", "tool_call_id", "source_call_id")
_STEP = {"step_id", "source", "message", "timestamp", "extra", "model_name",
         "metrics", "llm_call_count", "reasoning_content", "reasoning"}
_TOOL = {"metadata", "observation", "paired_event_idx", "paired_call_idx",
         *_RESULT_IDS, *_STATUS}


def _calls(raw: dict, step: Any, i: int) -> Iterator[tuple[int | str, str]]:
    inputs = raw.get("tool_calls", [])
    if type(inputs) is not list or len(inputs) != len(step.tool_calls):
        raise ConversionError("invalid_calls", i)
    for src, call in zip(inputs, step.tool_calls):
        _fields(src, {"id", "call_id", "tool_call_id", "name", "function_name",
                      "function", "arguments", "extra", "type"}, i)
        _fields(src.get("extra", {}), {"raw_arguments", "tool_use_name"}, i)
        function = src.get("function", {})
        _fields(function, {"name", "arguments"}, i)
        key = _identity(src, ("call_id", "id", "tool_call_id"), i)
        name = call.get("name")
        names = [d[k] for d, k in ((src, "name"), (src, "function_name"),
                                   (function, "name")) if k in d]
        if (src.get("type", "function") != "function" or not names
                or type(name) is not str or not name.strip()
                or any(n != name for n in names) or call.get("call_id") != key):
            raise ConversionError("invalid_call", i)
        yield key, name


def _check_content(text: str, original: dict, details: dict, status: Status, i: int) -> None:
    """Check the redundant ShellBench rendering against its structured inputs."""
    if "content" not in original:
        if "tool_use_result" in details:
            raise ConversionError("unsupported_rendering", i)
        return
    raw = original["content"]
    if isinstance(raw, list):
        if len(raw) != 1 or not isinstance(raw[0], dict) or raw[0].get("type") != "text":
            raise ConversionError("multipart_result", i)
        _fields(raw[0], {"type", "text"}, i)
        raw = raw[0].get("text")
    if type(raw) is not str or type(text) is not str:
        raise ConversionError("unsupported_result_content", i)
    if "tool_use_result" not in details:
        if text == raw or (status == "error" and text == raw + "\n\n[error] tool reported failure"):
            return
    elif status == "ok":
        output = details["tool_use_result"]
        if (type(output) is dict and output.get("interrupted") is False
                and output.get("isImage") is False
                and all(type(output.get(k)) is str for k in ("stdout", "stderr"))):
            body, marker, suffix = text.rpartition("[metadata] ")
            streams = "\n".join(f"[{k}]\n{output[k]}" for k in ("stdout", "stderr") if output[k])
            meta = {k: v for k, v in output.items()
                    if k not in ("stdout", "stderr", "interrupted", "isImage")}
            if marker and body.strip() == (raw + "\n\n" + streams).strip():
                try:
                    if _digest(json.loads(suffix, object_pairs_hook=_unique)) == _digest(meta):
                        return
                except ValueError:
                    pass
    raise ConversionError("conflicting_content", i)


def _results(raw: dict, step: Any, i: int) -> Iterator[tuple[int | str, str, Status]]:
    """Read separate tool steps or ordered ATIF observation results."""
    if step.source == "tool":
        meta = raw.get("metadata", {})
        _fields(meta, _STATUS, i)
        if ("message" in raw) == ("observation" in raw):
            raise ConversionError("ambiguous_content", i)
        yield (_identity(raw, _RESULT_IDS, i), raw.get("observation", step.message),
               _status(i, raw, meta))
    elif "observation" in raw:
        observation = raw["observation"]
        _fields(observation, {"results"}, i)
        results = observation.get("results")
        parsed = step.observation_data
        if (type(results) is not list or not results or type(parsed) is not dict
                or len(parsed.get("results", [])) != len(results)):
            raise ConversionError("invalid_observation", i)
        for result, view in zip(results, parsed["results"]):
            _fields(result, {"source_call_id", "content", "extra", *_STATUS}, i)
            extra = result.get("extra", {})
            _fields(extra, {"tool_result_metadata", *_STATUS}, i)
            details = extra.get("tool_result_metadata", {})
            _fields(details, {"raw_tool_result", "tool_use_result", *_STATUS}, i)
            identity = _identity(result, ("source_call_id",), i)
            original = details.get("raw_tool_result", {})
            _fields(original, {"tool_use_id", "type", "content", *_STATUS}, i)
            if original.get("type", "tool_result") != "tool_result":
                raise ConversionError("unsupported_result_content", i)
            if ("tool_use_id" in original and
                    _identity(original, ("tool_use_id",), i) != identity):
                raise ConversionError("conflicting_pair", i)
            text = view.get("content_raw", view.get("content"))
            if view.get("source_call_id") != identity or text != result.get("content"):
                raise ConversionError("parser_mismatch", i)
            status = _status(i, result, extra, details, original)
            _check_content(text, original, details, status, i)
            yield identity, text, status


def _project(rows: list, steps: list, version: str, fingerprint: str,
             raw_hash: str | None) -> Conversion:
    events: list[Event] = []
    mapping: list[SourceEvent] = []
    seen: set[int | str] = set()
    calls = {}
    pending = {}
    if not rows or len(steps) != len(rows):
        raise ConversionError("missing_or_partial_steps")

    for i, (raw, step) in enumerate(zip(rows, steps), 1):
        role = step.source
        if role not in ("agent", "assistant", "user", "tool"):
            raise ConversionError("unsupported_role", i)
        allowed = _TOOL if role == "tool" else (
            set() if role == "user" else {"tool_calls", "observation"})
        _fields(raw, _STEP | allowed, i)
        if (step.index != i or raw.get("source") != role or step.parts
                or raw.get("message", "") != step.message or type(step.message) is not str):
            raise ConversionError("parser_mismatch", i)
        sid = _identity(raw, ("step_id",), i) if "step_id" in raw else None
        if sid != step.step_id or sid in seen:
            raise ConversionError("invalid_step_identity", i)
        if sid is not None:
            seen.add(sid)
        step_hash = _digest(sid) if sid is not None else None
        extra = raw.get("extra", {})
        _fields(extra, {"is_sidechain", "stop_reason", "cwd"}, i)
        stop = extra.get("stop_reason")
        if (extra.get("is_sidechain", False) is not False
                or stop not in (None, "tool_use", "end_turn")
                or stop == "tool_use" and not step.tool_calls
                or stop == "end_turn" and (step.tool_calls or role not in ("agent", "assistant"))):
            raise ConversionError("unsupported_execution", i)

        def emit(event: Event, identity: int | str | None = None) -> None:
            event.text.encode("utf-8")  # Reject unpaired surrogates before report writing.
            events.append(event)
            mapping.append(SourceEvent(event.id, i, role, step_hash,
                                       _digest(identity) if identity is not None else None))

        if role != "tool" and (step.message or not step.tool_calls):
            if not step.message:
                raise ConversionError("missing_content", i)
            final = i == len(rows) and stop == "end_turn"
            emit(Event(f"s{i}.message", "final" if final else "message", step.message))

        for j, (key, name) in enumerate(_calls(raw, step, i), 1):
            if key in calls:
                raise ConversionError("duplicate_call", i)
            event_id = f"s{i}.call{j}"
            emit(Event(event_id, "tool_call", name), key)
            calls[key] = (event_id, i, sid, j - 1)
            pending[key] = event_id

        for j, (key, text, status) in enumerate(_results(raw, step, i), 1):
            if key not in pending:
                raise ConversionError("duplicate_result" if key in calls else "unmatched_result", i)
            parent, index, parent_sid, offset = calls[key]
            if step.paired_step_index not in (None, index):
                raise ConversionError("conflicting_pair", i)
            for field, expected in (("paired_event_idx", parent_sid), ("paired_call_idx", offset)):
                if field in raw and _identity(raw, (field,), i) != expected:
                    raise ConversionError("conflicting_pair", i)
            if type(text) is not str:
                raise ConversionError("unsupported_result_content", i)
            emit(Event(f"s{i}.result{j}", "tool_result", text, (parent,), parent, status), key)
            del pending[key]

    warnings = ("open_calls",) if pending else ()
    return Conversion(Trace(tuple(events)), version, fingerprint, raw_hash, tuple(mapping),
                      tuple(pending.values()), warnings, "incomplete" if pending else "unknown")


def convert_item(item: dict) -> Conversion:
    """Parse an AutoFA rollout and convert its native steps or raise ConversionError."""
    parser, version = _parser()
    try:
        if type(item) is not dict:
            raise ConversionError("invalid_item")
        blobs = [item[k] for k in ("response_text", "generation", "trace", "messages",
                                   "conversation") if item.get(k)]
        flags = ("length_truncated", "truncated", "limitations", "unavailable",
                 "availability", "execution", "_parse_limitations", "partial")
        if (len(blobs) != 1 or any(item.get(k) for k in flags)
                or item.get("complete", True) is not True):
            raise ConversionError("missing_or_ambiguous_source")
        blob, = blobs
        raw_hash = None
        if type(blob) is str:
            raw_hash = hashlib.sha256(blob.encode()).hexdigest()
            blob = json.loads(blob, object_pairs_hook=_unique)
        else:
            # Reject Python containers that JSON serialization would silently coerce.
            _check_json(blob)
            blob = json.loads(json.dumps(blob, allow_nan=False))
        _fields(blob, {"steps", "schema_version", "session_id", "agent", "final_metrics"})
        rows = blob.get("steps")
        if (type(rows) is not list or not rows
                or blob.get("schema_version", "ATIF-v1.7") != "ATIF-v1.7"):
            raise ConversionError("unsupported_trajectory")
        metrics = blob.get("final_metrics", {})
        if (type(metrics) is not dict or type(metrics.get("total_steps", 0)) is not int
                or metrics.get("total_steps", len(rows)) != len(rows)):
            raise ConversionError("partial_trajectory")
        fingerprint = _digest(blob)
        snapshot = {"response_text": blob}
        summary = parser.parse(snapshot)
        if not summary.get("ok") or summary.get("limitations"):
            raise ConversionError("parser_limitations")
        return _project(rows, parser.steps(snapshot), version, fingerprint, raw_hash)
    except ConversionError:
        raise
    except Exception:
        raise ConversionError("invalid_trajectory") from None
