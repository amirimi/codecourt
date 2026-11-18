"""How a reference resolves to text, the one place gates and the `licode_case` adapter read stored words from.

A blob's text is `Evidence.texts[object_sha256]`, the upstream bytes decoded, and an `EvidenceRef` into it selects
1-based inclusive lines, each with its line ending. Any other version's text is `Evidence.texts[text_sha256]`, its
normalised text, and a reference selects characters `[start, end)`. A blob version's `native_id` is
`<upstream path>@<commit>`. An excerpt side's text is `Evidence.texts[side.sha256]` when present, else the kept lines of
its blob. A quote is shown with its whitespace collapsed and a leading list marker removed, and the source file saved
beside it holds the paragraphs its span touches.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable

from curator.domain.contracts import (
    ArtifactVersion,
    Episode,
    Evidence,
    EvidenceRef,
    Excerpt,
    ExcerptSide,
    SlotLimit,
)
from curator.domain.elision import rendered
from curator.domain.prose_check import quote_sentences

MAX_SAVED_SOURCE = 1500
LIST_MARKER = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
RST_CODE = re.compile(r"``([^`]+)``")
WHITESPACE = re.compile(r"\s+")


def sha256_of(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def blob_native_id(path: str, revision: str) -> str:
    return f"{path}@{revision}"


def blob_path(version: ArtifactVersion) -> str:
    return version.native_id.rsplit("@", 1)[0]


def blob_revision(version: ArtifactVersion) -> str:
    return version.native_id.rsplit("@", 1)[-1]


def blob_version(episode: Episode, path: str, revision: str) -> ArtifactVersion | None:
    native_id = blob_native_id(path, revision)
    return next((version for version in episode.versions if version.kind == "blob" and version.native_id == native_id), None)


def text_key(version: ArtifactVersion) -> str | None:
    if version.kind == "blob":
        return version.object_sha256
    return version.text_sha256


def version_text(evidence: Evidence, version: ArtifactVersion) -> str | None:
    key = text_key(version)
    if key is None:
        return None
    return evidence.texts.get(key)


def version_intact(evidence: Evidence, version: ArtifactVersion) -> bool:
    """The stored text exists and still hashes to the key it is stored under."""
    key = text_key(version)
    text = version_text(evidence, version)
    return key is not None and text is not None and sha256_of(text) == key


def lines_of(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def by_lines(version: ArtifactVersion) -> bool:
    """A reference into code selects whole lines. A reference into quotable text, release notes included, selects
    characters."""
    return version.kind == "blob" and version.use == "excerpt"


def select(version: ArtifactVersion, text: str, start: int, end: int) -> str | None:
    if by_lines(version):
        lines = lines_of(text)
        if 1 <= start <= end <= len(lines):
            return "".join(lines[start - 1:end])
        return None
    if 0 <= start <= end <= len(text):
        return text[start:end]
    return None


def span_text(evidence: Evidence, ref: EvidenceRef) -> str | None:
    version = evidence.episode.version(ref.version_id)
    if version is None:
        return None
    text = version_text(evidence, version)
    if text is None:
        return None
    return select(version, text, ref.start, ref.end)


def ref_resolves(evidence: Evidence, ref: EvidenceRef) -> bool:
    version = evidence.episode.version(ref.version_id)
    span = span_text(evidence, ref)
    return version is not None and span is not None and version_intact(evidence, version) and sha256_of(span) == ref.sha256


def kept_text(blob: str, kept: tuple[tuple[int, int], ...], markers: tuple[tuple[int, int], ...]) -> str:
    return rendered(lines_of(blob), kept, markers)


def side_blob(evidence: Evidence, side: ExcerptSide) -> str | None:
    version = evidence.episode.version(side.blob_version)
    if version is None:
        return None
    return version_text(evidence, version)


def excerpt_text(evidence: Evidence, side: ExcerptSide) -> str | None:
    stored = evidence.texts.get(side.sha256)
    if stored is not None:
        return stored
    blob = side_blob(evidence, side)
    if blob is None:
        return None
    return kept_text(blob, side.kept, side.markers)


def excerpt_sides(excerpt: Excerpt) -> tuple[ExcerptSide, ...]:
    if excerpt.before is None:
        return (excerpt.after,)
    return (excerpt.before, excerpt.after)


def quote_text(span: str) -> str:
    """A quote as a reader sees it: one line, without the list marker a release note puts before it."""
    return LIST_MARKER.sub("", WHITESPACE.sub(" ", span).strip())


def quote_fits(span: str, limit: SlotLimit) -> bool:
    """Whether a quote, as a reader sees it, stays within the adapter's quote limit by LiCode's own sentence count."""
    text = quote_text(span)
    return len(text) <= limit.characters and quote_sentences(text) <= limit.sentences


def plain(text: str) -> str:
    """Text as LiCode's quote check compares it: links reduced to their words, code in single backticks, and each run
    of whitespace as one space."""
    return WHITESPACE.sub(" ", RST_CODE.sub(r"`\1`", MARKDOWN_LINK.sub(r"\1", text))).strip()


def paragraph_spans(text: str) -> tuple[tuple[int, int], ...]:
    """Character ranges of the runs of non-blank lines."""
    spans: list[tuple[int, int]] = []
    offset = 0
    start: int | None = None
    for line in lines_of(text):
        if line.strip():
            if start is None:
                start = offset
        elif start is not None:
            spans.append((start, offset))
            start = None
        offset += len(line)
    if start is not None:
        spans.append((start, offset))
    return tuple(spans)


def leading_paragraphs(text: str, limit: int) -> tuple[int, int] | None:
    """The character range of a text's opening paragraphs that together fit the limit, or None when the first alone
    does not."""
    spans = paragraph_spans(text)
    if not spans or spans[0][1] - spans[0][0] > limit:
        return None
    start, end = spans[0]
    for _, span_end in spans[1:]:
        if span_end - start > limit:
            break
        end = span_end
    return start, end


def character_range(version: ArtifactVersion, text: str, ref: EvidenceRef) -> tuple[int, int]:
    if not by_lines(version):
        return (ref.start, ref.end)
    lines = lines_of(text)
    start = sum(len(line) for line in lines[:ref.start - 1])
    end = sum(len(line) for line in lines[:ref.end])
    return (start, end)


def saved_source(evidence: Evidence, version: ArtifactVersion, refs: Iterable[EvidenceRef]) -> str | None:
    """The paragraphs of a version that hold the given quotes, in their order, as the saved source beside a case."""
    text = version_text(evidence, version)
    if text is None:
        return None
    ranges = [character_range(version, text, ref) for ref in refs]
    chosen = [
        (start, end)
        for start, end in paragraph_spans(text)
        if any(start < quote_end and quote_start < end for quote_start, quote_end in ranges)
    ]
    return "\n".join(text[start:end].rstrip("\n") + "\n" for start, end in chosen)
