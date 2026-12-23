"""Distribution identity is independent of the public Python and CLI names."""
from importlib import metadata
from pathlib import Path
import tomllib

import mutagenx


def test_package_identity():
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    assert project["name"] == "mutagnx"
    assert project["version"] == mutagenx.__version__
    assert project["scripts"]["mutagenx"] == "mutagenx.cli:main"

    if Path(mutagenx.__file__).resolve().is_relative_to(root / "src"):
        return  # Source-only test runs need no installed distribution.
    dist = metadata.distribution("mutagnx")
    assert dist.version == mutagenx.__version__
    assert dist.locate_file("mutagenx/__init__.py").resolve() == Path(mutagenx.__file__).resolve()
    entry, = dist.entry_points.select(group="console_scripts", name="mutagenx")
    assert entry.value == "mutagenx.cli:main"
