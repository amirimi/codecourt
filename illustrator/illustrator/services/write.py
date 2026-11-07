"""Writing a drawn case into its folder: the SVG, the `illustration` block before `provenance:`, and one `scene:` line
on the Unwind event an after-call scene names. Every other byte of `case.yaml` stays as it was."""

from __future__ import annotations

import yaml

from illustrator.domain.plan import Cite, Plan, Scene
from illustrator.domain.scenes import hidden, with_details


DRAWING_FILE = "illustration.svg"


class CaseFileError(ValueError):
    pass


def cite_entry(cite: Cite) -> dict[str, str]:
    if cite.view is not None:
        return {"view": cite.view, "text": cite.text}
    if cite.path is None or cite.side is None:
        raise CaseFileError(f"The citation of {cite.text!r} names neither a view nor a path and side.")
    return {"path": cite.path, "side": cite.side, "text": cite.text}


def scene_entry(plan: Plan, scene: Scene) -> dict[str, object]:
    return {
        "key": scene.key,
        "label": scene.label,
        "when": scene.when,
        "hide": list(hidden(plan, scene)),
        "steps": [
            {
                "title": step.title,
                "text": step.text,
                "cite": cite_entry(step.cite),
                "lit": list(with_details(plan, scene, step.lit)),
                "warn": list(with_details(plan, scene, step.warn)),
            }
            for step in scene.steps
        ],
    }


def illustration_block(plan: Plan) -> str:
    block = {"illustration": {"file": DRAWING_FILE, "label": plan.label, "scenes": [scene_entry(plan, scene) for scene in plan.scenes]}}
    return yaml.safe_dump(block, sort_keys=False, allow_unicode=True, width=120)


def line_starting(lines: list[str], prefix: str) -> int:
    for index, line in enumerate(lines):
        if line.startswith(prefix):
            return index
    raise CaseFileError(f"case.yaml has no line starting {prefix!r}.")


def event_lines(lines: list[str]) -> list[int]:
    """The first line of each Unwind event, in order."""
    start = line_starting(lines, "unwind:") + 1
    first = next(index for index in range(start, len(lines)) if lines[index].strip())
    item = lines[first][: len(lines[first]) - len(lines[first].lstrip())] + "- "
    found: list[int] = []
    for index in range(first, len(lines)):
        line = lines[index]
        if line and not line.startswith((" ", "-")):
            break
        if line.startswith(item):
            found.append(index)
    return found


def with_scene_lines(lines: list[str], plan: Plan) -> list[str]:
    events = event_lines(lines)
    marks: dict[int, str] = {}
    for scene in plan.scenes:
        if scene.when == "after_call" and scene.event is not None:
            first = events[scene.event - 1]
            indent = len(lines[first]) - len(lines[first].lstrip()) + 2
            marks[first] = " " * indent + f"scene: {scene.key}"
    out: list[str] = []
    for index, line in enumerate(lines):
        out.append(line)
        if index in marks:
            out.append(marks[index])
    return out


def written_case(original: str, plan: Plan) -> str:
    """The case.yaml text with the drawing declared. A case that already declares one is refused."""
    if "\nillustration:" in f"\n{original}":
        raise CaseFileError("case.yaml already declares an illustration.")
    lines = with_scene_lines(original.splitlines(), plan)
    at = line_starting(lines, "provenance:")
    block = illustration_block(plan).rstrip("\n").splitlines()
    return "\n".join(lines[:at] + block + lines[at:]) + "\n"
