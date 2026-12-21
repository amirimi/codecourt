"""Distilling: the code a plan's exhibits show, chosen by rule (section 8, "Distilling").

Files are the pull request's changed files that hold a member the discriminating probe executed at `reviewed`,
ranked by executed lines. In each, every member the pull request changed is kept, with every statement the harness
used to run the probes, so the excerpt runs by itself. For harness probes kept members stay whole. For tests a kept
function shows its hunks, and each longer run of other lines is marked. Everything else is elided. When the excerpts
pass the adapter's capacity, changed members the probes never executed are left out, furthest from an executed member
first, and named. When the executed members of harness excerpts alone do not fit, each is cut to its signature, its
changed lines and every line a run executed, unless the cut would not parse. When that still does not fit the
candidate stops with `over_capacity`, naming the limit and the size. Views follow while room remains: a caller, then
the tests.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from curator.domain.contracts import Capacity, CodeRevisions, Cut, Episode, Excerpt, ExcerptSide, Frozen, Observation, ViewRole, sha256_text, short_id
from curator.domain.elision import Cutting, by_name, changed_names, common_classes, common_units, cut, line_count, names_in_lines, names_in_ranges
from curator.domain import observed
from curator.domain.hunks import evened, member_lines
from curator.domain.observed import DECIDING, executed, executed_texts, ran_differently
from curator.domain.outcome import Abstain
from curator.domain.readers import reader_at
from curator.domain.source_shape import SourceReader, Unit


class CodeInputs(Frozen):
    """Blob texts by `<path>@<revision>`, the paths the pull request changed between its base and `reviewed`, and which
    of those are tests."""

    blobs: dict[str, str]
    changed: tuple[str, ...]
    tests: tuple[str, ...]

    def blob(self, path: str, revision: str) -> str | None:
        return self.blobs.get(blob_key(path, revision))


class Excerpts(Frozen):
    """The excerpts of one cut and the text of every side, by SHA-256."""

    excerpts: tuple[Excerpt, ...]
    texts: dict[str, str]

    def changes(self) -> tuple[Excerpt, ...]:
        return tuple(excerpt for excerpt in self.excerpts if excerpt.kind == "change")

    def views(self) -> tuple[Excerpt, ...]:
        return tuple(excerpt for excerpt in self.excerpts if excerpt.kind == "view")


class Gap(Frozen):
    detail: str


def blob_key(path: str, revision: str) -> str:
    return f"{path}@{revision}"


SideLines = dict[str, frozenset[int]]


@dataclass
class FilePlan:
    """The members one shown file keeps on each side, the lines a kept function shows on each side when the evidence
    is tests, and what fitting it to the capacity left out."""

    path: str
    after: set[str]
    before: set[str]
    altered: set[str]
    removable: list[str]
    inside_after: SideLines = field(default_factory=dict)
    inside_before: SideLines = field(default_factory=dict)
    left_out: list[str] = field(default_factory=list)


def compared_revisions(cut_record: Cut, cuts: tuple[Cut, ...]) -> tuple[str, str] | None:
    """The revision that has the behaviour and the one that corrects it, which gate E7 compares: the introducing
    change's reviewed revision and the correction's, or, for a correction shown alone, its base and its head."""
    if cut_record.code is None:
        return None
    if cut_record.prerequisite is not None:
        prerequisite = next((other for other in cuts if other.id == cut_record.prerequisite), None)
        if prerequisite is None or prerequisite.code is None:
            return None
        return prerequisite.code.reviewed, cut_record.code.reviewed
    follower = next((other for other in cuts if other.prerequisite == cut_record.id), None)
    if follower is not None:
        if follower.code is None:
            return None
        return cut_record.code.reviewed, follower.code.reviewed
    return cut_record.code.base, cut_record.code.reviewed


def target_path(episode: Episode, probe_id: str) -> str | None:
    probe = next((probe for probe in episode.probes if probe.id == probe_id), None)
    if probe is None:
        return None
    return observed.target_path(probe)


def runs_at(episode: Episode, probe_ids: tuple[str, ...], revision: str) -> tuple[Observation, ...]:
    return tuple(
        observation for observation in episode.observations
        if observation.revision == revision and observation.probe_id in probe_ids and observation.outcome in DECIDING
    )


def all_runs_at(episode: Episode, revision: str) -> tuple[Observation, ...]:
    """The runs an excerpt must hold the code of: every harness probe, because the case runs them all on the excerpt,
    and the discriminating tests alone, because no test runs on the excerpt and E5 asks only for theirs."""
    shown = tuple(probe.id for probe in episode.probes if probe.tier == "harness" or probe.id in episode.discriminating)
    return runs_at(episode, shown, revision)


def executed_lines(episode: Episode, observations: tuple[Observation, ...]) -> dict[str, set[int]]:
    """Upstream lines each file ran: the target file's traced lines, and the statements the harness used elsewhere."""
    executed: dict[str, set[int]] = {}
    for observation in observations:
        path = target_path(episode, observation.probe_id)
        if path is not None:
            executed.setdefault(path, set()).update(observation.lines)
        for used_path, ranges in observation.used.items():
            if used_path != path:
                executed.setdefault(used_path, set()).update(line for start, end in ranges for line in range(start, end + 1))
    return executed


