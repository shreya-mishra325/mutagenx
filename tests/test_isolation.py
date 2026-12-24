"""Exercise real interpreter boundaries, including failures before a verdict."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

from mutagenx import Trace, cli, isolation

ROOT = Path(__file__).resolve().parents[1]
TRACE = str(ROOT / "examples/trace.json")
BRITTLE = f"{ROOT}/examples/detector.py:brittle"
ROBUST = f"{ROOT}/examples/detector.py:robust"
ENV = dict(os.environ, PYTHONPATH=str(Path(cli.__file__).resolve().parents[1]))
COMMAND = [sys.executable, "-m", "mutagenx"]


def invoke(*args):
    return subprocess.run([*COMMAND, *args], env=ENV, text=True,
                          capture_output=True, timeout=15)


def detector(directory, source):
    path = directory / "probe.py"
    path.write_text(source)
    return f"{path}:detect"


@pytest.mark.parametrize("strategy", ["greedy", "ddmin"])
@pytest.mark.parametrize("flags", [[], ["--directional-any-error"], ["--any-error-contract"]])
def test_equivalent_reports(tmp_path, strategy, flags):
    path = tmp_path / "report.json"
    args = ["run", TRACE, "--detector", BRITTLE, "--stats", "--minimize", "--strategy",
            strategy, "--coverage", "--diagnostics", "--report", path, *flags]
    plain = invoke(*args)
    expected = path.read_bytes()
    path.write_bytes(b"old")
    isolated = invoke(*args, "--isolate")
    assert isolated.returncode == plain.returncode in (0, 1)
    assert isolated.stdout == plain.stdout
    assert not isolated.stderr
    assert path.read_bytes() == expected


def test_noise_state_and_repeated_runs(tmp_path):
    spec = detector(tmp_path, """
import os, sys
os.write(1, b'private')
print('private', file=sys.stderr)
calls = 0
def detect(trace):
    global calls
    calls += 1
    print('private')
    os.write(2, b'private')
    return calls == 1
""")
    args = ["run", TRACE, "--detector", spec, "--isolate", "--minimize", "--stats"]
    for _ in range(2):
        p = invoke(*args)
        assert p.returncode == 1 and not p.stderr
        report = json.loads(p.stdout)
        assert report["summary"]["violation"] == 1
        stats = report["stats"]
        assert stats["verification_detector_calls"] == 4
        assert stats["minimization_detector_calls"] > 0
        assert stats["reductions"][0]["accepted_reductions"] == 0


@pytest.mark.parametrize("body,code,reason", [
    ("while True: pass", 6, "timeout"),
    ("def detect(t):\n    while True: pass", 6, "timeout"),
    ("def detect(t):\n    while len(t.events) < 4: pass\n"
     "    return any(e.text.startswith('Error:') for e in t.events)", 6, "timeout"),
    ("raise RuntimeError('private')", 3, "cannot load"),
    ("raise SystemExit(1)", 5, "worker failed"),
    ("def detect(t): raise SystemExit(0)", 5, "invalid worker response"),
    ("def detect(t): raise KeyboardInterrupt", 5, "worker failed"),
    ("import os; os._exit(1)", 5, "worker failed"),
    ("def detect(t):\n    import os; os._exit(23)", 5, "worker failed"),
])
def test_failed_worker(tmp_path, body, code, reason):
    report = tmp_path / "report"
    report.write_bytes(b"old")
    p = invoke("run", TRACE, "--isolate", "--timeout", "1", "--minimize",
               "--detector", detector(tmp_path, body), "--report", report)
    assert p.returncode == code
    assert not p.stdout and reason in p.stderr
    assert "private" not in p.stderr and "Traceback" not in p.stderr
    assert report.read_bytes() == b"old"


@pytest.mark.parametrize("payload", [
    b'{', b'null', b'not json', b'{"version":1,"version":1,"index":0,"result":{}}',
    b'{"version":1,"index":0,"result":{"report":{"summary":{},"results":[]}}}',
    b'{"version":true,"index":0,"result":{"error":"load_failure"}}',
    b'{"version":1,"index":1,"result":{"error":"load_failure"}}',
    b'{"version":1,"index":0,"result":{"error":"private"}}',
])
def test_corrupt_response(tmp_path, payload):
    spec = detector(tmp_path, f"""
