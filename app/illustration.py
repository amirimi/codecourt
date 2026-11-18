"""The check that a curator's drawing holds only drawing markup, and the copy of it the page may show before a call.

A journey case's illustration is inlined into the page, so its SVG may hold only shapes, text, groups and arrow markers,
with geometry, ids, a fixed set of classes and accessibility attributes. No colour, style, link, script or foreign
content survives, and the page colours the classes in both themes. A part classed `after-call`, such as a label naming
a client certificate, exists only in the full drawing, so the copy served before a call cannot hint at the failure.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass


SVG = "http://www.w3.org/2000/svg"
MAX_BYTES = 24_000
AFTER_CALL = "after-call"
ELEMENTS = frozenset(
    {
        "svg", "g", "rect", "line", "path", "polyline", "polygon", "circle", "ellipse",
        "text", "tspan", "title", "desc", "defs", "marker",
    }
)
ATTRIBUTES = frozenset(
    {
        "x", "y", "x1", "y1", "x2", "y2", "dx", "dy", "width", "height", "rx", "ry", "cx", "cy", "r", "d", "points",
        "transform", "viewBox", "preserveAspectRatio", "refX", "refY", "markerWidth", "markerHeight", "markerUnits",
        "orient", "id", "class", "text-anchor", "dominant-baseline", "marker-end", "role",
    }
)
CLASSES = frozenset({"node", "label", "detail", "wire", "wire-head", AFTER_CALL})
MARKER_REFERENCE = re.compile(r"^url\(#([A-Za-z][\w-]*)\)$")
ARIA = re.compile(r"^aria-[a-z]+$")

ElementTree.register_namespace("", SVG)


class DrawingError(ValueError):
    pass


@dataclass(frozen=True)
class Drawing:
    full: str
    before_call: str
    parts: frozenset[str]
    after_call_parts: frozenset[str]


def local(name: str) -> str:
    return name.rpartition("}")[2]


def classes(element: ElementTree.Element) -> list[str]:
    return element.get("class", "").split()


def check_element(element: ElementTree.Element) -> None:
    name = local(element.tag)
    if not element.tag.startswith(f"{{{SVG}}}") or name not in ELEMENTS:
        raise DrawingError(f"holds the element {name}, which a drawing may not use.")
    for attribute in element.attrib:
        if attribute.startswith("{") or (attribute not in ATTRIBUTES and not ARIA.match(attribute)):
            raise DrawingError(f"gives {name} the attribute {local(attribute)}, which a drawing may not use.")
    for token in classes(element):
        if token not in CLASSES:
            allowed = ", ".join(sorted(CLASSES))
            raise DrawingError(f"gives {name} the class {token}. A drawing names only {allowed}, and the page sets the rest.")


def ids_in(root: ElementTree.Element) -> list[str]:
    return [element.get("id", "") for element in root.iter() if element.get("id")]


def check_markers(root: ElementTree.Element) -> None:
    markers = {element.get("id") for element in root.iter(f"{{{SVG}}}marker")}
    for element in root.iter():
        reference = element.get("marker-end")
        if reference is None:
            continue
        found = MARKER_REFERENCE.match(reference)
        if found is None or found.group(1) not in markers:
            raise DrawingError(f"points marker-end at {reference!r}, which is not a marker in this drawing.")


def after_call_parts(root: ElementTree.Element) -> frozenset[str]:
    parts: set[str] = set()
    for element in root.iter():
        if AFTER_CALL in classes(element):
            parts.update(ids_in(element))
    return frozenset(parts)


def without_after_call(root: ElementTree.Element) -> ElementTree.Element:
    for parent in list(root.iter()):
        for child in list(parent):
            if AFTER_CALL in classes(child):
                parent.remove(child)
    return root


def serialized(root: ElementTree.Element) -> str:
    return ElementTree.tostring(root, encoding="unicode")


def parsed(text: str) -> ElementTree.Element:
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as error:
        raise DrawingError(f"is not well-formed SVG: {error}.") from error
    if root.tag != f"{{{SVG}}}svg":
        raise DrawingError("must be an svg element in the SVG namespace.")
    return root


def load_drawing(text: str) -> Drawing:
    """A drawing checked against the allowlist, with every part it names and its copy for before the call."""
    if len(text.encode()) > MAX_BYTES:
        raise DrawingError("runs past 24 KB.")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise DrawingError("holds a DOCTYPE or an entity, which a drawing may not use.")
    root = parsed(text)
    for element in root.iter():
        check_element(element)
    ids = ids_in(root)
    repeated = sorted({part for part in ids if ids.count(part) > 1})
    if repeated:
        raise DrawingError(f"uses the id {repeated[0]} twice.")
    check_markers(root)
    return Drawing(
        full=serialized(root),
        before_call=serialized(without_after_call(parsed(text))),
        parts=frozenset(ids),
        after_call_parts=after_call_parts(root),
    )