def needed_names(episode: Episode, observations: tuple[Observation, ...], path: str, source: str) -> set[str]:
    """The statements and members a run used in this file: those it executed and those the harness read."""
    found = reader_at(path).units(source)
    needed: set[str] = set()
    for observation in observations:
        if target_path(episode, observation.probe_id) == path:
            needed |= names_in_lines(found, set(observation.lines))
        needed |= names_in_ranges(found, observation.used.get(path, ()))
    return needed


def ranked_files(code: CodeInputs, revisions: CodeRevisions, executed: dict[str, set[int]], limit: int) -> tuple[str, ...]:
    scored = []
    for path in code.changed:
        source = code.blob(path, revisions.reviewed)
        if path in code.tests or source is None:
            continue
        hits = executed.get(path, set())
        if names_in_lines(reader_at(path).units(source), hits):
            scored.append((-len(hits), path))
    return tuple(path for _, path in sorted(scored)[:limit])


def distance(unit: Unit, executed: list[Unit]) -> int:
    if not executed:
        return 0
    return min(abs(unit.start - other.start) for other in executed)


def ran_by_tests(episode: Episode) -> bool:
    """A test reaches the shown code through everything else it runs, so its excerpt keeps the members the pull request
    changed that it ran, and the members holding a line it ran differently, which E7 requires shown."""
    return bool(episode.probes) and all(probe.tier == "tests" for probe in episode.probes)


def changed_lines_by_side(before: str | None, after: str) -> tuple[frozenset[int], frozenset[int]]:
    """The lines a diff changes on each side. An insertion marks the lines either side of where it lands."""
    before_lines: list[str] = []
    if before is not None:
        before_lines = before.splitlines()
    matcher = difflib.SequenceMatcher(a=before_lines, b=after.splitlines(), autojunk=False)
    old: set[int] = set()
    new: set[int] = set()
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        old |= set(range(i1 + 1, i2 + 1)) or {i1, i1 + 1}
        new |= set(range(j1 + 1, j2 + 1)) or {j1, j1 + 1}
    return frozenset(old), frozenset(new)


def differing_lines(episode: Episode, discriminating: tuple[str, ...], code: CodeInputs, compared: tuple[str, str] | None, path: str, revision: str) -> frozenset[int]:
    """The lines of one file at one revision that a discriminating probe ran there and not at the compared revision."""
    if compared is None or revision not in compared:
        return frozenset()
    other = compared[0]
    if revision == compared[0]:
        other = compared[1]
    text, other_text = code.blob(path, revision), code.blob(path, other)
    if text is None or other_text is None:
        return frozenset()
    found: set[int] = set()
    for probe in episode.probes:
        if probe.id not in discriminating:
            continue
        here = next((item for item in runs_at(episode, (probe.id,), revision)), None)
        there = next((item for item in runs_at(episode, (probe.id,), other)), None)
        if here is None or there is None:
            continue
        ran = executed_texts(text, executed(probe, here).get(path, frozenset()))
        ran_there = executed_texts(other_text, executed(probe, there).get(path, frozenset()))
        found |= ran_differently(ran, ran_there)
    return frozenset(found)


def side_lines(reader: SourceReader, source: str, names: set[str], changed: frozenset[int], required: frozenset[int]) -> SideLines:
    present = by_name(reader.units(source))
    return {name: member_lines(reader, source, present[name], changed, required) for name in names if name in present}


def shown_inside(unit: Unit, names: set[str], inside: SideLines) -> frozenset[int]:
    if unit.name not in names:
        return frozenset()
    return inside.get(unit.name, frozenset(unit.lines()))


