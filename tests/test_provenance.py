"""Compare observations, candidate distributions and explicit metadata requests."""
import builtins
from hashlib import sha256
from importlib import metadata
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from mutagenx import cli, provenance

ROOT = Path(__file__).resolve().parents[1]
TRACE = ROOT / "examples/trace.json"


def invoke(tmp_path, *options):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((
        str(Path(cli.__file__).resolve().parents[1]), str(tmp_path))),
        DO_NOT_EXPORT="private-env-value")
    return subprocess.run(
        [sys.executable, "-B", "-m", "mutagenx", "run", TRACE,
         "--detector", f"{tmp_path / 'detector.py'}:detect", *options],
        env=env, capture_output=True, text=True, timeout=15,
    )


@pytest.mark.parametrize("mode", [(), ("--isolate",)])
def test_direct_cached_local_and_runtime_imports(tmp_path, mode):
    helper = tmp_path / "phase9_helper.py"
    helper.write_bytes(b"flag=True\n# private-source-value\n")
    (tmp_path / "never_import.py").write_text("raise AssertionError('not a dependency')")
    (tmp_path / "detector.py").write_text("""
import json
import phase9_helper
def detect(t):
    import math
    import phase9_helper
    if False:
        import never_import
    return phase9_helper.flag
""")
    flags = [*mode, "--manifest", "--dependency", "NEVER_import", "--dependency", "never.import"]
    first = invoke(tmp_path, *flags)
    assert first.returncode == 0 and not first.stderr
    assert first.stdout == invoke(tmp_path, *flags).stdout
    assert all(secret not in first.stdout for secret in
               [str(tmp_path), "private-env-value", "private-source-value", "DO_NOT_EXPORT"])
    deps = json.loads(first.stdout)["manifest"]["dependencies"]
    rows = deps["observed_imports"]
    assert [row["module"] for row in rows] == ["json", "math", "phase9_helper"]
    assert rows[-1] == {"module": "phase9_helper", "origin": "source",
                        "source_sha256": sha256(helper.read_bytes()).hexdigest()}
    assert deps["schema_version"] == 1
    assert deps["stdlib_names"] == ["json", "math"]
    assert deps["declared_distributions"] == ["never-import"]
    assert deps["installed_versions"] == {"never-import": None}
    assert deps["distribution_candidates"] == {"phase9_helper": []}
    helper.write_bytes(b"flag=True\n# changed\n")
    changed = json.loads(invoke(tmp_path, *flags).stdout)["manifest"]["dependencies"]
    assert changed != deps
    rows[-1]["source_sha256"] = sha256(helper.read_bytes()).hexdigest()
    assert changed == deps


def test_metadata_does_not_import_candidates(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(tmp_path))
    marker = tmp_path / "side_effect"
    (tmp_path / "phase9_unused.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).touch()")
    (tmp_path / "phase9_shared.py").write_text("flag = True")
    source = tmp_path / "detect.py"
    source.write_text("import phase9_shared\ndef detect(t): return phase9_shared.flag")
    versions = {"phase9-alpha": "1.5", "phase9-unused": "1.1", "phase9-beta": "2.0"}
    monkeypatch.setattr(metadata, "packages_distributions", lambda: {
        "phase9_shared": ["Phase9_Beta", "phase9-alpha", "phase9.beta", "https://user:pwd@host"]
    })
    monkeypatch.setattr(metadata, "version", versions.__getitem__)
    original = builtins.__import__

    def run():
        assert cli.main(["run", str(TRACE), "--detector", f"{source}:detect",
                         "--manifest", "--dependency", "phase9-unused"]) == 0
        return json.loads(capsys.readouterr().out)["manifest"]["dependencies"]

    try:
        first = run()
        assert run() == first
        assert first["distribution_candidates"] == {"phase9_shared": ["phase9-alpha", "phase9-beta"]}
        assert first["installed_versions"] == versions
        versions["phase9-alpha"] = "2.1"
        assert run() != first
        versions["phase9-unused"] = "1.2+https://user:pwd@host"
        assert run()["installed_versions"]["phase9-unused"] is None
        assert builtins.__import__ is original and not marker.exists()
    finally:
        sys.modules.pop("phase9_shared", None)


def test_missing_metadata_and_no_discovery_without_manifest(monkeypatch, capsys):
    def broken():
        raise OSError("private metadata location")

    rows = [{"module": "absent_module", "source_sha256": None, "origin": "unknown"}]
    monkeypatch.setattr(metadata, "packages_distributions", broken)
    assert provenance.dependencies(rows, [])["distribution_candidates"] == {"absent_module": []}
    monkeypatch.setattr(provenance, "dependencies", pytest.fail)
    monkeypatch.setattr(provenance, "observe_imports", pytest.fail)
    source = ROOT / "examples/synthetic/detectors.py"
    assert cli.main(["run", str(TRACE), "--de", f"{source}:recorded_error"]) == 0
    assert "dependencies" not in capsys.readouterr().out


@pytest.mark.parametrize("value", ["", "x==2", "https://user:pw@host/", "foo bar", "/private/x",
                                   ".", "pkg[dev]", "a"*129, "é", "p\n"])
def test_reject_unsafe_distribution_names(tmp_path, value):
    result = invoke(tmp_path, "--manifest", "--dependency", value)
    assert result.returncode == 2 and not result.stdout
    assert "bare distribution name" in result.stderr
    assert "user:pw" not in result.stderr


def test_declaration_requires_manifest(tmp_path):
    result = invoke(tmp_path, "--dependency", "mutagnx")
    assert result.returncode == 2 and "requires --manifest" in result.stderr


def test_batch_variant_identity_and_imports(tmp_path, capsys):
    source = tmp_path / "detector.py"
    source.write_text("import json\ndef detect(t): return any(e.text.startswith('Error:') for e in t.events)")
    report = tmp_path / "report.json"
    assert cli.main(["batch", str(TRACE), str(TRACE), "--manifest", "--dependency", "phase9-absent",
                     "--minimize", "--jobs", "2", "--report", str(report),
                     "--detector", f"{source}:detect"]) == 1
    for i, run in enumerate(json.loads(report.read_bytes())["runs"]):
        assert run["index"] == i
        m = run["report"]["manifest"]
        assert m["dependencies"]["stdlib_names"] == ["json"]
        assert m["dependencies"]["installed_versions"] == {"phase9-absent": None}
        assert m["operator_variants"] == ["file-not-found-exception.v1", "fresh-prefix.v1"]
        rows = run["report"]["results"]
        assert [row["variant"] for row in rows] == m["operator_variants"]
        assert rows[0]["minimized"]["variant"] == rows[0]["variant"]
    assert [r["index"] for r in json.loads(capsys.readouterr().out)["runs"]] == [0, 1]
