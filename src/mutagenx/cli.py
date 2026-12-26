"""Local CLI for explicitly trusted Python detector functions."""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import platform
import sys
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import asdict
from enum import IntEnum
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import CodeType, ModuleType

from . import (
    DirectionalResolveSingleError, ErrorWording, Operator, RenameIDs, ResolveSingleError,
    Trace, __version__, minimize, minimize_with_stats, summarize, verify, verify_with_coverage,
)
from . import provenance
from .engine import Detector, Result
from .limits import Budget, LimitReached, Observation, active
from .minimize import DEFAULT_MAX_CHECKS, ReductionStats


class ExitCode(IntEnum):
    """Process status for a completed CLI command."""

    SUCCESS = 0
    VIOLATION = 1
    INVALID_OR_UNRESOLVED = 2
    DETECTOR_LOAD_FAILURE = 3
    REPORT_FAILURE = 4
    INTERNAL_FAILURE = 5
    LIMIT_REACHED = 6
    INTERRUPTED = 130


def _detector_spec(spec: str) -> str:
    if not all(spec.rpartition(":")):
        raise argparse.ArgumentTypeError("expected path/to/detector.py:function")
    return spec


def load_detector(spec: str) -> Detector:
    """Execute one snapshot of a trusted .py file and look up its detector."""
    return _load_detector_snapshot(spec)[0]


def _load_detector_snapshot(
    spec: str, snapshot: bytes | None = None,
    observe: Callable[[ModuleType, CodeType], None] | None = None,
) -> tuple[Detector, bytes]:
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
    if snapshot is None:
        snapshot = source.read_bytes()
    code = compile(snapshot, module.__file__, "exec", dont_inherit=True)
    if observe is not None:
        observe(module, code)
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


def _settings(args: argparse.Namespace) -> dict:
    settings = {name: getattr(args, name) for name in
                ("max_calls", "max_cases", "max_deletions") if getattr(args, name) is not None}
    if args.dependency:
        settings.update(declared_distributions=args.dependency)
    if args.isolate:
        settings.update(isolate=True, timeout=args.timeout)
    if args.command == "batch":
        settings.update(jobs=args.jobs, batch_index=args.index)
    if args.strategy == "ddmin":
        settings["strategy"] = args.strategy
    settings.update(minimize=args.minimize, max_checks=args.max_checks,
                    coverage=args.coverage, diagnostics=args.diagnostics, stats=args.stats)
    return settings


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
        "configuration": _settings(args),
    }


def _check_report_destination(path: Path, inputs: tuple[Path, ...]) -> None:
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


def _write_report(path: Path, report: dict, inputs: tuple[Path, ...]) -> None:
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


def _operators(args: argparse.Namespace) -> list[Operator]:
    ops: list[Operator] = [ErrorWording(), RenameIDs()]
    if args.directional_any_error:
        ops = [DirectionalResolveSingleError()]
    elif args.any_error_contract:
        ops.append(ResolveSingleError())
    return ops


def _binding(args: argparse.Namespace, raw: bytes, source: bytes) -> dict:
    """Identify private protocol inputs even when public manifests are omitted."""
    return {
        "trace": sha256(raw).hexdigest(), "source": sha256(source).hexdigest(),
        "callable": args.detector.rpartition(":")[2],
        "operators": [op.name for op in _operators(args)],
        "settings": _settings(args),
    }


def _evaluate_run(
    args: argparse.Namespace, trace: Trace, detector: Detector, manifest: dict | None
) -> dict:
    """Construct a complete report before publication."""
    ops = _operators(args)
    coverage = None
    if args.coverage:
        results, coverage = verify_with_coverage(detector, trace, ops)
    else:
        results = verify(detector, trace, ops)

    def reduce(result: Result, op: Operator) -> tuple[Result, ReductionStats | None]:
        options = {"max_checks": args.max_checks, "strategy": args.strategy}
        if args.stats or manifest is not None:
            return minimize_with_stats(detector, result, op, **options)
        return minimize(detector, result, op, **options), None

    return _assemble_report(args, ops, results, coverage, manifest, reduce)


def _assemble_report(
    args: argparse.Namespace, ops: list[Operator], results: list[Result],
    coverage: dict | None, manifest: dict | None,
    reduce: Callable[[Result, Operator], tuple[Result, ReductionStats | None]],
) -> dict:
    if manifest is not None:
        manifest["operators"] = [op.name for op in ops]
        manifest["operator_variants"] = [getattr(op, "variant", None) for op in ops]
    summary = summarize(results)
    header = {"summary": summary}
    if coverage is not None:
        header["coverage"] = coverage
    rows = []
    searches = []
    for index, result in enumerate(results):
        row = result.to_dict(diagnostics=args.diagnostics, include_variant=args.manifest)
        if args.minimize and result.outcome == "violation":
            op = next(op for op in ops if op.name == result.mutation.operator)
            reduced, work = reduce(result, op)
            if work is not None:
                searches.append({"result_index": index, **asdict(work)})
            row["minimized"] = reduced.to_dict(
                diagnostics=args.diagnostics, include_variant=args.manifest
            )
        rows.append(row)
    status, outcome, reason = _completion(summary)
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
    return {**header, "results": rows}


