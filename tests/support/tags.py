"""What an HTML document says to a crawler: its tags, its text, and which text sits in the gated section."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser


VOID = frozenset({"meta", "link", "br", "img", "input", "hr"})
WHITESPACE = re.compile(r"\s+")


@dataclass
class Document(HTMLParser):
    meta: dict[str, str] = field(default_factory=dict)
    canonicals: list[str] = field(default_factory=list)
    titles: list[str] = field(default_factory=list)
    headings: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    gated_links: list[str] = field(default_factory=list)
    link_labels: dict[str, str] = field(default_factory=dict)
    drawings: list[str] = field(default_factory=list)
    json_ld: list[dict] = field(default_factory=list)
    visible_parts: list[str] = field(default_factory=list)
    gated_parts: list[str] = field(default_factory=list)
    stack: list[tuple[str, bool]] = field(default_factory=list)
    script_type: str = ""

    def __post_init__(self) -> None:
        super().__init__(convert_charrefs=True)

    @property
    def gated(self) -> bool:
        return any(gated for _, gated in self.stack)

    @property
    def visible_text(self) -> str:
        return WHITESPACE.sub(" ", "".join(self.visible_parts))

    @property
    def gated_text(self) -> str:
        return WHITESPACE.sub(" ", "".join(self.gated_parts))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "meta" and (name := values.get("property") or values.get("name")):
            self.meta[name] = values.get("content", "")
        if tag == "link" and values.get("rel") == "canonical":
            self.canonicals.append(values["href"])
        if tag == "script":
            self.script_type = values.get("type", "")
        if tag == "h1":
            self.headings.append("")
        if tag not in VOID:
            self.stack.append((tag, values.get("class") == "gated"))
        if tag == "a":
            self.links.append(values["href"])
            if self.gated:
                self.gated_links.append(values["href"])
            if label := values.get("aria-label"):
                self.link_labels[values["href"]] = label
        if tag == "use":
            self.drawings.append(values["href"])

    def handle_endtag(self, tag: str) -> None:
        while self.stack and self.stack.pop()[0] != tag:
            pass

    def handle_data(self, data: str) -> None:
        if not self.stack:
            return
        tag = self.stack[-1][0]
        if tag == "script":
            if self.script_type == "application/ld+json":
                self.json_ld.append(json.loads(data))
            return
        if tag == "title":
            self.titles.append(data)
            return
        if "h1" in [open_tag for open_tag, _ in self.stack]:
            self.headings[-1] += data
        if self.gated:
            self.gated_parts.append(data)
        else:
            self.visible_parts.append(data)


def read(html: str) -> Document:
    document = Document()
    document.feed(html)
    document.close()
    return document


def plain(text: str) -> str:
    return WHITESPACE.sub(" ", text.replace("`", ""))
