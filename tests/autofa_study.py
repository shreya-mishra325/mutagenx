"""Paired, offline minimization study. Run in a dedicated single-threaded process."""
import argparse
from collections import Counter
import hashlib
import importlib
import json
from pathlib import Path
import random
import statistics
import runpy
import tarfile
from time import perf_counter
from unittest.mock import patch

from mutagenx import DirectionalResolveSingleError, RenameIDs, ResolveSingleError, verify
from mutagenx.adapters.autofa import ConversionError, convert_item
from mutagenx.adapters.autofa_bridge import DetectorBridge
from mutagenx.engine import evaluate

reducer = importlib.import_module("mutagenx.minimize")
DIGEST = "97ff1c4bab356f9466e739510f55008250dde64530298bc31e3a725b10b850c2"


def measure(detector, source, item, witness, operator, strategy, budgets):
    """Record deletion prefixes of one deterministic search and complete-pair call prefixes."""
    work = Counter()
    checkpoints = {}
    best = witness
    deletions = reducer._deletions

    def counted(payload):
        work["actual"] += 1
        return detector(payload)

    bridge = DetectorBridge(counted, source, item)

    def save():
        checks = work["checks"]
        if checks in budgets:
            checkpoints[checks] = dict(work, size=len(best.original.events))

    def observe(*args):
        for pair in deletions(*args):
            save()
            work["checks"] += 1
            yield pair

    frontier = [(0, len(best.original.events))]

    def assess(candidate, mutation):
        nonlocal best
        result = evaluate(bridge, candidate, mutation)
        work["evaluated"] += 1
        work["calls"] += result.detector_calls
        work["unresolved"] += result.outcome == "unresolved"
        if (result.outcome == "violation" and
                (result.before, result.after) == (witness.before, witness.after)):
            assert mutation.variant == witness.mutation.variant
            assert result.evidence_status == witness.evidence_status
            best = result
            work["accepted"] += 1
            frontier.append((work["actual"], len(candidate.events)))
        return result

    start = perf_counter()
    with patch.object(reducer, "_deletions", observe):
        result, stats = reducer._reduce(witness, operator, max(budgets), strategy, assess)
    elapsed = perf_counter() - start
    assert result == best and work["calls"] == stats.detector_calls
    assert work["evaluated"] == stats.evaluated_candidates == stats.generated_candidates
    assert work["accepted"] == stats.accepted_reductions
    # The iterator can yield one final root before the reducer tests its budget.
    work["checks"] = stats.attempted_deletions
    for limit in budgets:
        if limit >= stats.attempted_deletions:
            checkpoints[limit] = dict(work, size=len(best.original.events))
        row = checkpoints[limit]
        row["generated"] = row.get("evaluated", 0)
        row["exhausted"] = int(limit < stats.attempted_deletions or
                               stats.stop_reason == "budget_exhausted")
        row["call_cap_size"] = min(n for cost, n in frontier if cost <= limit)
    return checkpoints, elapsed


def archive_items(path):
    import zstandard

    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
            raise ValueError("Unexpected archive")
    with zstandard.open(path, "rb") as stream, tarfile.open(fileobj=stream, mode="r|") as tar:
        for member in tar:
            if member.isreg() and member.name.endswith("agent/trajectory.json"):
                yield {"response_text": tar.extractfile(member).read().decode()}


def summarize(path):
    with path.open() as stream:
        records = [json.loads(line) for line in stream]
    config = records[0]["config"]
    witnesses = [r for r in records if "strategies" in r]
    summary = {"rejections": Counter(r["rejected"] for r in records if "rejected" in r),
               "witnesses": len(witnesses), "source_events": sum(r["size"] for r in witnesses)}
    for strategy in config["strategies"]:
        runs = [r["strategies"][strategy] for r in witnesses]
        totals = {str(limit): Counter() for limit in config["budgets"]}
        durations = []
        for run in runs:
            durations.append(statistics.median(run["seconds"]))
            for limit, work in run["rows"].items():
                totals[limit].update(work)
        summary[strategy] = {"work": totals, "median_seconds": statistics.median(durations)
                             if durations else None, "p95_seconds": statistics.quantiles(
                                 durations, n=100, method="inclusive")[94] if len(durations) > 1 else None}
    print(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--budgets", nargs="+", type=int, default=[1, 5, 12, 25, 50, 100, 250, 500, 1000])
    parser.add_argument("--strategies", nargs="+", choices=["greedy", "ddmin"], default=["greedy", "ddmin"])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--sample", type=int)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if min(args.budgets) < 1 or args.repeat < 1:
        parser.error("positive budgets and repeat count required")
    detectors = runpy.run_path(str(Path(__file__).resolve().parents[1] / "examples/evaluate_autofa.py"))
    rng = random.Random(args.seed)
    selected = set(rng.sample(range(180), args.sample)) if args.sample is not None else None
    print(json.dumps(dict(config=vars(args), sha256=DIGEST), default=str))
    for index, item in enumerate(archive_items(args.archive)):
        if selected is not None and index not in selected:
            continue
        try:
            source = convert_item(item)
        except ConversionError as exc:
            print(json.dumps(dict(index=index, rejected=exc.code)))
            continue
        for name, op in (("identifiers", RenameIDs()), ("wording", ResolveSingleError()),
                         ("wording", DirectionalResolveSingleError())):
            fn = detectors[name]
            bridge = DetectorBridge(fn, source, item)
            for witness in verify(bridge, source.trace, [op]):
                if witness.outcome != "violation":
                    continue
                records = {}
                for trial in range(args.repeat):
                    for strategy in rng.sample(args.strategies, len(args.strategies)):
                        rows, seconds = measure(fn, source, item, witness, op, strategy, args.budgets)
                        record = records.setdefault(strategy, dict(rows=rows, seconds=[]))
                        assert rows == record["rows"]
                        record["seconds"].append(seconds)
                print(json.dumps(dict(index=index, operator=op.name, size=len(source.trace.events),
                                      strategies=records)), flush=True)


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["--summarize"]:
        summarize(Path(sys.argv[2]))
    else:
        main()
