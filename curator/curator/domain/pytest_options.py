"""The plugins a revision's own pytest options load or turn off. A test run clears `addopts`, and a project that loads
its test plugin there, or turns one off, needs that part of it kept."""

from __future__ import annotations

import configparser
import shlex
import tomllib
from collections.abc import Callable

from curator.domain.dependencies import nested


PLUGIN_OPTION = "-p"
ADDED_OPTIONS = "addopts"


def pyproject_options(text: str) -> list[str] | None:
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    for keys in (("tool", "pytest", "ini_options"), ("tool", "pytest")):
        table = nested(document, keys)
        if table:
            return option_words(table.get(ADDED_OPTIONS, ""))
    return None


def ini_options(section: str) -> Callable[[str], list[str] | None]:
    def read(text: str) -> list[str] | None:
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            parser.read_string(text)
        except configparser.Error:
            return None
        if not parser.has_section(section):
            return None
        return option_words(parser.get(section, ADDED_OPTIONS, fallback=""))

    return read


def option_words(value: object) -> list[str]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    if not isinstance(value, str):
        return []
    try:
        return shlex.split(value)
    except ValueError:
        return []


OPTION_READERS: dict[str, Callable[[str], list[str] | None]] = {
    "pytest.ini": ini_options("pytest"),
    "pyproject.toml": pyproject_options,
    "tox.ini": ini_options("pytest"),
    "setup.cfg": ini_options("tool:pytest"),
}


def added_options(files: dict[str, str]) -> list[str]:
    """The `addopts` of the first file that configures pytest, in pytest's own order."""
    for name, read in OPTION_READERS.items():
        if name in files:
            found = read(files[name])
            if found is not None:
                return found
    return []


def plugin_options(files: dict[str, str]) -> tuple[str, ...]:
    """The value of every `-p` in the revision's `addopts`, such as `pytester` or `no:aiohttp`."""
    found: list[str] = []
    awaiting = False
    for word in added_options(files):
        if awaiting:
            found.append(word)
            awaiting = False
        elif word == PLUGIN_OPTION:
            awaiting = True
        elif word.startswith(PLUGIN_OPTION):
            found.append(word.removeprefix(PLUGIN_OPTION))
    return tuple(found)
