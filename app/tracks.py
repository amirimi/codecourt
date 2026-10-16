"""Practice tracks: short ordered runs of authored cases set in one shared, simplified service.

A track and its cases are loaded from `app/fixtures/tracks/` once and validated before anything is served. Each
case holds the code before and after one change, a question with three answers of which exactly one is correct, and
where the case came from. The diff is built here from the two versions, so authors never write hunks by hand.

A case adapted from a real change also carries its historical record: the revisions it was cut from, what became of
the change, and when the history was last checked. The record is kept apart from the answer key, because what
happened to a change never decides whether the code was sound. Only its outcome, summary and evidence links are ever
served, and only after an answer.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal, assert_never

import yaml

from app.patches import cited_line_keys, validate_paths


FIXTURES = Path(__file__).parent / "fixtures" / "tracks"
TRACK_KEYS = ("requests-credentials", "cancel-cleanly")
ANSWERS_PER_CASE = 3
PULL_REQUEST = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")

ProvenanceKind = Literal["adapted", "authored"]
Side = Literal["old", "new"]
OutcomeKind = Literal[
    "merged",
    "merged_then_fixed",
    "merged_then_reverted",
    "closed_by_maintainer",
    "superseded",
    "abandoned",
]
OUTCOME_KINDS: tuple[OutcomeKind, ...] = (
    "merged",
    "merged_then_fixed",
    "merged_then_reverted",
    "closed_by_maintainer",
    "superseded",
    "abandoned",
)
COMMIT = re.compile(r"^[0-9a-f]{40}$")


class TrackError(RuntimeError):
    pass


@dataclass(frozen=True)
class Citation:
    path: str
    side: Side
    line: int


@dataclass(frozen=True)
class TrackAnswer:
    key: str
    label: str
    correct: bool
    result: str
    explanation: str
    cites: tuple[Citation, ...]


@dataclass(frozen=True)
class TrackView:
    key: str
    label: str
    path: str
    language: str
    source: str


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
                return "Written for LiCode"
            case _:
                assert_never(self.kind)


@dataclass(frozen=True)
class Link:
    label: str
    url: str


@dataclass(frozen=True)
class Note:
    """One dated fact from the history, such as a review comment or a later commit. Kept for authors, never served."""

    date: str
    summary: str
    url: str


@dataclass(frozen=True)
class Record:
    outcome: OutcomeKind
    summary: str
    evidence: tuple[Link, ...]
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
            case "closed_by_maintainer":
                return "Closed by a maintainer without merging"
            case "superseded":
                return "Superseded by another change"
            case "abandoned":
                return "Abandoned by its author"
            case _:
                assert_never(self.outcome)


@dataclass(frozen=True)
class TrackCase:
    key: str
    position: int
    title: str
    topic: str
    lesson: str
    area: str
    situation: str
    question: str
    hint: str
    files: tuple[dict[str, str], ...]
    views: tuple[TrackView, ...]
    answers: tuple[TrackAnswer, ...]
    provenance: Provenance
    record: Record | None

    @property
    def correct_answer(self) -> TrackAnswer:
        return next(answer for answer in self.answers if answer.correct)

    def answer(self, key: str) -> TrackAnswer | None:
        return next((answer for answer in self.answers if answer.key == key), None)

    def has_view(self, key: str) -> bool:
        return any(view.key == key for view in self.views)


@dataclass(frozen=True)
class ServicePart:
    name: str
    signature: str


@dataclass(frozen=True)
class NextStep:
    label: str
    url: str
    note: str


@dataclass(frozen=True)
class Track:
    key: str
    title: str
    repository: str
    language: str
    destination: str
    introduction: str
    service: tuple[ServicePart, ...]
    next_step: NextStep
    cases: tuple[TrackCase, ...]

    def case(self, key: str) -> TrackCase | None:
        return next((case for case in self.cases if case.key == key), None)


def language_of(path: str) -> str:
    match Path(path).suffix:
        case ".py":
            return "python"
        case ".md":
            return "markdown"
        case ".rst":
            return "text"
        case suffix:
            raise TrackError(f"{path} has no known language for the suffix {suffix!r}.")


def hunks(path: str, before: str, after: str) -> str:
    """The hunks of a unified diff between two versions, without the file header the patch wrapper adds."""
    lines = list(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True), n=3))
    if not lines:
        raise TrackError(f"{path} is identical before and after the change.")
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
            raise TrackError(f"{where} names side {value!r}, which is neither old nor new.")


def resolve_citation(
    cite: dict[str, str],
    versions: dict[tuple[str, Side], list[str]],
    shown: set[tuple[str, str, int]],
    where: str,
) -> Citation:
    side = parse_side(cite["side"], where)
    lines = versions.get((cite["path"], side))
    if lines is None:
        raise TrackError(f"{where} cites {cite['path']}, which the change does not touch.")
    matches = [number for number, line in enumerate(lines, start=1) if line.strip() == cite["text"]]
    if len(matches) != 1:
        raise TrackError(f"{where} cites text {cite['text']!r}, found {len(matches)} times instead of once.")
    citation = Citation(path=cite["path"], side=side, line=matches[0])
    if (citation.path, citation.side, citation.line) not in shown:
        raise TrackError(f"{where} cites a line the diff does not show.")
    return citation


def parse_provenance(document: dict[str, str], where: str) -> Provenance:
    kind: ProvenanceKind
    match document.get("kind"):
        case "adapted":
            kind = "adapted"
            if not PULL_REQUEST.fullmatch(document["source_url"]):
                raise TrackError(f"{where} must adapt a GitHub pull request, so its link opens the files it changed.")
            link_label = f"{document['source_label']} · Files changed"
            link_url = f"{document['source_url']}/files"
        case "authored":
            kind = "authored"
            link_label, link_url = document["reference_label"], document["reference_url"]
        case other:
            raise TrackError(f"{where} declares provenance {other!r}. Use adapted or authored.")
    if not link_url.startswith("https://"):
        raise TrackError(f"{where} must link its source or reference over https.")
    return Provenance(kind=kind, note=document["note"], link_label=link_label, link_url=link_url)


def https_link(url: str, where: str) -> str:
    if not url.startswith("https://"):
        raise TrackError(f"{where} links {url!r}, which is not https.")
    return url


def parse_outcome(value: object, where: str) -> OutcomeKind:
    for kind in OUTCOME_KINDS:
        if value == kind:
            return kind
    raise TrackError(f"{where} records outcome {value!r}. Use one of {', '.join(OUTCOME_KINDS)}.")


def commit(value: object, field: str, where: str) -> str:
    if not isinstance(value, str) or not COMMIT.match(value):
        raise TrackError(f"{where} needs a full 40-character {field} commit.")
    return value


def notes(entries: list[dict[str, str]], where: str) -> tuple[Note, ...]:
    return tuple(
        Note(date=str(entry["date"]), summary=entry["summary"], url=https_link(entry["url"], where)) for entry in entries
    )


def parse_record(document: dict | None, where: str) -> Record | None:
    """A real change's history. A case written for LiCode has none."""
    if document is None:
        return None
    evidence = tuple(
        Link(label=link["label"], url=https_link(link["url"], where)) for link in document["evidence"]
    )
    if not evidence:
        raise TrackError(f"{where} records an outcome with no evidence.")
    return Record(
        outcome=parse_outcome(document.get("outcome"), where),
        summary=document["summary"],
        evidence=evidence,
        base=commit(document.get("base"), "base", where),
        reviewed=commit(document.get("reviewed"), "reviewed", where),
        checked_through=str(document["checked_through"]),
        review_notes=notes(document.get("review_notes", []), where),
        later=notes(document.get("later", []), where),
    )


