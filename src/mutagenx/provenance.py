"""Partial, path-free dependency observations for an opt-in execution manifest."""
from __future__ import annotations

import builtins
from hashlib import file_digest
from importlib.machinery import ExtensionFileLoader, SourceFileLoader
from pathlib import Path
import re
import sys
from types import ModuleType

Imports = dict[str, tuple[str, str | None]]


def distribution_name(value: str) -> str:
    """Accept only bare distribution names, never paths, URLs or requirement strings."""
    if type(value) is not str or len(value) > 128 or not re.fullmatch(
        r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?", value
    ):
        raise ValueError("invalid distribution name")
    return re.sub(r"[-_.]+", "-", value).lower()


def _module_name(name: object) -> bool:
    return (type(name) is str and len(name) <= 256 and name.isascii()
            and all(part.isidentifier() for part in name.split(".")))


def _origin(name: str) -> tuple[str, str | None]:
    """The disk sample is separate from the bytes Python actually imported."""
    module = sys.modules.get(name)
    if type(module) is not ModuleType:
        return "unknown", None
    spec = vars(module).get("__spec__")
    loader = getattr(spec, "loader", None)
    if isinstance(loader, ExtensionFileLoader):
        return "extension", None
    if isinstance(loader, SourceFileLoader):
        digest = None
        if name.partition(".")[0] not in sys.stdlib_module_names:
            path = Path(loader.path)
            if path.suffix == ".py" and path.is_file():
                with path.open("rb") as stream:
                    digest = file_digest(stream, "sha256").hexdigest()
        return "source", digest
    if getattr(spec, "origin", None) in ("built-in", "frozen"):
        return spec.origin, None
    return "unknown", None


def observe_imports(module: ModuleType, imports: Imports) -> None:
    """Observe successful absolute imports through this detector's own builtins."""
    original = builtins.__import__

    def observed(name, globals=None, locals=None, fromlist=(), level=0):
        result = original(name, globals, locals, fromlist, level)
        if not level and _module_name(name) and name not in imports:
            try:
                imports[name] = _origin(name)
            except Exception:
                # Missing files or unusual loaders must not turn a successful import into a fault.
                imports[name] = ("unknown", None)
        return result

    module.__dict__["__builtins__"] = {**vars(builtins), "__import__": observed}


def records(imports: Imports) -> list[dict]:
    """Canonicalize direct observations independently of their import order."""
    return [{"module": name, "origin": origin, "source_sha256": digest}
            for name, (origin, digest) in sorted(imports.items())]


def validate_records(rows: object) -> None:
    """Validate worker observations without resolving or opening worker-selected paths."""
    if type(rows) is not list:
        raise ValueError("invalid import observations")
    previous = ""
    for row in rows:
        if type(row) is not dict or set(row) != {"module", "origin", "source_sha256"}:
            raise ValueError("invalid import observation")
        name, origin, digest = row["module"], row["origin"], row["source_sha256"]
        if not _module_name(name) or name <= previous or origin not in (
            "source", "extension", "built-in", "frozen", "unknown"
        ):
            raise ValueError("invalid import identity")
        if digest is not None and (
            origin != "source" or name.partition(".")[0] in sys.stdlib_module_names
            or type(digest) is not str or not re.fullmatch("[0-9a-f]{64}", digest)
        ):
            raise ValueError("invalid source fingerprint")
        previous = name


def _installed_version(name: str) -> str | None:
    from importlib import metadata

    try:
        version = metadata.version(name)
    except (OSError, ValueError, TypeError, KeyError, metadata.PackageNotFoundError):
        return None
    if type(version) is str and re.fullmatch(r"[vV]?[0-9][0-9A-Za-z.+!_-]{0,126}", version):
        return version
    return None


def dependencies(rows: list[dict], declared: list[str]) -> dict:
    """Resolve candidate distributions without importing the observed packages."""
    roots = sorted({row["module"].partition(".")[0] for row in rows})
    external = [root for root in roots if root not in sys.stdlib_module_names]
    mapping = {}
    if external:
        from importlib import metadata

        try:
            mapping = metadata.packages_distributions()
        except (OSError, ValueError, TypeError, KeyError):
            mapping = {}
    candidates = {}
    names = set(declared)
    for root in external:
        matches = set()
        for value in mapping.get(root, ()):
            try:
                matches.add(distribution_name(value))
            except ValueError:
                continue
        candidates[root] = sorted(matches)
        names.update(matches)
    return {
        "schema_version": 1,
        "observed_imports": rows,
        "stdlib_names": [root for root in roots if root in sys.stdlib_module_names],
        "declared_distributions": declared,
        "distribution_candidates": candidates,
        "installed_versions": {name: _installed_version(name) for name in sorted(names)},
    }
