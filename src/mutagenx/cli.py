"""Local CLI for explicitly trusted Python detector functions."""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
from . import (
    DirectionalResolveSingleError, ErrorWording, RenameIDs, ResolveSingleError,
    Trace, minimize, summarize, verify,
)


def load_detector(spec: str):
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mutagenx", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="validate a trace")
    check.add_argument("trace")
    run = sub.add_parser("run", help="verify a trusted detector")
    run.add_argument("trace")
    run.add_argument("--detector", required=True, help="trusted file.py:function; executes Python code")
    run.add_argument("--report", type=Path)
    run.add_argument("--minimize", action="store_true")
    contracts = run.add_mutually_exclusive_group()
    contracts.add_argument("--any-error-contract", action="store_true",
                           help="add the relative any-tool-error sensitivity test")
    contracts.add_argument("--directional-any-error", action="store_true",
                           help="run only the status-backed check for removing a recorded error")
    args = parser.parse_args(argv)
    try:
        trace = Trace.load(args.trace)
        if args.command == "check":
            print(f"Valid trace: {len(trace.events)} events")
            return 0
        ops = [ErrorWording(), RenameIDs()]
        if args.directional_any_error:
            ops = [DirectionalResolveSingleError()]
        elif args.any_error_contract:
            ops.append(ResolveSingleError())
        detector = load_detector(args.detector)
        results = verify(detector, trace, ops)
        report = {"summary": summarize(results), "results": []}
        for result in results:
            row = result.to_dict()
            if args.minimize and result.outcome == "violation":
                op = next(op for op in ops if op.name == result.mutation.operator)
                reduced = minimize(detector, result, op)
                row["minimized"] = reduced.to_dict()
            report["results"].append(row)
        print(json.dumps(report["summary"], indent=2))
        if args.report:
            args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if not results or report["summary"]["unresolved"]:
            return 2
        return int(bool(report["summary"]["violation"]))
    except (OSError, ValueError, TypeError, ImportError, AttributeError, KeyError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