def load_answers(document: dict, versions: dict[tuple[str, Side], list[str]], shown: set, key: str) -> tuple[TrackAnswer, ...]:
    answers = tuple(
        TrackAnswer(
            key=answer["key"],
            label=answer["label"],
            correct=answer["correct"],
            result=answer["result"],
            explanation=answer["explanation"],
            cites=tuple(resolve_citation(cite, versions, shown, f"{key}/{answer['key']}") for cite in answer["cites"]),
        )
        for answer in document["answers"]
    )
    if len(answers) != ANSWERS_PER_CASE:
        raise TrackError(f"{key} must offer {ANSWERS_PER_CASE} answers.")
    if sum(answer.correct for answer in answers) != 1:
        raise TrackError(f"{key} must have exactly one correct answer.")
    if len({answer.key for answer in answers}) != len(answers):
        raise TrackError(f"{key} repeats an answer key.")
    if any(not answer.cites for answer in answers):
        raise TrackError(f"{key} must anchor every explanation in at least one line.")
    return answers


def load_case(directory: Path, position: int) -> TrackCase:
    document = yaml.safe_load((directory / "case.yaml").read_text())
    key = document["key"]
    if key != directory.name:
        raise TrackError(f"{directory.name} holds a case named {key}.")
    files = changed_files(directory, document["files"])
    views = tuple(
        TrackView(
            key=view["key"],
            label=view["label"],
            path=view["path"],
            language=language_of(view["path"]),
            source=(directory / view["file"]).read_text(),
        )
        for view in document["views"]
    )
    if len({view.key for view in views}) != len(views):
        raise TrackError(f"{key} repeats a view key.")
    shown = cited_line_keys(files)
    provenance = parse_provenance(document["provenance"], key)
    record = parse_record(document.get("record"), key)
    if (provenance.kind == "adapted") != (record is not None):
        raise TrackError(f"{key} must carry a history record exactly when it adapts a real change.")
    return TrackCase(
        key=key,
        position=position,
        title=document["title"],
        topic=document["topic"],
        lesson=document["lesson"],
        area=document["area"],
        situation=document["situation"],
        question=document["question"],
        hint=document["hint"],
        files=files,
        views=views,
        answers=load_answers(document, version_lines(directory, document["files"]), shown, key),
        provenance=provenance,
        record=record,
    )


