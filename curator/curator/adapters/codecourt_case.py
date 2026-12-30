"""The `codecourt_case` adapter: the only code that knows `case.yaml`, the four directions and Unwind.

It declares the capacity of section 9, takes the slot limits and counting rules from the checkout's case contract,
renders a validated plan as the case folder of section 12, and runs CodeCourt's own checks on a fixture tree as
subprocesses from the checkout: L1 is the contract's check module with `--root <tree>`, and L2 runs each curated
case's `evidence/check.py`. A plan the format cannot show comes back `Unrendered` with the reason `capacity_problem`
gives.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path, PurePosixPath
from typing import assert_never

import yaml
from pydantic import JsonValue, TypeAdapter

from curator.adapters.codecourt_contract import CaseContract, Checkout
from curator.domain import code_shape
from curator.domain.contracts import (
    ArtifactVersion,
    Capacity,
    CaseDraft,
    CatalogueEntry,
    Cut,
    DraftFile,
    EventKind,
    Evidence,
    EvidenceRef,
    Excerpt,
    ExcerptSide,
    GateResult,
    HistoryEvent,
    JourneyPlan,
    Observation,
    Probe,
    RecordOutcome,
    Sentence,
    SlotLimit,
    SlotLimits,
    Unrendered,
    sha256_text,
)
from curator.domain.evidence_text import (
    blob_path,
    blob_version,
    excerpt_text,
    kept_text,
    quote_text,
    saved_source,
    span_text,
    version_text,
)
from curator.domain.gates.adapter import capacity_problem
from curator.domain.observed import target_path
from curator.domain.plan_reading import (
    AFTER_PHASES,
    code_exhibits,
    plan_cut,
    quote_for,
    view_exhibits,
)
from curator.domain.profile import Language, Profile
from curator.domain.readers import reader_at

ADAPTER = "codecourt_case@1"
DIRECTIONS: dict[str, str] = {"accept": "carry", "accept_narrower": "narrow", "keep_existing": "keep", "request": "hold"}
DIRECTION_ORDER = ("carry", "narrow", "keep", "hold")
CAPACITY = Capacity(
    decisions=(1,),
    options_per_decision=(2, 3, 4),
    roles=tuple(DIRECTIONS),
    required_roles=("accept", "keep_existing"),
    files=2,
    views=3,
    changed_lines=60,
    excerpt_lines=240,
    view_lines=80,
    events=frozenset({"reviewed", "merged", "released", "disclosed", "reverted", "reported"}),
)
MAX_KEY = 80
OUTCOMES: TypeAdapter[RecordOutcome] = TypeAdapter(RecordOutcome)
REVIEW_KINDS = frozenset({"opened", "reviewed", "objected", "revised"})
VIEW_LABELS = {"caller": "Caller", "tests": "Tests"}
SLUG = re.compile(r"[^a-z0-9]+")
FILE_SLUG = re.compile(r"[^A-Za-z0-9.-]+")
CHECK_SCRIPT = files("curator.adapters").joinpath("evidence_check.py")
CHECK_RUNNER = (
    "import importlib.util, pathlib, sys\n"
    "case = pathlib.Path(sys.argv[1])\n"
    "spec = importlib.util.spec_from_file_location('evidence_check', case / 'evidence' / 'check.py')\n"
    "module = importlib.util.module_from_spec(spec)\n"
    "spec.loader.exec_module(module)\n"
    "module.run(case)\n"
)
SUBPROCESS_SECONDS = 600


def case_limits(contract: CaseContract) -> SlotLimits:
    """Each slot's limits as the contract's loader enforces them. A slot the loader bounds by characters alone is held to
    the loader's prose sentence limit too, so no slot runs longer than the prose beside it."""
    prose = contract.max_sentences
    return SlotLimits(
        slots={
            "situation": SlotLimit(characters=contract.max_situation, sentences=prose),
            "context": SlotLimit(characters=contract.max_context, sentences=contract.max_context_sentences),
            "label": SlotLimit(characters=contract.max_direction_label, sentences=prose),
            "detail": SlotLimit(characters=contract.max_direction_detail, sentences=prose),
            "response": SlotLimit(characters=contract.max_echo, sentences=prose),
            "tab": SlotLimit(characters=contract.max_tab, sentences=prose),
            "title": SlotLimit(characters=contract.max_event_title, sentences=prose),
            "text": SlotLimit(characters=contract.max_event_text, sentences=prose),
            "aside": SlotLimit(characters=contract.max_aside, sentences=prose),
            "quote": SlotLimit(characters=contract.max_quote, sentences=contract.max_quote_sentences),
            "payoff": SlotLimit(characters=contract.max_lesson, sentences=prose),
        },
        prose_sentences=contract.sentence_count,
        quote_sentences=contract.quote_sentences,
        plain=contract.plain,
    )


