"""A manifest must leave builtin lookup, verdicts and reduction work intact."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from mutagenx import cli

TRACE = Path(__file__).resolve().parents[1] / "examples/trace.json"
GETTEXT = """
import gettext
gettext.NullTranslations().install()

def detect(trace):
    return any(_("error") in e.text.lower() for e in trace.events)
"""

LIVE = """
import builtins
assert __builtins__ is vars(builtins)
assert __import__ is builtins.__import__
builtins.phase9_lookup = "initial"
assert phase9_lookup == "initial"
builtins.phase9_lookup = "changed"
assert phase9_lookup == "changed"
del builtins.phase9_lookup
try:
    phase9_lookup
except NameError:
    pass
else:
    raise AssertionError("removed builtin still visible")

def detect(trace):
    saved = builtins.abs
    builtins.abs = lambda x: 42
    try:
        assert abs(1) == 42
        del builtins.abs
        try:
            abs(1)
        except NameError:
            pass
        else:
            raise AssertionError("stale builtin")
    finally:
        builtins.abs = saved
    __builtins__["phase9_lookup"] = "error"
    try:
        assert builtins.phase9_lookup == phase9_lookup
        return any(phase9_lookup in e.text.lower() for e in trace.events)
    finally:
        del builtins.phase9_lookup
"""


def run(directory, mode, *flags, expected=1):
    command = (["batch", TRACE, TRACE, "--jobs", "2"] if mode == "batch"
               else ["run", TRACE] + (["--isolate"] if mode == "isolated" else []))
    out = directory / "report"
    out.write_text("previous")
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "mutagenx", *command, "--report", out,
         "--detector", f"{directory / 'detector.py'}:detect", "--stats",
         "--coverage", "--diagnostics", *flags],
        capture_output=True, text=True, timeout=15,
        env=dict(os.environ, PYTHONPATH=os.pathsep.join(
            (str(Path(cli.__file__).resolve().parents[1]), str(directory)))),
    )
    assert proc.returncode == expected, (proc.stdout, proc.stderr)
    if expected in (3, 6):
        assert out.read_text() == "previous"
        return proc.stdout, proc.stderr
    assert not proc.stderr
    data = json.loads(out.read_bytes())
    if mode == "batch":
        assert [(r["index"], r["exit_code"]) for r in data["runs"]] == [(0, expected), (1, expected)]
        return [r["report"] for r in data["runs"]]
    return [data]


@pytest.mark.parametrize("mode", ["normal", "isolated", "batch"])
@pytest.mark.parametrize("strategy", ["greedy", "ddmin"])
@pytest.mark.parametrize("source", [GETTEXT, LIVE], ids=["gettext", "live"])
def test_manifest_equivalence(tmp_path, mode, strategy, source):
    (tmp_path / "detector.py").write_text(source)
    flags = ("--minimize", "--strategy", strategy)
    expected = run(tmp_path, mode, *flags)
    actual = run(tmp_path, mode, *flags, "--manifest")
    for report in actual:
        assert report["summary"] == {
            "total": 2, "pass": 1, "violation": 1, "unresolved": 0, "pass_rate": 0.5,
        }
        assert report["stats"]["verification_detector_calls"] == 4
        assert report["stats"]["minimization_detector_calls"] > 0
        manifest = report.pop("manifest")
        for row, variant in zip(report["results"], manifest["operator_variants"], strict=True):
            assert row.pop("variant") == variant
            if row["outcome"] == "violation":
                assert row["minimized"].pop("variant") == variant
    assert actual == expected


@pytest.mark.parametrize("mode", ["normal", "isolated", "batch"])
def test_completed_imports_only(tmp_path, mode):
    (tmp_path / "indirect_helper.py").write_text("import fractions\n")
    (tmp_path / "raising_helper.py").write_text("raise RuntimeError('load failed')\n")
    (tmp_path / "detector.py").write_text("""
import sys
import json
import indirect_helper

def nested():
    import json as cached
    from math import floor
    try:
        import raising_helper
    except RuntimeError:
        pass
    try:
        import phase9b_absent
    except ImportError:
        pass
    try:
        from decimal import phase9b_absent
    except ImportError:
        pass
    return cached is json and floor(1.5) == 1

def detect(t):
    if not t.events:
        import os
    return nested() and any("error" in e.text.lower() for e in t.events)
""")
    for report in run(tmp_path, mode, "--manifest"):
        observed = report["manifest"]["dependencies"]["observed_imports"]
        assert [r["module"] for r in observed] == ["indirect_helper", "json", "math", "sys"]


@pytest.mark.parametrize("mode", ["normal", "isolated", "batch"])
def test_initialization_failure_and_call_limit(tmp_path, mode):
    source = tmp_path / "detector.py"
    source.write_text(GETTEXT + "\nimport phase9b_absent\n")
    assert run(tmp_path, mode, expected=3) == run(tmp_path, mode, "--manifest", expected=3)
    source.write_text(GETTEXT)
    flags = ("--max-calls", "3")
    assert run(tmp_path, mode, *flags, expected=6) == run(
        tmp_path, mode, *flags, "--manifest", expected=6
    )


def test_custom_spec_is_opaque(tmp_path):
    marker = tmp_path / "touched"
    (tmp_path / "detector.py").write_text(f"""
import sys
import types
accesses = []
class Spec:
    @property
    def loader(self):
        with open({str(marker)!r}, "w"):
            pass
        accesses.append(1)
        return None

helper = types.ModuleType("phase9b_custom")
helper.__spec__ = Spec()
sys.modules[helper.__name__] = helper
import phase9b_custom

def detect(t):
    assert not accesses
    return any("error" in e.text.lower() for e in t.events)
