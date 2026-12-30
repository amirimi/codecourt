"""Practice: every case CodeCourt teaches with, and the journeys that put them in order.

Cases live in `app/fixtures/cases/`, one folder each, and are loaded and validated once before anything is served.
Each case holds the code before and after one change, four ungraded directions the learner can take it,
and where the case came from. The diff is built here from the two versions, so authors never write hunks by hand.

After the learner keeps a call, the case unwinds. A case adapted from a real change unwinds through dated events
from its history, and a case written for CodeCourt through one undated event saying what its code does. Every event
quotes its sources, and each quote is checked against the source text saved in the case's `sources/` folder, so the
page shows only words the source holds. A direction's echo compares it with what happened, and nothing grades it.

A case may also carry an illustration the curator drew: one SVG and the scenes that step through it. Before-call
scenes show the code before and after the change and mark nothing as failing. An after-call scene, such as the path a
client certificate takes, belongs to exactly one Unwind event. Every step cites the line it depicts.

A journey in `app/fixtures/journeys/` lists case keys in order, all in one language, and names its topics as canonical
tags, the same tags a person's repositories yield. Its cases may come from several repositories, unless it names the
parts of one service. `app/fixtures/journeys.yaml` lists the journeys in the order Practice shows them, and every case
belongs to exactly one journey. A case's key is its address, so a case keeps its address and its records whichever
journey holds it. A journey's key is its address too, so `moved` in `journeys.yaml` says which journey holds a retired
one's cases, and that key is never used again.

A case adapted from a real change also carries its historical record: the revisions it was cut from, what became of
the change, and when the history was last checked. Only its outcome and that date are ever served, and only after a
call.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Literal, assert_never

import yaml

from app.case_contract import (
    MAX_ASIDE,
    MAX_CONTEXT,
    MAX_CONTEXT_SENTENCES,
    MAX_DIRECTION_DETAIL,
    MAX_DIRECTION_LABEL,
    MAX_ECHO,
    MAX_EVENT_TEXT,
    MAX_EVENT_TITLE,
    MAX_LESSON,
    MAX_SENTENCES,
    MAX_SITUATION,
    MAX_TAB,
    sentence_count,
)
from app.case_sources import quote_problem
from app.illustration import Drawing, DrawingError, load_drawing
from app.patches import cited_line_keys, validate_paths
from app.topics import TagTable, canonical, is_canonical, load_tag_table


FIXTURES = Path(__file__).parent / "fixtures"
SOURCES = "sources"
MIN_DIRECTIONS = 2
MAX_DIRECTIONS = 4
REQUIRED_DIRECTIONS = ("carry", "keep")
MAX_SOURCE_LABEL = 60
MAX_STEPS = 6
MAX_STEP_TITLE = 60
MAX_STEP_TEXT = 160
MAX_SCENE_LABEL = 32
MAX_ILLUSTRATION_LABEL = 120
CASE_FIELDS = frozenset(
    {
        "key",
        "repository",
        "language",
        "title",
        "topic",
        "lesson",
        "area",
        "situation",
        "context",
        "files",
        "views",
        "directions",
        "taken",
        "unwind",
        "illustration",
        "provenance",
        "record",
    }
)
PULL_REQUEST = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")

ProvenanceKind = Literal["adapted", "authored"]
SceneWhen = Literal["before_call", "after_call"]
Side = Literal["old", "new"]
OutcomeKind = Literal[
    "merged",
    "merged_then_fixed",
    "merged_then_reverted",
    "revised_before_merge",
    "closed_by_maintainer",
    "superseded",
    "abandoned",
]
OUTCOME_KINDS: tuple[OutcomeKind, ...] = (
    "merged",
    "merged_then_fixed",
    "merged_then_reverted",
    "revised_before_merge",
    "closed_by_maintainer",
    "superseded",
    "abandoned",
)
COMMIT = re.compile(r"^[0-9a-f]{40}$")


class PracticeError(RuntimeError):
    pass


@dataclass(frozen=True)
class DiffCitation:
    """One line on one side of the change, numbered as that version numbers it."""

    path: str
    side: Side
    line: int


@dataclass(frozen=True)
class ViewCitation:
    """One line of a context view, numbered from the view's first line."""

    view: str
    line: int


Citation = DiffCitation | ViewCitation


@dataclass(frozen=True)
class Direction:
    key: str
    label: str
    detail: str
    echo: str


