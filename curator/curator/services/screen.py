"""`curator screen`: count a repository's small corrected pairs from its function histories."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from curator.domain.code_shape import changed_line_count
from curator.domain.lineage import Lineage
from curator.domain.profile import Source
from curator.domain.screen import Pair, small_pairs
from curator.services.lineage import decoded, lineages
from curator.services.ports import GitObjects


@dataclass(frozen=True)
class Screen:
    functions: int
    pairs: tuple[Pair, ...]


def file_change(git: GitObjects, sha: str, path: str) -> int:
    """The lines a commit changes in one file, measured against its first parent."""
    info = git.commit(sha)
    assert info is not None, f"the lineage names {sha}, which git cannot read"
    before = ""
    if info.parents:
        before = decoded(git.blob(info.parents[0], path)) or ""
    return changed_line_count(before, decoded(git.blob(sha, path)) or "")


def lineage_sizes(git: GitObjects, lineage: Lineage) -> dict[str, int]:
    return {change.sha: file_change(git, change.sha, change.path) for change in lineage.changes}


def screen(git: GitObjects, source: Source, horizon: date) -> Screen:
    found = lineages(git, source, git.head(source.default_branch), ())
    pairs = tuple(pair for lineage in found for pair in small_pairs(lineage, lineage_sizes(git, lineage), horizon))
    return Screen(functions=len(found), pairs=pairs)
