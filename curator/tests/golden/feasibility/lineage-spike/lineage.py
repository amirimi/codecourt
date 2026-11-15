"""Zero-model spike, part 1: how many functions in a repository changed behaviour three or more times.

A function's behaviour is taken to change in a commit when its syntax tree, with docstrings removed, differs from
the parent's. Formatting, comments and docstring edits therefore do not count. Renamed files are followed. Usage: lineage.py <bare clone> <package root> [<package root> ...]
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime

RUNNABLE_FROM = datetime(2019, 1, 1, tzinfo=UTC)
REVERT_WORDS = ("revert", "Revert")


def git(clone: str, *arguments: str) -> str:
    return subprocess.run(["git", "--git-dir", clone, *arguments], capture_output=True, text=True, check=True).stdout


def head_files(clone: str, roots: list[str]) -> list[str]:
    names = git(clone, "ls-tree", "-r", "--name-only", "HEAD").splitlines()
    return [name for name in names if name.endswith(".py") and any(name.startswith(f"{root}/") for root in roots) and "/tests/" not in name]


def file_history(clone: str, path: str) -> list[tuple[str, datetime, str, str]]:
    """The commits that touched a file, oldest first, following renames, each with the path it had there."""
    out = git(clone, "log", "--follow", "--format=@@%H%x09%cI%x09%s", "--name-only", "HEAD", "--", path)
    found = []
    header = None
    for line in out.splitlines():
        if line.startswith("@@"):
            header = line[2:].split("\t", 2)
        elif line.strip() and header is not None:
            found.append((header[0], datetime.fromisoformat(header[1]), header[2], line.strip()))
            header = None
    return list(reversed(found))


def blob(clone: str, revision: str, path: str) -> str | None:
    finished = subprocess.run(["git", "--git-dir", clone, "show", f"{revision}:{path}"], capture_output=True, text=True, check=False)
    if finished.returncode != 0:
        return None
    return finished.stdout


def without_docstring(node: ast.AST) -> ast.AST:
    body = getattr(node, "body", None)
    if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        node.body = body[1:] or [ast.Pass()]
    return node


def functions(source: str) -> dict[str, str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    found: dict[str, str] = {}

    def visit(body: list[ast.stmt], prefix: str) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                visit(node.body, f"{prefix}{node.name}.")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found[f"{prefix}{node.name}"] = ast.dump(without_docstring(node), annotate_fields=False, include_attributes=False)

    visit(tree.body, "")
    return found


def main(clone: str, roots: list[str]) -> None:
    changes: dict[str, list[dict[str, object]]] = defaultdict(list)
    for path in head_files(clone, roots):
        previous: dict[str, str] = {}
        for sha, when, subject, at in file_history(clone, path):
            source = blob(clone, sha, at)
            if source is None:
                previous = {}
                continue
            current = functions(source)
            for name, dump in current.items():
                if name in previous and previous[name] != dump:
                    changes[f"{path}::{name}"].append({"sha": sha[:8], "when": when.date().isoformat(), "revert": any(word in subject for word in REVERT_WORDS), "subject": subject[:80]})
            previous = current
    counts = Counter({name: len(found) for name, found in changes.items()})
    recent = Counter({name: sum(1 for item in found if datetime.fromisoformat(str(item["when"])).replace(tzinfo=UTC) >= RUNNABLE_FROM) for name, found in changes.items()})
    reverts = sorted(name for name, found in changes.items() if any(item["revert"] for item in found))
    summary = {
        "functions_changed": len(counts),
        "three_or_more": sum(1 for value in counts.values() if value >= 3),
        "five_or_more": sum(1 for value in counts.values() if value >= 5),
        "three_or_more_since_2019": sum(1 for value in recent.values() if value >= 3),
        "with_a_revert": len(reverts),
        "top": [(name, counts[name], recent[name]) for name, _ in counts.most_common(8)],
    }
    print(json.dumps(summary))
    with open(f"{clone.rstrip('/').split('/')[-1]}.lineage.json", "w") as handle:
        json.dump(changes, handle)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