SourceKind = Literal["issue", "pull_request", "release_notes", "advisory", "documentation"]
DIRECTION_KEYS = ("carry", "narrow", "keep", "hold")
GITHUB_KINDS: tuple[tuple[str, SourceKind], ...] = (
    ("/issues/", "issue"),
    ("/pull/", "pull_request"),
    ("/security/advisories/", "advisory"),
    ("/blob/", "release_notes"),
    ("/releases/", "release_notes"),
)


def source_kind(url: str) -> SourceKind:
    """What a source is, read from its URL, so the page can show its pictograph."""
    if url.startswith("https://github.com/"):
        for marker, kind in GITHUB_KINDS:
            if marker in url:
                return kind
    return "documentation"


@dataclass(frozen=True)
class Source:
    """A link and the verbatim words it is quoted for."""

    label: str
    url: str
    quote: str

    @property
    def kind(self) -> SourceKind:
        return source_kind(self.url)


EventKind = Literal["reviewed", "merged", "released", "broke", "disclosed", "reverted"]
EVENT_KINDS: tuple[EventKind, ...] = ("reviewed", "merged", "released", "broke", "disclosed", "reverted")
ViewKind = Literal["code", "library", "session", "prose", "tests"]
TEST_PATH = re.compile(r"(^|/)tests?[/_.]|_test\.|\.test\.")
SESSION_PROMPT = ">>> "


def package_of(path: str) -> str | None:
    """The top-level package a path sits in, past a leading `src/`, or None for a file at the root."""
    parts = path.split("/")
    if parts[0] == "src" and len(parts) > 1:
        parts = parts[1:]
    if len(parts) == 1:
        return None
    return parts[0]


def view_kind(path: str, language: str, source: str, changed: tuple[str, ...]) -> ViewKind:
    """What a context view holds, so the page can show its pictograph: prose, tests, an interpreter session, code
    from a library the change does not touch, or the project's own code."""
    if language == "markdown":
        return "prose"
    if TEST_PATH.search(path):
        return "tests"
    if source.startswith(SESSION_PROMPT):
        return "session"
    package = package_of(path)
    if package is not None and package not in {package_of(each) for each in changed}:
        return "library"
    return "code"


@dataclass(frozen=True)
class Event:
    """One step of a case's Unwind. An adapted case's events are dated history, each naming what happened, and an
    authored case's one is not."""

    date: str | None
    kind: EventKind | None
    tab: str | None
    title: str
    text: str
    aside: str | None
    cites: tuple[Citation, ...]
    sources: tuple[Source, ...]
    scene: str | None


@dataclass(frozen=True)
class Step:
    """One numbered step of a scene: what it says, the line it depicts, and the parts it lights or marks failing."""

    title: str
    text: str
    cite: Citation
    lit: tuple[str, ...]
    warn: tuple[str, ...]


@dataclass(frozen=True)
class Scene:
    key: str
    label: str
    when: SceneWhen
    hide: tuple[str, ...]
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Illustration:
    label: str
    drawing: Drawing
    scenes: tuple[Scene, ...]

    def scene(self, key: str) -> Scene | None:
        return next((scene for scene in self.scenes if scene.key == key), None)

    @property
    def before_call(self) -> tuple[Scene, ...]:
        return tuple(scene for scene in self.scenes if scene.when == "before_call")


@dataclass(frozen=True)
class View:
    key: str
    label: str
    path: str
    language: str
    source: str
    kind: ViewKind


@dataclass(frozen=True)
class Provenance:
    kind: ProvenanceKind
    note: str
    link_label: str
    link_url: str

    @property
    def label(self) -> str:
        match self.kind:
            case "adapted":
                return "Adapted from a public change"
            case "authored":
                return "Written for CodeCourt"
            case _:
                assert_never(self.kind)


@dataclass(frozen=True)
class Note:
    """One dated fact from the history, such as a review comment or a later commit. Kept for authors, never served."""

    date: str
    summary: str
    url: str


@dataclass(frozen=True)
class Record:
    outcome: OutcomeKind
    base: str
    reviewed: str
    checked_through: str
    review_notes: tuple[Note, ...]
    later: tuple[Note, ...]

    @property
    def outcome_label(self) -> str:
        match self.outcome:
            case "merged":
                return "Merged"
            case "merged_then_fixed":
                return "Merged, then fixed"
            case "merged_then_reverted":
                return "Merged, then reverted"
            case "revised_before_merge":
                return "Revised before merge"
            case "closed_by_maintainer":
                return "Closed by a maintainer without merging"
            case "superseded":
                return "Superseded by another change"
            case "abandoned":
                return "Abandoned by its author"
            case _:
                assert_never(self.outcome)


