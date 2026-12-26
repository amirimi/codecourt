"""The SVG a layout writes. It uses only what CodeCourt's drawing allowlist accepts: shapes, text, groups and one arrow
marker, with geometry, ids and the classes node, label, detail, wire, wire-head and after-call."""

from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr

from illustrator.domain.plan import Part, Plan, Wire
from illustrator.domain.scenes import after_id
from illustrator.layout.geometry import FIRST_BASELINE, LINE, PAD, WIDTH, Box
from illustrator.layout.route import Route


MARKER = (
    '  <defs>\n'
    '    <marker id="arrow" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="6" markerHeight="6" orient="auto">\n'
    '      <path class="wire-head" d="M0,0 L6,3 L0,6 z"/>\n'
    "    </marker>\n"
    "  </defs>\n"
)


def number(value: float) -> str:
    rounded = round(value, 1)
    if rounded == int(rounded):
        return str(int(rounded))
    return str(rounded)


def text_element(words: str, css: str, x: float, y: float, element_id: str | None) -> str:
    named = ""
    if element_id is not None:
        named = f" id={quoteattr(element_id)}"
    return f'    <text{named} class="{css}" x="{number(x)}" y="{number(y)}">{escape(words)}</text>\n'


def node(part: Part, box: Box) -> str:
    x = box.x + PAD
    out = f'  <g id={quoteattr(part.id)} class="node">\n'
    out += f'    <rect x="{number(box.x)}" y="{number(box.y)}" width="{number(box.width)}" height="{number(box.height)}" rx="6"/>\n'
    baseline = box.y + FIRST_BASELINE
    out += text_element(part.label.words, "label", x, baseline, None)
    if part.detail is not None:
        baseline += LINE + 1
        out += text_element(part.detail.words, "detail", x, baseline, None)
    if part.after_call_detail is not None:
        baseline += LINE - 1
        out += text_element(part.after_call_detail.words, "detail after-call", x, baseline, after_id(part.id))
    return out + "  </g>\n"


def wire(item: Wire, route: Route) -> str:
    way = " L".join(f"{number(x)},{number(y)}" for x, y in route)
    return f'  <path id={quoteattr(item.id)} class="wire" d="M{way}" marker-end="url(#arrow)"/>\n'


def guide(x: float, top: float, bottom: float) -> str:
    return f'  <path class="wire" d="M{number(x)},{number(top)} L{number(x)},{number(bottom)}"/>\n'


def document(plan: Plan, boxes: dict[str, Box], ways: dict[str, Route], height: float, guides: str) -> str:
    parts = {part.id: part for part in plan.parts}
    out = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {number(height)}">\n'
    out += f"  <title>{escape(plan.label)}</title>\n"
    out += MARKER
    out += guides
    for row in plan.rows:
        for slot in row.slots:
            for name in slot:
                out += node(parts[name], boxes[name])
    for item in plan.wires:
        out += wire(item, ways[item.id])
    return out + "</svg>\n"
