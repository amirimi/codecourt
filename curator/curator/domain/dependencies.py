"""What a revision needs installed to run its own tests, read statically from its files (docs/curator.md section 7,
"The second tier"). Nothing here runs upstream code: `setup.py` is read by AST, and only literal values, or names
bound to literals at module level, count.

Runtime requirements always count. Test requirements come from the first source that has any: the files the profile
names, then the conventional requirement files, then `tests_require` with the extras and dependency groups named for
tests, then those named `dev`. A line naming the project itself expands to its runtime requirements and the extras it
asks for, because the project is never installed."""

from __future__ import annotations

import ast
import configparser
import posixpath
import re
import tomllib
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import PurePosixPath
from typing import Literal

from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name

from curator.domain.contracts import Frozen, short_id


CONVENTIONAL_FILES = ("requirements-dev.txt", "dev-requirements.txt", "test-requirements.txt", "requirements-test.txt", "requirements-tests.txt")
CONVENTIONAL_DIRECTORY = "requirements"
CONVENTIONAL_PREFIX = "test"
METADATA_FILES = ("pyproject.toml", "setup.cfg", "setup.py")
TEST_NAMES = ("test", "tests", "testing")
DEV_NAMES = ("dev",)
RUNNER = "pytest"
INTERPRETER_SETTLES = timedelta(days=90)
WHEELS_SETTLE = timedelta(days=180)
FOLLOW_DEPTH = 2
PROJECT_LINE = re.compile(r"^(?:-e\s+|--editable\s+)?\.(?:\[(?P<extras>[^\]]*)\])?/?$")
INCLUDE = re.compile(r"^(?:-r|--requirement)\s*=?\s*(?P<path>\S+)$")


class Interpreter(Frozen):
    version: str
    released: date


class EnvironmentSpec(Frozen):
    """What to resolve for one revision: an interpreter, requirements, the date nothing newer may be installed from,
    the project's distribution name for its stand-in metadata, and the directory its packages import from."""

    id: str
    python: str
    requirements: tuple[str, ...]
    exclude_newer: date
    project: str | None
    source_root: str


class Unresolved(Frozen):
    detail: str


LockStatus = Literal["resolved", "unresolved"]


class EnvironmentLock(Frozen):
    """A spec resolved to exact pins. Revisions whose specs resolve to the same pins share one environment, so its id
    follows the interpreter and the pins alone. Requirements with no wheel for the interpreter by the date are
    `dropped`, and only a spec where pytest itself does not resolve is `unresolved`."""

    id: str
    spec: str
    python: str
    status: LockStatus
    pins: tuple[str, ...]
    dropped: tuple[str, ...]
    detail: str


def lock_id(python: str, pins: tuple[str, ...]) -> str:
    return short_id("env", python, *pins)


@dataclass(frozen=True)
class ProjectInputs:
    name: str | None
    runtime: tuple[str, ...]
    tests: tuple[str, ...]
    extras: dict[str, tuple[str, ...]]
    requires_python: str | None
    dropped: tuple[str, ...]

    @property
    def requirements(self) -> tuple[str, ...]:
        return tuple(sorted(set(self.runtime) | set(self.tests)))


@dataclass
class Metadata:
    name: str | None = None
    runtime: list[str] | None = None
    tests_require: list[str] | None = None
    extras: dict[str, list[str]] | None = None
    groups: dict[str, list[str]] | None = None
    requires_python: str | None = None

    def merge(self, other: Metadata) -> None:
        if self.name is None:
            self.name = other.name
        if self.runtime is None:
            self.runtime = other.runtime
        if self.tests_require is None:
            self.tests_require = other.tests_require
        if self.extras is None:
            self.extras = other.extras
        if self.groups is None:
            self.groups = other.groups
        if self.requires_python is None:
            self.requires_python = other.requires_python


def string_list(value: object) -> list[str] | None:
    if isinstance(value, str):
        return [line.strip() for line in value.splitlines() if line.strip()]
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return list(value)
    return None


def pyproject_metadata(text: str) -> Metadata:
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return Metadata()
    project = document.get("project", {})
    found = Metadata()
    if not isinstance(project, dict):
        return found
    name = project.get("name")
    if isinstance(name, str):
        found.name = name
    found.runtime = string_list(project.get("dependencies"))
    extras = project.get("optional-dependencies")
    if isinstance(extras, dict):
        found.extras = {key: listed for key, value in extras.items() if (listed := string_list(value)) is not None}
    groups = document.get("dependency-groups")
    if isinstance(groups, dict):
        found.groups = {key: group_items(groups, key, 0) for key in groups}
    requires = project.get("requires-python")
    if isinstance(requires, str):
        found.requires_python = requires
    return found