def slug(text: str) -> str:
    return SLUG.sub("-", text.lower()).strip("-")


def file_slug(text: str) -> str:
    cleaned = FILE_SLUG.sub("-", text).strip(".-")
    assert cleaned and ".." not in cleaned, f"{text!r} gives no safe file name"
    return cleaned


def loader_language(language: Language) -> str:
    match language:
        case "python":
            return "Python"
        case "go":
            return "Go"
        case other:
            assert_never(other)


def loader_event(kind: EventKind) -> str:
    match kind:
        case "reported":
            return "broke"
        case "reviewed" | "merged" | "released" | "disclosed" | "reverted":
            return kind
        case "opened" | "objected" | "revised" | "closed":
            raise ValueError(f"The codecourt_case adapter cannot show a {kind} event.")
        case _:
            assert_never(kind)


def joined(sentences: tuple[Sentence, ...]) -> str:
    return " ".join(sentence.rendered for sentence in sentences)


def case_key(repository_name: str, number: int, title: str) -> str:
    return f"{slug(repository_name)}-{number}-{slug(title)}"[:MAX_KEY].rstrip("-")


@dataclass(frozen=True)
class Placed:
    """Local file names for what a case shows, from a fixed pattern and slugs."""

    files: dict[str, tuple[str, str]]
    views: dict[str, tuple[str, str]]


def place_files(code: tuple[Excerpt, ...], views: tuple[Excerpt, ...]) -> Placed:
    names: dict[str, tuple[str, str]] = {}
    for excerpt in code:
        stem = slug(excerpt.name) or slug(PurePosixPath(excerpt.path).stem)
        if any(name[0].startswith(f"{stem}.before") for name in names.values()):
            stem = f"{slug(excerpt.path)}"
        suffix = PurePosixPath(excerpt.path).suffix
        names[excerpt.id] = (f"{stem}.before{suffix}", f"{stem}.after{suffix}")
    keys: dict[str, tuple[str, str]] = {}
    for index, excerpt in enumerate(views, start=1):
        key = excerpt.view or "view"
        if any(existing == key for existing, _ in keys.values()):
            key = f"{key}-{index}"
        keys[excerpt.id] = (key, f"{key}{PurePosixPath(excerpt.path).suffix}")
    return Placed(files=names, views=keys)


def side_text(evidence: Evidence, side: ExcerptSide) -> str:
    text = excerpt_text(evidence, side)
    assert text is not None, f"the excerpt of {side.blob_version} has no text"
    return text


def view_label(excerpt: Excerpt) -> str:
    match excerpt.view:
        case "caller" | "tests":
            return VIEW_LABELS[excerpt.view]
        case "library":
            return excerpt.path.removeprefix("src/").split("/")[0]
        case None:
            return PurePosixPath(excerpt.path).stem
        case _:
            assert_never(excerpt.view)


def source_label(version: ArtifactVersion) -> str:
    match version.kind:
        case "pull":
            return f"Pull request {version.native_id}"
        case "issue":
            return f"Issue {version.native_id}"
        case "issue_comment":
            return "Issue comment"
        case "review" | "review_comment":
            return "Review comment"
        case "advisory":
            return f"Advisory {version.native_id}"
        case "blob":
            return "Release notes"
        case "commit":
            return f"Commit {version.native_id[:8]}"
        case "document" | "tag" | "timeline_event":
            return "Documentation"
        case _:
            assert_never(version.kind)


