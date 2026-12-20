"""Local CLI for explicitly trusted Python detector functions."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from enum import IntEnum
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import (
    DirectionalResolveSingleError, ErrorWording, Operator, RenameIDs, ResolveSingleError,
    Trace, minimize, summarize, verify, verify_with_coverage,
)
from .engine import Detector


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
    """Import a trusted Python module and look up its detector callable."""
    path, sep, name = spec.rpartition(":")
    if not sep or not path or not name:
        raise ValueError("use path/to/detector.py:function")
    module_spec = importlib.util.spec_from_file_location("_user_detector", path)
    if module_spec is None or module_spec.loader is None:
        raise ValueError("cannot load detector")
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    detector = getattr(module, name)
    if not callable(detector):
        raise ValueError("detector is not callable")
    return detector


def _write_report(path: Path, report: dict) -> None:
    """Publish a complete JSON report by replacing the destination after close."""
    payload = json.dumps(report, indent=2) + "\n"
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                delete=False) as stream:
            temporary = Path(stream.name)
            if stream.write(payload) != len(payload):
                raise OSError("incomplete report write")
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _evaluate_run(
    args: argparse.Namespace, trace: Trace, detector: Detector
) -> tuple[dict, dict, ExitCode]:
    """Prepare the report, stdout content and verification status before publication."""
    ops: list[Operator] = [ErrorWording(), RenameIDs()]
    if args.directional_any_error:
        ops = [DirectionalResolveSingleError()]
    elif args.any_error_contract:
        ops.append(ResolveSingleError())
    coverage = None
    if args.coverage:
        results, coverage = verify_with_coverage(detector, trace, ops)
    else:
        results = verify(detector, trace, ops)
    summary = summarize(results)
    header = {"summary": summary}
    if coverage is not None:
        header["coverage"] = coverage
    report = {**header, "results": []}
    for result in results:
        row = result.to_dict(diagnostics=args.diagnostics)
        if args.minimize and result.outcome == "violation":
            op = next(op for op in ops if op.name == result.mutation.operator)
            reduced = minimize(detector, result, op)
            row["minimized"] = reduced.to_dict(diagnostics=args.diagnostics)
        report["results"].append(row)
    output = header if args.coverage else summary
    if args.diagnostics and not args.report:
        output = report
    if not results or summary["unresolved"]:
        status = ExitCode.INVALID_OR_UNRESOLVED
    elif summary["violation"]:
        status = ExitCode.VIOLATION
    else:
        status = ExitCode.SUCCESS
    return report, output, status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mutagenx", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="validate a trace")
    check.add_argument("trace")
    run = sub.add_parser("run", help="verify a trusted detector")
    run.add_argument("trace")
    run.add_argument("--detector", type=_detector_spec, required=True,
                     help="trusted file.py:function; executes Python code")
    run.add_argument("--report", type=Path)
    run.add_argument("--coverage", action="store_true",
                     help="include operator applicability and evaluation counts")
    run.add_argument("--diagnostics", action="store_true",
                     help="include detector execution details, printing the full report "
                          "including traces to stdout if --report is omitted")
    run.add_argument("--minimize", action="store_true")
    contracts = run.add_mutually_exclusive_group()
    contracts.add_argument("--any-error-contract", action="store_true",
                           help="add the relative any-tool-error sensitivity test")
    contracts.add_argument("--directional-any-error", action="store_true",
                           help="run only the status-backed check for removing a recorded error")
    args = parser.parse_args(argv)
    try:
        trace = Trace.load(args.trace)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError):
        print("Error: cannot read or validate trace", file=sys.stderr)
        return ExitCode.INVALID_OR_UNRESOLVED
    if args.command == "check":
        print(f"Valid trace: {len(trace.events)} events")
        return ExitCode.SUCCESS

    try:
        detector = load_detector(args.detector)
    except Exception:
        print("Error: cannot load detector", file=sys.stderr)
        return ExitCode.DETECTOR_LOAD_FAILURE

    try:
        report, output, status = _evaluate_run(args, trace, detector)
    except Exception:
        print("Error: internal verification failure", file=sys.stderr)
        return ExitCode.INTERNAL_FAILURE

    try:
        rendered = json.dumps(output, indent=2)
        if args.report:
            _write_report(args.report, report)
    except Exception:
        print("Error: cannot write report", file=sys.stderr)
        return ExitCode.REPORT_FAILURE
    print(rendered)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
