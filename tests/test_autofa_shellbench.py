"""Opt-in comparison with an independently licensed, locally supplied archive."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import runpy
import tarfile

import pytest

from mutagenx import RenameIDs, verify
from mutagenx.adapters.autofa_bridge import DetectorBridge
from mutagenx.adapters.autofa import ConversionError, convert_item


@pytest.mark.skipif("AUTOFA_FABLE" not in os.environ, reason="local ShellBench archive required")
def test_fable_rollouts():
    import zstandard

    archive = Path(os.environ["AUTOFA_FABLE"])
    with archive.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    assert digest == "97ff1c4bab356f9466e739510f55008250dde64530298bc31e3a725b10b850c2"
    example = Path(__file__).resolve().parents[1] / "examples" / "autofa_trajectory.py"
    demonstrate = runpy.run_path(str(example))["demonstrate"]
    evaluation = runpy.run_path(str(example.with_name("evaluate_autofa.py")))
    counts = Counter()
    with zstandard.open(archive, "rb") as stream, tarfile.open(fileobj=stream, mode="r|") as tar:
        for member in tar:
            if not member.isreg() or not member.name.endswith("agent/trajectory.json"):
                continue
            text = tar.extractfile(member).read().decode()
            item = {"response_text": text}
            rows = json.loads(text)["steps"]
            expected = []
            calls = {}
            missing = False
            for i, row in enumerate(rows, 1):
                if row["message"]:
                    kind = "final" if i == len(rows) else "message"
                    expected.append((kind, row["message"], None, None))
                for call in row.get("tool_calls", []):
                    calls[call["tool_call_id"]] = len(expected)
                    expected.append(("tool_call", call["function_name"], None, None))
                for result in row.get("observation", {}).get("results", []):
                    flag = result.get("extra", {}).get("tool_result_is_error")
                    missing |= flag is None
                    expected.append(("tool_result", result["content"],
                                     calls[result["source_call_id"]], "error" if flag else "ok"))
            if missing:
                with pytest.raises(ConversionError, match="missing_status"):
                    convert_item(item)
                counts["rejected"] += 1
                continue
            source = convert_item(item)
            bridge = DetectorBridge(evaluation["identifiers"], source, item)
            result, = verify(bridge, source.trace, [RenameIDs()])
            assert (result.before, result.after, result.outcome) == (False, True, "violation")
            events = source.trace.events
            positions = {e.id: j for j, e in enumerate(events)}
            actual = [(e.kind, e.text, positions.get(e.call_id), e.status) for e in events]
            if actual != expected:
                pytest.fail("Source projection mismatch")
            report = demonstrate(item)
            assert report["summary"]["violation"] == 1
            assert report["witness"]["events"] == ["tool_call", "tool_result"]
            counts["converted"] += 1
            counts["events"] += len(events)
    assert counts == {"rejected": 77, "converted": 103, "events": 1709}