def source_file(version: ArtifactVersion, release: str | None) -> str:
    match version.kind:
        case "blob":
            stem = PurePosixPath(blob_path(version)).stem
            return f"{file_slug(stem)}-{file_slug(release or version.native_id.rsplit('@', 1)[-1][:12])}.md"
        case "pull" | "issue" | "advisory":
            return f"{version.kind}-{file_slug(version.native_id)}.md"
        case "issue_comment" | "review" | "review_comment":
            return f"comment-{file_slug(version.native_id)}.md"
        case "commit":
            return f"commit-{file_slug(version.native_id[:12])}.md"
        case "document" | "tag" | "timeline_event":
            return f"document-{version.object_sha256[:12]}.md"
        case _:
            assert_never(version.kind)


@dataclass
class Rendering:
    """The parts of one draft as they are assembled."""

    plan: JourneyPlan
    evidence: Evidence
    profile: Profile
    cut: Cut
    placed: Placed
    files: list[DraftFile] = field(default_factory=list)
    sources: dict[str, tuple[ArtifactVersion, list[EvidenceRef]]] = field(default_factory=dict)

    def add(self, path: str, text: str) -> None:
        assert not path.startswith("/") and ".." not in PurePosixPath(path).parts, f"{path} leaves the case folder"
        self.files.append(DraftFile(path=path, text=text))

    def excerpt_by_version(self, version_id: str) -> tuple[Excerpt, str] | None:
        for excerpt in (*code_exhibits(self.plan, self.evidence), *view_exhibits(self.plan, self.evidence)):
            if excerpt.before is not None and excerpt.before.blob_version == version_id:
                return excerpt, "old"
            if excerpt.after.blob_version == version_id:
                return excerpt, "new"
        return None


def entry_slot(plan: JourneyPlan, slot: str) -> str:
    for beat in plan.beats:
        if beat.phase == "entry" and slot in beat.prose:
            return joined(beat.prose[slot])
    raise ValueError(f"The plan's entry beat has no {slot}.")


def cite_line(local: str, upstream: str, ref: EvidenceRef) -> str:
    """The text of the first cited line that occurs once in the local file, as CodeCourt's loader names a line."""
    local_lines = [line.strip() for line in local.splitlines()]
    cited = [line.strip() for line in upstream.splitlines()[ref.start - 1:ref.end]]
    for line in cited:
        if line and local_lines.count(line) == 1:
            return line
    return cited[0]


def render_cite(rendering: Rendering, ref: EvidenceRef) -> dict[str, str]:
    found = rendering.excerpt_by_version(ref.version_id)
    assert found is not None, "a citation names shown code, which S1 checked"
    excerpt, side_name = found
    version = rendering.evidence.episode.version(ref.version_id)
    assert version is not None
    upstream = version_text(rendering.evidence, version) or ""
    if excerpt.kind == "view":
        key, _ = rendering.placed.views[excerpt.id]
        return {"view": key, "text": cite_line(side_text(rendering.evidence, excerpt.after), upstream, ref)}
    side = excerpt.after
    if side_name == "old":
        assert excerpt.before is not None
        side = excerpt.before
    return {"path": excerpt.path, "side": side_name, "text": cite_line(side_text(rendering.evidence, side), upstream, ref)}


def render_source(rendering: Rendering, ref: EvidenceRef, release: str | None) -> dict[str, str]:
    version = rendering.evidence.episode.version(ref.version_id)
    span = span_text(rendering.evidence, ref)
    assert version is not None and span is not None, "a quote resolves, which P7 checked"
    name = source_file(version, release)
    entry = rendering.sources.setdefault(name, (version, []))
    entry[1].append(ref)
    return {"label": source_label(version), "url": version.url, "file": name, "quote": quote_text(span)}


def render_event(rendering: Rendering, index: int) -> dict:
    beat = rendering.plan.beats[index]
    assert beat.event is not None, "every reveal and after beat tells an event, which L0 checked"
    event = rendering.evidence.episode.event(beat.event)
    assert event is not None
    entry: dict[str, JsonValue] = {"date": event.at.date().isoformat(), "kind": loader_event(event.kind)}
    for slot in ("tab", "title", "text", "aside"):
        if slot in beat.prose:
            entry[slot] = joined(beat.prose[slot])
    sources = []
    for exhibit_id in beat.exhibits:
        exhibit = rendering.plan.exhibit(exhibit_id)
        if exhibit is not None and exhibit.kind == "quote":
            quote = quote_for(rendering.plan, exhibit)
            assert quote is not None
            sources.append(render_source(rendering, quote, event.release))
    entry["sources"] = sources
    if beat.cites:
        entry["cites"] = [render_cite(rendering, ref) for ref in beat.cites]
    return entry


