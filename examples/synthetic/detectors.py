"""Synthetic detectors for the presence of any recorded tool error."""
from mutagenx import Trace


def recorded_error(trace: Trace) -> bool:
    return any(e.kind == "tool_result" and e.status == "error" for e in trace.events)


def message_prefix(trace: Trace) -> bool:
    return any(e.kind == "tool_result" and e.text.startswith("Error:") for e in trace.events)


def call_prefix(trace: Trace) -> bool:
    return any(e.kind == "tool_result" and e.status == "error" and e.call_id.startswith("call_")
               for e in trace.events)


def inverted(trace: Trace) -> bool:
    return not recorded_error(trace)
