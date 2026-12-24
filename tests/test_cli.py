"""Process-level CLI contracts and fault injection at the report boundary."""
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import py_compile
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


@pytest.mark.parametrize("warm", [False, True], ids=["cold", "warm"])
def test_same_timestamp_source_edit(tmp_path, warm):
    source = tmp_path / "local.py"
    cache = Path(importlib.util.cache_from_source(str(source)))
    args = ("run", TRACE, "--detector", f"{source}:detect", "--directional-any-error")

    def write(tag):
        source.write_text(f'def detect(t): return any(e.status == "{tag}" for e in t.events)\n')
        os.utime(source, (1700000000, 1700000000))
        return source.stat()

    first = write("error")
    if warm:
        py_compile.compile(str(source), doraise=True,
                           invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    cached = cache.read_bytes() if warm else None
    assert invoke(*args).returncode == 0
    second = write("okay!")
    assert (second.st_size, second.st_mtime_ns) == (first.st_size, first.st_mtime_ns)
    process = invoke(*args)
    assert process.returncode == 1
    assert json.loads(process.stdout)["violation"] == 1
    assert not process.stderr
    assert (cache.read_bytes() if cache.exists() else None) == cached


@pytest.mark.parametrize("edited", [b"def detect(:", b"def other(t): return True"])
def test_cached_callable_cannot_mask_source_errors(tmp_path, edited):
    source = tmp_path / "local.py"
    valid = b"def detect(t): return True\n"
    source.write_bytes(valid)
    os.utime(source, (1700000000, 1700000000))
    py_compile.compile(str(source), doraise=True,
                       invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    source.write_bytes(edited.ljust(len(valid)))
    os.utime(source, (1700000000, 1700000000))
    process = invoke("run", TRACE, "--detector", f"{source}:detect")
    assert process.returncode == 3
    assert process.stderr == "Error: cannot load detector\n"
    assert not process.stdout


def test_detector_source_snapshot_and_module_metadata(tmp_path, monkeypatch):
    source = tmp_path / "local.py"
    source.write_bytes(
        b"# coding: latin-1\n"
        b"def detect(t) -> bool:\n"
        b"    return ('caf\xe9' == 'caf\\u00e9' and __name__ == '_user_detector'\n"
        b"            and __file__ == __spec__.origin and __loader__ is __spec__.loader\n"
        b"            and __package__ == __spec__.parent)\n"
    )
    reads = []
    read_bytes = Path.read_bytes

    def read_then_edit(path):
        data = read_bytes(path)
        if path == source:
            reads.append(path)
            source.write_text("def detect(t): return False\n")
        return data

    monkeypatch.setattr(Path, "read_bytes", read_then_edit)
    detect = cli.load_detector(f"{source}:detect")
    assert reads == [source]
    assert detect(Trace(())) is True
    assert detect.__annotations__["return"] is bool
    assert detect.__code__.co_filename == str(source)
    assert cli.load_detector(f"{source}:detect")(Trace(())) is False


def test_dataclass_detector_with_postponed_annotations(tmp_path):
    source = tmp_path / "detector.py"
    source.write_text(
        "from __future__ import annotations\n"
        "from dataclasses import dataclass\n"
        "@dataclass\n"
        "class Config:\n"
        "    status: str = 'error'\n"
        "def detect(trace):\n"
        "    return any(e.status == Config().status for e in trace.events)\n"
    )
    process = invoke("run", TRACE, "--detector", f"{source}:detect", "--directional-any-error")
    assert process.returncode == 0
    assert not process.stderr
    assert json.loads(process.stdout)["pass"] == 1


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("fails", [False, True])
def test_detector_registration_is_scoped_to_loading(tmp_path, monkeypatch, existing, fails):
    name = "_user_detector"
    if existing:
        monkeypatch.setitem(sys.modules, name, cli)
    else:
        monkeypatch.delitem(sys.modules, name, raising=False)
    source = tmp_path / "detector.py"
    source.write_text(
        "import sys\n"
        "assert vars(sys.modules[__name__]) is globals()\n"
        + ("raise RuntimeError('initialization failed')\n" if fails else "def detect(t): return True\n")
    )
    if fails:
        with pytest.raises(RuntimeError, match="initialization failed"):
            cli.load_detector(f"{source}:detect")
    else:
        assert cli.load_detector(f"{source}:detect")(Trace(())) is True
    if existing:
        assert sys.modules[name] is cli
    else:
        assert name not in sys.modules


@pytest.mark.parametrize("suffix", [".pyc", ".txt", ".so", ""])
def test_unsupported_detector_format(tmp_path, suffix):
    source = tmp_path / "source.py"
    source.write_text("raise SystemExit(17)\n")
    other = tmp_path / f"detector{suffix}"
    if suffix == ".pyc":
        py_compile.compile(str(source), cfile=str(other), doraise=True)
    else:
        other.write_bytes(source.read_bytes())
    process = invoke("run", TRACE, "--detector", f"{other}:detect")
    assert process.returncode == 3
    assert process.stderr == "Error: cannot load detector\n"
    assert not process.stdout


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


@pytest.mark.parametrize("input_name", ["trace.json", "detector.py"])
@pytest.mark.parametrize("alias", ["identical", "relative", "normalized", "symlink", "hardlink"])
def test_report_collision_precedes_module_execution(tmp_path, monkeypatch, input_name, alias):
    monkeypatch.chdir(tmp_path)
    trace = tmp_path / "trace.json"
    detector = tmp_path / "detector.py"
    trace.write_bytes(Path(TRACE).read_bytes())
    detector.write_text(
        "from pathlib import Path\n"
        "Path('initialized').touch()\n"
        "def detect(t):\n"
        "    Path('called').touch()\n"
        "    return True\n"
    )
    original = trace.read_bytes(), detector.read_bytes()
    protected = tmp_path / input_name
    report = protected
    if alias == "relative":
        report = Path(input_name)
    elif alias == "normalized":
        (tmp_path / "sub").mkdir()
        report = tmp_path / "sub" / ".." / input_name
    elif alias in ("symlink", "hardlink"):
        report = tmp_path / "alias"
        try:
            if alias == "symlink":
                report.symlink_to(input_name)
            else:
                report.hardlink_to(protected)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"cannot create {alias}: {exc}")

    before = set(tmp_path.iterdir())
    process = invoke("run", trace, "--detector", f"{detector}:detect", "--report", report)
    assert process.returncode == 4
    assert process.stderr == "Error: cannot write report\n"
    assert not process.stdout
    assert (trace.read_bytes(), detector.read_bytes()) == original
    assert report.samefile(protected)
    assert report.is_symlink() == (alias == "symlink")
    assert set(tmp_path.iterdir()) == before


def test_relative_report_stays_in_original_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "other").mkdir()
    detector = tmp_path / "detector.py"
    detector.write_text("import os\nos.chdir('other')\ndef detect(t): return True\n")
    process = invoke("run", TRACE, "--detector", "detector.py:detect", "--report", "report.json")
    assert process.returncode == 0
    assert json.loads((tmp_path / "report.json").read_bytes())["summary"] == json.loads(process.stdout)
    assert not (tmp_path / "other" / "report.json").exists()


