"""Process-level CLI contracts and fault injection at the report boundary."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from mutagenx import ErrorWording, Result, Trace, cli, engine, verify

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TRACE = str(EXAMPLES / "trace.json")
ROBUST = f"{EXAMPLES / 'detector.py'}:robust"
BRITTLE = f"{EXAMPLES / 'detector.py'}:brittle"


def invoke(*args):
    # Use the same source tree or installed wheel that pytest imported.
    env = dict(os.environ, PYTHONPATH=str(Path(cli.__file__).resolve().parents[1]))
    return subprocess.run([sys.executable, "-m", "mutagenx", *args], env=env,
                          capture_output=True, text=True, check=False)


def test_check():
    process = invoke("check", TRACE)
    assert process.returncode == 0
    assert process.stdout == "Valid trace: 4 events\n"
    assert not process.stderr


@pytest.mark.parametrize("detector, flags, code, passes, violations", [
    (ROBUST, ["--any-error-contract"], 0, 3, 0),
    (BRITTLE, ["--minimize"], 1, 1, 1),
])
def test_verification_replaces_report(tmp_path, detector, flags, code, passes, violations):
    report = tmp_path / "report.json"
    report.write_bytes(b"previous report")
    process = invoke("run", TRACE, "--detector", detector, "--report", report, *flags)
    assert process.returncode == code
    assert not process.stderr
    summary = {"total": passes + violations, "pass": passes, "violation": violations,
               "unresolved": 0, "pass_rate": passes / (passes + violations)}
    assert process.stdout == json.dumps(summary, indent=2) + "\n"
    assert json.loads(report.read_bytes())["summary"] == summary
    assert list(tmp_path.iterdir()) == [report]
    if detector == BRITTLE:
        assert report.read_bytes() == (EXAMPLES / "brittle-report.json").read_bytes()


def test_directional_report_with_diagnostics_and_coverage(tmp_path):
    report = tmp_path / "report.json"
    process = invoke("run", TRACE, "--detector", ROBUST, "--directional-any-error",
                     "--coverage", "--diagnostics", "--minimize", "--report", report)
    assert process.returncode == 0
    assert not process.stderr
    data = json.loads(report.read_bytes())
    row, = data.pop("results")
    assert json.loads(process.stdout) == data
    assert data["coverage"]["generated_mutations"] == 1
    assert row["evidence_status"] == "validated"
    assert row["diagnostics"]["original"]["verdict"] is True
    assert row["diagnostics"]["mutant"]["verdict"] is False


def test_no_applicable_cases(tmp_path):
    trace = tmp_path / "empty.json"
    trace.write_text('{"schema_version":1,"events":[]}')
    process = invoke("run", trace, "--detector", ROBUST, "--coverage", "--diagnostics")
    assert process.returncode == 2
    assert not process.stderr
    data = json.loads(process.stdout)
    assert data["results"] == []
    assert data["summary"]["pass_rate"] is None
    assert data["coverage"]["applicable_operators"] == 0


@pytest.mark.parametrize("body, expected", [
    ("    return None", (0, 0, 3)),
    ("    raise RuntimeError('sensitive detail')", (0, 0, 3)),
    ("""    if trace.events[0].id != 'context':
        return None
    return any(e.text == 'Error: file not found' for e in trace.events)""", (1, 1, 1)),
])
def test_unresolved_precedes_violations(tmp_path, body, expected):
    detector = tmp_path / "detector.py"
    detector.write_text(f"def detect(trace):\n{body}\n")
    process = invoke("run", TRACE, "--detector", f"{detector}:detect",
                     "--any-error-contract", "--diagnostics")
    assert process.returncode == 2
    assert not process.stderr
    assert "sensitive detail" not in process.stdout
    summary = json.loads(process.stdout)["summary"]
    assert (summary["pass"], summary["violation"], summary["unresolved"]) == expected


@pytest.mark.parametrize("content", [
    None, b"{", b"[]", b"\xff", b'{"schema_version":1,"events":[{}]}',
    b'{"schema_version":1,"events":[{"id":"x","kind":"sensitive detail"}]}',
])
def test_invalid_input_precedes_loading(tmp_path, content):
    trace = tmp_path / "trace.json"
    if content is not None:
        trace.write_bytes(content)
    process = invoke("run", trace, "--detector", f"{tmp_path / 'absent.py'}:detect")
    assert process.returncode == 2
    assert not process.stdout
    assert process.stderr == "Error: cannot read or validate trace\n"


@pytest.mark.parametrize("args", [
    [], ["run", TRACE], ["run", TRACE, "--detector", "missing-separator"],
    ["run", TRACE, "--detector", ":missing_file"],
    ["run", TRACE, "--detector", "missing_function.py:"],
    ["run", TRACE, "--detector", ROBUST, "--any-error-contract", "--directional-any-error"],
])
def test_invalid_arguments(args):
    process = invoke(*args)
    assert process.returncode == 2
    assert not process.stdout
    assert process.stderr and "Traceback" not in process.stderr


@pytest.mark.parametrize("source", [
    None,
    "def other(t): return True",
    "detect = 42",
    "raise RuntimeError('sensitive detail')",
    "raise ImportError('sensitive detail')",
    "from mutagenx.cli import load_detector\nload_detector('invalid')",
    "import missing_mutagenx_test_dependency",
    "def detect(: # sensitive detail",
    "def __getattr__(name): raise ValueError('sensitive detail')",
])
def test_loading_failure_preserves_report_and_redacts_errors(tmp_path, source):
    detector = tmp_path / "detector.py"
    if source is not None:
        detector.write_text(source)
    report = tmp_path / "report.json"
    report.write_bytes(b"old report")
    process = invoke("run", TRACE, "--detector", f"{detector}:detect",
                     "--diagnostics", "--report", report)
    assert process.returncode == 3
    assert not process.stdout
    assert process.stderr == "Error: cannot load detector\n"
    assert report.read_bytes() == b"old report"


@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit])
def test_module_initialization_control_flow_propagates(tmp_path, error):
    detector = tmp_path / "detector.py"
    detector.write_text(f"raise {error.__name__}(17)")
    with pytest.raises(error) as raised:
        cli.main(["run", TRACE, "--detector", f"{detector}:detect"])
    assert raised.value.args == (17,)


@pytest.mark.parametrize("target, flags", [
    ("verify", []),
    ("verify_with_coverage", ["--coverage"]),
    ("summarize", []),
    ("minimize", ["--minimize"]),
    ("to_dict", ["--diagnostics"]),
])
def test_internal_failure_prevents_publication(tmp_path, monkeypatch, capsys, target, flags):
    report = tmp_path / "report.json"
    report.write_bytes(b"previous report")

    def fail(*args, **kwargs):
        raise RuntimeError("sensitive detail")

    monkeypatch.setattr(Result if target == "to_dict" else cli, target, fail)
    code = cli.main(["run", TRACE, "--detector", BRITTLE, "--report", str(report), *flags])
    assert code == cli.ExitCode.INTERNAL_FAILURE == 5
    streams = capsys.readouterr()
    assert not streams.out
    assert streams.err == "Error: internal verification failure\n"
    assert report.read_bytes() == b"previous report"
    assert list(tmp_path.iterdir()) == [report]


def test_only_cli_converts_engine_failure_to_exit_code(monkeypatch, capsys):
    def fail(*args):
        raise RuntimeError("engine detail")

    monkeypatch.setattr(engine, "evaluate", fail)
    with pytest.raises(RuntimeError, match="engine detail"):
        verify(lambda _: True, Trace.load(TRACE), [ErrorWording()])
    assert cli.main(["run", TRACE, "--detector", ROBUST]) == 5
    streams = capsys.readouterr()
    assert not streams.out
    assert streams.err == "Error: internal verification failure\n"


@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit])
def test_verification_control_flow_propagates(monkeypatch, error):
    def interrupt(*args):
        raise error(17)

    monkeypatch.setattr(cli, "verify", interrupt)
    with pytest.raises(error) as raised:
        cli.main(["run", TRACE, "--detector", ROBUST])
    assert raised.value.args == (17,)


def test_report_replaces_symbolic_link_without_changing_target(tmp_path):
    target = tmp_path / "target.json"
    target.write_bytes(b"original bytes")
    report = tmp_path / "report.json"
    try:
        report.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"cannot create symbolic link: {exc}")
    process = invoke("run", TRACE, "--detector", ROBUST, "--report", report)
    assert process.returncode == 0
    assert not report.is_symlink()
    assert json.loads(report.read_bytes())["summary"] == json.loads(process.stdout)
    assert target.read_bytes() == b"original bytes"


@pytest.mark.parametrize("detector", [ROBUST, BRITTLE, "abstain"])
def test_report_creation_failure_overrides_verification(tmp_path, detector):
    if detector == "abstain":
        source = tmp_path / "detector.py"
        source.write_text("def abstain(t): return None")
        detector = f"{source}:abstain"
    report = tmp_path / "missing" / "report.json"
    process = invoke("run", TRACE, "--detector", detector, "--coverage",
                     "--diagnostics", "--minimize", "--report", report)
    assert process.returncode == 4
    assert not process.stdout
    assert process.stderr == "Error: cannot write report\n"
    assert not report.parent.exists()


def test_cannot_replace_directory(tmp_path):
    directory = tmp_path / "report"
    directory.mkdir()
    process = invoke("run", TRACE, "--detector", ROBUST, "--report", directory)
    assert process.returncode == 4
    assert not process.stdout
    assert process.stderr == "Error: cannot write report\n"
    assert directory.is_dir()
    assert list(tmp_path.iterdir()) == [directory]


@pytest.mark.parametrize("failure", ["serialize", "write", "short_write", "close", "replace"])
def test_atomic_failure_preserves_previous_bytes(tmp_path, monkeypatch, capsys, failure):
    report = tmp_path / "report.json"
    report.write_bytes(b"original bytes")
    temporary_file = cli.NamedTemporaryFile
    created = []
    replacements = []

    def fail(*args, **kwargs):
        raise OSError("sensitive detail")

    @contextmanager
    def open_temporary(**kwargs):
        with temporary_file(**kwargs) as stream:
            created.append(Path(stream.name))
            write = stream.write

            def partial_write(payload):
                count = write(payload[:10])
                if failure == "write":
                    fail()
                return count

            if failure in ("short_write", "write"):
                stream.write = partial_write
            yield stream
        if failure == "close":
            fail()

    def replace(source, destination):
        replacements.append((Path(source).read_bytes(), Path(destination).read_bytes()))
        fail()

    if failure == "serialize":
        dumps = json.dumps

        def serialize(data, **kwargs):
            if "results" in data:
                raise TypeError("sensitive detail")
            return dumps(data, **kwargs)

        monkeypatch.setattr(cli.json, "dumps", serialize)
    monkeypatch.setattr(cli, "NamedTemporaryFile", open_temporary)
    monkeypatch.setattr(cli.os, "replace", replace)
    assert cli.main(["run", TRACE, "--detector", BRITTLE, "--minimize",
                     "--report", str(report)]) == 4
    streams = capsys.readouterr()
    assert not streams.out
    assert streams.err == "Error: cannot write report\n"
    assert report.read_bytes() == b"original bytes"
    assert list(tmp_path.iterdir()) == [report]
    assert [p.parent for p in created] == ([] if failure == "serialize" else [tmp_path])
    if failure == "replace":
        assert replacements == [((EXAMPLES / "brittle-report.json").read_bytes(), b"original bytes")]
    else:
        assert not replacements


@pytest.mark.parametrize("raw", [
    b'{"schema_version":true,"events":[]}',
    b'{"schema_version":1.0,"events":[]}',
    b'{"schema_version":1,"events":[],"events":[]}',
    b'{"schema_version":1,"events":[{"id":"a","kind":"message","kind":"final"}]}',
    b'{"schema_version":1,"events":[],"sensitive":NaN}',
])
def test_strict_decoding_prevents_module_initialization(tmp_path, raw):
    path = tmp_path / "trace.json"
    path.write_bytes(raw)
    module = tmp_path / "marker.py"
    module.write_text("raise SystemExit(17)")
    for args in [("check", path), ("run", path, "--detector", f"{module}:detect")]:
        process = invoke(*args)
        assert process.returncode == 2
        assert process.stdout == ""
        assert process.stderr == "Error: cannot read or validate trace\n"
