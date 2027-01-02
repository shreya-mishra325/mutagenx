"""Offline ShellBench comparison using independently authored step detectors."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import tarfile
from time import perf_counter

from autofa import trace
import zstandard

from mutagenx import (DirectionalResolveSingleError, ErrorWording, RenameIDs,
                       ResolveSingleError, minimize_with_stats, verify)
from mutagenx.adapters.autofa import ConversionError, convert_item
from mutagenx.adapters.autofa_bridge import DetectorBridge, ProjectionError


def results(item):
    for step in trace.steps(item):
        if step.observation_data:
            yield from step.observation_data["results"]


def errors(item):
    return any(r["extra"]["tool_result_is_error"] for r in results(item))


def wording(item):
    return any("error" in str(r["content"]).lower() for r in results(item))


def identifiers(item):
    return any(str(c["call_id"]).startswith("mut_") for s in trace.steps(item)
               for c in s.tool_calls)


def repeated(item):
    names = [name for s in trace.steps(item) for name in s.tool_names]
    return len(names) != len(set(names))


def retry(item):
    failed = set()
    for s in trace.steps(item):
        if any(name in failed for name in s.tool_names):
            return True
        names = {c["call_id"]: c["name"] for c in s.tool_calls}
        for r in (s.observation_data or {}).get("results", []):
            if r["extra"]["tool_result_is_error"]:
                failed.add(names[r["source_call_id"]])
    return False


def evaluate(archive):
    counts = Counter()
    times = Counter()
    operators = [RenameIDs(), ErrorWording(), ResolveSingleError(), DirectionalResolveSingleError()]
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != "97ff1c4bab356f9466e739510f55008250dde64530298bc31e3a725b10b850c2":
        raise ValueError("Unexpected ShellBench archive")
    with zstandard.open(archive, "rb") as stream, tarfile.open(fileobj=stream, mode="r|") as tar:
        for member in tar:
            if not member.isreg() or not member.name.endswith("agent/trajectory.json"):
                continue
            item = {"response_text": tar.extractfile(member).read().decode()}
            counts["source"] += 1
            start = perf_counter()
            try:
                source = convert_item(item)
            except ConversionError as exc:
                counts[exc.code] += 1
                continue
            finally:
                times["conversion"] += perf_counter() - start
            counts["accepted"] += 1
            for op in operators:
                for case in op.generate(source.trace):
                    start = perf_counter()
                    try:
                        DetectorBridge(errors, source, item).project(case.trace)
                        counts[op.name + ".supported"] += 1
                    except ProjectionError:
                        counts[op.name + ".unsupported"] += 1
                    times["bind_project"] += perf_counter() - start
            for fn in (errors, wording, identifiers, repeated, retry):
                def counted(payload):
                    counts[phase + ".detector_calls"] += 1
                    return fn(payload)

                phase = "identity"
                bridge = DetectorBridge(counted, source, item)
                assert fn(item) is bridge(source.trace)
                counts["identity"] += 1
                for op in operators if fn in (errors, wording) else operators[:2]:
                    label = fn.__name__ + "." + op.name
                    start = perf_counter()
                    phase = "verification"
                    runs = verify(bridge, source.trace, [op])
                    times["verification"] += perf_counter() - start
                    for run in runs:
                        counts[label + "." + run.outcome] += 1
                        counts["verify_calls"] += run.detector_calls
                        if run.outcome == "unresolved":
                            continue
                        expected = (run.before == run.after if op.name in ("rename-ids", "error-wording")
                                    else run.before != run.after if op.name == "resolve-single-error"
                                    else run.before and not run.after)
                        assert expected == (run.outcome == "pass")
                        if expected:
                            continue
                        counts["original_events"] += len(source.trace.events)
                        for strategy in ("greedy", "ddmin"):
                            start = perf_counter()
                            phase = strategy
                            small, stats = minimize_with_stats(bridge, run, op, strategy=strategy,
                                                               max_checks=12)
                            times[strategy] += perf_counter() - start
                            counts[strategy + ".events"] += len(small.original.events)
                            counts[strategy + ".calls"] += stats.detector_calls
                            counts[strategy + "." + stats.stop_reason] += 1
                            assert small.outcome == "violation"
                            assert (small.before, small.after) == (run.before, run.after)
    print(json.dumps({"counts": counts, "seconds": times}, sort_keys=True, indent=2))


if __name__ == "__main__":
    evaluate(Path(sys.argv[1]))
