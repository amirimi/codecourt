"""Practice: every case LiCode teaches with, and the tracks that put them in order.

Cases live in `app/fixtures/cases/`, one folder each, and are loaded and validated once before anything is served.
Each case holds the code before and after one change, a question with three answers of which exactly one is correct,
and where the case came from. Every answer opens with a review verdict, so choosing one reads as a review. The diff is
built here from the two versions, so authors never write hunks by hand.

A track in `app/fixtures/tracks/` lists case keys in order, all from one repository, and names its topics as
canonical tags, the same tags a person's repositories yield. `app/fixtures/practice.yaml`
lists the tracks in the order Practice shows them, and every case belongs to exactly one track. A case's key is its
address, so a case keeps its address and its records whichever track holds it.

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
from app.topics import TagTable, canonical, is_canonical, load_tag_table


FIXTURES = Path(__file__).parent / "fixtures"
ANSWERS_PER_CASE = 3
VERDICTS = ("Approve. ", "Request changes. ", "Need more context. ")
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


class PracticeError(RuntimeError):
    pass


@dataclass(frozen=True)
class Citation:
    path: str
    side: Side
    line: int


@dataclass(frozen=True)
class Answer:
    key: str
    label: str
    correct: bool
    result: str
    explanation: str
    cites: tuple[Citation, ...]


@dataclass(frozen=True)
class View:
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
class Case:
    key: str
    repository: str
    language: str
    title: str
    topic: str
    lesson: str
    area: str
    situation: str
    question: str
    hint: str
    files: tuple[dict[str, str], ...]
    views: tuple[View, ...]
    answers: tuple[Answer, ...]
    provenance: Provenance
    record: Record | None

    @property
    def correct_answer(self) -> Answer:
        return next(answer for answer in self.answers if answer.correct)

    def answer(self, key: str) -> Answer | None:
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
    topics: tuple[str, ...]
    cases: tuple[Case, ...]

    def case(self, key: str) -> Case | None:
        return next((case for case in self.cases if case.key == key), None)

    def position(self, key: str) -> int:
        """Where a case of this track comes in it, counting from 1."""
        positions = [index for index, case in enumerate(self.cases, start=1) if case.key == key]
        assert len(positions) == 1, f"{key} is a case of {self.key}."
        return positions[0]


def language_of(path: str) -> str:
    match Path(path).suffix:
        case ".py":
            return "python"
        case ".md":
            return "markdown"
        case ".rst":
            return "text"
        case suffix:
            raise PracticeError(f"{path} has no known language for the suffix {suffix!r}.")


def hunks(path: str, before: str, after: str) -> str:
    """The hunks of a unified diff between two versions, without the file header the patch wrapper adds."""
    lines = list(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True), n=3))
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


def resolve_citation(
    cite: dict[str, str],
    versions: dict[tuple[str, Side], list[str]],
    shown: set[tuple[str, str, int]],
    where: str,
) -> Citation:
    side = parse_side(cite["side"], where)
    lines = versions.get((cite["path"], side))
    if lines is None:
        raise PracticeError(f"{where} cites {cite['path']}, which the change does not touch.")
    matches = [number for number, line in enumerate(lines, start=1) if line.strip() == cite["text"]]
    if len(matches) != 1:
        raise PracticeError(f"{where} cites text {cite['text']!r}, found {len(matches)} times instead of once.")
    citation = Citation(path=cite["path"], side=side, line=matches[0])
    if (citation.path, citation.side, citation.line) not in shown:
        raise PracticeError(f"{where} cites a line the diff does not show.")
    return citation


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
    """A real change's history. A case written for LiCode has none."""
    if document is None:
        return None
    evidence = tuple(
        Link(label=link["label"], url=https_link(link["url"], where)) for link in document["evidence"]
    )
    if not evidence:
        raise PracticeError(f"{where} records an outcome with no evidence.")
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


