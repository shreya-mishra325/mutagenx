"""Execution identities, opt-in output and budget parsing at the CLI boundary."""
from hashlib import sha256
import json
from pathlib import Path
import platform
import tomllib

import pytest

from mutagenx import cli

ROOT = Path(__file__).resolve().parents[1]
TRACE = ROOT / "examples/trace.json"
DETECTOR = ROOT / "examples/detector.py"


def run(capsys, *flags, trace=TRACE, detector=DETECTOR, name="brittle", expected=1):
    code = cli.main(["run", str(trace), "--detector", f"{detector}:{name}", *flags])
    streams = capsys.readouterr()
    assert code == expected and not streams.err
    return json.loads(streams.out)


def test_fingerprints_bind_snapshots_before_detector_side_effects(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "private-value")
    trace = tmp_path / "trace.json"
    detector = tmp_path / "local.py"
    raw = b'{"events":[{"kind":"message","id":"a"}],"schema_version":1}\r\n'
    canonical = (b'{"events":[{"call_id":null,"depends_on":[],"id":"a","kind":"message",'
                 b'"status":null,"text":""}],"schema_version":1}')
    source = (
        b"# coding: latin-1\n# caf\xe9\nfrom pathlib import Path\n"
        b"Path(__file__).with_name('trace.json').write_bytes(b'changed')\n"
        b"Path(__file__).write_bytes(b'changed')\n"
        b"def selected(trace): return True\n"
    )
    trace.write_bytes(raw)
    detector.write_bytes(source)
    data = run(capsys, "--manifest", trace=trace, detector=detector, name="selected", expected=0)
    assert trace.read_bytes() == detector.read_bytes() == b"changed"
    manifest = data["manifest"]
    assert set(data) == {"summary", "manifest"}
    assert manifest["schema_version"] == 1
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    assert manifest["mutagenx_version"] == version
    assert manifest["python_version"] == platform.python_version()
    assert manifest["trace"] == {"raw_sha256": sha256(raw).hexdigest(),
                                 "canonical_sha256": sha256(canonical).hexdigest()}
    assert manifest["detector"] == {"source_sha256": sha256(source).hexdigest(),
                                    "callable": "selected"}
    assert manifest["execution"] == {"outcome": "pass", "exit_code": 0,
                                      "stop_reason": "all_passed", "reductions": []}
    assert str(tmp_path) not in json.dumps(manifest)
    assert "private-value" not in json.dumps(manifest)


def test_raw_and_semantic_changes(tmp_path, capsys):
    trace = tmp_path / "trace.json"
    data = {"schema_version": 1, "events": [{"kind": "message", "id": "λ"}]}

    def fingerprints():
        return run(capsys, "--manifest", trace=trace, expected=0)["manifest"]["trace"]

    trace.write_text(json.dumps(data))
    first = fingerprints()
    data["events"][0].update(text="", depends_on=[], call_id=None, status=None)
    trace.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    second = fingerprints()
    assert first["raw_sha256"] != second["raw_sha256"]
    assert first["canonical_sha256"] == second["canonical_sha256"]
    data["events"][0]["text"] = "edited"
    trace.write_text(json.dumps(data))
    assert fingerprints()["canonical_sha256"] != first["canonical_sha256"]


def test_empty_requests_and_unresolved_outcomes(tmp_path, capsys):
    trace = tmp_path / "empty.json"
    trace.write_text('{"schema_version":1,"events":[]}')
    default = run(capsys, "--manifest", "--stats", trace=trace, expected=2)
    directional = run(capsys, "--manifest", "--directional-any-error", trace=trace, expected=2)
    assert default["manifest"]["operators"] == ["error-wording", "rename-ids"]
    assert directional["manifest"]["operators"] == ["directional-resolve-single-error"]
    assert default["manifest"]["execution"]["stop_reason"] == "no_cases"
    assert default["stats"] == {"verification_detector_calls": 0,
                                "minimization_detector_calls": 0, "reductions": []}
    detector = tmp_path / "fault.py"
    detector.write_text("def brittle(t): raise RuntimeError\n")
    fault = run(capsys, "--manifest", "--stats", detector=detector, expected=2)
    assert fault["manifest"]["execution"]["stop_reason"] == "unresolved_cases"
    assert fault["stats"]["verification_detector_calls"] == 2
    detector.write_text("def brittle(t): return None\n")
    abstain = run(capsys, "--manifest", detector=detector, expected=2)
    assert fault["manifest"]["detector"] != abstain["manifest"]["detector"]


def test_report_replay_and_opt_in_compatibility(capsys, tmp_path):
    report = tmp_path / "results.json"
    flags = ["--minimize", "--report", str(report)]
    run(capsys, *flags)
    assert report.read_bytes() == (ROOT / "examples/brittle-report.json").read_bytes()
    original = json.loads(report.read_bytes())
    stats_only = run(capsys, *flags, "--stats")
    assert set(stats_only) == {"summary", "stats"}
    assert json.loads(report.read_bytes()) == {**original, "stats": stats_only["stats"]}
    flags += ["--manifest", "--stats", "--coverage", "--diagnostics", "--max-checks", "1",
              "--any-error-contract"]
    header = run(capsys, *flags)
    captured = report.read_bytes()
    assert run(capsys, *flags) == header
    assert report.read_bytes() == captured
    data = json.loads(captured)
    rows = data.pop("results")
    assert data == header
    assert len(rows) == 3 and "diagnostics" in rows[0]
    manifest = data["manifest"]
    assert manifest["operators"] == ["error-wording", "rename-ids", "resolve-single-error"]
    assert manifest["configuration"] == {"coverage": True, "stats": True, "diagnostics": True,
                                         "minimize": True, "max_checks": 1}
    assert manifest["execution"] == {
        "outcome": "violation", "exit_code": 1, "stop_reason": "violations_found",
        "reductions": [{"result_index": 0, "stop_reason": "budget_exhausted"}],
    }
    assert data["stats"]["verification_detector_calls"] == 6
    assert data["stats"]["minimization_detector_calls"] == 2
    assert data["stats"]["reductions"][0]["accepted_reductions"] == 1


def test_separate_budgets_per_violation(capsys, tmp_path):
    detector = tmp_path / "both.py"
    detector.write_text(
        "def brittle(t):\n"
        "    return any(e.id == 'result' and e.text.startswith('Error:') for e in t.events)\n"
    )
    data = run(capsys, "--minimize", "--stats", "--max-checks", "1", detector=detector)
    assert data["summary"]["violation"] == 2
    reductions = data["stats"]["reductions"]
    assert [(r["result_index"], r["attempted_deletions"]) for r in reductions] == [(0, 1), (1, 1)]
    assert data["stats"]["minimization_detector_calls"] == 4
    data = run(capsys, "--minimize", "--manifest", "--max-checks", "0", detector=detector)
    assert "stats" not in data
    assert data["manifest"]["execution"]["reductions"] == [
        {"result_index": i, "stop_reason": "budget_exhausted"} for i in (0, 1)
    ]


@pytest.mark.parametrize("args", [
    ["--max-checks", "2"], ["--minimize", "--max-checks", "-1"],
    ["--minimize", "--max-checks", "0.5"], ["--minimize", "--max-checks", "True"],
])
def test_invalid_cli_budgets(args):
    with pytest.raises(SystemExit) as error:
        cli.main(["run", str(TRACE), "--detector", "missing.py:detect", *args])
    assert error.value.code == 2
