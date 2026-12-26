"""The way a wire takes. It runs straight to its target unless a box stands between them, and then it goes around that
box, because a wire behind a box looks joined to it."""

from __future__ import annotations

from illustrator.domain.plan import Plan
from illustrator.layout.geometry import END_GAP, GAP, MARGIN, ROW_GAP, WIDTH, Box, wire_ends


Point = tuple[float, float]
Route = tuple[Point, ...]
EDGE = MARGIN / 2
CLEARANCE = 3


def spans(start: float, end: float, low: float, high: float) -> tuple[float, float]:
    """The share of the way from start to end that lies strictly between low and high, as two fractions."""
    if start == end:
        if low < start < high:
            return 0.0, 1.0
        return 1.0, 0.0
    first, last = sorted(((low - start) / (end - start), (high - start) / (end - start)))
    return max(first, 0.0), min(last, 1.0)


def crosses(start: Point, end: Point, box: Box) -> bool:
    across = spans(start[0], end[0], box.x, box.right)
    down = spans(start[1], end[1], box.y, box.bottom)
    return max(across[0], down[0]) < min(across[1], down[1])


def clear(route: Route, boxes: tuple[Box, ...]) -> bool:
    return not any(crosses(start, end, box) for start, end in zip(route, route[1:]) for box in boxes)


def length(route: Route) -> float:
    return sum(abs(end[0] - start[0]) + abs(end[1] - start[1]) for start, end in zip(route, route[1:]))


def beside(source: Box, target: Box, lane: float) -> Route:
    """Out of the source's side, along the lane and into the target's side."""
    leaves, enters = source.x, target.x - END_GAP
    if lane > source.right:
        leaves = source.right
    if lane > target.right:
        enters = target.right + END_GAP
    return (leaves, source.center_y), (lane, source.center_y), (lane, target.center_y), (enters, target.center_y)


def between_rows(source: Box, target: Box, lane: float) -> Route:
    """Out of the source toward the target's row, across to the lane, along it, and across to the target. Two boxes of
    one row are joined below it."""
    turn = ROW_GAP / 2
    if target.y == source.y:
        below = source.bottom + turn
        return (source.center_x, source.bottom), (source.center_x, below), (target.center_x, below), (target.center_x, target.bottom + END_GAP)
    start, end, leave, arrive = source.bottom, target.y - END_GAP, source.bottom + turn, target.y - turn
    if target.y < source.y:
        start, end, leave, arrive = source.y, target.bottom + END_GAP, source.y - turn, target.bottom + turn
    return (source.center_x, start), (source.center_x, leave), (lane, leave), (lane, arrive), (target.center_x, arrive), (target.center_x, end)


def lanes(boxes: tuple[Box, ...], step: float) -> tuple[float, ...]:
    """The upright lines that run this far beside a box and stay inside the drawing, the rightmost first."""
    found = {box.x - step for box in boxes} | {box.right + step for box in boxes}
    return tuple(sorted((lane for lane in found if EDGE <= lane <= WIDTH - EDGE), reverse=True))


def grown(box: Box) -> Box:
    return Box(x=box.x - CLEARANCE, y=box.y - CLEARANCE, width=box.width + 2 * CLEARANCE, height=box.height + 2 * CLEARANCE)


def route(source: Box, target: Box, others: tuple[Box, ...]) -> Route:
    """The straight way when it is clear, else the shortest clear way beside the boxes, else one between the rows, first
    down the gap between two columns and then along the drawing's edge."""
    direct = straight(source, target)
    if clear(direct, others):
        return direct
    ends = (source, target)
    kept_off = tuple(grown(box) for box in others)
    for shape, step in ((beside, 2 * MARGIN), (between_rows, GAP / 2), (between_rows, EDGE)):
        ways = [shape(source, target, lane) for lane in lanes(others + ends, step)]
        open_ways = [way for way in ways if clear(way, kept_off + ends)]
        if open_ways:
            return min(open_ways, key=length)
    return direct


def straight(source: Box, target: Box) -> Route:
    x1, y1, x2, y2 = wire_ends(source, target)
    return (x1, y1), (x2, y2)


def routes(plan: Plan, boxes: dict[str, Box]) -> dict[str, Route]:
    """The way of every wire. A timeline's wires run straight, because its lanes already pass behind the boxes. Parts
    that share a slot share its box, so that box is never in its own way."""
    match plan.layout:
        case "timeline":
            return {wire.id: straight(boxes[wire.source], boxes[wire.target]) for wire in plan.wires}
        case "flow":
            return clear_routes(plan, boxes)


def clear_routes(plan: Plan, boxes: dict[str, Box]) -> dict[str, Route]:
    found: dict[str, Route] = {}
    for wire in plan.wires:
        ends = (boxes[wire.source], boxes[wire.target])
        others = tuple(box for box in dict.fromkeys(boxes.values()) if box not in ends)
        found[wire.id] = route(ends[0], ends[1], others)
    return found
