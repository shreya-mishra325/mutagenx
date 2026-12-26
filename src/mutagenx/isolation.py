"""Supervise fresh per-trace interpreters. Workers never publish reports."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic

from . import cli, provenance
from .engine import DetectorExecution, Result, _collect_coverage, _observed_result
from .limits import Budget, LimitReached, active
from .minimize import ReductionStats, _reduce
from .mutations import Mutation, Operator
from .trace import Trace, _reject_constant, _unique_object


@dataclass(frozen=True)
class _Request:
    args: argparse.Namespace
    trace: Trace
    raw: bytes
    source: bytes


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid worker response")


def _same_json(actual: object, expected: object) -> bool:
    """Compare closed schemas without allocating two serialized reports."""
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            _same_json(actual[key], value) for key, value in expected.items()
        )
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(
            _same_json(a, b) for a, b in zip(actual, expected)
        )
    return actual == expected


def _execution(entry: object) -> DetectorExecution:
    """Decode one actual invocation. Prevention is inferred from execution order."""
    if not isinstance(entry, list) or len(entry) != 2:
        raise ValueError("invalid execution record")
    status, detail = entry
    if status == "verdict" and type(detail) is bool:
        return DetectorExecution("verdict", verdict=detail)
    if status == "abstained" and detail is None:
        return DetectorExecution("abstained")
    if status in ("exception", "invalid_return") and type(detail) is str:
        return DetectorExecution(status, type_name=detail)
    raise ValueError("invalid execution record")


def _expected(request: _Request, observations: list, imports: list[dict]) -> dict:
    """Reconstruct deterministic work using only parent inputs and execution data."""
    args, trace = request.args, request.trace
    budget = Budget(cli._limits(args))
    ops = cli._operators(args)

    def consume() -> DetectorExecution:
        position = budget.used["calls"]
        budget.charge("calls")
        _require(position < len(observations))
        return _execution(observations[position])

    def assess(original: Trace, mutation: Mutation) -> Result:
        first = consume()
        if first.status == "exception":
            second = DetectorExecution("prevented", prevented_by="original_exception")
        else:
            second = consume()
        return _observed_result(original, mutation, first, second)

    def reduce(result: Result, operator: Operator) -> tuple[Result, ReductionStats]:
        return _reduce(result, operator, args.max_checks, args.strategy, assess)

    token = active.set(budget)
    try:
        batches = ((op, op.name, [assess(trace, m) for m in op.generate(trace)], None)
                   for op in ops)
        results, coverage = _collect_coverage(trace, batches)
        manifest = cli._manifest(args, trace, request.raw, request.source) if args.manifest else None
        report = cli._assemble_report(args, ops, results, coverage if args.coverage else None,
                                      manifest, reduce)
        if manifest is not None:
            manifest["dependencies"] = provenance.dependencies(imports, args.dependency)
        expected = {"report": report}
    except LimitReached as exc:
        expected = {"error": "max_" + str(exc), "used": budget.used}
    finally:
        active.reset(token)
    _require(budget.used["calls"] == len(observations))
    return expected


def _decode(payload: bytes, index: int, request: _Request) -> dict:
    packet = json.loads(payload.decode("ascii"), object_pairs_hook=_unique_object,
                        parse_constant=_reject_constant)
    _require(type(packet) is dict and set(packet) == {
        "version", "index", "inputs", "observations", "imports", "result"
    })
    _require(type(packet["version"]) is int and packet["version"] == 3)
    _require(type(packet["index"]) is int and packet["index"] == index)
    binding = cli._binding(request.args, request.raw, request.source)
    _require(_same_json(packet["inputs"], binding))
    observations = packet["observations"]
    result = packet["result"]
    _require(type(observations) is list and type(result) is dict)
    imports = packet["imports"]
    provenance.validate_records(imports)
    _require(not imports or (request.args.manifest and "report" in result))
    if result == {"error": "load_failure"}:
        _require(not observations)
    elif result == {"error": "internal_failure"}:
        for entry in observations:
            _execution(entry)
    else:
        _require(set(result) in ({"report"}, {"error", "used"}))
        _require(_same_json(result, _expected(request, observations, imports)))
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


def _one(directory: Path, index: int, argv: list[str], request: _Request,
         cancelled: threading.Event) -> dict:
    args = request.args
    (directory / "trace").write_bytes(request.raw)
    (directory / "source").write_bytes(request.source)
    env = os.environ.copy()
    root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (root, env.get("PYTHONPATH"))))
    command = [sys.executable, "-P", "-m", "mutagenx._worker", str(directory), str(index), *argv]
    deadline = None if args.timeout is None else monotonic() + args.timeout
    if cancelled.is_set():
        return {"error": "worker_failure"}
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
        return _decode((directory / "response").read_bytes(), index, request)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        return {"error": "invalid_response"}


def supervise(argv: list[str], count: int, args: argparse.Namespace,
              data: tuple[Trace, bytes] | None) -> list[dict]:
    """Bound concurrent subprocesses and collect results in request order."""
    cancelled = threading.Event()

    def run(index: int) -> dict:
        if cancelled.is_set():
            return {"error": "worker_failure"}
        if args.timeout == 0:
            return {"error": "timeout"}
        captured = data
        if captured is None:
            path = Path(args.traces[index])
            try:
                if path.is_file():
                    captured = cli._read_trace(str(path))
            except (OSError, ValueError):
                return {"error": "invalid_trace"}
            if captured is None:
                return {"error": "invalid_trace"}
        try:
            source = Path(args.detector.rpartition(":")[0])
            if source.suffix != ".py" or not source.is_file():
                return {"error": "load_failure"}
            snapshot = source.read_bytes()
        except (OSError, ValueError):
            return {"error": "load_failure"}
        try:
            options = argparse.Namespace(**vars(args), index=index)
            request = _Request(options, *captured, snapshot)
            with TemporaryDirectory() as temp:
                return _one(Path(temp).absolute(), index, argv, request, cancelled)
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
