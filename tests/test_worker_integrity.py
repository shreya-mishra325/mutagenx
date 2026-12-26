"""Corrupt complete worker replies after real execution, before parent validation."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from mutagenx import cli, engine

ROOT = Path(__file__).resolve().parents[1]
TRACE = ROOT / "examples/trace.json"
ENV = dict(os.environ, PYTHONPATH=str(Path(cli.__file__).resolve().parents[1]))


def _fault(tmp_path, flags, change):
    """Inject at shutdown so the worker computes the baseline result normally."""
    probe = tmp_path / "probe.py"
    marker = tmp_path / "injected"
    out = tmp_path / "report"
    out.write_bytes(b"previous")
    probe.write_text(f"""
import atexit, json, sys
from pathlib import Path
response = Path(sys.argv[1]) / "response"
def detect(trace):
    return any(e.text.startswith("Error:") for e in trace.events)
@atexit.register
def corrupt():
    packet = json.loads(response.read_bytes())
    result = packet["result"]
    report = result.get("report")
    if report:
        rows = report["results"]
        row = rows[0]
    before = json.dumps(packet)
    {change}
    assert json.dumps(packet) != before
    response.write_bytes(json.dumps(packet).encode())
    Path({str(marker)!r}).touch()
""")
    p = subprocess.run([sys.executable, "-m", "mutagenx", "run", TRACE, "--isolate",
                        "--report", out, "--detector", f"{probe}:detect", *flags.split()],
                       text=True, capture_output=True, env=ENV, timeout=10)
    assert marker.exists(), "fault did not reach the response"
    assert p.returncode == 5
    assert not p.stdout and p.stderr == "Error: invalid worker response\n"
    assert out.read_bytes() == b"previous"


@pytest.mark.parametrize("flags,change", [
    pytest.param("--diagnostics", 'row["diagnostics"]["original"]["verdict"] = False',
                 id="contradictory-diagnostics"),
    pytest.param("", 'row["operator"] = "unrequested"', id="unrequested-operator"),
    pytest.param("--manifest", 'del report["manifest"]["trace"]; '
                 'del report["manifest"]["detector"]["source_sha256"]', id="missing-hashes"),
    pytest.param("--coverage", 'report["coverage"]["operator_applicability_rate"] = 500',
                 id="impossible-rate"),
    pytest.param("--minimize", 'row["minimized"]["original"]["events"][0]["text"] = "other"',
                 id="substituted-event"),
    pytest.param("", 'rows.pop(0); report["summary"].update(total=1, violation=0, pass_rate=1.0)',
                 id="removed-violation"),
])
def test_review_findings(tmp_path, flags, change):
    _fault(tmp_path, flags, change)


@pytest.mark.parametrize("flags,change", [
    ("", 'rows.pop(0); del packet["observations"][:2]; '
     'report["summary"].update(total=1, violation=0, pass_rate=1.0)'),
    ("", 'rows.reverse()'),
    ("", 'rows[1] = rows[0]'),
    ("", 'row["target"] = "*"'),
    ("", 'row["assumption"] = "different"'),
    ("", 'row["mutant"]["events"][2]["text"] = "other"'),
    ("", 'row["before"] = 1'),
    ("", 'packet["version"] = 2.0'),
    ("", 'packet["index"] = False'),
    ("", 'packet["inputs"]["trace"] = "0" * 64'),
    ("", 'packet["inputs"]["source"] = "0" * 64'),
    ("", 'packet["observations"][0] = ["verdict", 1]'),
    ("", 'packet["observations"].append(["abstained", None])'),
    ("", 'packet["observations"].pop()'),
    ("--diagnostics", 'row["diagnostics"]["mutant"]["prevented_by"] = "original_exception"'),
    ("--manifest", 'report["manifest"]["trace"]["raw_sha256"] = "1" * 64'),
    ("--manifest", 'report["manifest"]["trace"]["canonical_sha256"] = "1" * 64'),
    ("--manifest", 'report["manifest"]["detector"]["source_sha256"] = "1" * 64'),
    ("--manifest", 'report["manifest"]["operators"].reverse()'),
    ("--manifest", 'del report["manifest"]["python_version"]'),
    ("--coverage", 'report["coverage"]["operators"].reverse()'),
    ("--coverage", 'report["coverage"]["decisive_evaluation_rate"] = False'),
    ("--coverage", 'report["coverage"]["operators"][0]["applicable"] = False'),
    ("--directional-any-error", 'row["evidence"]["expected_before"] = 1'),
    ("--directional-any-error", 'row["mutant"]["events"][0]["text"] = "other"'),
    ("--minimize --strategy ddmin", 'row["minimized"]["mutant"]["events"].reverse()'),
    ("--minimize --max-checks 0", 'row["minimized"]["original"]["events"].pop()'),
    ("--minimize --stats", 'report["stats"]["reductions"][0]["generated_candidates"] += 1'),
    ("--minimize --manifest", 'report["manifest"]["execution"]["reductions"][0]'
     '["stop_reason"] = "budget_exhausted"'),
    ("--stats", 'report["stats"]["verification_detector_calls"] -= 1'),
    ("--max-calls 1", 'result["used"]["cases"] = 0'),
    ("--max-cases 1", 'result["used"]["calls"] = 0'),
    ("--minimize --max-deletions 1", 'result["used"]["calls"] = 0'),
])
def test_inconsistent_packet(tmp_path, flags, change):
    _fault(tmp_path, flags, change)


@pytest.mark.parametrize("body,calls", [
    ("raise ValueError", 2),
    ("return None", 4),
    ("return 1", 4),
    ("if count == 2: raise RuntimeError\n    return True", 4),
    ("return None if count == 2 else True", 4),
    ("return 0 if count == 2 else True", 4),
])
def test_faults_preserve_legacy_and_diagnostics(tmp_path, capsys, body, calls):
    source = tmp_path / "probe.py"
    source.write_text("count = 0\ndef detect(t):\n    global count\n    count += 1\n    " + body)
    args = ["run", str(TRACE), "--detector", f"{source}:detect", "--stats", "--diagnostics"]
    assert cli.main(args) == 2
    expected = capsys.readouterr()
    assert cli.main([*args, "--isolate"]) == 2
    assert capsys.readouterr() == expected
    assert json.loads(expected.out)["stats"]["verification_detector_calls"] == calls


@pytest.mark.parametrize("batch", [False, True])
def test_captured_files_and_no_parent_execution(tmp_path, capsys, monkeypatch, batch):
    trace = tmp_path / "input"
    raw = TRACE.read_bytes() + b"\n"
    trace.write_bytes(raw)
    source = tmp_path / "probe.py"
    log = tmp_path / "calls"
    snapshot = f"""
