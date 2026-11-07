"""The two layouts. A flow stacks rows of parts from top to bottom, centred, for a value travelling through code. A
timeline gives each lane a column under its name and each moment a row, for an order of events."""

from __future__ import annotations

from illustrator.domain.plan import Plan
from illustrator.layout.geometry import drawing_height, fit_failures, place
from illustrator.layout.svg import document, guide


def centred(plan: Plan) -> bool:
    match plan.layout:
        case "flow":
            return True
        case "timeline":
            return False


def lane_guides(plan: Plan) -> str:
    boxes = place(plan, centred=False)
    bottom = drawing_height(boxes) - 8
    out = ""
    for slot in plan.rows[0].slots:
        lane = boxes[slot[0]]
        out += guide(lane.center_x, lane.bottom, bottom)
    return out


def draw(plan: Plan) -> str:
    """The plan as SVG. The plan has passed its checks, so every part sits in one slot and every wire joins two."""
    boxes = place(plan, centred(plan))
    guides = ""
    match plan.layout:
        case "flow":
            guides = ""
        case "timeline":
            guides = lane_guides(plan)
    return document(plan, boxes, drawing_height(boxes), guides)


def fits(plan: Plan) -> tuple[str, ...]:
    return fit_failures(plan, centred(plan))
