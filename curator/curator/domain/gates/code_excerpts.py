"""C1, C2 and C5 to C7: shown code is upstream's by elision alone, and what it leaves out is named (section 10, "Code")."""

from __future__ import annotations

from curator.domain import code_shape
from curator.domain.contracts import Cut, Excerpt, ExcerptSide, GateResult
from curator.domain.elision import holds_marker
from curator.domain.evidence_text import blob_version, excerpt_sides, excerpt_text, kept_text, side_blob, version_text
from curator.domain.gates.context import GateContext, lines_in, tests_journey, verdict
from curator.domain.hunks import marker_problem, uneven_members
from curator.domain.plan_reading import code_exhibits, shown_excerpts
from curator.domain.readers import reader_at
from curator.domain.source_shape import SourceReader, merged


def side_pairs(context: GateContext) -> list[tuple[Excerpt, str, str | None, str | None]]:
    """Every shown excerpt side as its excerpt, revision, text and upstream blob."""
    pairs = []
    for excerpt in shown_excerpts(context.plan, context.evidence):
        for side in excerpt_sides(excerpt):
            pairs.append((excerpt, side.revision, excerpt_text(context.evidence, side), side_blob(context.evidence, side)))
    return pairs


def gate_c1(context: GateContext) -> GateResult:
    problems = []
    for excerpt, revision, text, blob in side_pairs(context):
        if text is None or blob is None:
            problems.append(f"{excerpt.path} at {revision[:8]} has no text to compare")
            continue
        missing = code_shape.in_order_with_markers(reader_at(excerpt.path), text, blob)
        if missing is not None:
            problems.append(f"line {missing} of {excerpt.path} at {revision[:8]} is not in the upstream blob in order")
    return verdict("C1", problems)


def side_elision_problem(reader: SourceReader, blob: str, side: ExcerptSide, tests: bool) -> str | None:
    """Why one side is not whole statements and members, with the marked runs a tests journey allows, or None."""
    if not side.markers:
        return reader.elision_problem(blob, frozenset(lines_in(side.kept)))
    if list(side.kept) != sorted(side.kept):
        return "the kept ranges are out of order"
    problem = reader.elision_problem(blob, frozenset(lines_in(merged([*side.kept, *side.markers]))))
    if problem is not None:
        return problem
    if not tests:
        return "a journey whose evidence is harness probes holds a marker"
    return marker_problem(reader, blob, side.kept, side.markers)


def uneven_problems(context: GateContext, excerpt: Excerpt) -> list[str]:
    """The members the two sides share word for word and show differently."""
    if excerpt.before is None:
        return []
    before, after = side_blob(context.evidence, excerpt.before), side_blob(context.evidence, excerpt.after)
    if before is None or after is None:
        return []
    kept_before, kept_after = frozenset(lines_in(excerpt.before.kept)), frozenset(lines_in(excerpt.after.kept))
    uneven = uneven_members(reader_at(excerpt.path), before, after, kept_before, kept_after)
    return [f"{name} in {excerpt.path} is the same at both revisions and its two sides show different lines" for name in uneven]


def gate_c2(context: GateContext) -> GateResult:
    problems = []
    tests = tests_journey(context)
    for excerpt in shown_excerpts(context.plan, context.evidence):
        for side in excerpt_sides(excerpt):
            blob = side_blob(context.evidence, side)
            text = excerpt_text(context.evidence, side)
            where = f"{excerpt.path} at {side.revision[:8]}"
            if blob is None or text is None:
                problems.append(f"{where} has no text to compare")
                continue
            reader = reader_at(excerpt.path)
            problem = side_elision_problem(reader, blob, side, tests)
            if problem is not None:
                problems.append(f"{where}: {problem}")
            elif kept_text(reader, blob, side.kept, side.markers) != text:
                problems.append(f"{where} is not exactly its kept upstream lines")
        problems.extend(uneven_problems(context, excerpt))
    return verdict("C2", problems)


