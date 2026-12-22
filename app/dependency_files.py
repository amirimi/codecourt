"""The dependency files CodeCourt reads at a repository's root, and the direct dependencies each one names.

`parser_for` maps a root filename to its parser, so adding a format is one entry in `PARSERS`. Each parser reduces a
dependency to its common name. Python names are normalised as pip does. A Go module keeps its last path element
without a `/vN` suffix, a scoped npm package and a Composer package keep their scope or vendor, and Maven, Gradle and
NuGet keep the artifact. Lockfiles are never read, so only what a person chose counts. A file that does not parse
contributes nothing.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable, Iterable

Parser = Callable[[str], Iterable[str]]

REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
PIP_SEPARATORS = re.compile(r"[-_.]+")
GO_VERSION_SUFFIX = re.compile(r"^v\d+$")
GO_REQUIREMENT = re.compile(r"^\s*(?:require\s+)?([^\s()]+)\s+v\S+(.*)$")
MAVEN_DEPENDENCY = re.compile(r"<dependency>(.*?)</dependency>", re.DOTALL)
MAVEN_ARTIFACT = re.compile(r"<artifactId>\s*([^<\s]+)\s*</artifactId>")
GRADLE_NOTATION = re.compile(r"""["']([\w.-]+):([\w.-]+)(?::[^"']*)?["']""")
GEM = re.compile(r"""^\s*gem\s+["']([^"']+)["']""", re.MULTILINE)
PACKAGE_REFERENCE = re.compile(r"""<PackageReference\s+Include=["']([^"']+)["']""")


def pip_name(name: str) -> str:
    return PIP_SEPARATORS.sub("-", name).lower()


def requirement_name(line: str) -> str | None:
    match = REQUIREMENT_NAME.match(line)
    if match is None:
        return None
    return pip_name(match.group(1))


def scoped(name: str) -> str:
    """`@scope/name` and `vendor/name` keep their scope or vendor, and a plain name stays."""
    if "/" in name:
        return name.lstrip("@").split("/", 1)[0].lower()
    return name.lower()


def toml_table(document: dict, path: tuple[str, ...]) -> dict:
    node: object = document
    for key in path:
        if not isinstance(node, dict):
            return {}
        node = node.get(key, {})
    if isinstance(node, dict):
        return node
    return {}


def pyproject(text: str) -> Iterable[str]:
    document = tomllib.loads(text)
    project = toml_table(document, ("project",)).get("dependencies", [])
    names = [requirement_name(entry) for entry in project if isinstance(entry, str)]
    poetry = toml_table(document, ("tool", "poetry", "dependencies"))
    names += [pip_name(key) for key in poetry if key.lower() != "python"]
    return [name for name in names if name is not None]


def requirements(text: str) -> Iterable[str]:
    names = []
    for line in text.splitlines():
        stripped = line.split("#", 1)[0].strip()
        if not stripped or stripped.startswith("-") or "://" in stripped:
            continue
        names.append(requirement_name(stripped))
    return [name for name in names if name is not None]


def pipfile(text: str) -> Iterable[str]:
    return [pip_name(key) for key in toml_table(tomllib.loads(text), ("packages",))]


def go_module(path: str) -> str:
    parts = [part for part in path.split("/") if part]
    if len(parts) > 1 and GO_VERSION_SUFFIX.match(parts[-1]):
        parts = parts[:-1]
    return parts[-1].lower()


def go_mod(text: str) -> Iterable[str]:
    names = []
    inside = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("require ("):
            inside = True
            continue
        if inside and stripped == ")":
            inside = False
            continue
        if not inside and not stripped.startswith("require "):
            continue
        match = GO_REQUIREMENT.match(stripped)
        if match is None or "// indirect" in match.group(2):
            continue
        names.append(go_module(match.group(1)))
    return names


def json_object(text: str) -> dict:
    document = json.loads(text)
    if isinstance(document, dict):
        return document
    return {}


def package_json(text: str) -> Iterable[str]:
    document = json_object(text)
    names = []
    for section in ("dependencies", "devDependencies"):
        table = document.get(section, {})
        if isinstance(table, dict):
            names += [scoped(name) for name in table]
    return names


def cargo_toml(text: str) -> Iterable[str]:
    return [name.lower() for name in toml_table(tomllib.loads(text), ("dependencies",))]


def pom_xml(text: str) -> Iterable[str]:
    names = []
    for block in MAVEN_DEPENDENCY.findall(text):
        artifact = MAVEN_ARTIFACT.search(block)
        if artifact is not None:
            names.append(artifact.group(1).lower())
    return names


def gradle(text: str) -> Iterable[str]:
    return [artifact.lower() for _, artifact in GRADLE_NOTATION.findall(text)]


def gemfile(text: str) -> Iterable[str]:
    return [name.lower() for name in GEM.findall(text)]


def composer_json(text: str) -> Iterable[str]:
    table = json_object(text).get("require", {})
    if not isinstance(table, dict):
        return []
    return [scoped(name) for name in table if "/" in name]


def csproj(text: str) -> Iterable[str]:
    return [PIP_SEPARATORS.sub("-", name).lower() for name in PACKAGE_REFERENCE.findall(text)]


PARSERS: dict[str, Parser] = {
    "pyproject.toml": pyproject,
    "requirements.txt": requirements,
    "Pipfile": pipfile,
    "go.mod": go_mod,
    "package.json": package_json,
    "Cargo.toml": cargo_toml,
    "pom.xml": pom_xml,
    "build.gradle": gradle,
    "build.gradle.kts": gradle,
    "Gemfile": gemfile,
    "composer.json": composer_json,
}
SUFFIX_PARSERS: dict[str, Parser] = {".csproj": csproj}


def parser_for(filename: str) -> Parser | None:
    exact = PARSERS.get(filename)
    if exact is not None:
        return exact
    return next((parser for suffix, parser in SUFFIX_PARSERS.items() if filename.endswith(suffix)), None)


def dependencies_in(filename: str, text: str) -> frozenset[str]:
    """The direct dependencies a root dependency file names, or none when it is not one or does not parse."""
    parser = parser_for(filename)
    if parser is None:
        return frozenset()
    try:
        return frozenset(name for name in parser(text) if name)
    except (ValueError, tomllib.TOMLDecodeError):
        return frozenset()
