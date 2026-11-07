"""Where every box goes. Code sets every coordinate at one fixed type size, so a drawing never shrinks its text and
the model never writes a number."""

from __future__ import annotations

from dataclasses import dataclass

from illustrator.domain.guardians import cut_by
from illustrator.domain.plan import Part, Plan, Text


WIDTH = 360
MARGIN = 8
GAP = 16
ROW_GAP = 32
TOP = 8
MAX_SLOT = 264
PAD = 12
LABEL_CHAR = 7.0
DETAIL_CHAR = 6.4
FIRST_BASELINE = 22
LINE = 16
END_GAP = 4


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    width: float
    height: float

    @property
    def center_x(self) -> float:
        return self.x + self.width / 2

    @property
    def center_y(self) -> float:
        return self.y + self.height / 2

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height


def lines_of(part: Part) -> tuple[Text, ...]:
    return tuple(text for text in (part.label, part.detail, part.after_call_detail) if text is not None)


def box_height(part: Part) -> float:
    return 20 + LINE * len(lines_of(part))


def slot_width(count: int, centred: bool) -> float:
    width = (WIDTH - 2 * MARGIN - (count - 1) * GAP) / count
    if centred:
        return min(MAX_SLOT, width)
    return width


def place(plan: Plan, centred: bool) -> dict[str, Box]:
    """Every box's place, row by row. Parts that share a slot share its box."""
    parts = {part.id: part for part in plan.parts}
    boxes: dict[str, Box] = {}
    y = float(TOP)
    for row in plan.rows:
        count = max(1, len(row.slots))
        width = slot_width(count, centred)
        total = count * width + (count - 1) * GAP
        x = (WIDTH - total) / 2
        heights = [box_height(parts[name]) for slot in row.slots for name in slot if name in parts]
        height = max(heights, default=36.0)
        for slot in row.slots:
            for name in slot:
                boxes[name] = Box(x=x, y=y, width=width, height=height)
            x += width + GAP
        y += height + ROW_GAP
    return boxes


def drawing_height(boxes: dict[str, Box]) -> float:
    return max((box.bottom for box in boxes.values()), default=TOP) + TOP


def wire_ends(source: Box, target: Box) -> tuple[float, float, float, float]:
    """From the side of the source facing the target to just short of the target, so the arrow head shows."""
    if target.y >= source.bottom:
        return source.center_x, source.bottom, target.center_x, target.y - END_GAP
    if target.bottom <= source.y:
        return source.center_x, source.y, target.center_x, target.bottom + END_GAP
    if target.x >= source.right:
        return source.right, source.center_y, target.x - END_GAP, target.center_y
    return source.x, source.center_y, target.right + END_GAP, target.center_y


def room(width: float, char: float) -> int:
    return int((width - 2 * PAD) // char)


def fit_failures(plan: Plan, centred: bool) -> tuple[str, ...]:
    """Every text too wide for its slot at the fixed type size."""
    boxes = place(plan, centred)
    failures: list[str] = []
    for part in plan.parts:
        box = boxes.get(part.id)
        if box is None:
            continue
        for where, text, char in (("label", part.label, LABEL_CHAR), ("detail", part.detail, DETAIL_CHAR), ("after-call detail", part.after_call_detail, DETAIL_CHAR)):
            if text is not None and len(text.words) > room(box.width, char):
                holds = room(box.width, char)
                failures.append(
                    f"fit: the {where} of {part.id}, '{text.words}', needs {len(text.words)} characters, and its slot holds {holds}. "
                    f"Cut it by {cut_by(text.words, holds)} or more"
                )
    return tuple(failures)
