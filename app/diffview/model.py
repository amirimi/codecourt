from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Literal, assert_never


LineKind = Literal["context", "added", "removed"]
Side = Literal["old", "new"]
ExpandDirection = Literal["up", "down", "both"]
CitedLineKey = tuple[str, Side, int]


@dataclass(frozen=True)
class Segment:
    css_class: str
    text: str
    changed: bool

    @property
    def css(self) -> str:
        if self.changed:
            return f"{self.css_class} diff-word".strip()
        return self.css_class


@dataclass(frozen=True)
class HunkRow:
    header: str
    section: str

    kind: ClassVar[str] = "hunk"


@dataclass(frozen=True)
class ExpanderRow:
    band: int
    hidden: int
    direction: ExpandDirection

    kind: ClassVar[str] = "expander"


@dataclass(frozen=True)
class LineRow:
    line_kind: LineKind
    old_number: int | None
    new_number: int | None
    segments: tuple[Segment, ...]
    band: int | None

    kind: ClassVar[str] = "line"

    @property
    def sign(self) -> str:
        match self.line_kind:
            case "added":
                return "+"
            case "removed":
                return "-"
            case "context":
                return " "
            case _:
                assert_never(self.line_kind)


Row = HunkRow | ExpanderRow | LineRow


@dataclass(frozen=True)
class DiffFile:
    path: str
    language: str
    added: int
    removed: int
    rows: tuple[Row, ...]
