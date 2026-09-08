from __future__ import annotations

import re

from app.db import Item


def normalize_python_package(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).lower()


def parse_manifest(manifest: str) -> list[str]:
    lines = manifest.splitlines()
    looks_like_go = any(line.strip().startswith(("module ", "go ", "require ")) for line in lines)
    packages: set[str] = set()

    if looks_like_go:
        in_require_block = False
        for raw_line in lines:
            line = raw_line.split("//", 1)[0].strip()
            if line == "require (":
                in_require_block = True
                continue
            if in_require_block and line == ")":
                in_require_block = False
                continue
            if line.startswith("require "):
                line = line.removeprefix("require ").strip()
            elif not in_require_block:
                continue
            if line:
                packages.add(line.split()[0])
    else:
        for raw_line in lines:
            line = raw_line.split("#", 1)[0].strip()
            if not line or line.startswith(("-", "http://", "https://", "git+")):
                continue
            package = re.split(r"\s*(?:===|==|~=|!=|<=|>=|<|>|@|;|\[)", line, maxsplit=1)[0]
            if package:
                packages.add(normalize_python_package(package))
    return sorted(packages)


def match_dependencies(items: list[Item], dependencies: list[str]) -> tuple[list[str], list[Item]]:
    dependency_set = set(dependencies)
    matched_packages: set[str] = set()
    matching: list[Item] = []
    for item in items:
        item_matched = False
        for fixture_package in item.package_names:
            normalized = (
                fixture_package
                if "/" in fixture_package
                else normalize_python_package(fixture_package)
            )
            if normalized in dependency_set:
                matched_packages.add(fixture_package)
                item_matched = True
        if item_matched:
            matching.append(item)
    return sorted(matched_packages), matching
