"""Supervise fresh per-trace interpreters. Workers never publish reports."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic

from . import __version__
from .contracts import evaluate_relation
from .evidence import tool_error_evidence
from .mutations import DirectionalResolveSingleError
from .trace import Trace, _reject_constant, _unique_object


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid worker response")


def _same_json(left: object, right: object) -> bool:
    # Plain dict equality accepts True in place of 1.
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True)


def _validate_row(row: dict, diagnostics: bool) -> None:
    for key in ("operator", "target", "assumption", "relation"):
        _require(type(row[key]) is str and bool(row[key].strip()))
    _require(type(row["reason"]) is str)
    valid = evaluate_relation(row["relation"], row["before"], row["after"])
    outcome = "unresolved" if valid is None else "pass" if valid else "violation"
    _require(row["outcome"] == outcome)
    original = Trace.from_dict(row["original"])
    mutant = Trace.from_dict(row["mutant"])
    _require(original != mutant)
    if row["operator"] == DirectionalResolveSingleError.name:
        expected = tool_error_evidence(original, mutant)
        _require(row["relation"] == "positive_to_negative")
        _require(expected.expected_before and not expected.expected_after)
        _require(row["evidence_status"] == "validated")
        _require(_same_json(row["evidence"], expected.to_dict()))
    if diagnostics:
        _require(set(row["diagnostics"]) == {"original", "mutant"})
        for execution in row["diagnostics"].values():
            _require(execution["status"] in (
                "verdict", "abstained", "exception", "invalid_return", "prevented"
            ))
            verdict = execution["verdict"]
            _require(type(verdict) is bool if execution["status"] == "verdict" else verdict is None)


def _validate_stats(stats: dict, rows: list, minimized: list[int], args: argparse.Namespace) -> None:
    verification = stats["verification_detector_calls"]
    _require(type(verification) is int and len(rows) <= verification <= 2 * len(rows))
    reductions = stats["reductions"]
    _require(type(reductions) is list)
    _require(_same_json([r["result_index"] for r in reductions], minimized))
    for search in reductions:
        for key in ("attempted_deletions", "generated_candidates", "evaluated_candidates",
                    "accepted_reductions", "detector_calls"):
            _require(type(search[key]) is int and search[key] >= 0)
        _require(search["stop_reason"] in ("search_complete", "budget_exhausted"))
        _require(search["accepted_reductions"] <= search["attempted_deletions"] <= args.max_checks)
        evaluated = search["evaluated_candidates"]
        _require(search["accepted_reductions"] <= evaluated <= search["generated_candidates"])
        _require(evaluated <= search["detector_calls"] <= 2 * evaluated)
    calls = sum(r["detector_calls"] for r in reductions)
    _require(_same_json(stats["minimization_detector_calls"], calls))
    cases = len(rows) + sum(r["generated_candidates"] for r in reductions)
    deletions = sum(r["attempted_deletions"] for r in reductions)
    _require(args.max_calls is None or verification + calls <= args.max_calls)
    _require(args.max_cases is None or cases <= args.max_cases)
    _require(args.max_deletions is None or deletions <= args.max_deletions)


def _decode(payload: bytes, index: int, args: argparse.Namespace) -> dict:
    from .cli import _completion, _settings

    packet = json.loads(payload.decode("ascii"), object_pairs_hook=_unique_object,
                        parse_constant=_reject_constant)
    _require(set(packet) == {"version", "index", "result"})
    _require(type(packet["version"]) is int and packet["version"] == 1)
    _require(type(packet["index"]) is int and packet["index"] == index)
    result = packet["result"]
    if "error" in result:
        reason = result["error"]
        if reason in ("max_calls", "max_cases", "max_deletions"):
            _require(set(result) == {"error", "used"})
            used = result["used"]
            _require(set(used) == {"calls", "cases", "deletions"})
            for name, value in used.items():
                limit = getattr(args, "max_" + name)
                _require(type(value) is int and value >= 0 and (limit is None or value <= limit))
            _require(used[reason[4:]] == getattr(args, reason))
        else:
            _require(set(result) == {"error"})
            _require(reason in ("invalid_trace", "load_failure", "internal_failure"))
        return result

    _require(set(result) == {"report"})
    report = result["report"]
    optional = {k for k in ("coverage", "stats", "manifest") if getattr(args, k)}
    _require(set(report) == {"summary", "results"} | optional)
    rows = report["results"]
    _require(type(rows) is list)
    counts = dict.fromkeys(("pass", "violation", "unresolved"), 0)
    for row in rows:
        _validate_row(row, args.diagnostics)
        counts[row["outcome"]] += 1
        _require(("minimized" in row) == (args.minimize and row["outcome"] == "violation"))
        if "minimized" in row:
            reduced = row["minimized"]
            _validate_row(reduced, args.diagnostics)
            for key in ("operator", "target", "relation", "before", "after", "outcome"):
                _require(reduced[key] == row[key])
    decisive = counts["pass"] + counts["violation"]
    rate = counts["pass"] / decisive if decisive else None
    _require(_same_json(report["summary"], {"total": len(rows), **counts, "pass_rate": rate}))
    minimized = [i for i, row in enumerate(rows) if "minimized" in row]
    if args.coverage:
        coverage = report["coverage"]
        _require(_same_json(coverage["generated_mutations"], len(rows)))
        operators = coverage["operators"]
        _require(type(operators) is list and len(operators) == coverage["requested_operators"])
        for outcome, total in counts.items():
            _require(sum(op[outcome] for op in operators) == total)
    if args.stats:
        _validate_stats(report["stats"], rows, minimized, args)
    if args.manifest:
        manifest = report["manifest"]
        status, outcome, reason = _completion(report["summary"])
        execution = manifest["execution"]
        _require(_same_json(execution["exit_code"], int(status)))
        _require(execution["outcome"] == outcome and execution["stop_reason"] == reason)
        _require(_same_json(manifest["configuration"], _settings(args, index)))
        _require(_same_json(manifest["schema_version"], 1))
        _require(manifest["mutagenx_version"] == __version__)
        _require(manifest["detector"]["callable"] == args.detector.rpartition(":")[2])
        _require(_same_json([r["result_index"] for r in execution["reductions"]], minimized))
    return result


def _cleanup(process: subprocess.Popen) -> None:
    try:
        if os.name == "posix":
            # Also terminate descendants left behind by a normally exiting worker.
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
        elif process.poll() is None:
            process.kill()
    finally:
        process.wait()


def _one(directory: Path, index: int, argv: list[str], args: argparse.Namespace,
         cancelled: threading.Event) -> dict:
    env = os.environ.copy()
    root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (root, env.get("PYTHONPATH"))))
    command = [sys.executable, "-P", "-m", "mutagenx._worker", str(directory), str(index), *argv]
    deadline = None if args.timeout is None else monotonic() + args.timeout
    if args.timeout == 0:
        return {"error": "timeout"}
    process = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env=env, start_new_session=os.name == "posix",
    )
    try:
        while not cancelled.is_set():
            remaining = None if deadline is None else deadline - monotonic()
            if remaining is not None and remaining <= 0:
                return {"error": "timeout"}
            try:
                code = process.wait(timeout=0.05 if remaining is None else min(0.05, remaining))
            except subprocess.TimeoutExpired:
                continue
            if deadline is not None and monotonic() >= deadline:
                return {"error": "timeout"}
            if code:
                return {"error": "worker_failure"}
            break
        else:
            return {"error": "worker_failure"}
    finally:
        _cleanup(process)
    try:
        return _decode((directory / "response").read_bytes(), index, args)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        return {"error": "invalid_response"}


def supervise(argv: list[str], count: int, args: argparse.Namespace,
              data: tuple[Trace, bytes] | None) -> list[dict]:
    """Bound concurrent subprocesses and collect results in request order."""
    cancelled = threading.Event()

    def run(index: int) -> dict:
        if cancelled.is_set():
            return {"error": "worker_failure"}
        try:
            with TemporaryDirectory() as temp:
                directory = Path(temp).absolute()
                if data is not None:
                    (directory / "trace").write_bytes(data[1])
                return _one(directory, index, argv, args, cancelled)
        except Exception:
            return {"error": "worker_failure"}

    previous = {}
    try:
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGINT, signal.SIGTERM):
                previous[sig] = signal.signal(sig, lambda *_: cancelled.set())
        with ThreadPoolExecutor(max_workers=min(count, getattr(args, "jobs", 1))) as pool:
            try:
                records = list(pool.map(run, range(count)))
            except BaseException:
                cancelled.set()
                raise
        if cancelled.is_set():
            raise KeyboardInterrupt
        return records
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
