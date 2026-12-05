"""K1: a journey whose cut or changed lines the catalogue already holds is dropped (section 10, "The catalogue").
"""

from __future__ import annotations

from collections.abc import Iterable

from curator.domain import code_shape
from curator.domain.contracts import CatalogueEntry, Cut, Evidence, Excerpt, GateResult
from curator.domain.evidence_text import excerpt_text
from curator.domain.gates.context import GateContext, verdict
from curator.domain.plan_reading import code_exhibits, plan_cut


def subject_url(evidence: Evidence, cut: Cut) -> str | None:
    version = evidence.episode.version(cut.subject)
    if version is None:
        return None
    return version.url.rstrip("/")


def changed_lines_of(evidence: Evidence, excerpts: Iterable[Excerpt]) -> frozenset[str]:
    found: set[str] = set()
    for excerpt in excerpts:
        before = ""
        if excerpt.before is not None:
            before = excerpt_text(evidence, excerpt.before) or ""
        after = excerpt_text(evidence, excerpt.after) or ""
        found |= code_shape.changed_lines(before, after)
    return frozenset(found)


def catalogued(evidence: Evidence, cut: Cut | None, excerpts: Iterable[Excerpt], catalogue: tuple[CatalogueEntry, ...]) -> list[str]:
    """K1: a published case that reviews the same pull request at the same cut, or shares half the changed lines.
    Decided from the cut and its excerpts alone, so a build can ask before composing."""
    lines = changed_lines_of(evidence, excerpts)
    url, reviewed = None, None
    if cut is not None:
        url = subject_url(evidence, cut)
        if cut.code is not None:
            reviewed = cut.code.reviewed
    problems = []
    for entry in catalogue:
        entry_url = None
        if entry.subject_url is not None:
            entry_url = entry.subject_url.rstrip("/")
        if url is not None and entry_url == url and entry.reviewed == reviewed:
            problems.append(f"{entry.case} already reviews this pull request at this cut")
        elif lines and 2 * len(lines & entry.changed_lines) >= len(lines):
            problems.append(f"{entry.case} shares half of this case's changed lines")
    return problems


def gate_k1(context: GateContext) -> GateResult:
    cut = plan_cut(context.plan, context.evidence)
    return verdict("K1", catalogued(context.evidence, cut, code_exhibits(context.plan, context.evidence), context.catalogue))
