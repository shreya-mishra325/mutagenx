"""Partial, path-free dependency observations for an opt-in execution manifest."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import file_digest
from importlib.machinery import ExtensionFileLoader, ModuleSpec, SourceFileLoader
from pathlib import Path
import re
import sys
from types import CodeType, FrameType, ModuleType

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
    if type(spec) is not ModuleSpec:
        return "unknown", None
    loader = spec.loader
    if type(loader) is ExtensionFileLoader:
        return "extension", None
    if type(loader) is SourceFileLoader:
        digest = None
        if name.partition(".")[0] not in sys.stdlib_module_names:
            paths = (loader.path, spec.origin, vars(module).get("__file__"))
            if (type(loader.name) is not str or loader.name != name
                    or not all(type(p) is str and p == loader.path for p in paths)):
                return "unknown", None
            path = Path(loader.path)
            if path.is_absolute() and path.suffix == ".py" and path.is_file():
                with path.open("rb") as stream:
                    digest = file_digest(stream, "sha256").hexdigest()
        return "source", digest
    if type(spec.origin) is str and spec.origin in ("built-in", "frozen"):
        return spec.origin, None
    return "unknown", None


def _import_sites(code: CodeType) -> dict[CodeType, dict[int, str]]:
    """Index completion offsets of recognized absolute imports in this snapshot."""
    import dis

    sites = {}
    pending = [code]
    while pending:
        current = pending.pop()
        pending.extend(c for c in current.co_consts if type(c) is CodeType)
        if dis.opmap["IMPORT_NAME"] not in current.co_code:
            continue
        instructions = list(dis.get_instructions(current))
        for i, op in enumerate(instructions):
            if op.opname != "IMPORT_NAME" or i < 2 or not _module_name(op.argval):
                continue
            level = instructions[i - 2]
            if level.opname not in ("LOAD_CONST", "LOAD_SMALL_INT") or level.argval != 0:
                continue
            # Wait for a successful import, including member lookup for from-imports.
            j = i + 1
            while (j + 1 < len(instructions) and instructions[j].opname == "IMPORT_FROM"
                   and instructions[j + 1].opname.startswith("STORE_")):
                j += 2
            if j < len(instructions) and instructions[j].opname in (
                "STORE_FAST", "STORE_NAME", "STORE_GLOBAL", "STORE_DEREF", "POP_TOP"
            ):
                sites.setdefault(current, {})[instructions[j].offset] = op.argval
    return sites


@contextmanager
def observe_imports(module: ModuleType, code: CodeType, imports: Imports) -> Iterator[None]:
    """Observe only this detector's import sites on the executing thread."""
    if (sys.implementation.name != "cpython" or sys.gettrace() is not None
            or sys.getprofile() is not None):
        yield
        return

    namespace = vars(module)
    names: set[str] = set()

    def trace(frame: FrameType, event: str, arg: object):
        if event != "call" or frame.f_globals is not namespace:
            return None
        try:
            current = frame.f_code
            offsets = sites.get(current)
        except Exception:
            # Frame access can be denied by an audit hook.
            return None
        if not offsets:
            return None
        last_site = max(offsets)

        def observe(frame: FrameType, event: str, arg: object):
            if event == "opcode":
                offset = frame.f_lasti
                name = offsets.get(offset)
                if name is not None and sys.modules.get(name) is not None:
                    names.add(name)
                    del offsets[offset]
                    if not offsets:
                        sites.pop(current, None)
                # Avoid tracing the rest of a hot frame for an untaken branch.
                if not offsets or offset >= last_site:
                    frame.f_trace_opcodes = False
                    frame.f_trace = None
                    if not sites and sys.gettrace() is trace:
                        sys.settrace(None)
                    return None
            return frame.f_trace

        # Set the local trace before enabling opcode events on newer CPython.
        frame.f_trace = observe
        frame.f_trace_lines = False
        frame.f_trace_opcodes = True
        return observe

    try:
        sites = _import_sites(code)
        if sites:
            # Python 3.12 needs an opcode-enabled frame at installation time.
            if sys.version_info[:2] == (3, 12):
                sys._getframe().f_trace_opcodes = True
            sys.settrace(trace)
    except Exception:
        # Unsupported bytecode or a denied tracing request leaves provenance partial.
        yield
        return
    try:
        yield
    finally:
        if sys.gettrace() is trace:
            sys.settrace(None)
        sites.clear()

    for name in sorted(names):
        try:
            imports[name] = _origin(name)
        except Exception:
            # Optional sampling must not change the detector's outcome.
            imports[name] = ("unknown", None)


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