def group_items(groups: dict[str, object], key: str, depth: int) -> list[str]:
    """A dependency group with its `include-group` entries expanded, to a bounded depth."""
    items = groups.get(key)
    if not isinstance(items, list) or depth > FOLLOW_DEPTH:
        return []
    found: list[str] = []
    for item in items:
        if isinstance(item, str):
            found.append(item)
        elif isinstance(item, dict) and isinstance(item.get("include-group"), str):
            found.extend(group_items(groups, str(item["include-group"]), depth + 1))
    return found


def setup_cfg_metadata(text: str) -> Metadata:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(text)
    except configparser.Error:
        return Metadata()
    found = Metadata()
    if parser.has_option("metadata", "name"):
        found.name = parser.get("metadata", "name").strip() or None
    if parser.has_option("options", "install_requires"):
        found.runtime = string_list(parser.get("options", "install_requires"))
    if parser.has_option("options", "tests_require"):
        found.tests_require = string_list(parser.get("options", "tests_require"))
    if parser.has_option("options", "python_requires"):
        found.requires_python = parser.get("options", "python_requires").strip() or None
    if parser.has_section("options.extras_require"):
        found.extras = {key: string_list(value) or [] for key, value in parser.items("options.extras_require")}
    return found


def module_literals(tree: ast.Module) -> dict[str, object]:
    bound: dict[str, object] = {}
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name):
            try:
                bound[statement.targets[0].id] = ast.literal_eval(statement.value)
            except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                continue
    return bound


def keyword_value(node: ast.expr, bound: dict[str, object]) -> object:
    if isinstance(node, ast.Name):
        return bound.get(node.id)
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None


def setup_call(tree: ast.Module) -> ast.Call | None:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            match node.func:
                case ast.Name(id="setup") | ast.Attribute(attr="setup"):
                    return node
    return None


def setup_py_metadata(text: str) -> Metadata:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return Metadata()
    call = setup_call(tree)
    if call is None:
        return Metadata()
    bound = module_literals(tree)
    values = {keyword.arg: keyword_value(keyword.value, bound) for keyword in call.keywords if keyword.arg is not None}
    found = Metadata()
    name = values.get("name")
    if isinstance(name, str):
        found.name = name
    found.runtime = string_list(values.get("install_requires"))
    found.tests_require = string_list(values.get("tests_require"))
    extras = values.get("extras_require")
    if isinstance(extras, dict):
        found.extras = {str(key): listed for key, value in extras.items() if (listed := string_list(value)) is not None}
    requires = values.get("python_requires")
    if isinstance(requires, str):
        found.requires_python = requires
    return found


READERS = {"pyproject.toml": pyproject_metadata, "setup.cfg": setup_cfg_metadata, "setup.py": setup_py_metadata}


def metadata(files: dict[str, str]) -> Metadata:
    found = Metadata()
    for name in METADATA_FILES:
        text = files.get(name)
        if text is not None:
            found.merge(READERS[name](text))
    return found


@dataclass
class Collected:
    requirements: list[str]
    extras_asked: set[str]
    asked_project: bool
    dropped: list[str]


def requirement_line(line: str) -> str:
    return line.split(" #", 1)[0].split("\t#", 1)[0].strip()


def include_target(path: str, included: str) -> str:
    return posixpath.normpath(posixpath.join(posixpath.dirname(path), included))


def read_file(files: dict[str, str], path: str, collected: Collected, depth: int) -> None:
    text = files.get(path)
    if text is None or depth > FOLLOW_DEPTH:
        return
    for raw in text.splitlines():
        line = requirement_line(raw)
        if not line or line.startswith("#"):
            continue
        project = PROJECT_LINE.match(line)
        include = INCLUDE.match(line)
        if project is not None:
            collected.asked_project = True
            extras = project.group("extras") or ""
            collected.extras_asked.update(extra.strip() for extra in extras.split(",") if extra.strip())
        elif include is not None:
            read_file(files, include_target(path, include.group("path")), collected, depth + 1)
        elif line.startswith("-"):
            continue
        else:
            collected.requirements.append(line)


def named(table: dict[str, list[str]] | None, names: tuple[str, ...]) -> list[str]:
    if table is None:
        return []
    return [item for name in names for item in table.get(name, [])]


