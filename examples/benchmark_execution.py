"""Measure complete CLI launches on synthetic traces, without external services."""
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

DETECTOR = """import time
from pathlib import Path

def detect(trace):
    time.sleep(DELAY)
    return any(e.status == 'error' for e in trace.events)
"""

SAMPLE = """
import resource
def sample(trace):
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    Path(__file__).with_suffix('.rss').write_text(str(peak))
    return detect(trace)
"""


def measure(paths: list[str], detector: Path, jobs: int) -> tuple[float, int]:
    if jobs == 0:
        command = ["run", paths[0]]
    elif jobs == -1:
        command = ["run", paths[0], "--isolate"]
    else:
        command = ["batch", *paths, "--jobs", str(jobs)]
    command += ["--stats", "--detector", f"{detector}:detect"]
    start = perf_counter_ns()
    output = subprocess.check_output([sys.executable, "-m", "mutagenx", *command])
    ms = (perf_counter_ns() - start) / 1e6
    data = json.loads(output)
    reports = [r["report"] for r in data["runs"]] if jobs > 0 else [data]
    calls = sum(r["stats"]["verification_detector_calls"] for r in reports)
    return ms, calls


def main() -> None:
    print(platform.platform(), platform.python_version())
    startup = []
    for _ in range(5):
        start = perf_counter_ns()
        subprocess.run([sys.executable, "-P", "-c", "import mutagenx._worker"], check=True)
        startup.append((perf_counter_ns() - start) / 1e6)
    print("interpreter + worker import + exit (ms)", [round(v, 2) for v in startup])
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        detector = directory / "detector.py"
        for size in (4, 64, 512):
            paths = []
            for index in range(4):
                events = [{"id": f"{index}-{i}", "kind": "message"} for i in range(size)]
                path = directory / f"{index}.json"
                path.write_text(json.dumps({"schema_version": 1, "events": events}))
                paths.append(str(path))
            for jobs in (0, -1, 1, 2, 4):
                delay = 0.02 if jobs > 0 else 0
                detector.write_text(DETECTOR.replace("DELAY", str(delay)))
                runs = [measure(paths, detector, jobs) for _ in range(3)]
                ms = [run[0] for run in runs]
                calls = {run[1] for run in runs}
                assert calls == {8 if jobs > 0 else 2}
                print(size, jobs, calls.pop(), [round(v, 2) for v in ms], round(median(ms), 2))
            if sys.platform in ("linux", "darwin"):
                detector.write_text(DETECTOR.replace("DELAY", "0") + SAMPLE)
                subprocess.check_output([sys.executable, "-m", "mutagenx", "run", paths[0],
                                         "--isolate", "--detector", f"{detector}:sample"])
                rss = int(detector.with_suffix(".rss").read_text())
                print("worker peak MiB at last call", round(rss / (2**20 if sys.platform == "darwin" else 1024), 2))


if __name__ == "__main__":
    main()
