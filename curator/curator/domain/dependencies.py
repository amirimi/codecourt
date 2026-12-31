"""What a revision needs installed to run its own tests, read statically from its files (docs/curator.md section 7,
"The second tier"). Nothing here runs upstream code: `setup.py` is read by AST, and only literal values, or names
bound to literals at module level, count.

Runtime requirements always count. Test requirements come from the first source that has any: the files the profile
names, then the conventional requirement files, then a root `requirements.txt` that names pytest, then tox's base
test environment, then the noxfile's test sessions,
then `tests_require` with the extras and dependency groups named for tests, then those named `dev`. A line naming the project itself expands to its runtime requirements and the extras it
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

from packaging.markers import Marker
from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name
from pydantic import field_validator

from curator.domain.contracts import Frozen, short_id


ROOT_REQUIREMENTS = "requirements.txt"
TEST_RUNNER = "pytest"
PLUGIN_GROUP = "pytest11"
CONVENTIONAL_FILES = ("requirements-dev.txt", "dev-requirements.txt", "test-requirements.txt", "requirements-test.txt", "requirements-tests.txt")
CONVENTIONAL_DIRECTORY = "requirements"
CONVENTIONAL_PREFIX = "test"
METADATA_FILES = ("pyproject.toml", "setup.cfg", "setup.py")
TOX_FILE = "tox.ini"
NOX_FILE = "noxfile.py"
TOX_SECTION = "testenv"
RUNNER_FILES = (TOX_FILE, NOX_FILE)
TOX_ENV_DEFAULT = re.compile(r"\{env:[^:{}]+:(?P<default>[^{}]*)\}")
TOX_FACTOR = re.compile(r"^(?P<factors>[\w.{},-]+):\s+(?P<value>.+)$")
TEST_NAMES = ("test", "tests", "testing")
DEV_NAMES = ("dev",)
RUNNER = "pytest"
UNKNOWN_VERSION = "0.0.0"
INTERPRETER_SETTLES = timedelta(days=90)
WHEELS_SETTLE = timedelta(days=180)
FOLLOW_DEPTH = 2
PROJECT_LINE = re.compile(r"^(?:-e\s+|--editable\s+)?\.(?:\[(?P<extras>[^\]]*)\])?/?$")
ANY_VERSION = re.compile(r"^(?P<name>[\w.-]+)\s*>=?\s*dev$")
INCLUDE = re.compile(r"^(?:-r|--requirement)\s*=?\s*(?P<path>\S+)$")


class Interpreter(Frozen):
    version: str
    released: date


class EnvironmentSpec(Frozen):
    """What to resolve for one revision: an interpreter, requirements, the date nothing newer may be installed from,
    the project's distribution name and pytest plugins for its stand-in metadata, and the directory its packages import
    from."""

    id: str
    python: str
    requirements: tuple[str, ...]
    exclude_newer: date
    project: str | None
    source_root: str
    plugins: tuple[str, ...]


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
    plugins: tuple[str, ...]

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
    plugins: list[str] | None = None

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
        if self.plugins is None:
            self.plugins = other.plugins


def string_list(value: object) -> list[str] | None:
    if isinstance(value, str):
        return [line.strip() for line in value.splitlines() if line.strip()]
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return list(value)
    return None


def entry_lines(value: object) -> list[str] | None:
    """Entry points of one group as `name = value` lines, from a table, a list of lines or an ini block."""
    if isinstance(value, dict) and all(isinstance(key, str) and isinstance(item, str) for key, item in value.items()):
        return [f"{key} = {item}" for key, item in value.items()]
    listed = string_list(value)
    if listed is None:
        return None
    return [" = ".join(part.strip() for part in line.split("=", 1)) for line in listed if "=" in line]


def nested(table: dict[str, object], keys: tuple[str, ...]) -> dict[str, object]:
    """The table at a path of keys, or an empty one when any step is missing or not a table."""
    found: object = table
    for key in keys:
        if not isinstance(found, dict):
            return {}
        found = found.get(key, {})
    if not isinstance(found, dict):
        return {}
    return found


def pyproject_version_files(text: str) -> tuple[str, ...]:
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return ()
    tool = document.get("tool", {})
    if not isinstance(tool, dict):
        return ()
    found: list[str] = []
    hatch_vcs = nested(tool, ("hatch", "build", "hooks", "vcs"))
    if isinstance(hatch_vcs.get("version-file"), str):
        found.append(hatch_vcs["version-file"])
    scm = tool.get("setuptools_scm", {})
    if isinstance(scm, dict):
        found.extend(scm[key] for key in ("write_to", "version_file") if isinstance(scm.get(key), str))
    return tuple(found)


def setup_py_version_files(text: str) -> tuple[str, ...]:
    """The file `setup.py` asks setuptools_scm to write, from a literal `use_scm_version`."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return ()
    call = setup_call(tree)
    if call is None:
        return ()
    bound = module_values(tree)
    for keyword in call.keywords:
        if keyword.arg == "use_scm_version":
            options = evaluated(keyword.value, bound)
            if isinstance(options, dict) and isinstance(options.get("write_to"), str):
                return (options["write_to"],)
    return ()