@dataclass(frozen=True)
class Case:
    key: str
    repository: str
    language: str
    title: str
    topic: str
    lesson: str
    area: str
    situation: str
    context: str | None
    files: tuple[dict[str, str], ...]
    views: tuple[View, ...]
    directions: tuple[Direction, ...]
    taken: Direction
    unwind: tuple[Event, ...]
    illustration: Illustration | None
    provenance: Provenance
    record: Record | None

    def direction(self, key: str) -> Direction | None:
        return next((direction for direction in self.directions if direction.key == key), None)

    def has_view(self, key: str) -> bool:
        return any(view.key == key for view in self.views)


@dataclass(frozen=True)
class ServicePart:
    name: str
    signature: str


@dataclass(frozen=True)
class Service:
    """The parts of one codebase that every case of a journey reuses."""

    repository: str
    parts: tuple[ServicePart, ...]


@dataclass(frozen=True)
class Journey:
    key: str
    title: str
    language: str
    destination: str
    introduction: str
    service: Service | None
    topics: tuple[str, ...]
    cases: tuple[Case, ...]

    def case(self, key: str) -> Case | None:
        return next((case for case in self.cases if case.key == key), None)

    def position(self, key: str) -> int:
        """Where a case of this journey comes in it, counting from 1."""
        positions = [index for index, case in enumerate(self.cases, start=1) if case.key == key]
        assert len(positions) == 1, f"{key} is a case of {self.key}."
        return positions[0]


@dataclass(frozen=True)
class CaseText:
    """Every line a citation may name: each changed file's two versions, the lines the diff shows, and each code view.
    A prose view, such as a requirements note, renders without line numbers, so nothing cites into it."""

    versions: dict[tuple[str, Side], list[str]]
    shown: set[tuple[str, str, int]]
    views: dict[str, list[str]]


def language_of(path: str) -> str:
    match Path(path).suffix:
        case ".py":
            return "python"
        case ".go":
            return "go"
        case ".md":
            return "markdown"
        case ".rst":
            return "text"
        case suffix:
            raise PracticeError(f"{path} has no known language for the suffix {suffix!r}.")


def hunks(path: str, before: str, after: str) -> str:
    """One hunk spanning both versions whole, without the file header the patch wrapper adds. The page folds the
    unchanged stretches and keeps every enclosing signature in view, so the patch carries the full context."""
    old_lines = before.splitlines(keepends=True)
    new_lines = after.splitlines(keepends=True)
    context = max(len(old_lines), len(new_lines))
    lines = list(difflib.unified_diff(old_lines, new_lines, n=context))
    if not lines:
        raise PracticeError(f"{path} is identical before and after the change.")
    return "".join(lines[2:])


def changed_files(directory: Path, entries: list[dict[str, str]]) -> tuple[dict[str, str], ...]:
    files = tuple(
        {
            "path": entry["path"],
            "diff": hunks(entry["path"], (directory / entry["before"]).read_text(), (directory / entry["after"]).read_text()),
        }
        for entry in entries
    )
    validate_paths(files)
    return files


def version_lines(directory: Path, entries: list[dict[str, str]]) -> dict[tuple[str, Side], list[str]]:
    versions: dict[tuple[str, Side], list[str]] = {}
    for entry in entries:
        versions[(entry["path"], "old")] = (directory / entry["before"]).read_text().splitlines()
        versions[(entry["path"], "new")] = (directory / entry["after"]).read_text().splitlines()
    return versions


def parse_side(value: str, where: str) -> Side:
    match value:
        case "old":
            return "old"
        case "new":
            return "new"
        case _:
            raise PracticeError(f"{where} names side {value!r}, which is neither old nor new.")


def line_of(lines: list[str], text: str, where: str) -> int:
    matches = [number for number, line in enumerate(lines, start=1) if line.strip() == text]
    if len(matches) != 1:
        raise PracticeError(f"{where} cites text {text!r}, found {len(matches)} times instead of once.")
    return matches[0]


def diff_citation(cite: dict[str, str], text: CaseText, where: str) -> DiffCitation:
    side = parse_side(cite["side"], where)
    lines = text.versions.get((cite["path"], side))
    if lines is None:
        raise PracticeError(f"{where} cites {cite['path']}, which the change does not touch.")
    citation = DiffCitation(path=cite["path"], side=side, line=line_of(lines, cite["text"], where))
    if (citation.path, citation.side, citation.line) not in text.shown:
        raise PracticeError(f"{where} cites a line the diff does not show.")
    return citation