def requirements_for_tests(files: dict[str, str], named_files: tuple[str, ...], found: Metadata) -> Collected:
    collected = Collected(requirements=[], extras_asked=set(), asked_project=False, dropped=[])
    paths = list(named_files)
    if not paths:
        paths = [path for path in CONVENTIONAL_FILES if path in files]
        paths.extend(sorted(path for path in files if PurePosixPath(path).parent.name == CONVENTIONAL_DIRECTORY and PurePosixPath(path).name.startswith(CONVENTIONAL_PREFIX)))
    for path in paths:
        read_file(files, path, collected, 0)
    if paths:
        return collected
    for names in (TEST_NAMES, DEV_NAMES):
        listed = (found.tests_require or []) + named(found.extras, names) + named(found.groups, names)
        if listed:
            collected.requirements.extend(listed)
            return collected
    return collected


def normalised(lines: list[str], project: str | None, dropped: list[str]) -> tuple[str, ...]:
    found: set[str] = set()
    own = None
    if project is not None:
        own = canonicalize_name(project)
    for line in lines:
        try:
            requirement = Requirement(line)
        except InvalidRequirement:
            dropped.append(line)
            continue
        if requirement.url is not None:
            dropped.append(line)
            continue
        if own is not None and canonicalize_name(requirement.name) == own:
            continue
        found.add(str(requirement))
    return tuple(sorted(found))


def included_paths(path: str, text: str) -> tuple[str, ...]:
    """The requirement files one requirement file includes, relative to the repository."""
    found = []
    for raw in text.splitlines():
        include = INCLUDE.match(requirement_line(raw))
        if include is not None:
            found.append(include_target(path, include.group("path")))
    return tuple(found)


def project_inputs(files: dict[str, str], named_files: tuple[str, ...], fallback_name: str) -> ProjectInputs:
    """The project's name, runtime and test requirements, and interpreter constraint, from its files at one revision.
    A name that is not a literal anywhere is the profile's repository name."""
    found = metadata(files)
    if found.name is None:
        found.name = fallback_name
    collected = requirements_for_tests(files, named_files, found)
    extras = {key: tuple(value) for key, value in (found.extras or {}).items()}
    tests = list(collected.requirements)
    if collected.asked_project:
        for extra in sorted(collected.extras_asked):
            tests.extend(extras.get(extra, ()))
    runtime = normalised(found.runtime or [], found.name, collected.dropped)
    return ProjectInputs(
        name=found.name,
        runtime=runtime,
        tests=normalised(tests, found.name, collected.dropped),
        extras=extras,
        requires_python=found.requires_python,
        dropped=tuple(collected.dropped),
    )


def admitted(requires_python: str | None, interpreter: Interpreter) -> bool:
    if requires_python is None:
        return True
    try:
        return SpecifierSet(requires_python).contains(interpreter.version, prereleases=True)
    except InvalidSpecifier:
        return True


def interpreter_for(requires_python: str | None, committed: date, interpreters: tuple[Interpreter, ...]) -> Interpreter | None:
    """The newest interpreter released at least ninety days before the revision and admitted by it, else the oldest
    it admits."""
    allowed = [interpreter for interpreter in interpreters if admitted(requires_python, interpreter)]
    if not allowed:
        return None
    settled = [interpreter for interpreter in allowed if interpreter.released + INTERPRETER_SETTLES <= committed]
    if settled:
        return max(settled, key=lambda interpreter: interpreter.released)
    return min(allowed, key=lambda interpreter: interpreter.released)


def environment_spec(inputs: ProjectInputs, committed: date, interpreters: tuple[Interpreter, ...], source_root: str) -> EnvironmentSpec | Unresolved:
    """The environment one revision's tests run in. Dependencies resolve as of the revision's date, or six months
    after its interpreter's release when that is later, because packages ship wheels for an interpreter after it."""
    interpreter = interpreter_for(inputs.requires_python, committed, interpreters)
    if interpreter is None:
        return Unresolved(detail=f"no interpreter the image holds satisfies {inputs.requires_python}")
    requirements = (*inputs.requirements, RUNNER)
    exclude_newer = max(committed, interpreter.released + WHEELS_SETTLE)
    identifier = short_id("es", interpreter.version, *requirements, exclude_newer.isoformat(), inputs.name or "", source_root)
    return EnvironmentSpec(id=identifier, python=interpreter.version, requirements=requirements, exclude_newer=exclude_newer, project=inputs.name, source_root=source_root)