def generated_version_files(files: dict[str, str]) -> tuple[str, ...]:
    """The version modules a build backend writes into the tree, as `pyproject.toml` and `setup.py` name them. The
    project is never built, so a tree that imports one needs a stand-in."""
    found = (*pyproject_version_files(files.get("pyproject.toml", "")), *setup_py_version_files(files.get("setup.py", "")))
    return tuple(dict.fromkeys(found))


def pinned_version(project: str | None, pins: tuple[str, ...]) -> str:
    """The version the project's environment pins the project itself at, as pytest's does, or 0.0.0 for one that is no
    dependency of its own tests."""
    if project is None:
        return UNKNOWN_VERSION
    for pin in pins:
        requirement = Requirement(pin)
        if canonicalize_name(requirement.name) == canonicalize_name(project):
            return exact_version(requirement) or UNKNOWN_VERSION
    return UNKNOWN_VERSION


def exact_version(requirement: Requirement) -> str | None:
    """The one version a requirement admits, or None when it admits several."""
    specifiers = list(requirement.specifier)
    if len(specifiers) != 1 or specifiers[0].operator != "==" or specifiers[0].version.endswith(".*"):
        return None
    return specifiers[0].version


class SourceBuild(Frozen):
    """One package at one exact version that provisioning may build from source, since it has no wheel. A dated one
    applies only to environments of its release day or later, which are the ones that could have installed it."""

    pin: str
    released: date | None = None

    @field_validator("pin")
    @classmethod
    def names_one_exact_version(cls, pin: str) -> str:
        if not is_exact_pin(pin):
            raise ValueError(f"the source build {pin!r} is not one package at one exact version")
        return pin


def builds_by(day: date, builds: tuple[SourceBuild, ...]) -> tuple[str, ...]:
    return tuple(build.pin for build in builds if build.released is None or build.released <= day)


def is_exact_pin(line: str) -> bool:
    """Whether a line is `name==version` and nothing more."""
    try:
        requirement = Requirement(line)
    except InvalidRequirement:
        return False
    return line == f"{requirement.name}=={exact_version(requirement)}"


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
    entry_points = project.get("entry-points")
    if isinstance(entry_points, dict):
        found.plugins = entry_lines(entry_points.get(PLUGIN_GROUP))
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
    if parser.has_option("options.entry_points", PLUGIN_GROUP):
        found.plugins = entry_lines(parser.get("options.entry_points", PLUGIN_GROUP))
    return found


def evaluated(node: ast.expr, bound: dict[str, object]) -> object:
    """A value built only from literals, names bound earlier, string-keyed lookups and `+`, or None."""
    match node:
        case ast.Constant(value=value):
            return value
        case ast.List(elts=elements) | ast.Tuple(elts=elements):
            items = [evaluated(element, bound) for element in elements]
            if any(item is None for item in items):
                return None
            return items
        case ast.Dict(keys=keys, values=values):
            table: dict[object, object] = {}
            for key, value in zip(keys, values, strict=True):
                if key is None:
                    return None
                table[evaluated(key, bound)] = evaluated(value, bound)
            return table
        case ast.Name(id=name):
            return bound.get(name)
        case ast.Subscript(value=container, slice=ast.Constant(value=str() as key)):
            found = evaluated(container, bound)
            if isinstance(found, dict):
                return found.get(key)
            return None
        case ast.BinOp(left=left, op=ast.Add(), right=right):
            first, second = evaluated(left, bound), evaluated(right, bound)
            if isinstance(first, list) and isinstance(second, list):
                return [*first, *second]
            if isinstance(first, str) and isinstance(second, str):
                return first + second
            return None
    return None