def _completion(summary: dict) -> tuple[ExitCode, str, str]:
    if not summary["total"] or summary["unresolved"]:
        reason = "unresolved_cases" if summary["total"] else "no_cases"
        return ExitCode.INVALID_OR_UNRESOLVED, "unresolved", reason
    if summary["violation"]:
        return ExitCode.VIOLATION, "violation", "violations_found"
    return ExitCode.SUCCESS, "pass", "all_passed"


def _output(args: argparse.Namespace, report: dict) -> dict:
    if args.diagnostics and not args.report:
        return report
    if args.coverage or args.stats or args.manifest:
        return {k: v for k, v in report.items() if k != "results"}
    return report["summary"]


def _budget(value: str) -> int:
    if not value.isascii() or not value.isdecimal():
        raise argparse.ArgumentTypeError("expected a nonnegative integer")
    return int(value)


def _seconds(value: str) -> float:
    seconds = float(value)
    if not math.isfinite(seconds) or seconds < 0:
        raise argparse.ArgumentTypeError("expected finite nonnegative seconds")
    return seconds


def _parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="mutagenx", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="validate a trace")
    check.add_argument("trace")
    run = argparse.ArgumentParser(add_help=False)
    run.add_argument("--timeout", type=_seconds, help="wall seconds per isolated trace")
    run.add_argument("--max-calls", type=_budget, help="detector invocations per trace")
    run.add_argument("--max-cases", type=_budget, help="mutation cases including regeneration")
    run.add_argument("--max-deletions", type=_budget, help="total deletion attempts per trace")
    # Preserve the previously unambiguous abbreviations of --max-checks.
    run.add_argument("--ma", "--max", "--max-", "--max-c", type=_budget,
                     dest="max_checks", help=argparse.SUPPRESS)
    # Retain the former abbreviation now shared with --dependency.
    run.add_argument("--detector", "--de", type=_detector_spec, required=True,
                     help="trusted file.py:function; executes Python code")
    run.add_argument("--report", type=Path, help="JSON output distinct from all input files")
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
    run.add_argument("--dependency", action="append", default=[], metavar="NAME",
                     help="record a distribution name with --manifest (repeatable)")
    run.add_argument("--stats", action="store_true", help="include detector calls and reduction work")
    # These unambiguous prefixes of --stats predate --strategy.
    run.add_argument("--s", "--st", dest="stats", action="store_true", help=argparse.SUPPRESS)
    contracts = run.add_mutually_exclusive_group()
    contracts.add_argument("--any-error-contract", action="store_true",
                           help="add the relative any-tool-error sensitivity test")
    contracts.add_argument("--directional-any-error", action="store_true",
                           help="run only the status-backed check for removing a recorded error")
    single = sub.add_parser("run", parents=[run], help="verify a trusted detector")
    single.add_argument("trace")
    single.add_argument("--isolate", action="store_true", help="execute in a fresh process")
    batch = sub.add_parser("batch", parents=[run], help="verify independent traces in order")
    batch.add_argument("traces", nargs="+")
    batch.add_argument("--jobs", type=_budget, default=1, help="concurrent workers (default 1)")
    batch.set_defaults(isolate=True)
    args = parser.parse_args(argv)
    if args.command != "check":
        if args.dependency and not args.manifest:
            parser.error("--dependency requires --manifest")
        try:
            args.dependency = sorted({provenance.distribution_name(d) for d in args.dependency})
        except ValueError:
            parser.error("--dependency requires a bare distribution name")
        if args.command == "batch" and args.jobs < 1:
            parser.error("--jobs requires a positive integer")
        if args.timeout is not None and not args.isolate:
            parser.error("--timeout requires --isolate or batch")
        if args.max_deletions is not None and not args.minimize:
            parser.error("--max-deletions requires --minimize")
        if args.strategy is not None and not args.minimize:
            parser.error("--strategy requires --minimize")
        args.strategy = args.strategy or "greedy"
        if args.max_checks is not None and not args.minimize:
            parser.error("--max-checks requires --minimize")
        if args.max_checks is None:
            args.max_checks = DEFAULT_MAX_CHECKS
    return args


def _read_trace(path: str) -> tuple[Trace, bytes] | None:
    try:
        raw = Path(path).read_bytes()
        return Trace.from_bytes(raw), raw
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError):
        return None


def _limits(args: argparse.Namespace) -> dict[str, int | None]:
    return {key: getattr(args, "max_" + key) for key in ("calls", "cases", "deletions")}