import atexit, sys
from pathlib import Path
response = Path(sys.argv[1]) / "response"
atexit.register(response.write_bytes, {payload!r})
def detect(t): return True
""")
    path = tmp_path / "out"
    path.write_text("old")
    p = invoke("run", TRACE, "--isolate", "--detector", spec, "--report", path)
    assert p.returncode == 5 and not p.stdout
    assert p.stderr == "Error: invalid worker response\n"
    assert path.read_text() == "old"


@pytest.mark.parametrize("flags", [
    ["--timeout", "1"], ["--isolate", "--timeout", "nan"],
    ["--isolate", "--timeout", "inf"], ["--isolate", "--timeout", "-1"],
    ["--max-calls", "-1"], ["--max-cases", "1.0"], ["--max-deletions", "2"],
])
def test_invalid_options(flags):
    assert invoke("run", TRACE, "--detector", ROBUST, *flags).returncode == 2


def test_zero_seconds_starts_no_detector(tmp_path):
    spec = detector(tmp_path, "from pathlib import Path\nPath(__file__).unlink()")
    p = invoke("run", TRACE, "--detector", spec, "--isolate", "--timeout", "0")
    assert p.returncode == 6 and (tmp_path / "probe.py").exists()


@pytest.mark.parametrize("mode", [[], ["--isolate"]])
@pytest.mark.parametrize("key,limit,calls,cases,deletions", [
    ("calls", 0, 0, 1, 0), ("calls", 1, 1, 1, 0), ("calls", 4, 4, 3, 1),
    ("cases", 0, 0, 0, 0), ("cases", 1, 2, 1, 0), ("cases", 2, 4, 2, 1),
    ("deletions", 0, 4, 2, 0), ("deletions", 5, 8, 4, 5),
])
def test_exact_stop(tmp_path, mode, key, limit, calls, cases, deletions):
    log = tmp_path / "calls"
    spec = detector(tmp_path, f"""
def detect(t):
    with open({str(log)!r}, 'a') as f: f.write('x')
    return any(e.text.startswith("Error:") for e in t.events)
""")
    path = tmp_path / "out"
    path.write_text("old")
    p = invoke("run", TRACE, *mode, "--minimize", "--coverage", "--manifest", "--stats",
               "--detector", spec, "--report", path, "--max-" + key, str(limit))
    assert p.returncode == 6 and not p.stdout and path.read_text() == "old"
    assert "max_" + key in p.stderr
    assert json.loads(p.stderr[p.stderr.index("{"):]) == dict(
        calls=calls, cases=cases, deletions=deletions)
    assert (log.read_text() if log.exists() else "") == "x" * calls


def test_zero_case_limit_prevents_construction(monkeypatch, capsys):
    def unexpected(*args, **kwargs):
        pytest.fail("constructed an excess case")

    monkeypatch.setattr(Trace, "replace_event", unexpected)
    assert cli.main(["run", TRACE, "--detector", BRITTLE, "--max-cases", "0"]) == 6
    assert not capsys.readouterr().out


def test_boundary_and_manifest():
    args = ["run", TRACE, "--detector", BRITTLE, "--isolate", "--timeout", "10",
            "--minimize", "--max-calls", "8", "--max-cases", "4", "--max-deletions",
            "6", "--stats", "--manifest"]
    p = invoke(*args)
    assert p.returncode == 1
    report = json.loads(p.stdout)
    config = report["manifest"]["configuration"]
    assert config["isolate"] is True and config["timeout"] == 10
    assert [config["max_" + k] for k in ("calls", "cases", "deletions")] == [8, 4, 6]
    assert report["stats"]["reductions"][0]["stop_reason"] == "search_complete"


@pytest.mark.parametrize("strategy", ["greedy", "ddmin"])
def test_directional_budget_excludes_evidence_checks(strategy):
    args = ["run", TRACE, "--detector", ROBUST, "--isolate", "--directional-any-error",
            "--max-cases", "1", "--max-calls", "2", "--minimize", "--strategy", strategy]
    assert invoke(*args).returncode == 0


def test_batch_state_order_and_counts(tmp_path):
    spec = detector(tmp_path, """
import time
count = 0
def detect(t):
    global count
    count += 1
    if t.events[0].id == 'slow': time.sleep(.05)
    return count == 1
""")
    paths = []
    for label in ("slow", "fast", "third"):
        path = tmp_path / label
        path.write_text(json.dumps({"schema_version": 1, "events": [{"kind": "message", "id": label}]}))
        paths.append(path)
    args = ["batch", *paths, paths[0], "--detector", spec, "--diagnostics",
            "--stats", "--coverage", "--max-calls", "2"]
    a = invoke(*args)
    b = invoke(*args, "--jobs", "2")
    assert a.returncode == b.returncode == 1
    assert a.stdout == b.stdout
    runs = json.loads(b.stdout)["runs"]
    assert [r["index"] for r in runs] == list(range(4))
    for item, path in zip(runs, [*paths, paths[0]]):
        assert item["exit_code"] == 1
        row, = item["report"]["results"]
        assert row["original"]["events"][0]["id"] == path.name
        assert (row["before"], row["after"]) == (True, False)
        assert item["report"]["stats"]["verification_detector_calls"] == 2


def test_mixed_batch_preserves_report(tmp_path):
    spec = detector(tmp_path, """