def module_values(tree: ast.Module) -> dict[str, object]:
    """The module-level names `setup.py` binds, in order, with `TABLE["key"] = ...` applied to a bound table."""
    bound: dict[str, object] = {}
    for statement in tree.body:
        if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
            continue
        value = evaluated(statement.value, bound)
        match statement.targets[0]:
            case ast.Name(id=name) if value is not None:
                bound[name] = value
            case ast.Subscript(value=ast.Name(id=name), slice=ast.Constant(value=str() as key)) if isinstance(bound.get(name), dict) and value is not None:
                table = bound[name]
                assert isinstance(table, dict)
                table[key] = value
    return bound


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
    bound = module_values(tree)
    values = {keyword.arg: evaluated(keyword.value, bound) for keyword in call.keywords if keyword.arg is not None}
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
    entry_points = values.get("entry_points")
    if isinstance(entry_points, dict):
        found.plugins = entry_lines(entry_points.get(PLUGIN_GROUP))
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
    read_lines(files, path, text.splitlines(), collected, depth)


def read_lines(files: dict[str, str], path: str, lines: list[str], collected: Collected, depth: int) -> None:
    """Requirement lines as one file at `path` holds them: comments, options and includes understood."""
    for raw in lines:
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


def tox_lines(text: str) -> tuple[list[str], list[str]]:
    """The `deps` and `extras` of tox's base test environment. A dependency drawn from another section is skipped."""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(text)
    except configparser.Error:
        return [], []
    if not parser.has_section(TOX_SECTION):
        return [], []
    deps = [line for line in tox_values(parser.get(TOX_SECTION, "deps", fallback="")) if "{" not in line]
    extras = [extra.strip() for line in tox_values(parser.get(TOX_SECTION, "extras", fallback="")) for extra in line.split(",") if extra.strip()]
    return deps, extras


def tox_values(text: str) -> list[str]:
    """The lines of a tox setting that apply to a test environment: unconditional ones, and those whose factors, as
    in `tests: hypothesis`, name tests. An environment substitution such as `{env:EXTRAS:tests}` takes its default."""
    found = []
    for raw in string_list(text) or []:
        line = TOX_ENV_DEFAULT.sub(lambda matched: matched.group("default"), raw)
        conditioned = TOX_FACTOR.match(line)
        if conditioned is None:
            found.append(line)
        elif any(factor.startswith(CONVENTIONAL_PREFIX) for factor in re.split(r"[,-]", conditioned.group("factors"))):
            found.append(conditioned.group("value"))
    return found


def install_lines(call: ast.Call) -> list[str]:
    """One `session.install(...)` as requirement lines, an option joined to the value after it."""
    values = [argument.value for argument in call.args if isinstance(argument, ast.Constant) and isinstance(argument.value, str)]
    if len(values) != len(call.args):
        return []
    lines: list[str] = []
    for value in values:
        if lines and lines[-1] in ("-r", "--requirement", "-e", "--editable", "-c"):
            lines[-1] = f"{lines[-1]} {value}"
        else:
            lines.append(value)
    return lines