def view_citation(cite: dict[str, str], text: CaseText, where: str) -> ViewCitation:
    lines = text.views.get(cite["view"])
    if lines is None:
        raise PracticeError(f"{where} cites a line of {cite['view']}, but the case has no code view {cite['view']}.")
    return ViewCitation(view=cite["view"], line=line_of(lines, cite["text"], where))


def resolve_citation(cite: dict[str, str], text: CaseText, where: str) -> Citation:
    """A line named by its exact text, which must appear exactly once in the version or view it names."""
    if "view" in cite:
        return view_citation(cite, text, where)
    return diff_citation(cite, text, where)


def parse_provenance(document: dict[str, str], where: str) -> Provenance:
    kind: ProvenanceKind
    match document.get("kind"):
        case "adapted":
            kind = "adapted"
            if not PULL_REQUEST.fullmatch(document["source_url"]):
                raise PracticeError(f"{where} must adapt a GitHub pull request, so its link opens the files it changed.")
            link_label = f"{document['source_label']} · Files changed"
            link_url = f"{document['source_url']}/files"
        case "authored":
            kind = "authored"
            link_label, link_url = document["reference_label"], document["reference_url"]
        case other:
            raise PracticeError(f"{where} declares provenance {other!r}. Use adapted or authored.")
    if not link_url.startswith("https://"):
        raise PracticeError(f"{where} must link its source or reference over https.")
    return Provenance(kind=kind, note=document["note"], link_label=link_label, link_url=link_url)


def https_link(url: str, where: str) -> str:
    if not url.startswith("https://"):
        raise PracticeError(f"{where} links {url!r}, which is not https.")
    return url


def parse_outcome(value: object, where: str) -> OutcomeKind:
    for kind in OUTCOME_KINDS:
        if value == kind:
            return kind
    raise PracticeError(f"{where} records outcome {value!r}. Use one of {', '.join(OUTCOME_KINDS)}.")


def commit(value: object, field: str, where: str) -> str:
    if not isinstance(value, str) or not COMMIT.match(value):
        raise PracticeError(f"{where} needs a full 40-character {field} commit.")
    return value


def notes(entries: list[dict[str, str]], where: str) -> tuple[Note, ...]:
    return tuple(
        Note(date=str(entry["date"]), summary=entry["summary"], url=https_link(entry["url"], where)) for entry in entries
    )


def parse_record(document: dict | None, where: str) -> Record | None:
    """A real change's history. A case written for CodeCourt has none."""
    if document is None:
        return None
    return Record(
        outcome=parse_outcome(document.get("outcome"), where),
        base=commit(document.get("base"), "base", where),
        reviewed=commit(document.get("reviewed"), "reviewed", where),
        checked_through=str(document["checked_through"]),
        review_notes=notes(document.get("review_notes", []), where),
        later=notes(document.get("later", []), where),
    )


def bounded(document: dict, field: str, limit: int, where: str) -> str:
    value = document.get(field)
    if not isinstance(value, str) or not value.strip():
        raise PracticeError(f"{where} has no {field}.")
    if len(value) > limit:
        raise PracticeError(f"{where} {field} runs past {limit} characters.")
    return value


def prose(document: dict, field: str, limit: int, where: str) -> str:
    """Prose beside the code: at most two sentences and the field's characters."""
    value = bounded(document, field, limit, where)
    if sentence_count(value) > MAX_SENTENCES:
        raise PracticeError(f"{where} {field} runs past two sentences.")
    return value


def optional_prose(document: dict, field: str, limit: int, where: str) -> str | None:
    if document.get(field) is None:
        return None
    return prose(document, field, limit, where)


def optional_context(document: dict, key: str) -> str | None:
    """What the code is for and how callers reach it, shown under the situation before the call: at most three
    sentences and the field's characters."""
    if document.get("context") is None:
        return None
    value = bounded(document, "context", MAX_CONTEXT, key)
    if sentence_count(value) > MAX_CONTEXT_SENTENCES:
        raise PracticeError(f"{key} context runs past three sentences.")
    return value


def optional_bounded(document: dict, field: str, limit: int, where: str) -> str | None:
    if document.get(field) is None:
        return None
    return bounded(document, field, limit, where)