import os
def detect(t):
    if len(t.events) == 1: os._exit(1)
    return any(e.text.startswith('Error:') for e in t.events)
""")
    small = tmp_path / "small"
    small.write_text('{"schema_version":1,"events":[{"id":"a","kind":"message"}]}')
    path = tmp_path / "out"
    path.write_bytes(b"old")
    p = invoke("batch", TRACE, small, tmp_path / "missing", TRACE, "--jobs", "2",
               "--detector", spec, "--report", path, "--manifest")
    assert p.returncode == 5 and path.read_bytes() == b"old"
    runs = json.loads(p.stdout)["runs"]
    assert [r["exit_code"] for r in runs] == [1, 5, 2, 1]
    assert runs[1]["error"] == "worker_failure"
    assert runs[2]["error"] == "invalid_trace"
    config = runs[-1]["report"]["manifest"]["configuration"]
    assert config["batch_index"] == 3 and config["jobs"] == 2


def test_batch_preflight_and_publish(tmp_path):
    other = tmp_path / "other"
    other.write_bytes(Path(TRACE).read_bytes())
    spec = detector(tmp_path, "raise SystemExit(1)")
    p = invoke("batch", TRACE, other, "--detector", spec, "--report", other)
    assert p.returncode == 4 and not p.stdout
    assert other.read_bytes() == Path(TRACE).read_bytes()
    out = tmp_path / "out"
    p = invoke("batch", other, TRACE, "--detector", ROBUST, "--report", out)
    assert p.returncode == 0
    assert len(json.loads(out.read_text())["runs"][1]["report"]["results"]) == 2
    assert invoke("batch", TRACE, "--jobs", "0", "--detector", ROBUST).returncode == 2


@pytest.mark.skipif(os.name != "posix", reason="POSIX signals and process groups")
@pytest.mark.parametrize("interrupt", [False, True])
def test_process_cleanup(tmp_path, interrupt):
    marker = tmp_path / "pid"
    spec = detector(tmp_path, f"""
import os, time
from pathlib import Path
Path({str(marker)!r}).write_text(str(os.getpid()))
while True: time.sleep(1)
""")
    command = [*COMMAND, "batch", TRACE, TRACE, "--detector", spec, "--timeout", "1"]
    with subprocess.Popen(command, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
        if interrupt:
            deadline = time.monotonic() + 5
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(.01)
            assert marker.exists()
            pid = marker.read_text()
            p.send_signal(signal.SIGINT)
        stdout, _ = p.communicate(timeout=10)
        assert p.returncode == (130 if interrupt else 6)
    if interrupt:
        assert not stdout and marker.read_text() == pid
    with pytest.raises(ProcessLookupError):
        os.kill(int(marker.read_text()), 0)


def test_corrupt_counts_and_verdicts(tmp_path):
    args = cli._parse(["run", TRACE, "--detector", ROBUST, "--isolate", "--stats"])
    for field in ("verdict", "calls", "total"):
        record = cli._run_trace(args, cli._read_trace(TRACE))
        report = record["report"]
        if field == "verdict":
            report["results"][0]["before"] = 1
        if field == "calls":
            report["stats"]["verification_detector_calls"] = -1
        if field == "total":
            report["summary"]["total"] = 0
        payload = json.dumps({"version": 1, "index": 0, "result": record}).encode()
        with pytest.raises((TypeError, ValueError)):
            isolation._decode(payload, 0, args)


def test_bounded_concurrency(monkeypatch):
    import threading

    lock = threading.Lock()
    barrier = threading.Barrier(2, timeout=5)
    running = maximum = 0

    def observe(directory, index, argv, args, cancelled):
        nonlocal running, maximum
        with lock:
            running += 1
            maximum = max(maximum, running)
        barrier.wait()
        with lock:
            running -= 1
        return {"index": index}

    monkeypatch.setattr(isolation, "_one", observe)
    argv = ["batch", *([TRACE] * 6), "--jobs", "2", "--detector", ROBUST]
    records = isolation.supervise(argv, 6, cli._parse(argv), None)
    assert [r["index"] for r in records] == list(range(6))
    assert maximum == 2


@pytest.mark.parametrize("strategy", ["greedy", "ddmin"])
def test_shared_limit_across_violations(tmp_path, strategy):
    spec = detector(tmp_path, """
