"""Private entry point for one trusted CLI evaluation."""
import json
from pathlib import Path
import sys

from .cli import _binding, _parse, _run_trace
from .trace import Trace


def main() -> None:
    directory = Path(sys.argv[1])
    index = int(sys.argv[2])
    args = _parse(sys.argv[3:])
    args.index = index
    raw = (directory / "trace").read_bytes()
    source = (directory / "source").read_bytes()
    observations = []
    inputs = _binding(args, raw, source)
    result = _run_trace(args, (Trace.from_bytes(raw), raw), snapshot=source,
                        observations=observations)
    payload = json.dumps({"version": 2, "index": index, "inputs": inputs,
                          "observations": observations, "result": result}, allow_nan=False)
    (directory / "response").write_bytes(payload.encode("ascii"))


if __name__ == "__main__":
    main()
