"""The LiCode repository as the illustrator reads and writes it: the cases on disk, Practice's order, and the
rulebook. It reads the case files LiCode loads, and it never imports LiCode."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from illustrator.domain.case import Case, Direction, Event, Source, View, changed_file
from illustrator.domain.rulebook import Rulebook, parse_rulebook


PRACTICE = Path("app") / "fixtures" / "practice.yaml"
RULEBOOK = Path("docs") / "illustrating.md"
DRAWING = "illustration.svg"
CODE_SUFFIXES = (".py", ".go")


class NotARepository(LookupError):
    pass


def repository_root(start: Path) -> Path:
    """The nearest folder at or above `start` that holds LiCode's practice fixtures."""
    for folder in (start.resolve(), *start.resolve().parents):
        if (folder / PRACTICE).is_file():
            return folder
    raise NotARepository(f"No LiCode repository holds {start}.")


def view_of(folder: Path, entry: dict) -> View:
    return View(
        key=entry["key"],
        label=entry["label"],
        path=entry["path"],
        lines=tuple((folder / entry["file"]).read_text().splitlines()),
        code=entry["path"].endswith(CODE_SUFFIXES),
    )


def source_of(folder: Path, entry: dict) -> Source:
    return Source(label=entry["label"], url=entry["url"], quote=entry["quote"], saved=(folder / "sources" / entry["file"]).read_text())


def event_of(folder: Path, position: int, entry: dict) -> Event:
    date = entry.get("date")
    if date is not None:
        date = str(date)
    return Event(
        position=position,
        date=date,
        tab=entry.get("tab"),
        title=entry["title"],
        text=entry["text"],
        aside=entry.get("aside"),
        sources=tuple(source_of(folder, source) for source in entry.get("sources", [])),
    )


@dataclass(frozen=True)
class Repository:
    root: Path

    @property
    def fixtures(self) -> Path:
        return self.root / "app" / "fixtures"

    def folder(self, key: str) -> Path:
        return self.fixtures / "cases" / key

    def practice_order(self) -> tuple[str, ...]:
        """Every case key, in the order Practice lists the tracks and each track lists its cases."""
        tracks = yaml.safe_load((self.root / PRACTICE).read_text())["tracks"]
        keys: list[str] = []
        for track in tracks:
            keys.extend(yaml.safe_load((self.fixtures / "tracks" / f"{track}.yaml").read_text())["cases"])
        return tuple(keys)

    def case_yaml(self, key: str) -> str:
        return (self.folder(key) / "case.yaml").read_text()

    def read_case(self, key: str) -> Case:
        folder = self.folder(key)
        document = yaml.safe_load(self.case_yaml(key))
        return Case(
            key=key,
            title=document["title"],
            situation=document["situation"],
            question=document["question"],
            directions=tuple(Direction(label=entry["label"], detail=entry["detail"]) for entry in document["directions"]),
            files=tuple(
                changed_file(entry["path"], (folder / entry["before"]).read_text(), (folder / entry["after"]).read_text())
                for entry in document["files"]
            ),
            views=tuple(view_of(folder, entry) for entry in document["views"]),
            events=tuple(event_of(folder, index, entry) for index, entry in enumerate(document["unwind"], start=1)),
            provenance=document["provenance"]["note"],
            illustrated="illustration" in document,
        )

    def rulebook(self) -> Rulebook:
        return parse_rulebook((self.root / RULEBOOK).read_text())

    def write_case(self, key: str, case_yaml: str, svg: str) -> None:
        folder = self.folder(key)
        (folder / DRAWING).write_text(svg)
        (folder / "case.yaml").write_text(case_yaml)