def detect(t):
    return any(e.id == 'result' and e.text.startswith('Error:') for e in t.events)
""")
    args = ["run", TRACE, "--detector", spec, "--isolate", "--minimize", "--max-checks",
            "1", "--strategy", strategy, "--stats", "--max-deletions"]
    p = invoke(*args, "1")
    assert p.returncode == 6 and "max_deletions" in p.stderr
    p = invoke(*args, "2")
    assert p.returncode == 1
    assert [r["attempted_deletions"] for r in json.loads(p.stdout)["stats"]["reductions"]] == [1, 1]


def test_batch_limits_and_unresolved_precedence(tmp_path):
    empty = tmp_path / "empty"
    empty.write_text('{"schema_version":1,"events":[]}')
    args = ["batch", empty, TRACE, "--detector", BRITTLE, "--jobs", "2"]
    p = invoke(*args, "--max-calls", "0", "--max-cases", "0")
    assert p.returncode == 6
    assert json.loads(p.stdout)["runs"][1]["error"] == "max_cases"
    p = invoke(*args)
    assert p.returncode == 2
    assert [r["exit_code"] for r in json.loads(p.stdout)["runs"]] == [2, 1]


def test_stalled_generator_and_large_trace(tmp_path):
    trace = tmp_path / "wide"
    trace.write_text(json.dumps({"schema_version": 1, "events": [
        {"kind": "message", "id": "m", "text": "x" * 1_000_000}
    ]}))
    spec = detector(tmp_path, """
from mutagenx import RenameIDs
def stalled(self, trace):
    while True: pass
RenameIDs.generate = stalled
def detect(t): return True
""")
    p = invoke("batch", trace, "--detector", spec, "--timeout", "1")
    assert p.returncode == 6 and json.loads(p.stdout)["runs"][0]["error"] == "timeout"
    assert invoke("run", trace, "--isolate", "--detector", ROBUST).returncode == 0


@pytest.mark.skipif(os.name != "posix", reason="requires a POSIX process group")
def test_descendant_cleanup(tmp_path):
    marker = tmp_path / "escaped"
    child = f"import time; time.sleep(.5); open({str(marker)!r}, 'w').close()"
    spec = detector(tmp_path, f"""
import subprocess, sys
child = subprocess.Popen([sys.executable, '-c', {child!r}])
def detect(t): return False
""")
    p = invoke("run", TRACE, "--isolate", "--detector", spec)
    assert p.returncode == 0
    time.sleep(.75)
    assert not marker.exists()


def test_direct_child_cleanup_without_process_groups(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    monkeypatch.setattr(isolation, "os", SimpleNamespace(name="nt"))
    process = Mock()
    process.poll.return_value = None
    isolation._cleanup(process)
    process.kill.assert_called_once_with()
    process.wait.assert_called_once_with()


def test_batch_worker_spawn_failure(monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise OSError("private")

    monkeypatch.setattr(isolation.subprocess, "Popen", fail)
    assert cli.main(["batch", TRACE, "--detector", ROBUST]) == 5
    result = json.loads(capsys.readouterr().out)
    assert result["runs"] == [{"index": 0, "exit_code": 5, "error": "worker_failure"}]


@pytest.mark.parametrize("strategy", ["greedy", "ddmin"])
def test_reduced_directional_evidence_matches_legacy(strategy):
    spec = f"{ROOT}/examples/synthetic/detectors.py:inverted"
    args = ["run", TRACE, "--detector", spec, "--directional-any-error", "--minimize",
            "--strategy", strategy, "--diagnostics", "--stats"]
    old = invoke(*args)
    isolated = invoke(*args, "--isolate", "--max-cases", "100", "--max-calls", "100")
    assert old.returncode == isolated.returncode == 1
    assert old.stdout == isolated.stdout
    row, = json.loads(isolated.stdout)["results"]
    assert row["minimized"]["evidence_status"] == "validated"
    assert len(row["minimized"]["original"]["events"]) < len(row["original"]["events"])


def test_worker_rechecks_destination(tmp_path):
    path = tmp_path / "report"
    trace = tmp_path / "trace"
    trace.write_bytes(Path(TRACE).read_bytes())
    spec = detector(tmp_path, f"""
import os
os.link({str(trace)!r}, {str(path)!r})
def detect(t): return True
""")
    p = invoke("run", trace, "--isolate", "--detector", spec, "--report", path)
    assert p.returncode == 4 and not p.stdout
    assert path.samefile(trace)
    assert trace.read_bytes() == Path(TRACE).read_bytes()