from pathlib import Path
import os
with open({str(log)!r}, 'a') as f: print(os.getpid(), file=f)
def detect(t):
    with open({str(log)!r}, 'a') as f: print(os.getpid(), file=f)
    return True
""".encode()
    source.write_bytes(snapshot)
    start = subprocess.Popen

    def launch(*args, **kwargs):
        trace.write_text("changed")
        source.write_text("raise SystemExit(1)")
        return start(*args, **kwargs)

    def forbidden(*args, **kwargs):
        pytest.fail("parent attempted detector execution")

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(cli, "_load_detector_snapshot", forbidden)
    monkeypatch.setattr(engine, "_execute", forbidden)
    args = ["batch"] if batch else ["run", "--isolate"]
    assert cli.main([*args, str(trace), "--detector", f"{source}:detect", "--manifest"]) == 0
    data = json.loads(capsys.readouterr().out)
    manifest = (data["runs"][0]["report"] if batch else data)["manifest"]
    assert manifest["trace"]["raw_sha256"] == hashlib.sha256(raw).hexdigest()
    assert manifest["detector"]["source_sha256"] == hashlib.sha256(snapshot).hexdigest()
    pids = log.read_text().splitlines()
    assert len(pids) == 5 and len(set(pids)) == 1 and int(pids[0]) != os.getpid()


@pytest.mark.parametrize("strategy", ["greedy", "ddmin"])
def test_rename_prefix_recomputed_after_removal(tmp_path, capsys, strategy):
    trace = tmp_path / "input"
    trace.write_text(json.dumps({"schema_version": 1, "events": [
        {"kind": "message", "id": "keep"}, {"kind": "message", "id": "mut_context"}
    ]}))
    source = tmp_path / "probe.py"
    source.write_text("def detect(t): return any(e.id == 'keep' for e in t.events)")
    assert cli.main(["run", str(trace), "--isolate", "--diagnostics", "--minimize",
                     "--strategy", strategy, "--detector", f"{source}:detect"]) == 1
    row, = json.loads(capsys.readouterr().out)["results"]
    assert row["mutant"]["events"][0]["id"] == "mut__keep"
    assert row["minimized"]["mutant"]["events"][0]["id"] == "mut_keep"


def test_one_invalid_batch_item_does_not_publish(tmp_path, capsys, monkeypatch):
    read_bytes = Path.read_bytes

    def substitute(path):
        payload = read_bytes(path)
        if path.name == "response":
            packet = json.loads(payload)
            if packet["index"] == 1:
                packet["result"]["report"]["results"][0]["target"] = "other"
                return json.dumps(packet).encode()
        return payload

    monkeypatch.setattr(Path, "read_bytes", substitute)
    out = tmp_path / "old"
    out.write_text("previous")
    code = cli.main(["batch", str(TRACE), str(TRACE), "--jobs", "2", "--report", str(out),
                     "--detector", f"{ROOT}/examples/detector.py:robust"])
    assert code == 5 and out.read_text() == "previous"
    first, second = json.loads(capsys.readouterr().out)["runs"]
    assert first["exit_code"] == 0
    assert second == {"index": 1, "exit_code": 5, "error": "invalid_response"}


@pytest.mark.parametrize("change", [
    'row["variant"] = "other"',
    'row["minimized"]["variant"] = "other"',
    'report["manifest"]["operator_variants"].reverse()',
    'del report["manifest"]["dependencies"]',
    'report["manifest"]["dependencies"]["schema_version"] = True',
    'report["manifest"]["dependencies"]["observed_imports"].pop()',
    'report["manifest"]["dependencies"]["installed_versions"]["phase9-absent"] = "9.9"',
    'report["manifest"]["dependencies"]["distribution_candidates"]["sys"] = []',
    'report["manifest"]["dependencies"]["declared_distributions"].clear()',
    'report["manifest"]["dependencies"]["stdlib_names"].clear()',
    'packet["imports"] = None',
    'packet["imports"].pop()',
    'packet["imports"].reverse()',
    'packet["imports"].append(packet["imports"][0])',
    'packet["imports"][0]["module"] = "/private/path"',
    'packet["imports"][0]["origin"] = "unknown-loader"',
    'packet["imports"][0]["source_sha256"] = "0" * 64',
    'packet["imports"][0]["path"] = "sensitive"',
])
def test_variant_and_dependency_faults(tmp_path, change):
    _fault(tmp_path, "--manifest --dependency phase9-absent --minimize", change)


@pytest.mark.parametrize("change", [
    'packet["imports"][0]["module"] = "../invalid"',
    'packet["imports"][0]["origin"] = "other"',
    'packet["imports"][0]["source_sha256"] = True',
    'packet["imports"].reverse()',
    'packet["imports"].append(packet["imports"][-1])',
    'packet["imports"][0]["path"] = "sensitive"',
])
def test_malformed_even_when_import_records_agree(tmp_path, change):
    _fault(tmp_path, "--manifest", change + '; report["manifest"]["dependencies"]'
           '["observed_imports"] = packet["imports"]')