def render_directions(rendering: Rendering) -> list[dict[str, str]]:
    decision = rendering.plan.decisions[0]
    by_key = {DIRECTIONS[option.role]: option for option in decision.options}
    return [
        {"key": key, "label": by_key[key].label, "detail": by_key[key].detail, "echo": joined(by_key[key].response)}
        for key in DIRECTION_ORDER
        if key in by_key
    ]


def event_label(rendering: Rendering, event: HistoryEvent) -> str:
    if event.kind == "released" and event.release is not None:
        return f"{rendering.profile.project} {event.release} is released."
    if event.kind == "reviewed":
        return f"A reviewer comments on pull request {event.number}."
    version = rendering.evidence.episode.version(event.subject)
    subject = "The change"
    if version is not None:
        subject = source_label(version)
    return f"{subject} is {event.kind}."


def follows_cut(rendering: Rendering, event: HistoryEvent) -> bool:
    """Whether an event comes after the decision. The review comment a cut is made at is told only after it."""
    cut = rendering.cut
    return event.at > cut.boundary or (event.id == cut.boundary_basis and event.kind in REVIEW_KINDS)


def render_notes(rendering: Rendering, later: bool) -> list[dict[str, str]]:
    notes = []
    for event in sorted(rendering.evidence.episode.events, key=lambda each: each.at):
        if later != follows_cut(rendering, event):
            continue
        if not later and event.kind not in REVIEW_KINDS:
            continue
        version = rendering.evidence.episode.version(event.subject)
        if version is None or not version.url.startswith("https://"):
            continue
        notes.append({"date": event.at.date().isoformat(), "summary": event_label(rendering, event), "url": version.url})
    return notes


def record_outcome(rendering: Rendering) -> RecordOutcome:
    outcome = next((each.outcome for each in rendering.evidence.episode.outcomes if each.cut == rendering.cut.id), None)
    assert outcome is not None, f"the episode records no outcome for {rendering.cut.id}"
    return outcome


def direction_taken(outcome: RecordOutcome) -> str:
    """The direction the project took with the change shown: it asked for a change first, or it merged what the reader
    sees."""
    if outcome == "revised_before_merge":
        return DIRECTIONS["request"]
    return DIRECTIONS["accept"]


def render_record(rendering: Rendering) -> dict:
    code = rendering.cut.code
    assert code is not None, "a rendered case compares code"
    return {
        "outcome": record_outcome(rendering),
        "base": code.teaching_base,
        "reviewed": code.reviewed,
        "checked_through": rendering.evidence.episode.horizon.isoformat(),
        "review_notes": render_notes(rendering, later=False),
        "later": render_notes(rendering, later=True),
    }


def provenance_note(rendering: Rendering, code: tuple[Excerpt, ...]) -> str:
    revisions = rendering.cut.code
    assert revisions is not None
    paths = ", ".join(f"`{excerpt.path}`" for excerpt in code)
    shown = ", ".join(f"`{member.rsplit('.', 1)[-1]}`" for excerpt in code for member in excerpt.members)
    note = f"Cut from {paths} at {revisions.teaching_base[:8]} and {revisions.reviewed[:8]}. Shown: {shown}."
    left_out = [member for excerpt in code for member in excerpt.left_out]
    if left_out:
        note = f"{note} Changed and left out: {', '.join(f'`{member}`' for member in left_out)}."
    marked = [member for excerpt in code for member in excerpt.marked]
    if marked:
        note = f"{note} Shown by its changed lines, with marked gaps: {', '.join(f'`{member}`' for member in marked)}."
    return note


def report_views(rendering: Rendering) -> list[dict[str, str]]:
    """Each quote shown at entry, as a Markdown view labelled by its source and holding the quoted paragraphs alone."""
    plan, evidence = rendering.plan, rendering.evidence
    entries = []
    for exhibit in plan.exhibits:
        if exhibit.kind != "quote" or exhibit.disclose != "entry":
            continue
        quote = quote_for(plan, exhibit)
        assert quote is not None, "an entry quote resolves, which P7 checked"
        version = evidence.episode.version(quote.version_id)
        span = span_text(evidence, quote)
        assert version is not None and span is not None
        label = source_label(version)
        name = slug(label)
        rendering.add(f"{name}.md", span.rstrip("\n") + "\n")
        entries.append({"key": name, "label": label, "path": f"{name}.md", "file": f"{name}.md"})
    return entries


