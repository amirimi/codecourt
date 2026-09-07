from __future__ import annotations

import re
from collections.abc import Sequence
from difflib import SequenceMatcher

from app.diffview.highlight import TokenSpan
from app.diffview.model import Segment


WORD = re.compile(r"\w+|\s+|.")
SIMILARITY_THRESHOLD = 0.5

CharRange = tuple[int, int]


def similar(old: str, new: str) -> bool:
    return SequenceMatcher(None, old, new, autojunk=False).ratio() >= SIMILARITY_THRESHOLD


def changed_ranges(old: str, new: str) -> tuple[list[CharRange], list[CharRange]]:
    old_words = _words(old)
    new_words = _words(new)
    matcher = SequenceMatcher(
        None, [word for _, word in old_words], [word for _, word in new_words], autojunk=False
    )
    old_ranges: list[CharRange] = []
    new_ranges: list[CharRange] = []
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag == "equal":
            continue
        if old_end > old_start:
            old_ranges.append(_span(old_words, old_start, old_end))
        if new_end > new_start:
            new_ranges.append(_span(new_words, new_start, new_end))
    return old_ranges, new_ranges


def to_segments(spans: Sequence[TokenSpan], ranges: Sequence[CharRange]) -> tuple[Segment, ...]:
    segments: list[Segment] = []
    offset = 0
    for css_class, text in spans:
        start = offset
        offset += len(text)
        for cut_start, cut_end in _cuts(start, offset, ranges):
            segments.append(
                Segment(
                    css_class,
                    text[cut_start - start : cut_end - start],
                    _inside(cut_start, ranges),
                )
            )
    return tuple(segments)


def _words(text: str) -> list[tuple[int, str]]:
    return [(match.start(), match.group()) for match in WORD.finditer(text)]


def _span(words: Sequence[tuple[int, str]], start: int, end: int) -> CharRange:
    last_start, last_word = words[end - 1]
    return words[start][0], last_start + len(last_word)


def _cuts(start: int, end: int, ranges: Sequence[CharRange]) -> list[CharRange]:
    points = {start, end}
    for range_start, range_end in ranges:
        for point in (range_start, range_end):
            if start < point < end:
                points.add(point)
    ordered = sorted(points)
    return list(zip(ordered, ordered[1:], strict=False))


def _inside(position: int, ranges: Sequence[CharRange]) -> bool:
    return any(start <= position < end for start, end in ranges)