def owners(units: tuple[Unit, ...], names: set[str]) -> set[str]:
    return {unit.owner for unit in units if unit.kind == "member" and unit.name in names and unit.owner is not None}


def anchor_class_headers(plan: FilePlan, reader: SourceReader, before: str, after: str) -> None:
    """Keep a member both revisions hold of each shown class that both revisions hold, so its header, which a kept
    member brings, shows on both sides. The member added is the class's first shared one, cut to its signature where
    the excerpt is trimmed."""
    old_units, new_units = reader.units(before), reader.units(after)
    shared = {new.name: (old, new) for old, new in common_units(reader, before, after)}
    shown = owners(old_units, plan.before) | owners(new_units, plan.after)
    for _, header in common_classes(reader, before, after):
        members = sorted((pair for pair in shared.values() if pair[1].owner == header.name and pair[1].kind == "member"), key=lambda pair: pair[1].start)
        if header.name not in shown or not members or any(new.name in plan.before | plan.after for _, new in members):
            continue
        old, new = members[0]
        plan.before.add(new.name)
        plan.after.add(new.name)
        if plan.inside_before or plan.inside_after:
            plan.inside_before[new.name] = member_lines(reader, before, old, frozenset(), frozenset())
            plan.inside_after[new.name] = member_lines(reader, after, new, frozenset(), frozenset())


def show_on_both_sides(plan: FilePlan, reader: SourceReader, before: str, after: str) -> None:
    """Show each line both revisions hold, inside a kept member or heading a kept class, on both sides or on neither.
    A line shown on one side alone would read as code the change added or removed."""
    anchor_class_headers(plan, reader, before, after)
    for old, new in common_units(reader, before, after):
        if new.name not in plan.before | plan.after:
            continue
        shown_before, shown_after = shown_inside(old, plan.before, plan.inside_before), shown_inside(new, plan.after, plan.inside_after)
        plan.before.add(new.name)
        plan.after.add(new.name)
        plan.inside_before[new.name], plan.inside_after[new.name] = evened(reader, before, after, old, new, shown_before, shown_after)


def file_plan(episode: Episode, code: CodeInputs, revisions: CodeRevisions, path: str, discriminating: tuple[str, ...], compared: tuple[str, str] | None) -> FilePlan:
    reader = reader_at(path)
    after_source = code.blob(path, revisions.reviewed)
    assert after_source is not None, f"{path} was ranked without its blob at {revisions.reviewed}"
    altered, removed = changed_names(reader, code.blob(path, revisions.base), after_source)
    after_units = by_name(reader.units(after_source))
    needed_after = needed_names(episode, all_runs_at(episode, revisions.reviewed), path, after_source)
    executed = needed_names(episode, runs_at(episode, discriminating, revisions.reviewed), path, after_source)
    teaching_source = code.blob(path, revisions.teaching_base)
    before: set[str] = set()
    if teaching_source is not None:
        teaching_names = set(by_name(reader.units(teaching_source)))
        needed_before = needed_names(episode, all_runs_at(episode, revisions.teaching_base), path, teaching_source)
        before = ((altered | removed) & teaching_names) | needed_before
    differing_after: frozenset[int] = frozenset()
    differing_before: frozenset[int] = frozenset()
    if ran_by_tests(episode):
        differing_after = differing_lines(episode, discriminating, code, compared, path, revisions.reviewed)
        needed_after = (needed_after & altered) | names_in_lines(reader.units(after_source), set(differing_after))
        before &= altered | removed
        if teaching_source is not None:
            differing_before = differing_lines(episode, discriminating, code, compared, path, revisions.teaching_base)
            before |= names_in_lines(reader.units(teaching_source), set(differing_before))
    executed_units = [after_units[name] for name in executed if name in after_units]
    removable = sorted(
        (name for name in altered if name in after_units and name not in needed_after | executed),
        key=lambda name: (-distance(after_units[name], executed_units), name),
    )
    plan = FilePlan(path=path, after=(altered & set(after_units)) | needed_after, before=before, altered=altered, removable=removable)
    if ran_by_tests(episode):
        old, new = changed_lines_by_side(teaching_source, after_source)
        plan.inside_after = side_lines(reader, after_source, plan.after, new, differing_after)
        if teaching_source is not None:
            plan.inside_before = side_lines(reader, teaching_source, plan.before, old, differing_before)
    if teaching_source is not None:
        show_on_both_sides(plan, reader, teaching_source, after_source)
    return plan


def changed_line_count(before: str, after: str) -> int:
    diff = difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=3)
    return sum(1 for line in diff if line[:1] in ("+", "-") and line[:3] not in ("+++", "---"))


