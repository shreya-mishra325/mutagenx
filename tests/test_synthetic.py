"""Pin synthetic outcomes independently of the timing harness."""
import json
import os
from pathlib import Path
import subprocess
import sys

import mutagenx
from mutagenx import DirectionalResolveSingleError, ResolveSingleError, Trace, verify
from mutagenx.cli import load_detector

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_evaluation_harness():
    env = dict(os.environ, PYTHONPATH=str(Path(mutagenx.__file__).resolve().parents[1]))
    output = subprocess.check_output([sys.executable, EXAMPLES / "evaluate.py"], env=env)
    rows = json.loads(output)
    assert len(rows) == 6
    expected = {
        "wording": ("message_prefix", 2, 6, "error-wording", "invoice", [True, False], 6, 3),
        "identifiers": ("call_prefix", 1, 10, "rename-ids", "*", [True, False], 6, 5),
        "direction": ("inverted", 1, 4, "directional-resolve-single-error", "checklist",
                      [False, True], 5, 3),
    }
    for i, (case, values) in enumerate(expected.items()):
        detector, mutations, calls, operator, target, pair, size, reduced = values
        control, defective = rows[2 * i:2 * i + 2]
        for row in (control, defective):
            assert row["case"] == case
            assert row["mutations"] == mutations
            assert row["verification_calls"] == 2 * mutations
            assert type(row["elapsed_ns"]) is int and row["elapsed_ns"] >= 0
        assert control["detector"] == "recorded_error"
        assert control["violations"] == control["minimization_calls"] == 0
        assert control["counterexamples"] == []
        assert defective["detector"] == detector
        assert defective["violations"] == 1
        assert defective["minimization_calls"] == calls
        assert defective["counterexamples"] == [{
            "operator": operator, "target": target, "verdicts": pair, "seed_events": size,
            "reduced_events": reduced, "reduced_mutant_events": reduced,
        }]


def test_inverted_example_needs_directional_evidence():
    trace = Trace.load(EXAMPLES / "synthetic/direction.json")
    inverted = load_detector(f"{EXAMPLES / 'synthetic/detectors.py'}:inverted")
    relative, directional = verify(inverted, trace, [
        ResolveSingleError(), DirectionalResolveSingleError(),
    ])
    assert relative.outcome == "pass"
    assert directional.outcome == "violation"
    assert directional.evidence_status == "validated"
    assert (directional.before, directional.after) == (False, True)
