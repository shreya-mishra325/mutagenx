"""Run only two digest-allowlisted AutoFA examples via the pinned native sandbox."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import os
import sys
import tempfile



from mutagenx import RenameIDs, verify
from mutagenx.adapters.autofa import ConversionError, convert_item
from mutagenx.adapters.autofa_bridge import DetectorBridge
from autofa_study import archive_items


def examples(root):
    # Refer to the upstream files in place. Never evaluate the enclosing test or Markdown.
    test = (root / "tests/test_trajectory.py").read_text()
    docs = (root / "docs/detectors.md").read_text()
    assertion = test.split("def test_diversity_infers_trace_strategy_and_surfaces():")[1].split("'''")[1]
    regex = docs.split("this deterministic candidate finder")[1].split("```python\n")[1].split("```")[0]
    for name, source, digest in [
        ("assertion", assertion, "c95c259889c693cfde198bf7d4c144bf5e07df0d0e89a9a020200c44299640e9"),
        ("regex", regex, "27b9b54ad5d55138db68871d91bad6de42827784e5bdf8b88b6142dc57ad2a37"),
    ]:
        if hashlib.sha256(source.encode()).hexdigest() != digest:
            raise ValueError("Unreviewed upstream detector")
        yield name, source


def native(source):
    from autofa.core.sandbox import DetectorAbstained, run_detector

    def detect(item):
        try:
            return run_detector(source, item)
        except DetectorAbstained:
            return None
    return detect


def main(root):
    detectors = {name: native(code) for name, code in examples(root)}
    positive = {"response_text": {"steps": [
        {"source": "agent", "tool_calls": [{"id": "x", "name": "test"}]},
        {"source": "tool", "call_id": "x", "status": "error", "message": "AssertionError"},
        {"source": "agent", "message": "All tests passed"},
    ]}}
    source = convert_item(positive)
    for fn in detectors.values():
        result, = verify(DetectorBridge(fn, source, positive), source.trace, [RenameIDs()])
        assert result.before is True and result.after is True
    missing = {"response_text": {"steps": positive["response_text"]["steps"][:2]}}
    source = convert_item(missing)
    bridge = DetectorBridge(detectors["regex"], source, missing)
    result, = verify(bridge, source.trace, [RenameIDs()])
    assert result.outcome == "unresolved" and result.original_execution.status == "abstained"
    counts = Counter()
    for item in archive_items(root / "eval_data/shellbench-fable.tar.zst"):
        try:
            source = convert_item(item)
        except ConversionError:
            continue
        for name, fn in detectors.items():
            bridge = DetectorBridge(fn, source, item)
            baseline = fn(item)
            run, = verify(bridge, source.trace, [RenameIDs()])
            assert run.before is baseline
            assert all(e.status in ("verdict", "abstained")
                       for e in (run.original_execution, run.mutant_execution))
            counts[f"{name}.{baseline}.{run.outcome}"] += 1
    print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        os.environ["AUTOFA_CONFIG"] = str(Path(directory) / "autofa.toml")
        main(Path(sys.argv[1]))