def cuttings(plan: FilePlan, code: CodeInputs, revisions: CodeRevisions) -> tuple[Cutting | None, Cutting]:
    reader = reader_at(plan.path)
    after_source = code.blob(plan.path, revisions.reviewed)
    assert after_source is not None
    teaching_source = code.blob(plan.path, revisions.teaching_base)
    before = None
    if teaching_source is not None:
        before = cut(reader, teaching_source, plan.before, plan.inside_before)
    return before, cut(reader, after_source, plan.after, plan.inside_after)


def side_text(cutting: Cutting | None) -> str:
    if cutting is None:
        return ""
    return cutting.text


def fit_problem(plans: list[FilePlan], code: CodeInputs, revisions: CodeRevisions, capacity: Capacity) -> str | None:
    """Which limit of the adapter's capacity the cut excerpts pass, with the measured size, or None when they fit."""
    changed = 0
    for plan in plans:
        before, after = cuttings(plan, code, revisions)
        for revision, text in ((revisions.teaching_base, side_text(before)), (revisions.reviewed, after.text)):
            if line_count(text) > capacity.excerpt_lines:
                return f"{plan.path} at {revision[:8]} runs {line_count(text)} lines, past {capacity.excerpt_lines}"
        changed += changed_line_count(side_text(before), after.text)
    if changed > capacity.changed_lines:
        return f"the excerpts change {changed} lines, past {capacity.changed_lines}"
    return None


def drop_one(plans: list[FilePlan]) -> bool:
    """Leave out one changed member the probes never executed, the furthest from an executed one first."""
    for plan in sorted(plans, key=lambda plan: -len(plan.removable)):
        if plan.removable:
            name = plan.removable.pop(0)
            plan.after.discard(name)
            plan.before.discard(name)
            plan.left_out.append(name)
            return True
    return False


def fitted(plans: list[FilePlan], code: CodeInputs, revisions: CodeRevisions, capacity: Capacity) -> str | None:
    """Leave out unexecuted members until the excerpts fit, and name the limit they still pass when none is left."""
    problem = fit_problem(plans, code, revisions, capacity)
    while problem is not None and drop_one(plans):
        problem = fit_problem(plans, code, revisions, capacity)
    return problem


def ran_at(episode: Episode, path: str, revision: str) -> frozenset[int]:
    """The lines of one file that any run the excerpt must hold executed or used at one revision."""
    return frozenset(executed_lines(episode, all_runs_at(episode, revision)).get(path, set()))


def runnable_lines(reader: SourceReader, source: str, names: set[str], changed: frozenset[int], required: frozenset[int]) -> SideLines:
    """Each kept member cut to its signature, its changed lines with their context, the lines a run executed and the
    headers of the blocks around them. A member whose cut no longer parses stays whole, so the harness can run it."""
    inside = side_lines(reader, source, names, changed, required)
    return {name: lines for name, lines in inside.items() if reader.parses(cut(reader, source, names, {name: lines}).text)}


def keep_runnable(plan: FilePlan, reader: SourceReader, before: str, after: str) -> None:
    """Show a member whole on both sides when its cut parses on only one of them or on neither."""
    for name in [name for name in plan.inside_after if name in plan.inside_before]:
        cuts = ((before, plan.inside_before[name]), (after, plan.inside_after[name]))
        if not all(reader.parses(cut(reader, source, {name}, {name: lines}).text) for source, lines in cuts):
            del plan.inside_before[name], plan.inside_after[name]


def trim(plans: list[FilePlan], episode: Episode, code: CodeInputs, revisions: CodeRevisions) -> None:
    """Cut the kept members of a harness excerpt whose whole members do not fit. Every line a run executed stays, so the
    harness runs the excerpt as it ran the file and E7 still sees each line that ran differently."""
    for plan in plans:
        reader = reader_at(plan.path)
        after_source = code.blob(plan.path, revisions.reviewed)
        assert after_source is not None, f"{plan.path} was planned without its blob at {revisions.reviewed}"
        teaching_source = code.blob(plan.path, revisions.teaching_base)
        old, new = changed_lines_by_side(teaching_source, after_source)
        plan.inside_after = runnable_lines(reader, after_source, plan.after, new, ran_at(episode, plan.path, revisions.reviewed))
        if teaching_source is not None:
            plan.inside_before = runnable_lines(reader, teaching_source, plan.before, old, ran_at(episode, plan.path, revisions.teaching_base))
            show_on_both_sides(plan, reader, teaching_source, after_source)
            keep_runnable(plan, reader, teaching_source, after_source)