def shown_lines(case: TrackCase) -> set[str]:
    """Every line a learner reads in the case, without its indentation or diff marker."""
    viewed = {line.strip() for view in case.views for line in view.source.splitlines()}
    changed = {line[1:].strip() for file in case.files for line in file["diff"].splitlines() if not line.startswith("@@")}
    return viewed | changed


def load_service(parts: list[dict[str, str]], cases: tuple[TrackCase, ...], key: str) -> tuple[ServicePart, ...]:
    service = tuple(ServicePart(name=part["name"], signature=part["signature"]) for part in parts)
    shown = set().union(*(shown_lines(case) for case in cases))
    unshown = [part.name for part in service if part.signature not in shown]
    if unshown:
        raise TrackError(f"{key} gives {', '.join(unshown)} a signature no case shows.")
    return service


def load_track(directory: Path) -> Track:
    document = yaml.safe_load((directory / "track.yaml").read_text())
    cases = tuple(load_case(directory / key, position) for position, key in enumerate(document["cases"], start=1))
    if len({case.key for case in cases}) != len(cases):
        raise TrackError(f"{document['key']} lists a case twice.")
    step = document["next_step"]
    return Track(
        key=document["key"],
        title=document["title"],
        repository=document["repository"],
        language=document["language"],
        destination=document["destination"],
        introduction=document["introduction"],
        service=load_service(document["service"], cases, document["key"]),
        next_step=NextStep(label=step["label"], url=step["url"], note=step["note"]),
        cases=cases,
    )


@cache
def tracks() -> tuple[Track, ...]:
    """Every track in the order Practice lists them. Case keys are unique across all of them."""
    loaded = tuple(load_track(FIXTURES / key) for key in TRACK_KEYS)
    keys = [case.key for track in loaded for case in track.cases]
    if len(keys) != len(set(keys)):
        raise TrackError("Two tracks share a case key.")
    return loaded


def find_track(key: str) -> Track | None:
    return next((track for track in tracks() if track.key == key), None)
