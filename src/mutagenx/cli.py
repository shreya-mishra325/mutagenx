"""Local CLI for explicitly trusted Python detector functions."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import sys
from dataclasses import asdict
from enum import IntEnum
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import (
    DirectionalResolveSingleError, ErrorWording, Operator, RenameIDs, ResolveSingleError,
    Trace, __version__, minimize, minimize_with_stats, summarize, verify, verify_with_coverage,
)
from .engine import Detector
from .minimize import DEFAULT_MAX_CHECKS


class ExitCode(IntEnum):
    """Process status for a completed CLI command."""

    SUCCESS = 0
    VIOLATION = 1
    INVALID_OR_UNRESOLVED = 2
    DETECTOR_LOAD_FAILURE = 3
    REPORT_FAILURE = 4
    INTERNAL_FAILURE = 5


def _detector_spec(spec: str) -> str:
    if not all(spec.rpartition(":")):
        raise argparse.ArgumentTypeError("expected path/to/detector.py:function")
    return spec


def load_detector(spec: str) -> Detector:
    """Execute one snapshot of a trusted .py file and look up its detector."""
    return _load_detector_snapshot(spec)[0]


def _load_detector_snapshot(spec: str) -> tuple[Detector, bytes]:
    path, sep, name = spec.rpartition(":")
    if not sep or not path or not name:
        raise ValueError("use path/to/detector.py:function")
    source = Path(path)
    if source.suffix != ".py":
        raise ValueError("expected a .py source file")
    module_spec = importlib.util.spec_from_file_location("_user_detector", path)
    if module_spec is None or module_spec.loader is None:
        raise ValueError("cannot load detector")
    module = importlib.util.module_from_spec(module_spec)
    # Compile bytes directly so Python handles encoding declarations but never reads a .pyc.
    snapshot = source.read_bytes()
    code = compile(snapshot, module.__file__, "exec", dont_inherit=True)
    # Dataclasses can consult sys.modules while resolving postponed annotations.
    missing = object()
    previous = sys.modules.get(module_spec.name, missing)
    sys.modules[module_spec.name] = module
    try:
        exec(code, module.__dict__)
        detector = getattr(module, name)
        if not callable(detector):
            raise ValueError("detector is not callable")
        return detector, snapshot
    finally:
        if previous is missing:
            sys.modules.pop(module_spec.name, None)
        else:
            sys.modules[module_spec.name] = previous


def _manifest(
    args: argparse.Namespace, trace: Trace, raw: bytes, source: bytes
) -> dict:
    """Record input identities from the decoded and compiled snapshots only."""
    canonical = json.dumps(trace.to_dict(), sort_keys=True, ensure_ascii=True,
                           separators=(",", ":")).encode("ascii")
    return {
        "schema_version": 1,
        "mutagenx_version": __version__,
        "python_version": platform.python_version(),
        "trace": {"raw_sha256": sha256(raw).hexdigest(),
                  "canonical_sha256": sha256(canonical).hexdigest()},
        "detector": {"source_sha256": sha256(source).hexdigest(),
                     "callable": args.detector.rpartition(":")[2]},
        "configuration": {
            **({"strategy": "ddmin"} if args.strategy == "ddmin" else {}),
            "minimize": args.minimize, "max_checks": args.max_checks,
            "coverage": args.coverage, "diagnostics": args.diagnostics, "stats": args.stats,
        },
    }


def _check_report_destination(path: Path, inputs: tuple[Path, Path]) -> None:
    """Reject input aliases without following the final link for publication."""
    destination = path.resolve()
    for source in inputs:
        if destination == source.resolve():
            raise ValueError("report destination aliases an input")
        try:
            if path.samefile(source):
                raise ValueError("report destination is a hard link to an input")
        except FileNotFoundError:
            # A new report has no file identity. Missing detectors fail during loading.
            continue


def _write_report(path: Path, report: dict, inputs: tuple[Path, Path]) -> None:
    """Publish a complete JSON report by replacing the destination after close."""
    payload = json.dumps(report, indent=2) + "\n"
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                delete=False) as stream:
            temporary = Path(stream.name)
            if stream.write(payload) != len(payload):
                raise OSError("incomplete report write")
        _check_report_destination(path, inputs)
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _evaluate_run(
    args: argparse.Namespace, trace: Trace, detector: Detector, manifest: dict | None
) -> tuple[dict, dict, ExitCode]:
    """Prepare the report, stdout content and verification status before publication."""
    ops: list[Operator] = [ErrorWording(), RenameIDs()]
    if args.directional_any_error:
        ops = [DirectionalResolveSingleError()]
    elif args.any_error_contract:
        ops.append(ResolveSingleError())
    if manifest is not None:
        manifest["operators"] = [op.name for op in ops]
    coverage = None
    if args.coverage:
        results, coverage = verify_with_coverage(detector, trace, ops)
    else:
        results = verify(detector, trace, ops)
    summary = summarize(results)
    header = {"summary": summary}
    if coverage is not None:
        header["coverage"] = coverage
    rows = []
    searches = []
    for index, result in enumerate(results):
        row = result.to_dict(diagnostics=args.diagnostics)
        if args.minimize and result.outcome == "violation":
            op = next(op for op in ops if op.name == result.mutation.operator)
            options = {"max_checks": args.max_checks, "strategy": args.strategy}
            if args.stats or manifest is not None:
                reduced, work = minimize_with_stats(detector, result, op, **options)
                searches.append({"result_index": index, **asdict(work)})
            else:
                reduced = minimize(detector, result, op, **options)
            row["minimized"] = reduced.to_dict(diagnostics=args.diagnostics)
        rows.append(row)
    if not results or summary["unresolved"]:
        status = ExitCode.INVALID_OR_UNRESOLVED
        outcome = "unresolved"
        reason = "unresolved_cases" if results else "no_cases"
    elif summary["violation"]:
        status = ExitCode.VIOLATION
        outcome, reason = "violation", "violations_found"
    else:
        status = ExitCode.SUCCESS
        outcome, reason = "pass", "all_passed"
    if manifest is not None:
        manifest["execution"] = {
            "outcome": outcome, "exit_code": int(status), "stop_reason": reason,
            "reductions": [{"result_index": s["result_index"], "stop_reason": s["stop_reason"]}
                           for s in searches],
        }
        header["manifest"] = manifest
    if args.stats:
        header["stats"] = {
            **({"strategy": "ddmin"} if args.strategy == "ddmin" else {}),
            "verification_detector_calls": sum(r.detector_calls for r in results),
            "minimization_detector_calls": sum(s["detector_calls"] for s in searches),
            "reductions": searches,
        }
    report = {**header, "results": rows}
    output = header if args.coverage or args.stats or args.manifest else summary
    if args.diagnostics and not args.report:
        output = report
    return report, output, status


def _budget(value: str) -> int:
    if not value.isascii() or not value.isdecimal():
        raise argparse.ArgumentTypeError("expected a nonnegative integer")
    return int(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mutagenx", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="validate a trace")
    check.add_argument("trace")
    run = sub.add_parser("run", help="verify a trusted detector")
    run.add_argument("trace")
    run.add_argument("--detector", type=_detector_spec, required=True,
                     help="trusted file.py:function; executes Python code")
    run.add_argument("--report", type=Path, help="JSON output distinct from both input files")
    run.add_argument("--coverage", action="store_true",
                     help="include operator applicability and evaluation counts")
    run.add_argument("--diagnostics", action="store_true",
                     help="include detector execution details, printing the full report "
                          "including traces to stdout if --report is omitted")
    run.add_argument("--minimize", action="store_true")
    run.add_argument("--strategy", choices=("greedy", "ddmin"),
                     help="reduction strategy for --minimize (default greedy)")
    run.add_argument("--max-checks", type=_budget, metavar="N",
                     help=f"deletions per violation with --minimize (default {DEFAULT_MAX_CHECKS})")
    run.add_argument("--manifest", action="store_true", help="include input hashes and run metadata")
    run.add_argument("--stats", action="store_true", help="include detector calls and reduction work")
    # These unambiguous prefixes of --stats predate --strategy.
    run.add_argument("--s", "--st", dest="stats", action="store_true", help=argparse.SUPPRESS)
    contracts = run.add_mutually_exclusive_group()
    contracts.add_argument("--any-error-contract", action="store_true",
                           help="add the relative any-tool-error sensitivity test")
    contracts.add_argument("--directional-any-error", action="store_true",
                           help="run only the status-backed check for removing a recorded error")
    args = parser.parse_args(argv)
    if args.command == "run":
        if args.strategy is not None and not args.minimize:
            parser.error("--strategy requires --minimize")
        args.strategy = args.strategy or "greedy"
        if args.max_checks is not None and not args.minimize:
            parser.error("--max-checks requires --minimize")
        if args.max_checks is None:
            args.max_checks = DEFAULT_MAX_CHECKS
    try:
        raw = Path(args.trace).read_bytes()
        trace = Trace.from_bytes(raw)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError):
        print("Error: cannot read or validate trace", file=sys.stderr)
        return ExitCode.INVALID_OR_UNRESOLVED
    if args.command == "check":
        print(f"Valid trace: {len(trace.events)} events")
        return ExitCode.SUCCESS

    report_path = args.report
    if report_path is not None:
        try:
            # Anchor relative paths before trusted detector code can change directories.
            report_path = report_path.absolute()
            detector_path = Path(args.detector.rpartition(":")[0])
            inputs = (Path(args.trace).absolute(), detector_path.absolute())
            _check_report_destination(report_path, inputs)
        except Exception:
            print("Error: cannot write report", file=sys.stderr)
            return ExitCode.REPORT_FAILURE

    try:
        detector, source = _load_detector_snapshot(args.detector)
    except Exception:
        print("Error: cannot load detector", file=sys.stderr)
        return ExitCode.DETECTOR_LOAD_FAILURE

    try:
        manifest = _manifest(args, trace, raw, source) if args.manifest else None
        del raw, source
        report, output, status = _evaluate_run(args, trace, detector, manifest)
    except Exception:
        print("Error: internal verification failure", file=sys.stderr)
        return ExitCode.INTERNAL_FAILURE

    try:
        rendered = json.dumps(output, indent=2)
        if report_path is not None:
            _write_report(report_path, report, inputs)
    except Exception:
        print("Error: cannot write report", file=sys.stderr)
        return ExitCode.REPORT_FAILURE
    print(rendered)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