def load_directions(document: dict, key: str) -> tuple[Direction, ...]:
    directions = tuple(
        Direction(
            key=bounded(entry, "key", 80, f"{key} direction"),
            label=bounded(entry, "label", MAX_DIRECTION_LABEL, f"{key}/{entry.get('key')}"),
            detail=bounded(entry, "detail", MAX_DIRECTION_DETAIL, f"{key}/{entry.get('key')}"),
            echo=prose(entry, "echo", MAX_ECHO, f"{key}/{entry.get('key')}"),
        )
        for entry in document.get("directions", [])
    )
    if not MIN_DIRECTIONS <= len(directions) <= MAX_DIRECTIONS:
        raise PracticeError(f"{key} must offer two to four directions.")
    if not set(REQUIRED_DIRECTIONS) <= {direction.key for direction in directions}:
        raise PracticeError(f"{key} must offer carry and keep.")
    if len({direction.key for direction in directions}) != len(directions):
        raise PracticeError(f"{key} repeats a direction key.")
    for direction in directions:
        if direction.key not in DIRECTION_KEYS:
            raise PracticeError(f"{key} direction {direction.key} must be carry, narrow, keep or hold.")
    return directions


def load_taken(document: dict, directions: tuple[Direction, ...], key: str) -> Direction:
    """The direction the project ended up taking, or for a case written for CodeCourt, the one its requirement asks for."""
    named = document.get("taken")
    if named is None:
        raise PracticeError(f"{key} names no taken direction.")
    for direction in directions:
        if direction.key == named:
            return direction
    raise PracticeError(f"{key} takes {named!r}, which is none of its directions.")


def saved_source(directory: Path, name: str, where: str) -> str:
    path = directory / SOURCES / name
    if Path(name).name != name or not path.is_file():
        raise PracticeError(f"{where} names {name}, which has no saved source in {SOURCES}/.")
    return path.read_text()


def load_source(document: dict, directory: Path, where: str) -> Source:
    quote = document["quote"]
    url = https_link(document["url"], where)
    match quote_problem(quote, saved_source(directory, document["file"], where)):
        case None:
            pass
        case "too_long":
            raise PracticeError(f"{where} quotes text that runs past 320 characters.")
        case "too_many_sentences":
            raise PracticeError(f"{where} quotes more than two sentences.")
        case "not_in_source":
            raise PracticeError(f"{where} quotes {quote!r}, which is not found in its saved source.")
        case _ as unreachable:
            assert_never(unreachable)
    label = bounded(document, "label", MAX_SOURCE_LABEL, where)
    if label.split()[0] == "Read":
        raise PracticeError(f"{where} source label {label!r} starts with Read, which its pictograph already says.")
    return Source(label=label, url=url, quote=quote)


def event_date(document: dict, kind: ProvenanceKind, where: str) -> str | None:
    value = document.get("date")
    match kind:
        case "adapted":
            if value is None:
                raise PracticeError(f"{where} must be dated, because it records history.")
            return date.fromisoformat(str(value)).isoformat()
        case "authored":
            if value is not None:
                raise PracticeError(f"{where} must be undated, because the case reconstructs no history.")
            return None
        case _:
            assert_never(kind)


def event_scene(document: dict, illustration: Illustration | None, where: str) -> str | None:
    key = document.get("scene")
    if key is None:
        return None
    if illustration is None:
        raise PracticeError(f"{where} shows the scene {key}, but the case has no illustration.")
    scene = illustration.scene(key)
    if scene is None or scene.when != "after_call":
        raise PracticeError(f"{where} shows {key}, but the illustration has no after-call scene {key}.")
    return key


def load_event(document: dict, directory: Path, text: CaseText, case: CaseShape, several: bool, where: str) -> Event:
    sources = tuple(load_source(source, directory, f"{where} source") for source in document.get("sources", []))
    if not sources:
        raise PracticeError(f"{where} needs at least one source.")
    tab = optional_bounded(document, "tab", MAX_TAB, where)
    if several and tab is None:
        raise PracticeError(f"{where} has no tab.")
    date = event_date(document, case.kind, where)
    return Event(
        date=date,
        kind=event_kind(document, date, where),
        tab=tab,
        title=bounded(document, "title", MAX_EVENT_TITLE, where),
        text=prose(document, "text", MAX_EVENT_TEXT, where),
        aside=optional_prose(document, "aside", MAX_ASIDE, where),
        cites=tuple(resolve_citation(cite, text, where) for cite in document.get("cites", [])),
        sources=sources,
        scene=event_scene(document, case.illustration, where),
    )


def event_kind(document: dict, date: str | None, where: str) -> EventKind | None:
    """A dated event names what happened. An undated one explains code and names nothing."""
    value = document.get("kind")
    if date is None:
        if value is not None:
            raise PracticeError(f"{where} is undated, so it names no kind.")
        return None
    if value is None:
        raise PracticeError(f"{where} is dated but names no kind.")
    for kind in EVENT_KINDS:
        if value == kind:
            return kind
    raise PracticeError(f"{where} names kind {value!r}. Use reviewed, merged, released, broke, disclosed or reverted.")


