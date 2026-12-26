from itertools import permutations

import pytest

from illustrator.domain.plan import Part, Row, Text
from illustrator.layout.draw import centred
from illustrator.layout.geometry import WIDTH, Box, place, wire_ends
from illustrator.layout.route import clear, crosses, length, route


ARROW = 10


def grid(plan, columns: tuple[int, ...], layout: str):
    """A plan of plain boxes, so many to each row."""
    names = [[f"b{row}-{slot}" for slot in range(count)] for row, count in enumerate(columns)]
    parts = tuple(Part(id=name, label=Text(words="Box", code=False)) for row in names for name in row)
    shaped = plan.model_copy(update={"layout": layout, "parts": parts, "rows": tuple(Row(slots=tuple((name,) for name in row)) for row in names)})
    return place(shaped, centred(shaped))


def test_a_wire_to_the_next_row_runs_straight(shared_plan):
    boxes = grid(shared_plan, (1, 1), "flow")
    x1, y1, x2, y2 = wire_ends(boxes["b0-0"], boxes["b1-0"])
    assert route(boxes["b0-0"], boxes["b1-0"], ()) == ((x1, y1), (x2, y2))


def test_a_wire_that_skips_a_row_goes_beside_the_box_between(shared_plan):
    boxes = grid(shared_plan, (1, 1, 1), "flow")
    way = route(boxes["b0-0"], boxes["b2-0"], (boxes["b1-0"],))
    assert len(way) == 4
    assert way[1][0] > boxes["b1-0"].right
    assert way[-1][0] > boxes["b2-0"].right


@pytest.mark.parametrize("columns", [(3,), (1, 1, 1), (1, 2, 1), (2, 1, 2), (1, 3, 1), (3, 3, 3), (2, 2, 2, 2), (1, 1, 1, 1, 1)])
@pytest.mark.parametrize("layout", ["flow", "timeline"])
def test_no_wire_between_any_two_boxes_passes_behind_a_third_or_leaves_the_drawing(shared_plan, columns, layout):
    boxes = grid(shared_plan, columns, layout)
    for source, target in permutations(boxes, 2):
        others = tuple(box for name, box in boxes.items() if name not in (source, target))
        way = route(boxes[source], boxes[target], others)
        assert clear(way, others), (source, target, way)
        assert all(0 < x < WIDTH and y > 0 for x, y in way), (source, target, way)
        assert length((way[-2], way[-1])) >= ARROW, (source, target, way)


def test_a_wire_along_an_edge_does_not_cross_and_one_through_a_corner_does():
    box = Box(x=10, y=10, width=20, height=20)
    assert not crosses((10, 0), (10, 40), box)
    assert crosses((0, 15), (15, 0), Box(x=5, y=5, width=20, height=20))
