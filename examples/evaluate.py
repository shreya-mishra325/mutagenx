"""Run the six synthetic checks with the current interpreter's MutagenX CLI."""
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

DATA = Path(__file__).resolve().parent / "synthetic"
CASES = (
    ("wording", "message_prefix", []),
    ("identifiers", "call_prefix", []),
    ("direction", "inverted", ["--directional-any-error"]),
)


def measure(case: str, detector: str, flags: list[str]) -> dict:
    """Time one complete CLI process, excluding parsing by this script."""
    command = [
        sys.executable, "-m", "mutagenx", "run", str(DATA / f"{case}.json"),
        "--detector", f"{DATA / 'detectors.py'}:{detector}",
        "--minimize", "--stats", "--diagnostics", *flags,
    ]
    start = perf_counter_ns()
    process = subprocess.run(command, capture_output=True, text=True)
    elapsed = perf_counter_ns() - start
    if process.returncode not in (0, 1):
        raise RuntimeError(f"{case}/{detector} exited {process.returncode} {process.stderr}")
    report = json.loads(process.stdout)
    stats = report["stats"]
    return {
        "case": case,
        "detector": detector,
        "mutations": report["summary"]["total"],
        "violations": report["summary"]["violation"],
        "verification_calls": stats["verification_detector_calls"],
        "minimization_calls": stats["minimization_detector_calls"],
        "counterexamples": [
            {"operator": row["operator"], "target": row["target"],
             "verdicts": [row["before"], row["after"]],
             "seed_events": len(row["original"]["events"]),
             "reduced_events": len(row["minimized"]["original"]["events"]),
             "reduced_mutant_events": len(row["minimized"]["mutant"]["events"])}
            for row in report["results"] if row["outcome"] == "violation"
        ],
        "elapsed_ns": elapsed,
    }


if __name__ == "__main__":
    rows = [measure(case, detector, flags) for case, defective, flags in CASES
            for detector in ("recorded_error", defective)]
    print(json.dumps(rows, indent=2))