def render_case(rendering: Rendering, key: str, number: int) -> dict:
    plan, evidence, profile = rendering.plan, rendering.evidence, rendering.profile
    code, views = code_exhibits(plan, evidence), view_exhibits(plan, evidence)
    files = []
    for excerpt in code:
        before_name, after_name = rendering.placed.files[excerpt.id]
        before = ""
        if excerpt.before is not None:
            before = side_text(evidence, excerpt.before)
        rendering.add(before_name, before)
        rendering.add(after_name, side_text(evidence, excerpt.after))
        files.append({"path": excerpt.path, "before": before_name, "after": after_name})
    view_entries = report_views(rendering)
    for excerpt in views:
        view_key, view_file = rendering.placed.views[excerpt.id]
        rendering.add(view_file, side_text(evidence, excerpt.after))
        view_entries.append({"key": view_key, "label": view_label(excerpt), "path": excerpt.path, "file": view_file})
    unwind = [render_event(rendering, index) for index, beat in enumerate(plan.beats) if beat.phase in AFTER_PHASES]
    title = rendering.cut.subject_title
    assert title is not None, "a rendered case is titled by its pull request's title as of the boundary"
    return {
        "key": key,
        "repository": profile.repository,
        "language": loader_language(profile.language),
        "title": title,
        "topic": entry_slot(plan, "topic"),
        "lesson": joined(plan.payoff),
        "area": entry_slot(plan, "area"),
        "situation": entry_slot(plan, "situation"),
        "context": entry_slot(plan, "context"),
        "files": files,
        "views": view_entries,
        "directions": render_directions(rendering),
        "taken": direction_taken(record_outcome(rendering)),
        "unwind": unwind,
        "provenance": {
            "kind": "adapted",
            "source_label": f"{profile.repository} pull request {number}",
            "source_url": f"https://github.com/{profile.repository}/pull/{number}",
            "note": provenance_note(rendering, code),
        },
        "record": render_record(rendering),
    }


def result_of(found: Observation) -> dict[str, JsonValue]:
    return {"outcome": found.outcome, "value": found.value, "exception": found.exception}


def probe_entry(probe: Probe) -> dict[str, JsonValue]:
    return {"id": probe.id, "target": probe.target, "args": list(probe.args), "self_attrs": probe.self_attrs, "read": probe.read}


def evidence_file(path: str, side_name: str, taken: set[str]) -> str:
    """`evidence/<stem>.<side>.py` for a module the harness followed, with its package when the stem is taken."""
    upstream = PurePosixPath(path)
    local = f"evidence/{file_slug(upstream.stem)}.{side_name}{upstream.suffix}"
    if local in taken:
        local = f"evidence/{file_slug(slug(str(upstream.with_suffix(''))))}.{side_name}{upstream.suffix}"
    return local


def evidence_side(rendering: Rendering, side_name: str, sides: list[tuple[Excerpt, ExcerptSide, str]], probes: tuple[Probe, ...]) -> dict:
    evidence = rendering.evidence
    revision = sides[0][1].revision
    files = {excerpt.path: local for excerpt, _, local in sides}
    observed = [found for probe in probes for found in evidence.episode.observations if found.probe_id == probe.id and found.revision == revision]
    used: dict[str, list[tuple[int, int]]] = {}
    for found in observed:
        for path, ranges in found.used.items():
            used.setdefault(path, []).extend(ranges)
    for path, ranges in sorted(used.items()):
        if path in files:
            continue
        version = blob_version(evidence.episode, path, revision)
        assert version is not None, f"the harness followed {path}, which the episode holds no blob of"
        blob = version_text(evidence, version)
        assert blob is not None
        local = evidence_file(path, side_name, set(files.values()))
        kept = reader_at(path).whole_statements(blob, tuple(ranges))
        assert kept is not None, f"{path} at {revision[:8]} does not parse"
        rendering.add(local, kept_text(reader_at(path), blob, kept, ()))
        files[path] = local
    results = {found.probe_id: result_of(found) for found in observed}
    return {"files": files, "results": results}


