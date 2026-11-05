from __future__ import annotations

from collections.abc import Iterable, Sequence

from unidiff import PatchSet


CitedLineKey = tuple[str, str, int]
EXCERPT_LINES = 12
SPECIMEN_LEAD_LINES = 3


def git_patch(files: Sequence[dict[str, str]]) -> str:
    """Wrap hand-authored hunk bodies in a standard multi-file git patch."""
    patches: list[str] = []
    for changed_file in files:
        path = changed_file["path"]
        body = changed_file["diff"].rstrip("\n")
        patches.append(
            "\n".join(
                (
                    f"diff --git a/{path} b/{path}",
                    "index 0000000..1111111 100644",
                    f"--- a/{path}",
                    f"+++ b/{path}",
                    body,
                )
            )
        )
    return "\n".join(patches) + "\n"


def parse_patch(files: Sequence[dict[str, str]]) -> PatchSet:
    return PatchSet.from_string(git_patch(files))


def patch_summary(files: Sequence[dict[str, str]]) -> dict[str, int | str]:
    parsed = parse_patch(files)
    return {
        "patch": git_patch(files),
        "file_count": len(parsed),
        "additions": sum(changed_file.added for changed_file in parsed),
        "deletions": sum(changed_file.removed for changed_file in parsed),
    }


def cited_line_keys(files: Sequence[dict[str, str]]) -> set[CitedLineKey]:
    keys: set[CitedLineKey] = set()
    for source, changed_file in zip(files, parse_patch(files), strict=True):
        path = source["path"]
        for hunk in changed_file:
            for line in hunk:
                if line.source_line_no is not None:
                    keys.add((path, "old", line.source_line_no))
                if line.target_line_no is not None:
                    keys.add((path, "new", line.target_line_no))
    return keys


def validate_paths(files: Sequence[dict[str, str]]) -> None:
    parsed_paths: Iterable[str] = (
        changed_file.path.removeprefix("b/") for changed_file in parse_patch(files)
    )
    expected = [changed_file["path"] for changed_file in files]
    if list(parsed_paths) != expected:
        raise ValueError("Parsed patch paths do not match the fixture paths.")


def excerpt(files: Sequence[dict[str, str]], max_lines: int = EXCERPT_LINES) -> dict[str, str | int]:
    """The first hunk from just before its first edit, re-headed so the lines form a valid one-file patch."""
    first = files[0]
    hunk = parse_patch([first])[0][0]
    whole = [line for line in hunk if line.line_type in ("+", "-", " ")]
    first_edit = next(index for index, line in enumerate(whole) if line.is_added or line.is_removed)
    start = max(first_edit - SPECIMEN_LEAD_LINES, 0)
    skipped = whole[:start]
    lines = whole[start : start + max_lines]
    source_start = hunk.source_start + sum(1 for line in skipped if not line.is_added)
    target_start = hunk.target_start + sum(1 for line in skipped if not line.is_removed)
    source_count = sum(1 for line in lines if not line.is_added)
    target_count = sum(1 for line in lines if not line.is_removed)
    header = f"@@ -{source_start},{source_count} +{target_start},{target_count} @@"
    if hunk.section_header:
        header = f"{header} {hunk.section_header}"
    body = "\n".join((header, *(str(line).rstrip("\n") for line in lines)))
    return {
        "path": first["path"],
        "patch": git_patch([{"path": first["path"], "diff": body}]),
        "shown_lines": len(lines),
        "additions": sum(1 for line in lines if line.is_added),
        "deletions": sum(1 for line in lines if line.is_removed),
    }