@dataclass(frozen=True)
class CaseShape:
    """What an event is checked against: whether the case records history, and the scenes its drawing offers."""

    kind: ProvenanceKind
    illustration: Illustration | None


def load_unwind(document: dict, directory: Path, text: CaseText, case: CaseShape, key: str) -> tuple[Event, ...]:
    entries = document.get("unwind", [])
    if not entries:
        raise PracticeError(f"{key} must unwind through at least one event.")
    if case.kind == "authored" and len(entries) != 1:
        raise PracticeError(f"{key} is written for CodeCourt, so it unwinds through exactly one event.")
    several = len(entries) > 1
    events = tuple(
        load_event(entry, directory, text, case, several, f"{key} event {index}")
        for index, entry in enumerate(entries, start=1)
    )
    dates = [event.date for event in events if event.date is not None]
    if dates != sorted(dates):
        raise PracticeError(f"{key} must list its events in date order.")
    check_scene_use(case.illustration, events, key)
    return events


def check_scene_use(illustration: Illustration | None, events: tuple[Event, ...], key: str) -> None:
    """Every after-call scene belongs to exactly one event, so the page shows each failing path once."""
    if illustration is None:
        return
    for scene in illustration.scenes:
        if scene.when == "before_call":
            continue
        showing = [event for event in events if event.scene == scene.key]
        if not showing:
            raise PracticeError(f"{key} draws the after-call scene {scene.key}, but no event shows it.")
        if len(showing) > 1:
            raise PracticeError(f"{key} shows the scene {scene.key} in more than one event.")


def parse_when(value: object, where: str) -> SceneWhen:
    match value:
        case "before_call":
            return "before_call"
        case "after_call":
            return "after_call"
        case _:
            raise PracticeError(f"{where} has when {value!r}. Use before_call or after_call.")


def named_parts(document: dict, field: str, drawing: Drawing, where: str) -> tuple[str, ...]:
    parts = tuple(document.get(field, []))
    missing = [part for part in parts if part not in drawing.parts]
    if missing:
        raise PracticeError(f"{where} has no part {missing[0]} in its drawing.")
    return parts


def check_before_call(scene: Scene, drawing: Drawing, where: str) -> None:
    """A before-call scene marks nothing failing and touches no part the drawing shows only after the call."""
    if scene.when == "after_call":
        return
    if any(step.warn for step in scene.steps):
        raise PracticeError(f"{where} marks a part failing before the call.")
    named = set(scene.hide).union(*(step.lit for step in scene.steps))
    hidden = sorted(named & drawing.after_call_parts)
    if hidden:
        raise PracticeError(f"{where} names the after-call part {hidden[0]}, which the drawing shows only after the call.")


def load_step(document: dict, drawing: Drawing, text: CaseText, where: str) -> Step:
    if "cite" not in document:
        raise PracticeError(f"{where} has no cite.")
    return Step(
        title=bounded(document, "title", MAX_STEP_TITLE, where),
        text=prose(document, "text", MAX_STEP_TEXT, where),
        cite=resolve_citation(document["cite"], text, where),
        lit=named_parts(document, "lit", drawing, where),
        warn=named_parts(document, "warn", drawing, where),
    )


def load_scene(document: dict, drawing: Drawing, text: CaseText, where: str) -> Scene:
    entries = document.get("steps", [])
    if not 1 <= len(entries) <= MAX_STEPS:
        raise PracticeError(f"{where} must hold one to six steps.")
    scene = Scene(
        key=bounded(document, "key", 40, where),
        label=bounded(document, "label", MAX_SCENE_LABEL, where),
        when=parse_when(document.get("when"), where),
        hide=named_parts(document, "hide", drawing, where),
        steps=tuple(load_step(entry, drawing, text, f"{where} step {index}") for index, entry in enumerate(entries, start=1)),
    )
    check_before_call(scene, drawing, where)
    return scene


def load_drawing_file(directory: Path, name: str, key: str) -> Drawing:
    path = directory / name
    if Path(name).name != name or not path.is_file():
        raise PracticeError(f"{key} names {name}, which has no drawing in its folder.")
    try:
        return load_drawing(path.read_text())
    except DrawingError as error:
        raise PracticeError(f"{key} drawing {error}") from error