""")
    report, = run(tmp_path, "normal", "--manifest")
    assert not marker.exists()
    rows = report["manifest"]["dependencies"]["observed_imports"]
    assert {"module": "phase9b_custom", "origin": "unknown", "source_sha256": None} in rows


def test_dynamic_import_does_not_export_runtime_data(tmp_path, monkeypatch):
    secret = "phase9b_private_identifier"
    monkeypatch.setenv("PHASE9B_LABEL", secret)
    (tmp_path / "detector.py").write_text("""
import os, sys, types
key = os.environ["PHASE9B_LABEL"]
sys.modules[key] = types.ModuleType(key)
assert __import__(key) is sys.modules[key]
def detect(t):
    return any("error" in e.text.lower() for e in t.events)
""")
    report, = run(tmp_path, "isolated", "--manifest")
    assert secret not in json.dumps(report)
    assert str(tmp_path) not in json.dumps(report)


def test_live_import_dispatch(tmp_path):
    (tmp_path / "detector.py").write_text("""
import builtins
original = builtins.__import__
seen = []
def hook(name, *args, **kwargs):
    seen.append(name)
    return original(name, *args, **kwargs)

def detect(t):
    builtins.__import__ = hook
    try:
        import json
        assert seen[-1] == "json"
    finally:
        builtins.__import__ = original
    return any("error" in e.text.lower() for e in t.events)
""")
    run(tmp_path, "normal", "--manifest")


@pytest.mark.parametrize("tool", ["trace", "profile"])
def test_an_existing_observer_is_never_replaced(tmp_path, tool):
    script = tmp_path / "detector.py"
    script.write_text(f"""
import sys
def detect(t):
    assert sys.get{tool}() is sys.phase9b_observer
    return any("error" in e.text.lower() for e in t.events)
""")
    setup = f"""
import sys
from mutagenx import cli
def observer(frame, event, arg):
    return observer
sys.phase9b_observer = observer
sys.set{tool}(observer)
try:
    result = cli.main(sys.argv[1:])
    assert sys.get{tool}() is observer
finally:
    sys.set{tool}(None)
assert result == 1
"""
    p = subprocess.run([sys.executable, "-c", setup, "run", TRACE, "--manifest",
                        "--detector", f"{script}:detect"], capture_output=True, text=True,
                       env=dict(os.environ, PYTHONPATH=str(Path(cli.__file__).resolve().parents[1])),
                       timeout=15)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["manifest"]["dependencies"]["observed_imports"] == []


def test_observer_stops_after_last_import(tmp_path):
    (tmp_path / "detector.py").write_text("""
import sys

def detect(t):
    assert sys.gettrace() is None
    return any("error" in e.text.lower() for e in t.events)
""")
    run(tmp_path, "normal", "--manifest")


def test_detector_installed_tracer_survives_cleanup(tmp_path):
    source = tmp_path / "detector.py"
    source.write_text("""
import sys
def observer(frame, event, arg):
    return observer
sys.phase9b_observer = observer
sys.settrace(observer)
def detect(t):
    if not t.events:
        import math
    return True
""")
    setup = """
import sys
from mutagenx import cli
assert cli.main(sys.argv[1:]) == 0
assert sys.gettrace() is sys.phase9b_observer
sys.settrace(None)
"""
    p = subprocess.run([sys.executable, "-c", setup, "run", TRACE, "--manifest",
                        "--detector", f"{source}:detect"], capture_output=True, text=True,
                       env=dict(os.environ, PYTHONPATH=str(Path(cli.__file__).resolve().parents[1])),
                       timeout=15)
    assert p.returncode == 0, p.stderr


@pytest.mark.parametrize("operation", ["modify", "remove"])
def test_existing_builtin_lookup(tmp_path, operation):
    change = ("builtins.abs = lambda x: 7\n    assert abs(1) == 7" if operation == "modify"
              else "del builtins.abs\n    assert missing()")
    (tmp_path / "detector.py").write_text(f"""
import builtins
def missing():
    try:
        abs(1)
    except NameError:
        return True
    return False

saved = builtins.abs
try:
    {change}
finally:
    builtins.abs = saved

def detect(t):
    return any("error" in e.text.lower() for e in t.events)
""")
    run(tmp_path, "normal", "--manifest")


def test_unavailable_tracing_and_cleanup(monkeypatch, tmp_path, capsys):
    source = tmp_path / "detector.py"
    source.write_text("""
import json
def detect(t):
    if not t.events:
        import math
    return True
""")
    args = ["run", str(TRACE), "--manifest", "--detector", f"{source}:detect"]
    previous = sys.gettrace()
    assert cli.main([*args, "--max-calls", "0"]) == 6
    assert sys.gettrace() is previous
    capsys.readouterr()
    source.write_text(source.read_text() + "\nraise RuntimeError()")
    assert cli.main(args) == 3
    assert sys.gettrace() is previous
    capsys.readouterr()

    def deny(hook):
        raise RuntimeError("tracing unavailable")

    source.write_text("import json\ndef detect(t): return True")
    monkeypatch.setattr(sys, "settrace", deny)
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["manifest"]["dependencies"]["observed_imports"] == []


def test_other_thread_retains_its_importer_and_trace(tmp_path):
    (tmp_path / "detector.py").write_text("""
import builtins, threading, sys
values = []
def work():
    import fractions
    values.append((sys.gettrace(), __import__ is builtins.__import__))

thread = threading.Thread(target=work)
thread.start()
thread.join()
assert values == [(None, True)]

def detect(t):
    import math
    return any("error" in e.text.lower() for e in t.events)
""")
    report, = run(tmp_path, "normal", "--manifest")
    assert report["manifest"]["dependencies"]["stdlib_names"] == [
        "builtins", "math", "sys", "threading"]