def _run_trace(
    args: argparse.Namespace, data: tuple[Trace, bytes] | None, *,
    snapshot: bytes | None = None, observations: list[Observation] | None = None,
    imports: provenance.Imports | None = None,
) -> dict:
    """Return either a complete report or a fixed failure record."""
    if data is None:
        return {"error": "invalid_trace"}
    trace, raw = data
    limits = _limits(args)
    track = observations is not None or any(n is not None for n in limits.values())
    budget = Budget(limits, observations) if track else None
    try:
        with ExitStack() as stack:
            observe = None
            if args.manifest:
                if imports is None:
                    imports = {}

                def observe(module: ModuleType, code: CodeType) -> None:
                    stack.enter_context(provenance.observe_imports(module, code, imports))

            try:
                detector, source = _load_detector_snapshot(args.detector, snapshot, observe)
            except Exception:
                return {"error": "load_failure"}

            token = active.set(budget)
            try:
                manifest = _manifest(args, trace, raw, source) if args.manifest else None
                report = _evaluate_run(args, trace, detector, manifest)
            finally:
                active.reset(token)
        if manifest is not None and imports is not None:
            manifest["dependencies"] = provenance.dependencies(
                provenance.records(imports), args.dependency
            )
        return {"report": report}
    except LimitReached as exc:
        if budget is None:
            raise
        return {"error": "max_" + str(exc), "used": budget.used}
    except Exception:
        return {"error": "internal_failure"}


_ERRORS = {
    "invalid_trace": (ExitCode.INVALID_OR_UNRESOLVED, "cannot read or validate trace"),
    "load_failure": (ExitCode.DETECTOR_LOAD_FAILURE, "cannot load detector"),
    "internal_failure": (ExitCode.INTERNAL_FAILURE, "internal verification failure"),
    "worker_failure": (ExitCode.INTERNAL_FAILURE, "worker failed"),
    "invalid_response": (ExitCode.INTERNAL_FAILURE, "invalid worker response"),
    "timeout": (ExitCode.LIMIT_REACHED, "worker timeout"),
    **{key: (ExitCode.LIMIT_REACHED, key + " exhausted")
       for key in ("max_cases", "max_calls", "max_deletions")},
}


def _status(record: dict) -> ExitCode:
    if "error" in record:
        return _ERRORS[record["error"]][0]
    return _completion(record["report"]["summary"])[0]


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    args = _parse(argv)
    batch = args.command == "batch"
    paths = args.traces if batch else [args.trace]
    data = None
    if not batch:
        data = _read_trace(args.trace)
        if data is None:
            print("Error: cannot read or validate trace", file=sys.stderr)
            return ExitCode.INVALID_OR_UNRESOLVED
        if args.command == "check":
            print(f"Valid trace: {len(data[0].events)} events")
            return ExitCode.SUCCESS

    report_path = args.report
    if report_path is not None:
        try:
            report_path = report_path.absolute()
            inputs = tuple(Path(p).absolute() for p in [*paths, args.detector.rpartition(":")[0]])
            _check_report_destination(report_path, inputs)
        except Exception:
            print("Error: cannot write report", file=sys.stderr)
            return ExitCode.REPORT_FAILURE

    if args.isolate:
        from .isolation import supervise

        try:
            records = supervise(argv, len(paths), args, data)
        except KeyboardInterrupt:
            print("Error: interrupted", file=sys.stderr)
            return ExitCode.INTERRUPTED
        except Exception:
            print("Error: worker failed", file=sys.stderr)
            return ExitCode.INTERNAL_FAILURE
    else:
        records = [_run_trace(args, data)]

    failed = any("error" in record for record in records)
    if batch:
        runs = [{"index": i, "exit_code": int(_status(record)), **record}
                for i, record in enumerate(records)]
        precedence = (ExitCode.SUCCESS, ExitCode.VIOLATION, ExitCode.INVALID_OR_UNRESOLVED,
                      ExitCode.DETECTOR_LOAD_FAILURE, ExitCode.LIMIT_REACHED, ExitCode.INTERNAL_FAILURE)
        status = max((_status(r) for r in records), key=precedence.index)
        report = {"runs": runs}
        output = {"runs": [{**r, "report": _output(args, r["report"])}
                           if "report" in r else r for r in runs]}
    else:
        record, = records
        status = _status(record)
        if failed:
            message = _ERRORS[record["error"]][1]
            if "used" in record:
                message += " " + json.dumps(record["used"])
            print("Error: " + message, file=sys.stderr)
            return status
        report = record["report"]
        output = _output(args, report)

    try:
        rendered = json.dumps(output, indent=2)
        if report_path is not None and not failed:
            _write_report(report_path, report, inputs)
    except Exception:
        print("Error: cannot write report", file=sys.stderr)
        return ExitCode.REPORT_FAILURE
    print(rendered)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