def load_illustration(document: dict | None, directory: Path, text: CaseText, key: str) -> Illustration | None:
    """A case's drawing and its scenes, or None for a case the curator has not drawn."""
    if document is None:
        return None
    drawing = load_drawing_file(directory, document["file"], key)
    scenes = tuple(
        load_scene(entry, drawing, text, f"{key} scene {entry.get('key')}") for entry in document.get("scenes", [])
    )
    if len({scene.key for scene in scenes}) != len(scenes):
        raise PracticeError(f"{key} repeats a scene key.")
    illustration = Illustration(
        label=bounded(document, "label", MAX_ILLUSTRATION_LABEL, f"{key} illustration"),
        drawing=drawing,
        scenes=scenes,
    )
    if not illustration.before_call:
        raise PracticeError(f"{key} draws no before-call scene, so its illustration would be empty before the call.")
    return illustration


def case_text(directory: Path, document: dict, files: tuple[dict[str, str], ...], views: tuple[View, ...]) -> CaseText:
    return CaseText(
        versions=version_lines(directory, document["files"]),
        shown=cited_line_keys(files),
        views={view.key: view.source.splitlines() for view in views if view.language != "markdown"},
    )


def load_view(view: dict, directory: Path, changed: tuple[str, ...]) -> View:
    language = language_of(view["path"])
    source = (directory / view["file"]).read_text()
    return View(
        key=view["key"],
        label=view["label"],
        path=view["path"],
        language=language,
        source=source,
        kind=view_kind(view["path"], language, source, changed),
    )


def load_case(directory: Path) -> Case:
    document = yaml.safe_load((directory / "case.yaml").read_text())
    key = document["key"]
    if key != directory.name:
        raise PracticeError(f"{directory.name} holds a case named {key}.")
    unknown = sorted(set(document) - CASE_FIELDS)
    if unknown:
        raise PracticeError(f"{key} has an unknown field {unknown[0]}.")
    files = changed_files(directory, document["files"])
    changed = tuple(entry["path"] for entry in files)
    views = tuple(load_view(view, directory, changed) for view in document["views"])
    if len({view.key for view in views}) != len(views):
        raise PracticeError(f"{key} repeats a view key.")
    provenance = parse_provenance(document["provenance"], key)
    record = parse_record(document.get("record"), key)
    if (provenance.kind == "adapted") != (record is not None):
        raise PracticeError(f"{key} must carry a history record exactly when it adapts a real change.")
    text = case_text(directory, document, files, views)
    directions = load_directions(document, key)
    illustration = load_illustration(document.get("illustration"), directory, text, key)
    return Case(
        key=key,
        repository=document["repository"],
        language=document["language"],
        title=document["title"],
        topic=document["topic"],
        lesson=prose(document, "lesson", MAX_LESSON, key),
        area=document["area"],
        situation=prose(document, "situation", MAX_SITUATION, key),
        context=optional_context(document, key),
        files=files,
        views=views,
        directions=directions,
        taken=load_taken(document, directions, key),
        unwind=load_unwind(document, directory, text, CaseShape(kind=provenance.kind, illustration=illustration), key),
        illustration=illustration,
        provenance=provenance,
        record=record,
    )


def shown_lines(case: Case) -> set[str]:
    """Every line a learner reads in the case, without its indentation or diff marker."""
    viewed = {line.strip() for view in case.views for line in view.source.splitlines()}
    changed = {line[1:].strip() for file in case.files for line in file["diff"].splitlines() if not line.startswith("@@")}
    return viewed | changed


def load_service(entries: list[dict[str, str]], cases: tuple[Case, ...], key: str) -> Service | None:
    if not entries:
        return None
    parts = tuple(ServicePart(name=entry["name"], signature=entry["signature"]) for entry in entries)
    shown = set().union(*(shown_lines(case) for case in cases))
    unshown = [part.name for part in parts if part.signature not in shown]
    if unshown:
        raise PracticeError(f"{key} gives {', '.join(unshown)} a signature no case shows.")
    return Service(repository=one_of({case.repository for case in cases}, "repositories", key), parts=parts)


def one_of(values: set[str], noun: str, key: str) -> str:
    if len(values) != 1:
        raise PracticeError(f"{key} holds cases from two {noun} or more, {', '.join(sorted(values))}.")
    return next(iter(values))


def journey_topics(key: str, named: list[str], table: TagTable) -> tuple[str, ...]:
    """A journey's tags, refused unless each is canonical, so Home matches them against what people save."""
    if not named:
        raise PracticeError(f"{key} names no topics.")
    for tag in named:
        if is_canonical(table, tag):
            continue
        meant = canonical(table, tag)
        if meant is None:
            raise PracticeError(f"{key} names the topic {tag!r}, which is not a topic tag.")
        raise PracticeError(f"{key} names the topic {tag!r}, whose canonical tag is {meant!r}.")
    return tuple(dict.fromkeys(named))


