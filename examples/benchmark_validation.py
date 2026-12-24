"""Measure parent validation of real Phase 8 and 8B replies without timing workers."""
import gc
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import tracemalloc

from mutagenx import Trace, cli, isolation


def measure(directory: Path, pairs: int, minimize: bool) -> None:
    events = []
    for i in range(pairs):
        call = f"call{i}"
        events.extend([
            {"id": call, "kind": "tool_call"},
            {"id": f"r{i}", "kind": "tool_result", "call_id": call, "depends_on": [call],
             "text": "Error: file not found", "status": "error"},
        ])
    raw = json.dumps({"schema_version": 1, "events": events}).encode()
    source = (b"def detect(t):\n"
              b"    return bool(sum(e.text.startswith('Error:') for e in t.events) % 2)\n")
    detector = directory / "detector.py"
    detector.write_bytes(source)
    (directory / "trace").write_bytes(raw)
    (directory / "source").write_bytes(source)
    argv = ["run", str(directory / "trace"), "--isolate", "--detector", f"{detector}:detect",
            "--diagnostics", "--manifest", "--stats", "--coverage"]
    if minimize:
        argv.extend(["--minimize", "--max-checks", "4"])
    subprocess.run([sys.executable, "-m", "mutagenx._worker", str(directory), "0", *argv],
                   check=True, timeout=60)
    payload = (directory / "response").read_bytes()
    args = cli._parse(argv)
    version = json.loads(payload)["version"]
    request = args if version == 1 else isolation._Request(args, Trace.from_bytes(raw), raw, source)

    def validate():
        return isolation._decode(payload, 0, request)

    stats = validate()["report"]["stats"]
    samples = []
    for _ in range(9):
        start = perf_counter_ns()
        validate()
        samples.append(perf_counter_ns() - start)
    gc.collect()
    tracemalloc.start()
    validate()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(version, pairs, minimize, stats["verification_detector_calls"],
          stats["minimization_detector_calls"], len(payload),
          round(median(samples) / 1e6, 3), round(peak / 1024))


if __name__ == "__main__":
    print(platform.platform(), platform.python_version())
    print("version pairs minimize verification_calls reduction_calls bytes median_ms peak_KiB")
    with TemporaryDirectory() as temp:
        for size in (1, 8, 32):
            for reduce in (False, True):
                measure(Path(temp), size, reduce)
