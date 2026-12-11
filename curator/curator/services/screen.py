"""`curator screen`: count a repository's small corrected pairs from its function histories."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from curator.domain.profile import Source
from curator.domain.screen import Pair, small_pairs
from curator.services.lineage import FileChanges, lineages
from curator.services.ports import GitObjects


@dataclass(frozen=True)
class Screen:
    functions: int
    pairs: tuple[Pair, ...]


def screen(git: GitObjects, source: Source, horizon: date) -> Screen:
    found = lineages(git, source, git.head(source.default_branch), ())
    changes = FileChanges(git=git)
    pairs = tuple(pair for lineage in found for pair in small_pairs(lineage, changes.sizes(lineage), horizon))
    return Screen(functions=len(found), pairs=pairs)