@pytest.mark.parametrize("input_name", ["trace.json", "detector.py"])
def test_recheck_collision_after_temporary_file_close(tmp_path, monkeypatch, capsys, input_name):
    trace = tmp_path / "trace.json"
    trace.write_bytes(Path(TRACE).read_bytes())
    detector = tmp_path / "detector.py"
    detector.write_text("def detect(t): return True\n")
    protected = tmp_path / input_name
    original = protected.read_bytes()
    report = tmp_path / "report.json"
    temporary_file = cli.NamedTemporaryFile
    created = []

    @contextmanager
    def link_before_replace(**kwargs):
        with temporary_file(**kwargs) as stream:
            created.append(Path(stream.name))
            yield stream
        report.hardlink_to(protected)

    monkeypatch.setattr(cli, "NamedTemporaryFile", link_before_replace)
    code = cli.main(["run", str(trace), "--detector", f"{detector}:detect",
                     "--report", str(report)])
    assert code == 4
    streams = capsys.readouterr()
    assert streams.err == "Error: cannot write report\n"
    assert not streams.out
    assert report.samefile(protected)
    assert protected.read_bytes() == original
    assert len(created) == 1 and not created[0].exists()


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


def test_strategy_selection_and_replay(tmp_path):
    args = ["run", TRACE, "--detector", BRITTLE]
    assert invoke(*args, "--strategy", "ddmin").returncode == 2
    assert invoke(*args, "--minimize", "--strategy", "other").returncode == 2
    args.extend(["--minimize", "--stats", "--manifest"])
    default = invoke(*args)
    assert default.returncode == 1
    assert invoke(*args, "--strategy", "greedy").stdout == default.stdout
    report = tmp_path / "result.json"
    for flags in (args, args[:5]):
        proc = invoke(*flags, "--strategy", "ddmin", "--report", str(report))
        assert proc.returncode == 1
        data = json.loads(report.read_text())
        assert len(data["results"][0]["minimized"]["original"]["events"]) == 2
        if "--manifest" in flags:
            assert data["manifest"]["configuration"]["strategy"] == "ddmin"
            assert data["stats"]["strategy"] == "ddmin"


@pytest.mark.parametrize("flags", [[], ["--stats"], ["--manifest"], ["--stats", "--manifest"]])
def test_cli_strategy_changes_witness(tmp_path, flags):
    # Either context deletion alone reverses the verdicts. Only ddmin can
    # delete both messages together while preserving the original polarity.
    trace = tmp_path / "trace.json"
    data = json.loads(Path(TRACE).read_text())
    events = data["events"]
    events.insert(0, events.pop())
    trace.write_text(json.dumps(data))
    detector = tmp_path / "detector.py"
    detector.write_text(
        'def detect(t):\n'
        '    error = any(e.text == "Error: file not found" for e in t.events)\n'
        '    return error != (len(t.events) == 3)\n'
    )
    for strategy, expected in (("greedy", ["note", "context", "call", "result"]),
                               ("ddmin", ["call", "result"])):
        report = tmp_path / f"{strategy}.json"
        proc = invoke("run", str(trace), "--detector", f"{detector}:detect",
                      "--minimize", "--max-checks", "4", "--strategy", strategy,
                      "--report", str(report), *flags)
        assert proc.returncode == 1, proc.stderr
        row = json.loads(report.read_text())["results"][0]["minimized"]
        assert [e["id"] for e in row["original"]["events"]] == expected
        assert (row["before"], row["after"], row["outcome"]) == (True, False, "violation")


@pytest.mark.parametrize("alias", ["--s", "--st"])
def test_stats_abbreviations(alias):
    args = ["run", TRACE, "--detector", ROBUST]
    proc = invoke(*args, alias)
    assert proc.returncode == 0
    assert proc.stdout == invoke(*args, "--stats").stdout