def code_sides(rendering: Rendering) -> tuple[list[tuple[Excerpt, ExcerptSide, str]], list[tuple[Excerpt, ExcerptSide, str]]]:
    before: list[tuple[Excerpt, ExcerptSide, str]] = []
    after: list[tuple[Excerpt, ExcerptSide, str]] = []
    for excerpt in code_exhibits(rendering.plan, rendering.evidence):
        before_name, after_name = rendering.placed.files[excerpt.id]
        if excerpt.before is not None:
            before.append((excerpt, excerpt.before, before_name))
        after.append((excerpt, excerpt.after, after_name))
    return before, after


def render_evidence(rendering: Rendering) -> None:
    """`evidence/probes.json` and the standard check. Harness probes record what the harness gives on the case's own
    files. Tests cannot run on the case alone, so their record holds what each test gave upstream on each side, how
    many runs agreed, and the SHA-256 of each shown file, which C1 and C2 proved to be cut from those upstream blobs."""
    evidence = rendering.evidence
    shown_paths = {excerpt.path for excerpt in code_exhibits(rendering.plan, evidence)}
    attributed = evidence.episode.discriminating
    harness = tuple(probe for probe in evidence.episode.probes if probe.tier == "harness" and target_path(probe) in shown_paths)
    tests = tuple(probe for probe in evidence.episode.probes if probe.tier == "tests" and probe.id in attributed)
    if harness:
        document = harness_document(rendering, harness)
    elif tests:
        document = tests_document(rendering, tests)
    else:
        return
    rendering.add("evidence/check.py", CHECK_SCRIPT.read_text())
    rendering.add("evidence/probes.json", json.dumps(document, indent=2) + "\n")


def harness_document(rendering: Rendering, probes: tuple[Probe, ...]) -> dict:
    before, after = code_sides(rendering)
    sides = {}
    if before:
        sides["before"] = evidence_side(rendering, "before", before, probes)
    sides["after"] = evidence_side(rendering, "after", after, probes)
    return {"tier": "harness", "stdlib_allow": list(rendering.profile.stdlib_allow), "probes": [probe_entry(probe) for probe in probes], "sides": sides}


def recorded_result(found: Observation) -> dict:
    """What `evidence/check.py` compares between the two sides, with the runs that agreed on it."""
    return {"outcome": found.outcome, "exception": found.exception, "detail": found.detail, "repeats": found.repeats}


def tests_side(rendering: Rendering, sides: list[tuple[Excerpt, ExcerptSide, str]], probes: tuple[Probe, ...]) -> dict:
    evidence = rendering.evidence
    revision = sides[0][1].revision
    files = {}
    for _, side, local in sides:
        text = excerpt_text(evidence, side)
        assert text is not None, f"the excerpt behind {local} has no stored text"
        files[local] = sha256_text(text)
    results = {}
    for probe in probes:
        found = next((item for item in evidence.episode.observations if item.probe_id == probe.id and item.revision == revision), None)
        assert found is not None, f"the test {probe.target} was not observed at {revision[:8]}"
        results[probe.id] = recorded_result(found)
    return {"revision": revision, "files": files, "results": results}


def tests_document(rendering: Rendering, probes: tuple[Probe, ...]) -> dict:
    before, after = code_sides(rendering)
    assert before, "a tier-2 case shows both sides of its change"
    sides = {"before": tests_side(rendering, before, probes), "after": tests_side(rendering, after, probes)}
    entries = [{"id": probe.id, "target": probe.target} for probe in probes]
    return {"tier": "tests", "probes": entries, "sides": sides}


def render_sources(rendering: Rendering) -> None:
    for name, (version, refs) in rendering.sources.items():
        text = saved_source(rendering.evidence, version, refs)
        assert text is not None, f"{name} has no stored text"
        rendering.add(f"sources/{name}", text)


def dump_yaml(document: dict) -> str:
    return yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=120)


def run_check(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=SUBPROCESS_SECONDS, check=False)


def last_line(text: str) -> str:
    lines = [line for line in text.strip().splitlines() if line.strip()]
    if not lines:
        return ""
    return lines[-1]


def changed_lines_of(case: Path, document: dict) -> frozenset[str]:
    found: set[str] = set()
    for entry in document.get("files", []):
        found |= code_shape.changed_lines((case / entry["before"]).read_text(), (case / entry["after"]).read_text())
    return frozenset(found)