def load_answers(document: dict, versions: dict[tuple[str, Side], list[str]], shown: set, key: str) -> tuple[Answer, ...]:
    answers = tuple(
        Answer(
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
        raise PracticeError(f"{key} must offer {ANSWERS_PER_CASE} answers.")
    if sum(answer.correct for answer in answers) != 1:
        raise PracticeError(f"{key} must have exactly one correct answer.")
    if len({answer.key for answer in answers}) != len(answers):
        raise PracticeError(f"{key} repeats an answer key.")
    if any(not answer.cites for answer in answers):
        raise PracticeError(f"{key} must anchor every explanation in at least one line.")
    for answer in answers:
        if not answer.label.startswith(VERDICTS):
            raise PracticeError(f"{key}/{answer.key} must open with a review verdict, such as Approve. or Request changes.")
    return answers


def load_case(directory: Path) -> Case:
    document = yaml.safe_load((directory / "case.yaml").read_text())
    key = document["key"]
    if key != directory.name:
        raise PracticeError(f"{directory.name} holds a case named {key}.")
    files = changed_files(directory, document["files"])
    views = tuple(
        View(
            key=view["key"],
            label=view["label"],
            path=view["path"],
            language=language_of(view["path"]),
            source=(directory / view["file"]).read_text(),
        )
        for view in document["views"]
    )
    if len({view.key for view in views}) != len(views):
        raise PracticeError(f"{key} repeats a view key.")
    shown = cited_line_keys(files)
    provenance = parse_provenance(document["provenance"], key)
    record = parse_record(document.get("record"), key)
    if (provenance.kind == "adapted") != (record is not None):
        raise PracticeError(f"{key} must carry a history record exactly when it adapts a real change.")
    return Case(
        key=key,
        repository=document["repository"],
        language=document["language"],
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


def shown_lines(case: Case) -> set[str]:
    """Every line a learner reads in the case, without its indentation or diff marker."""
    viewed = {line.strip() for view in case.views for line in view.source.splitlines()}
    changed = {line[1:].strip() for file in case.files for line in file["diff"].splitlines() if not line.startswith("@@")}
    return viewed | changed


def load_service(parts: list[dict[str, str]], cases: tuple[Case, ...], key: str) -> tuple[ServicePart, ...]:
    service = tuple(ServicePart(name=part["name"], signature=part["signature"]) for part in parts)
    shown = set().union(*(shown_lines(case) for case in cases))
    unshown = [part.name for part in service if part.signature not in shown]
    if unshown:
        raise PracticeError(f"{key} gives {', '.join(unshown)} a signature no case shows.")
    return service


def one_of(values: set[str], noun: str, key: str) -> str:
    if len(values) != 1:
        raise PracticeError(f"{key} holds cases from two {noun} or more, {', '.join(sorted(values))}.")
    return next(iter(values))


def track_topics(key: str, named: list[str], table: TagTable) -> tuple[str, ...]:
    """A track's tags, refused unless each is canonical, so Home matches them against what people save."""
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


def load_track(key: str, document: dict, folders: dict[str, Case], table: TagTable) -> Track:
    if document["key"] != key:
        raise PracticeError(f"tracks/{key}.yaml holds a track named {document['key']}.")
    cases = tuple(folders[case_key] for case_key in document["cases"])
    if not cases:
        raise PracticeError(f"{key} lists no cases.")
    step = document["next_step"]
    return Track(
        key=key,
        title=document["title"],
        repository=one_of({case.repository for case in cases}, "repositories", key),
        language=one_of({case.language for case in cases}, "languages", key),
        destination=document["destination"],
        introduction=document["introduction"],
        service=load_service(document["service"], cases, key),
        next_step=NextStep(label=step["label"], url=step["url"], note=step["note"]),
        topics=track_topics(key, document["topics"], table),
        cases=cases,
    )


def placed_cases(listed: list[str], documents: dict[str, dict], folders: dict[str, Case]) -> None:
    """Refuse a track that lists a missing case, and a case that no track or two tracks list."""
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
        raise PracticeError(f"No track lists {unplaced[0]}.")


def load_practice(root: Path) -> tuple[Track, ...]:
    """Every track in the order Practice lists them, with each case loaded once and placed in exactly one track."""
    listed = yaml.safe_load((root / "practice.yaml").read_text())["tracks"]
    files = {path.stem: path for path in (root / "tracks").glob("*.yaml")}
    if len(set(listed)) != len(listed):
        raise PracticeError("practice.yaml lists a track twice.")
    missing = [key for key in listed if key not in files]
    if missing:
        raise PracticeError(f"practice.yaml names {missing[0]}, which has no track file.")
    unlisted = sorted(set(files) - set(listed))
    if unlisted:
        raise PracticeError(f"practice.yaml leaves out the track {unlisted[0]}.")
    documents = {key: yaml.safe_load(files[key].read_text()) for key in listed}
    folders = {path.name: load_case(path) for path in sorted((root / "cases").iterdir()) if path.is_dir()}
    placed_cases(listed, documents, folders)
    table = load_tag_table(root / "topic_aliases.json", root / "topic_aliases_extra.yaml")
    return tuple(load_track(key, documents[key], folders, table) for key in listed)


@cache
def tracks() -> tuple[Track, ...]:
    """Every track in the order Practice lists them."""
    return load_practice(FIXTURES)


def cases() -> tuple[Case, ...]:
    """Every case, in the order Practice lists them."""
    return tuple(case for track in tracks() for case in track.cases)


def find_track(key: str) -> Track | None:
    return next((track for track in tracks() if track.key == key), None)


def find_case(key: str) -> Case | None:
    return next((case for case in cases() if case.key == key), None)


def track_of(case: Case) -> Track:
    holding = [track for track in tracks() if track.case(case.key) is not None]
    assert len(holding) == 1, f"{case.key} belongs to exactly one track."
    return holding[0]
