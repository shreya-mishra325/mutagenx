"""Require the pinned checkout, licensed archive and real integration tests."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def check_report(path: Path) -> None:
    cases = ET.parse(path).findall(".//testcase")
    required = {"test_nvidia_parser_integration", "test_fable_rollouts", "test_bridge"}
    if required - {case.get("name") for case in cases} or any(
        case.find("skipped") is not None for case in cases
    ):
        raise SystemExit("Missing or skipped AutoFA integration checks")


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    revision = subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True)
    if revision.strip() != "1f5fe5ef9f8ba1348cfa687bf583cd006f4f446f":
        raise SystemExit("Unexpected AutoFA revision")
    archive = root / "eval_data/shellbench-fable.tar.zst"
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != "97ff1c4bab356f9466e739510f55008250dde64530298bc31e3a725b10b850c2":
        raise SystemExit("Unexpected archive")
    with tempfile.TemporaryDirectory() as directory:
        report = Path(directory) / "results.xml"
        subprocess.run([sys.executable, "-m", "pytest", "-q", "--junitxml", report,
                        *sorted(Path("tests").glob("test_autofa*.py"))],
                       env=dict(os.environ, AUTOFA_FABLE=str(archive)), check=True)
        check_report(report)