JOURNEY_FIELDS = frozenset({"key", "title", "destination", "introduction", "service", "topics", "cases"})


def load_journey(key: str, document: dict, folders: dict[str, Case], table: TagTable) -> Journey:
    if document["key"] != key:
        raise PracticeError(f"journeys/{key}.yaml holds a journey named {document['key']}.")
    if unknown := sorted(set(document) - JOURNEY_FIELDS):
        raise PracticeError(f"{key} has the field {unknown[0]!r}, which no journey takes.")
    cases = tuple(folders[case_key] for case_key in document["cases"])
    if not cases:
        raise PracticeError(f"{key} lists no cases.")
    return Journey(
        key=key,
        title=document["title"],
        language=one_of({case.language for case in cases}, "languages", key),
        destination=document["destination"],
        introduction=document["introduction"],
        service=load_service(document["service"], cases, key),
        topics=journey_topics(key, document["topics"], table),
        cases=cases,
    )


def placed_cases(listed: list[str], documents: dict[str, dict], folders: dict[str, Case]) -> None:
    """Refuse a journey that lists a missing case, and a case that no journey or two journeys list."""
    placed = []
    for key in listed:
        for case_key in documents[key]["cases"]:
            if case_key not in folders:
                raise PracticeError(f"{key} lists {case_key}, which has no case folder.")
            placed.append(case_key)
    repeated = sorted({case_key for case_key in placed if placed.count(case_key) > 1})
    if repeated:
        raise PracticeError(f"{repeated[0]} is listed more than once in Practice.")
    unplaced = sorted(set(folders) - set(placed))
    if unplaced:
        raise PracticeError(f"No journey lists {unplaced[0]}.")


def load_moves(root: Path) -> dict[str, str]:
    """The key of each retired journey, with the listed journey that holds its cases now."""
    document = yaml.safe_load((root / "journeys.yaml").read_text())
    listed = document["journeys"]
    moved = document.get("moved", {})
    for retired, current in moved.items():
        if retired in listed:
            raise PracticeError(f"journeys.yaml moves {retired}, which it still lists.")
        if current not in listed:
            raise PracticeError(f"journeys.yaml moves {retired} to {current}, which it does not list.")
    return moved


def load_practice(root: Path) -> tuple[Journey, ...]:
    """Every journey in the order Practice lists them, with each case loaded once and placed in exactly one journey."""
    load_moves(root)
    listed = yaml.safe_load((root / "journeys.yaml").read_text())["journeys"]
    files = {path.stem: path for path in (root / "journeys").glob("*.yaml")}
    if len(set(listed)) != len(listed):
        raise PracticeError("journeys.yaml lists a journey twice.")
    missing = [key for key in listed if key not in files]
    if missing:
        raise PracticeError(f"journeys.yaml names {missing[0]}, which has no journey file.")
    unlisted = sorted(set(files) - set(listed))
    if unlisted:
        raise PracticeError(f"journeys.yaml leaves out the journey {unlisted[0]}.")
    documents = {key: yaml.safe_load(files[key].read_text()) for key in listed}
    folders = {path.name: load_case(path) for path in sorted((root / "cases").iterdir()) if path.is_dir()}
    placed_cases(listed, documents, folders)
    table = load_tag_table(root / "topic_aliases.json", root / "topic_aliases_extra.yaml")
    return tuple(load_journey(key, documents[key], folders, table) for key in listed)


@cache
def journeys() -> tuple[Journey, ...]:
    """Every journey in the order Practice lists them."""
    return load_practice(FIXTURES)


@cache
def journey_moves() -> dict[str, str]:
    """The key of each retired journey, with the key of the one that holds its cases now."""
    return load_moves(FIXTURES)


def cases() -> tuple[Case, ...]:
    """Every case, in the order Practice lists them."""
    return tuple(case for journey in journeys() for case in journey.cases)


def find_journey(key: str) -> Journey | None:
    return next((journey for journey in journeys() if journey.key == key), None)


def find_case(key: str) -> Case | None:
    return next((case for case in cases() if case.key == key), None)


def journey_of(case: Case) -> Journey:
    holding = [journey for journey in journeys() if journey.case(case.key) is not None]
    assert len(holding) == 1, f"{case.key} belongs to exactly one journey."
    return holding[0]