def blob_version(episode: Episode, path: str, revision: str) -> str | None:
    native = blob_key(path, revision)
    found = next((version for version in episode.versions if version.kind == "blob" and version.native_id == native), None)
    if found is None:
        return None
    return found.id


def side(episode: Episode, path: str, revision: str, cutting: Cutting, texts: dict[str, str]) -> ExcerptSide | Gap:
    version = blob_version(episode, path, revision)
    if version is None:
        return Gap(detail=f"no blob version of {path} at {revision}")
    digest = sha256_text(cutting.text)
    texts[digest] = cutting.text
    return ExcerptSide(revision=revision, blob_version=version, kept=cutting.kept, markers=cutting.markers, sha256=digest)


def file_names(paths: tuple[str, ...]) -> dict[str, str]:
    stems = [PurePosixPath(path).stem for path in paths]
    names = {}
    for path, stem in zip(paths, stems, strict=True):
        if stems.count(stem) > 1:
            names[path] = str(PurePosixPath(path).with_suffix("")).replace("/", "-")
        else:
            names[path] = stem
    return names


def change_excerpt(episode: Episode, cut_record: Cut, code: CodeInputs, plan: FilePlan, name: str, texts: dict[str, str]) -> Excerpt | Gap:
    revisions = cut_record.code
    assert revisions is not None
    reader = reader_at(plan.path)
    before_cut, after_cut = cuttings(plan, code, revisions)
    after_side = side(episode, plan.path, revisions.reviewed, after_cut, texts)
    if isinstance(after_side, Gap):
        return after_side
    before_side = None
    members = set(after_cut.names)
    after_source = code.blob(plan.path, revisions.reviewed)
    assert after_source is not None
    marked = set(after_cut.marked(reader, after_source))
    if before_cut is not None:
        found = side(episode, plan.path, revisions.teaching_base, before_cut, texts)
        if isinstance(found, Gap):
            return found
        before_side = found
        members |= set(before_cut.names)
        teaching_source = code.blob(plan.path, revisions.teaching_base)
        assert teaching_source is not None
        marked |= set(before_cut.marked(reader, teaching_source))
    return Excerpt(
        id=short_id("xc", cut_record.id, "change", plan.path),
        kind="change",
        path=plan.path,
        name=name,
        view=None,
        before=before_side,
        after=after_side,
        members=tuple(sorted(members)),
        left_out=tuple(plan.left_out),
        marked=tuple(sorted(marked)),
    )


def callable_names(names: set[str]) -> set[str]:
    """The identifiers code can call or name a unit by: a member's or statement's own name, never an import's."""
    found = set()
    for name in names:
        if name.startswith(("from ", "import ")):
            continue
        identifier = name.split("#")[0].split(".")[-1]
        if identifier.isidentifier():
            found.add(identifier)
    return found


def caller_candidates(code: CodeInputs, revisions: CodeRevisions, plans: list[FilePlan]) -> list[tuple[str, str]]:
    """Members that call a changed member and are not shown, nearest first: the shown files, then other changed files."""
    called: set[str] = set()
    for plan in plans:
        called |= callable_names(plan.altered & plan.after)
    shown = {plan.path: plan.after for plan in plans}
    ordered = [plan.path for plan in plans] + [path for path in code.changed if path not in shown and path not in code.tests]
    found: list[tuple[str, str]] = []
    for path in ordered:
        source = code.blob(path, revisions.reviewed)
        if source is None:
            continue
        reader = reader_at(path)
        present = by_name(reader.units(source))
        anchors = [present[name].start for name in shown.get(path, set()) if name in present]
        hits = [name for name, names in reader.identifiers(source, calls_only=True).items() if names & called and name not in shown.get(path, set())]
        hits.sort(key=lambda name: min([abs(present[name].start - anchor) for anchor in anchors] or [0]))
        found.extend((path, name) for name in hits)
    return found


def caller_view(code: CodeInputs, revisions: CodeRevisions, plans: list[FilePlan], limit: int) -> tuple[str, Cutting] | None:
    for path, name in caller_candidates(code, revisions, plans):
        source = code.blob(path, revisions.reviewed)
        assert source is not None
        cutting = cut(reader_at(path), source, {name})
        if line_count(cutting.text) <= limit:
            return path, cutting
    return None