def nox_lines(text: str) -> list[str]:
    """What the noxfile's test sessions install: every literal `session.install` in a function named `test*`."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    lines: list[str] = []
    for statement in tree.body:
        if isinstance(statement, ast.FunctionDef) and statement.name.startswith(CONVENTIONAL_PREFIX):
            for node in ast.walk(statement):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "install":
                    lines.extend(install_lines(node))
    return lines


def requirement_includes(path: str, text: str) -> tuple[str, ...]:
    """The requirement files a requirement file, `tox.ini` or the noxfile includes."""
    if path == TOX_FILE:
        return included_paths(path, "\n".join(tox_lines(text)[0]))
    if path == NOX_FILE:
        return included_paths(path, "\n".join(nox_lines(text)))
    if path.endswith(".txt"):
        return included_paths(path, text)
    return ()


def names_test_runner(text: str) -> bool:
    """Whether a requirement file lists pytest itself, which marks a root `requirements.txt` as the test environment."""
    for raw in text.splitlines():
        try:
            requirement = Requirement(requirement_line(raw))
        except InvalidRequirement:
            continue
        if canonicalize_name(requirement.name) == TEST_RUNNER:
            return True
    return False


def found_any(collected: Collected) -> bool:
    return bool(collected.requirements) or collected.asked_project


def requirements_for_tests(files: dict[str, str], named_files: tuple[str, ...], found: Metadata) -> Collected:
    """The first source of test requirements that has any, in the order the module docstring gives."""
    collected = Collected(requirements=[], extras_asked=set(), asked_project=False, dropped=[])
    paths = list(named_files)
    if not paths:
        paths = [path for path in CONVENTIONAL_FILES if path in files]
        paths.extend(sorted(path for path in files if PurePosixPath(path).parent == PurePosixPath(CONVENTIONAL_DIRECTORY) and PurePosixPath(path).name.startswith(CONVENTIONAL_PREFIX)))
    if not paths and names_test_runner(files.get(ROOT_REQUIREMENTS, "")):
        paths = [ROOT_REQUIREMENTS]
    for path in paths:
        read_file(files, path, collected, 0)
    if paths:
        return collected
    deps, extras = tox_lines(files.get(TOX_FILE, ""))
    read_lines(files, TOX_FILE, deps, collected, 0)
    if extras:
        collected.asked_project = True
        collected.extras_asked.update(extras)
    if found_any(collected):
        return collected
    read_lines(files, NOX_FILE, nox_lines(files.get(NOX_FILE, "")), collected, 0)
    if found_any(collected):
        return collected
    for names in (TEST_NAMES, DEV_NAMES):
        listed = (found.tests_require or []) + named(found.extras, names) + named(found.groups, names)
        if listed:
            collected.requirements.extend(listed)
            return collected
    return collected


def current_form(line: str) -> str:
    """A requirement line as today's tools read it. `pytz>dev` once meant any version of pytz."""
    old = ANY_VERSION.match(line)
    if old is None:
        return line
    return old.group("name")


def normalised(lines: list[str], project: str | None, dropped: list[str]) -> tuple[str, ...]:
    found: set[str] = set()
    own = None
    if project is not None:
        own = canonicalize_name(project)
    for line in lines:
        try:
            requirement = Requirement(current_form(line))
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


def own_extras(lines: list[str], project: str) -> list[tuple[str, Marker | None]]:
    """The extras test requirements ask of the project itself, such as `anyio[trio]` in anyio's test group, each with
    the marker of the line that asks for it."""
    own = canonicalize_name(project)
    found: list[tuple[str, Marker | None]] = []
    for line in lines:
        try:
            requirement = Requirement(line)
        except InvalidRequirement:
            continue
        if canonicalize_name(requirement.name) == own:
            found.extend((extra, requirement.marker) for extra in sorted(requirement.extras))
    return found


def under(line: str, marker: Marker | None) -> str:
    """A requirement line that applies only where `marker` holds too."""
    if marker is None:
        return line
    try:
        requirement = Requirement(line)
    except InvalidRequirement:
        return line
    if requirement.marker is None:
        requirement.marker = marker
    else:
        requirement.marker = Marker(f"({requirement.marker}) and ({marker})")
    return str(requirement)


def project_inputs(files: dict[str, str], named_files: tuple[str, ...], named_extras: tuple[str, ...], fallback_name: str) -> ProjectInputs:
    """The project's name, runtime and test requirements, and interpreter constraint, from its files at one revision.
    A name that is not a literal anywhere is the profile's repository name. The tests also get the project's extras
    that a test requirement asks of the project itself, and those the profile names, because the project's CI installs
    them though no test source lists them."""
    found = metadata(files)
    if found.name is None:
        found.name = fallback_name
    collected = requirements_for_tests(files, named_files, found)
    extras = {key: tuple(value) for key, value in (found.extras or {}).items()}
    tests = list(collected.requirements)
    asked = set(named_extras)
    if collected.asked_project:
        asked |= collected.extras_asked
    for extra in sorted(asked):
        tests.extend(extras.get(extra, ()))
    for extra, marker in own_extras(tests, found.name):
        tests.extend(under(line, marker) for line in extras.get(extra, ()))
    runtime = normalised(found.runtime or [], found.name, collected.dropped)
    return ProjectInputs(
        name=found.name,
        runtime=runtime,
        tests=normalised(tests, found.name, collected.dropped),
        extras=extras,
        requires_python=found.requires_python,
        dropped=tuple(collected.dropped),
        plugins=tuple(found.plugins or ()),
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
    identifier = short_id("es", interpreter.version, *requirements, exclude_newer.isoformat(), inputs.name or "", source_root, *inputs.plugins)
    return EnvironmentSpec(id=identifier, python=interpreter.version, requirements=requirements, exclude_newer=exclude_newer, project=inputs.name, source_root=source_root, plugins=inputs.plugins)