def catalogue(tree: Path) -> tuple[CatalogueEntry, ...]:
    """Every case in a fixture tree as K1 compares a new case with it."""
    entries = []
    for case in sorted((tree / "cases").iterdir()):
        if not (case / "case.yaml").is_file():
            continue
        document = yaml.safe_load((case / "case.yaml").read_text())
        provenance = document.get("provenance", {})
        record = document.get("record") or {}
        entries.append(
            CatalogueEntry(
                case=document["key"],
                repository=document["repository"],
                subject_url=provenance.get("source_url"),
                reviewed=record.get("reviewed"),
                changed_lines=changed_lines_of(case, document),
            )
        )
    return tuple(entries)


def catalogue_outcomes(tree: Path) -> tuple[RecordOutcome, ...]:
    """The record outcome of every case in a fixture tree that names one, whatever its repository."""
    found: list[RecordOutcome] = []
    for case in sorted((tree / "cases").iterdir()):
        document = case / "case.yaml"
        if not document.is_file():
            continue
        record = yaml.safe_load(document.read_text()).get("record") or {}
        outcome = record.get("outcome")
        if outcome is not None:
            found.append(OUTCOMES.validate_python(outcome))
    return tuple(found)


@dataclass(frozen=True)
class CodeCourtCase:
    """Renders plans for the loader of one CodeCourt checkout. `python` is the interpreter of CodeCourt's own environment."""

    profile: Profile
    checkout: Checkout
    python: Path
    name: str = "codecourt_case"

    def capacity(self) -> Capacity:
        return CAPACITY

    def limits(self) -> SlotLimits:
        return case_limits(self.checkout.contract)

    def render(self, plan: JourneyPlan, evidence: Evidence) -> CaseDraft | Unrendered:
        problem = capacity_problem(plan, evidence, CAPACITY)
        if problem is not None:
            reason, detail = problem
            return Unrendered(plan=plan.id, reason=reason, detail=detail)
        cut = plan_cut(plan, evidence)
        assert cut is not None and cut.subject_title is not None, "a plan that fits takes a position at a titled cut"
        subject = evidence.episode.version(cut.subject)
        assert subject is not None and subject.native_id.isdigit(), "the cut's subject is a pull request"
        number = int(subject.native_id)
        key = case_key(self.profile.name, number, cut.subject_title)
        rendering = Rendering(
            plan=plan,
            evidence=evidence,
            profile=self.profile,
            cut=cut,
            placed=place_files(code_exhibits(plan, evidence), view_exhibits(plan, evidence)),
        )
        document = render_case(rendering, key, number)
        rendering.add("case.yaml", dump_yaml(document))
        render_sources(rendering)
        render_evidence(rendering)
        return CaseDraft(adapter=ADAPTER, key=key, family=plan.family, files=tuple(sorted(rendering.files, key=lambda each: each.path)))

    def check(self, tree: Path) -> tuple[GateResult, ...]:
        return (self.check_fixtures(tree), self.check_evidence(tree))

    def check_fixtures(self, tree: Path) -> GateResult:
        finished = run_check([str(self.python), "-m", self.checkout.contract.check_module, "--root", str(tree)], self.checkout.root)
        detail = last_line(finished.stdout) or last_line(finished.stderr)
        if finished.returncode != 0:
            detail = last_line(finished.stderr) or detail
        return GateResult(id="L1", passed=finished.returncode == 0, detail=detail)

    def check_evidence(self, tree: Path) -> GateResult:
        if not self.checkout.harness().is_file():
            return GateResult(id="L2", passed=False, detail=f"{self.checkout.contract.evidence_harness} is missing")
        problems = []
        curated = sorted(path.parent.parent for path in (tree / "cases").glob("*/evidence/probes.json"))
        for case in curated:
            finished = run_check([str(self.python), "-I", "-c", CHECK_RUNNER, str(case)], self.checkout.root)
            if finished.returncode != 0:
                problems.append(f"{case.name}: {last_line(finished.stderr)}")
        if problems:
            return GateResult(id="L2", passed=False, detail="; ".join(problems))
        return GateResult(id="L2", passed=True, detail=f"{len(curated)} curated cases pass their evidence check")