def tests_view(code: CodeInputs, revisions: CodeRevisions, plans: list[FilePlan], limit: int) -> tuple[str, Cutting] | None:
    """The test functions in the pull request's changed test files that name a changed member, those the pull request
    changed first, while they fit."""
    named: set[str] = set()
    for plan in plans:
        named |= callable_names(plan.altered & plan.after)
    for path in code.tests:
        source = code.blob(path, revisions.reviewed)
        if source is None:
            continue
        reader = reader_at(path)
        altered, _ = changed_names(reader, code.blob(path, revisions.base), source)
        hits = [name for name, names in reader.identifiers(source, calls_only=False).items() if names & named]
        hits.sort(key=lambda name: (name not in altered, by_name(reader.units(source))[name].start))
        chosen: set[str] = set()
        for name in hits:
            if line_count(cut(reader, source, chosen | {name}).text) <= limit:
                chosen.add(name)
        if chosen:
            return path, cut(reader, source, chosen)
    return None


def view_excerpt(episode: Episode, cut_record: Cut, path: str, role: ViewRole, cutting: Cutting, texts: dict[str, str]) -> Excerpt | Gap:
    revisions = cut_record.code
    assert revisions is not None
    after_side = side(episode, path, revisions.reviewed, cutting, texts)
    if isinstance(after_side, Gap):
        return after_side
    return Excerpt(
        id=short_id("xc", cut_record.id, "view", path, role),
        kind="view",
        path=path,
        name=role,
        view=role,
        before=None,
        after=after_side,
        members=cutting.names,
        left_out=(),
    )


def views(episode: Episode, cut_record: Cut, code: CodeInputs, plans: list[FilePlan], capacity: Capacity, texts: dict[str, str]) -> tuple[Excerpt, ...] | Gap:
    revisions = cut_record.code
    assert revisions is not None
    found: list[Excerpt] = []
    chosen = (
        ("caller", caller_view(code, revisions, plans, capacity.view_lines)),
        ("tests", tests_view(code, revisions, plans, capacity.view_lines)),
    )
    for role, picked in chosen:
        if picked is None or len(found) >= capacity.views:
            continue
        excerpt = view_excerpt(episode, cut_record, picked[0], view_role(role), picked[1], texts)
        if isinstance(excerpt, Gap):
            return excerpt
        found.append(excerpt)
    return tuple(found)


def view_role(role: str) -> ViewRole:
    match role:
        case "caller":
            return "caller"
        case "tests":
            return "tests"
        case _:
            return "library"


def distil(episode: Episode, cut_record: Cut, capacity: Capacity, code: CodeInputs, compared: tuple[str, str] | None) -> Excerpts | Abstain:
    """The excerpts and views one cut shows, within the adapter's capacity. `compared` names the revisions gate E7
    compares, and their blobs are among `code`'s."""
    revisions = cut_record.code
    assert revisions is not None, "distilling needs a cut that compares revisions"
    discriminating = episode.discriminating
    if not discriminating:
        return Abstain(reason="no_discriminating_probe", stage="distil", detail="the episode attributes no discriminating probe")
    executed = executed_lines(episode, runs_at(episode, discriminating, revisions.reviewed))
    paths = ranked_files(code, revisions, executed, capacity.files)
    if not paths:
        return Abstain(reason="unharnessable", stage="distil", detail=f"no discriminating probe executed a changed member at {revisions.reviewed}")
    plans = [file_plan(episode, code, revisions, path, discriminating, compared) for path in paths]
    problem = fitted(plans, code, revisions, capacity)
    if problem is not None and not ran_by_tests(episode):
        trim(plans, episode, code, revisions)
        problem = fitted(plans, code, revisions, capacity)
    if problem is not None:
        return Abstain(reason="over_capacity", stage="distil", detail=f"the executed members alone pass the adapter's capacity: {problem}")
    texts: dict[str, str] = {}
    names = file_names(paths)
    excerpts: list[Excerpt] = []
    for plan in plans:
        excerpt = change_excerpt(episode, cut_record, code, plan, names[plan.path], texts)
        if isinstance(excerpt, Gap):
            return Abstain(reason="source_gap", stage="distil", detail=excerpt.detail)
        excerpts.append(excerpt)
    shown_views = views(episode, cut_record, code, plans, capacity, texts)
    if isinstance(shown_views, Gap):
        return Abstain(reason="source_gap", stage="distil", detail=shown_views.detail)
    return Excerpts(excerpts=(*excerpts, *shown_views), texts=texts)
