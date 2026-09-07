from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import count

from unidiff import PatchSet
from unidiff.patch import Line

from app.diffview.highlight import TokenSpan, highlight_lines, language_for_path
from app.diffview.model import (
    CitedLineKey,
    DiffFile,
    ExpandDirection,
    ExpanderRow,
    HunkRow,
    LineKind,
    LineRow,
    Row,
    Segment,
)
from app.diffview.words import CharRange, changed_ranges, similar, to_segments


VISIBLE_CONTEXT = 3
MINIMUM_HIDDEN = 2

LINE_KINDS: dict[str, LineKind] = {" ": "context", "+": "added", "-": "removed"}


@dataclass(frozen=True)
class ParsedLine:
    kind: LineKind
    old_number: int | None
    new_number: int | None
    text: str


@dataclass(frozen=True)
class ParsedHunk:
    header: str
    section: str
    lines: tuple[ParsedLine, ...]


def build_files(entries: Sequence[Mapping[str, str]]) -> list[DiffFile]:
    return [build_file(entry["path"], entry["diff"]) for entry in entries]


def build_file(path: str, diff_text: str) -> DiffFile:
    language = language_for_path(path)
    hunks = parse_hunks(path, diff_text)
    lines = [line for hunk in hunks for line in hunk.lines]
    spans = _highlighted_spans(lines, language)

    rows: list[Row] = []
    bands = count()
    offset = 0
    for hunk in hunks:
        segments = _segments_for(hunk.lines, spans[offset : offset + len(hunk.lines)])
        rows.extend(_rows_for_hunk(hunk, segments, bands))
        offset += len(hunk.lines)

    return DiffFile(
        path=path,
        language=language,
        added=sum(1 for line in lines if line.kind == "added"),
        removed=sum(1 for line in lines if line.kind == "removed"),
        rows=tuple(rows),
    )


def cited_line_keys(files: Sequence[DiffFile]) -> set[CitedLineKey]:
    keys: set[CitedLineKey] = set()
    for diff_file in files:
        for row in diff_file.rows:
            if not isinstance(row, LineRow):
                continue
            if row.old_number is not None:
                keys.add((diff_file.path, "old", row.old_number))
            if row.new_number is not None:
                keys.add((diff_file.path, "new", row.new_number))
    return keys


def parse_hunks(path: str, diff_text: str) -> list[ParsedHunk]:
    patch = PatchSet(_patch_text(path, diff_text))
    assert len(patch) == 1, f"{path} produced {len(patch)} patched files"
    hunks = []
    for hunk in patch[0]:
        lines = tuple(_parse_line(path, line) for line in hunk)
        header = (
            f"@@ -{hunk.source_start},{hunk.source_length} "
            f"+{hunk.target_start},{hunk.target_length} @@"
        )
        hunks.append(ParsedHunk(header=header, section=hunk.section_header, lines=lines))
    return hunks


def _parse_line(path: str, line: Line) -> ParsedLine:
    kind = LINE_KINDS.get(line.line_type)
    if kind is None:
        raise ValueError(f"{path} contains an unsupported diff line marker {line.line_type!r}")
    return ParsedLine(
        kind=kind,
        old_number=line.source_line_no,
        new_number=line.target_line_no,
        text=line.value.rstrip("\n"),
    )


def _patch_text(path: str, diff_text: str) -> str:
    body = "\n".join(line or " " for line in diff_text.rstrip("\n").split("\n"))
    return f"--- a/{path}\n+++ b/{path}\n{body}\n"


def _highlighted_spans(
    lines: Sequence[ParsedLine], language: str
) -> list[tuple[TokenSpan, ...]]:
    spans: list[tuple[TokenSpan, ...]] = [() for _ in lines]
    for kind in ("removed", "added"):
        indexes = [
            index for index, line in enumerate(lines) if line.kind in ("context", kind)
        ]
        highlighted = highlight_lines([lines[index].text for index in indexes], language)
        for position, index in enumerate(indexes):
            spans[index] = highlighted[position]
    return spans


def _segments_for(
    lines: Sequence[ParsedLine], spans: Sequence[tuple[TokenSpan, ...]]
) -> list[tuple[Segment, ...]]:
    ranges = _word_ranges(lines)
    return [to_segments(spans[index], ranges[index]) for index in range(len(lines))]


def _word_ranges(lines: Sequence[ParsedLine]) -> list[list[CharRange]]:
    ranges: list[list[CharRange]] = [[] for _ in lines]
    for start, end in _change_groups(lines):
        removed = [index for index in range(start, end) if lines[index].kind == "removed"]
        added = [index for index in range(start, end) if lines[index].kind == "added"]
        for old_index, new_index in zip(removed, added, strict=False):
            old_text = lines[old_index].text
            new_text = lines[new_index].text
            if not similar(old_text, new_text):
                continue
            ranges[old_index], ranges[new_index] = changed_ranges(old_text, new_text)
    return ranges


def _change_groups(lines: Sequence[ParsedLine]) -> Iterator[tuple[int, int]]:
    start = None
    for index, line in enumerate(lines):
        if line.kind == "context":
            if start is not None:
                yield start, index
                start = None
        elif start is None:
            start = index
    if start is not None:
        yield start, len(lines)


def _context_runs(lines: Sequence[ParsedLine]) -> Iterator[tuple[int, int]]:
    start = None
    for index, line in enumerate(lines):
        if line.kind == "context":
            if start is None:
                start = index
        elif start is not None:
            yield start, index
            start = None
    if start is not None:
        yield start, len(lines)


def _hidden_slice(run: tuple[int, int], line_count: int) -> tuple[int, int] | None:
    run_start, run_end = run
    leading = run_start == 0
    trailing = run_end == line_count
    if leading and trailing:
        return None
    if leading:
        hidden = (run_start, run_end - VISIBLE_CONTEXT)
    elif trailing:
        hidden = (run_start + VISIBLE_CONTEXT, run_end)
    else:
        hidden = (run_start + VISIBLE_CONTEXT, run_end - VISIBLE_CONTEXT)
    if hidden[1] - hidden[0] < MINIMUM_HIDDEN:
        return None
    return hidden


def _direction(run: tuple[int, int], line_count: int) -> ExpandDirection:
    if run[0] == 0:
        return "up"
    if run[1] == line_count:
        return "down"
    return "both"


def _rows_for_hunk(
    hunk: ParsedHunk, segments: Sequence[tuple[Segment, ...]], bands: Iterator[int]
) -> list[Row]:
    line_count = len(hunk.lines)
    band_of: dict[int, int] = {}
    expander_at: dict[int, ExpanderRow] = {}

    for run in _context_runs(hunk.lines):
        hidden = _hidden_slice(run, line_count)
        if hidden is None:
            continue
        start, end = hidden
        band = next(bands)
        expander_at[start] = ExpanderRow(
            band=band, hidden=end - start, direction=_direction(run, line_count)
        )
        for index in range(start, end):
            band_of[index] = band

    rows: list[Row] = [HunkRow(header=hunk.header, section=hunk.section)]
    for index, line in enumerate(hunk.lines):
        expander = expander_at.get(index)
        if expander is not None:
            rows.append(expander)
        rows.append(
            LineRow(
                line_kind=line.kind,
                old_number=line.old_number,
                new_number=line.new_number,
                segments=segments[index],
                band=band_of.get(index),
            )
        )
    return rows
