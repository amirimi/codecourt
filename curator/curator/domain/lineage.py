"""A function's lineage and its interest, read from git alone (rulebook 4, "Lineage and ranking").

A function changes in a commit when its syntax tree, docstrings removed, differs from the parent's version. A change
is tested when the same commit edits a test line that names the function. Ranking orders lineages by four keys in
turn and passes no judgement: a revert, a changed assertion, a tested change soon after another, and the number of
tested changes, each counted only from the profile's horizon on."""

from __future__ import annotations

import ast
import difflib
import re
import warnings
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal


QUICK_FOLLOW_UP = timedelta(days=365)
REVERT_SUBJECT = 'Revert "'
REVERTED_COMMIT = re.compile(r"This reverts commit ([0-9a-f]{7,40})")
ASSERTION = re.compile(r"\bassert")

ChangeKind = Literal["created", "changed"]


def without_docstring(node: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.FunctionDef | ast.AsyncFunctionDef:
    body = node.body
    first = body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        rest: list[ast.stmt] = body[1:]
        if not rest:
            rest = [ast.Pass()]
        node.body = rest
    return node


def function_trees(source: str) -> dict[str, str]:
    """Each function and method of a module by qualified name, as its syntax tree with the docstring removed."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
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


@dataclass(frozen=True)
class SuiteEdit:
    """The lines one commit removed from and added to its test files."""

    removed: tuple[str, ...]
    added: tuple[str, ...]


def suite_edit(pairs: tuple[tuple[str | None, str | None], ...]) -> SuiteEdit:
    """The edit across test files, each given as its text before and after the commit."""
    removed: list[str] = []
    added: list[str] = []
    for before, after in pairs:
        old_lines = (before or "").splitlines()
        new_lines = (after or "").splitlines()
        matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
        for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
            if tag in ("replace", "delete"):
                removed.extend(old_lines[old_start:old_end])
            if tag in ("replace", "insert"):
                added.extend(new_lines[new_start:new_end])
    return SuiteEdit(removed=tuple(removed), added=tuple(added))


def member_pattern(member: str) -> re.Pattern[str]:
    return re.compile(rf"\b{re.escape(member.rsplit('.', 1)[-1])}\b")


@dataclass(frozen=True)
class FunctionChange:
    """One commit that created or changed the function, with the path its file had there."""

    sha: str
    path: str
    kind: ChangeKind
    committed_at: datetime
    subject: str
    tested: bool
    assertion_changed: bool
    reverts: str | None
    is_revert: bool


def reverted_commit(message: str) -> str | None:
    found = REVERTED_COMMIT.search(message)
    if found is None:
        return None
    return found.group(1)


def function_change(sha: str, path: str, kind: ChangeKind, committed_at: datetime, message: str, member: str, edit: SuiteEdit) -> FunctionChange:
    pattern = member_pattern(member)
    subject = next(iter(message.splitlines()), "")
    named = [line for line in (*edit.removed, *edit.added) if pattern.search(line)]
    assertion = any(pattern.search(line) and ASSERTION.search(line) for line in edit.removed)
    reverts = reverted_commit(message)
    return FunctionChange(
        sha=sha,
        path=path,
        kind=kind,
        committed_at=committed_at,
        subject=subject,
        tested=bool(named),
        assertion_changed=assertion,
        reverts=reverts,
        is_revert=subject.startswith(REVERT_SUBJECT) or reverts is not None,
    )


@dataclass(frozen=True)
class Lineage:
    """Every change to one function, oldest first. `path` is the file at the head the lineage was read from."""

    path: str
    member: str
    changes: tuple[FunctionChange, ...]

    @property
    def key(self) -> str:
        return f"{self.path}::{self.member}"

    def since(self, horizon: date) -> tuple[FunctionChange, ...]:
        return tuple(change for change in self.changes if change.committed_at.date() >= horizon)

    def reverts_within(self, horizon: date) -> bool:
        shas = {change.sha for change in self.changes}
        for change in self.since(horizon):
            if change.reverts is not None and any(sha.startswith(change.reverts) for sha in shas):
                return True
            if change.is_revert and change.reverts is None:
                return True
        return False


@dataclass(frozen=True)
class Interest:
    """The ranking keys, compared in this order."""

    revert: bool
    assertion_changed: bool
    quick_follow_up: bool
    tested: int
    changed: int


def quick_follow_up(tested: tuple[FunctionChange, ...]) -> bool:
    return any(later.committed_at - earlier.committed_at <= QUICK_FOLLOW_UP for earlier, later in zip(tested, tested[1:]))


def interest(lineage: Lineage, horizon: date) -> Interest:
    recent = lineage.since(horizon)
    tested = tuple(change for change in recent if change.tested)
    return Interest(
        revert=lineage.reverts_within(horizon),
        assertion_changed=any(change.assertion_changed for change in tested),
        quick_follow_up=quick_follow_up(tested),
        tested=len(tested),
        changed=len(recent),
    )


def ranking_key(lineage: Lineage, horizon: date, pairs: dict[str, int]) -> tuple[int, int, int, int, int, str]:
    found = interest(lineage, horizon)
    return (-pairs.get(lineage.key, 0), -int(found.revert), -int(found.assertion_changed), -int(found.quick_follow_up), -found.tested, lineage.key)


def ranked(lineages: tuple[Lineage, ...], horizon: date, pairs: dict[str, int]) -> tuple[Lineage, ...]:
    """Lineages with at least one tested change since the horizon, the most small corrected pairs first, then the most
    interesting, ties by key. `pairs` counts each lineage's pairs by its key."""
    candidates = tuple(lineage for lineage in lineages if interest(lineage, horizon).tested > 0)
    return tuple(sorted(candidates, key=lambda lineage: ranking_key(lineage, horizon, pairs)))
