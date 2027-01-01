"""Verify a synthetic rollout or a local ATIF steps envelope supplied on stdin."""
import argparse
import json
import sys

from mutagenx import RenameIDs, Trace, minimize, summarize, verify
from mutagenx.adapters.autofa import convert_item


def brittle(trace: Trace) -> bool:
    """Deliberately depend on the spelling of a result's opaque identifier."""
    return any(e.kind == "tool_result" and e.id.startswith("s") for e in trace.events)


def demonstrate(item: dict) -> dict:
    """Return a compact report without displaying source content or identifiers."""
    converted = convert_item(item)
    trace = Trace.from_dict(converted.trace.to_dict())
    operator = RenameIDs()
    results = verify(brittle, trace, [operator])
    report = {"events": len(trace.events), "summary": summarize(results)}
    if results[0].outcome == "violation":
        witness = minimize(brittle, results[0], operator)
        report["witness"] = {
            "operator": witness.mutation.operator,
            "before": witness.before,
            "after": witness.after,
            "events": [e.kind for e in witness.original.events],
        }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdin", action="store_true")
    options = parser.parse_args()
    response = sys.stdin.read() if options.stdin else {"steps": [
        {"source": "user", "message": "Check inventory."},
        {"source": "agent", "tool_calls": [{"id": "a", "name": "inventory"}]},
        {"source": "tool", "call_id": "a", "observation": "2 units", "status": "ok"},
        {"source": "agent", "message": "Two left.", "extra": {"stop_reason": "end_turn"}},
    ]}
    print(json.dumps(demonstrate({"response_text": response}), indent=2))
