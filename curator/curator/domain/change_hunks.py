"""A change's hunks, numbered as the frame sees them, and the partial version a narrower option keeps.

A hunk is one run of lines the change replaces, read file by file from the change's base to its reviewed revision.
The hunks are numbered from 1 across every changed file, in path order. A partial version is each file at the base with
only the chosen hunks applied, so it holds exactly the part of the change a narrower option ships."""

from __future__ import annotations

import ast
import difflib

from curator.domain.contracts import CodeRevisions, Frozen
from curator.domain.distil import CodeInputs, Excerpts


class ChangeHunk(Frozen):
    number: int
    path: str
    start: int
    end: int
    replacement: tuple[str, ...]
    removed: tuple[str, ...]


def change_hunks(changed: dict[str, tuple[str, str]]) -> tuple[ChangeHunk, ...]:
    """Every run of replaced lines in each changed file, numbered from 1 across the files in path order."""
    found: list[ChangeHunk] = []
    for path in sorted(changed):
        before, after = changed[path]
        old, new = before.splitlines(keepends=True), after.splitlines(keepends=True)
        for tag, start, end, low, high in difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            found.append(ChangeHunk(number=len(found) + 1, path=path, start=start, end=end, replacement=tuple(new[low:high]), removed=tuple(old[start:end])))
    return tuple(found)


def partial_texts(bases: dict[str, str], hunks: tuple[ChangeHunk, ...], kept: tuple[int, ...]) -> dict[str, str]:
    """Each file a kept hunk touches, at the base with only the kept hunks applied."""
    chosen = [hunk for hunk in hunks if hunk.number in kept]
    texts: dict[str, str] = {}
    for path in sorted({hunk.path for hunk in chosen}):
        lines = bases[path].splitlines(keepends=True)
        for hunk in sorted((hunk for hunk in chosen if hunk.path == path), key=lambda hunk: hunk.start, reverse=True):
            lines[hunk.start:hunk.end] = list(hunk.replacement)
        texts[path] = "".join(lines)
    return texts


def parses(path: str, text: str) -> bool:
    """Whether a partial Python file is still a program. A file in any other language is taken as it is."""
    if not path.endswith(".py"):
        return True
    try:
        ast.parse(text)
    except SyntaxError:
        return False
    return True


def kept_problem(kept: tuple[int, ...], hunks: tuple[ChangeHunk, ...]) -> str | None:
    """Why a narrower option's hunks are not some but not all of the change, or None when they are."""
    numbers = {hunk.number for hunk in hunks}
    chosen = set(kept)
    if not chosen or not chosen <= numbers or chosen == numbers or len(chosen) != len(kept):
        return f"keeps hunks {list(kept)}, which must be some but not all of 1 to {len(hunks)}, each once"
    return None


def hunk_lines(hunks: tuple[ChangeHunk, ...]) -> list[str]:
    """The hunks as the frame reads them: each number, its file, and the lines it removes and adds."""
    lines: list[str] = []
    for hunk in hunks:
        lines.append(f"Hunk {hunk.number}, {hunk.path}, from line {hunk.start + 1}:")
        lines.extend(f"- {line.rstrip()}" for line in hunk.removed)
        lines.extend(f"+ {line.rstrip()}" for line in hunk.replacement)
    return lines


def shown_change(code: CodeInputs, revisions: CodeRevisions, excerpts: Excerpts) -> tuple[tuple[ChangeHunk, ...], dict[str, str]]:
    """The hunks of every changed file the reader is shown, and each file's text at the base."""
    changed: dict[str, tuple[str, str]] = {}
    for path in sorted({excerpt.path for excerpt in excerpts.changes()}):
        before, after = code.blob(path, revisions.base), code.blob(path, revisions.reviewed)
        if before is not None and after is not None:
            changed[path] = (before, after)
    return change_hunks(changed), {path: texts[0] for path, texts in changed.items()}