def gate_c7(context: GateContext) -> GateResult:
    """Every member that holds a marker is named, so the provenance note names it."""
    problems = []
    for excerpt in shown_excerpts(context.plan, context.evidence):
        for side in excerpt_sides(excerpt):
            blob = side_blob(context.evidence, side)
            if blob is None or not side.markers:
                continue
            holding = {unit.name for unit in reader_at(excerpt.path).units(blob) if unit.kind in ("statement", "member") and any(unit.start <= start <= unit.end for start, _ in side.markers)}
            problems.extend(f"{name} in {excerpt.path} holds a marker and is not named" for name in sorted(holding - set(excerpt.marked)))
    return verdict("C7", problems)


def cut_excerpts(context: GateContext, cut: Cut) -> tuple[Excerpt, ...]:
    if cut.code is None:
        return ()
    reviewed = cut.code.reviewed
    return tuple(excerpt for excerpt in code_exhibits(context.plan, context.evidence) if excerpt.after.revision == reviewed)


def plan_cuts(context: GateContext) -> tuple[Cut, ...]:
    ids = [*context.plan.cuts, *(decision.cut for decision in context.plan.decisions)]
    return tuple(cut for cut_id in dict.fromkeys(ids) if (cut := context.evidence.episode.cut(cut_id)) is not None)


def gate_c5(context: GateContext) -> GateResult:
    problems = []
    for excerpt, revision, text, _ in side_pairs(context):
        if text is None or (not holds_marker(text) and not reader_at(excerpt.path).parses(text)):
            problems.append(f"{excerpt.path} at {revision[:8]} does not parse")
    return verdict("C5", problems)


def left_out_names(excerpt: Excerpt) -> set[str]:
    return {*excerpt.left_out, *(name.rsplit(".", 1)[-1] for name in excerpt.left_out)}


def covered_keys(reader: SourceReader, blob: str, side: ExcerptSide) -> set[str]:
    """The members a side keeps, by their kept lines and the runs its markers stand for."""
    covered = lines_in(side.kept) | lines_in(side.markers)
    return {member.key for member in reader.members(blob) or () if set(range(member.start, member.end + 1)) <= covered}


def unnamed_changes(context: GateContext, cut: Cut, excerpt: Excerpt) -> list[str]:
    assert cut.code is not None, "a cut with excerpts compares code"
    evidence = context.evidence
    base = blob_version(evidence.episode, excerpt.path, cut.code.base)
    base_text = None
    if base is not None:
        base_text = version_text(evidence, base)
    if base_text is None and excerpt.before is not None:
        base_text = side_blob(evidence, excerpt.before)
    head_text = side_blob(evidence, excerpt.after)
    if base_text is None or head_text is None:
        return [f"{excerpt.path} has no blobs to compare"]
    reader = reader_at(excerpt.path)
    old, new = code_shape.member_sources(reader, base_text), code_shape.member_sources(reader, head_text)
    changed = code_shape.changed_members(reader, base_text, head_text)
    if old is None or new is None or changed is None:
        return [f"{excerpt.path} does not parse upstream"]
    shown_after = excerpt_text(evidence, excerpt.after) or ""
    covered_after = covered_keys(reader, head_text, excerpt.after)
    shown_before = ""
    covered_before: set[str] = set()
    if excerpt.before is not None:
        shown_before = excerpt_text(evidence, excerpt.before) or ""
        before_blob = side_blob(evidence, excerpt.before)
        if before_blob is not None:
            covered_before = covered_keys(reader, before_blob, excerpt.before)
    named = left_out_names(excerpt)
    problems = []
    for key in changed:
        if key in new and (new[key] in shown_after or key in covered_after):
            continue
        if key not in new and key in old and (old[key] in shown_before or key in covered_before):
            continue
        if key not in named and key.rsplit(".", 1)[-1] not in named:
            problems.append(f"{key} in {excerpt.path} changed, is not shown, and is not named as left out")
    return problems


def gate_c6(context: GateContext) -> GateResult:
    problems = []
    for cut in plan_cuts(context):
        for excerpt in cut_excerpts(context, cut):
            problems.extend(unnamed_changes(context, cut, excerpt))
    return verdict("C6", problems)
