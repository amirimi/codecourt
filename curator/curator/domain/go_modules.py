"""The Go modules one revision's tests build in. A test belongs to the nearest `go.mod` above it. Every module file of
the repository goes with them, because one module may replace another by its directory. One toolchain runs every
revision, so a module whose `go` directive names a newer Go is unresolved, as is a revision with no module."""

from __future__ import annotations

import json
import re
from pathlib import PurePosixPath

from packaging.version import Version

from curator.domain.contracts import Frozen, short_id
from curator.domain.dependencies import Unresolved
from curator.domain.go_syntax import NOT_SOURCE

MODULE_FILE = "go.mod"
MODULE_FILES = frozenset({MODULE_FILE, "go.sum"})
GO_DIRECTIVE = re.compile(r"^go[ \t]+(?P<version>\d+\.\d+(?:\.\d+)?(?:(?:rc|beta)\d+)?)", re.MULTILINE)
MODULE_DIRECTIVE = re.compile(r"^module[ \t]+\"?(?P<name>[^\s\"]+)", re.MULTILINE)


class GoModules(Frozen):
    """What provisioning downloads for and a test run builds in. `files` holds every module file by path, `directories`
    the modules the tests belong to, and `names` each module's import path by its directory, the root's being empty."""

    id: str
    go: str
    files: dict[str, str]
    directories: tuple[str, ...]
    names: dict[str, str]


class ModuleLock(Frozen):
    """Whether a revision's modules could be downloaded, and why not."""

    status: str
    detail: str


def is_module_file(path: str) -> bool:
    """Whether a path is a module file of the project's own, never one of vendored code or test data."""
    parts = PurePosixPath(path).parts
    return parts[-1] in MODULE_FILES and NOT_SOURCE.isdisjoint(parts[:-1])


def directory_of(path: str) -> str:
    parent = str(PurePosixPath(path).parent)
    if parent == ".":
        return ""
    return parent


def module_directory(path: str, directories: tuple[str, ...]) -> str | None:
    """The nearest module directory above a file, or None when no module holds it."""
    holding = [directory for directory in directories if directory == "" or path.startswith(f"{directory}/")]
    if not holding:
        return None
    return max(holding, key=len)


def go_modules(files: dict[str, str], tests: tuple[str, ...], go: str) -> GoModules | Unresolved:
    modules = {directory_of(path): text for path, text in files.items() if PurePosixPath(path).name == MODULE_FILE}
    names: dict[str, str] = {}
    for directory, text in sorted(modules.items()):
        named = MODULE_DIRECTIVE.search(text)
        if named is not None:
            names[directory] = named.group("name")
    wanted: set[str] = set()
    for path in tests:
        directory = module_directory(path, tuple(names))
        if directory is None:
            return Unresolved(detail=f"no go.mod holds {path}")
        wanted.add(directory)
    for directory in sorted(wanted):
        directive = GO_DIRECTIVE.search(modules[directory])
        if directive is not None and Version(directive.group("version")) > Version(go):
            return Unresolved(detail=f"the module asks for Go {directive.group('version')}, and the image runs {go}")
    directories = tuple(sorted(wanted))
    identity = short_id("gm", go, json.dumps(sorted(files.items())), json.dumps(directories))
    return GoModules(id=identity, go=go, files=files, directories=directories, names=names)
