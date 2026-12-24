"""Private entry point for one trusted CLI evaluation."""
import json
from pathlib import Path
import sys

from .cli import _parse, _read_trace, _run_trace


def main() -> None:
    directory = Path(sys.argv[1])
    index = int(sys.argv[2])
    args = _parse(sys.argv[3:])
    if args.command == "batch":
        args.index = index
        path = args.traces[index]
    else:
        path = str(directory / "trace")
    result = _run_trace(args, _read_trace(path))
    payload = json.dumps({"version": 1, "index": index, "result": result}, allow_nan=False)
    (directory / "response").write_bytes(payload.encode("ascii"))


if __name__ == "__main__":
    main()
