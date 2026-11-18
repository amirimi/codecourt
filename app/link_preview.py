"""Link preview cards: what a chat or social app shows when someone pastes a LiCode link.

Crawlers read the first HTML response and never run JavaScript, so the server writes these tags into `index.html`.
`card_for_path` picks a case, journey or site card from the address. A card carries only what its page shows before an
answer. Every card has an image rendered ahead of time from `frontend/og/card.html`, named by a digest of the card's
content, so a changed card gets a new image address and no crawler cache can pair new text with an old picture.

Run `python -m app.link_preview` to print every card as JSON for the render script.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from html import escape
from typing import Literal, assert_never

from app import practice
from app.cases import authored_cases, find_case
from app.cases.model import AuthoredCase
from app.patches import parse_patch
from app.practice import Case, Journey, find_journey, journey_of, journeys


TEMPLATE_VERSION = 3
IMAGE_WIDTH = 2400
IMAGE_HEIGHT = 1260
MAX_IMAGE_BYTES = 300_000
CODE_LINES = 5
SITE_NAME = "LiCode"
SITE_TITLE = "LiCode: don't rubber-stamp AI slop"
SITE_DESCRIPTION = (
    "Agents are eroding your review judgment. Take it back on real changes from prominent open-source projects."
)
SITE_HEADLINE = "Your agent writes fast. Your judgment decides what ships."
SITE_SUBLINE = "Real changes from prominent open-source projects."

CardKind = Literal["site", "journey", "case", "investigation"]

JOURNEY_PATH = re.compile(r"^/journeys/([^/]+)/?$")
CASE_PATH = re.compile(r"^/cases/([^/]+)/?$")
INVESTIGATION_PATH = re.compile(r"^/investigate/([^/]+)/?$")


@dataclass(frozen=True)
class Card:
    kind: CardKind
    key: str
    title: str
    description: str
    headline: str
    subline: str
    code: tuple[str, ...]
    code_label: str
    steps: int
    image_alt: str

    @property
    def image_name(self) -> str:
        content = json.dumps({"template": TEMPLATE_VERSION, **asdict(self)}, sort_keys=True)
        return f"{self.kind.replace('_', '-')}-{self.key}-{hashlib.sha256(content.encode()).hexdigest()[:10]}.png"


def plain(text: str) -> str:
    """Authored copy marks code with backticks, which no card can render."""
    return text.replace("`", "")


def marked(lines: Sequence[tuple[str, str]]) -> tuple[str, ...]:
    """Lines as the image draws them: the diff marker, then the code without the indentation all of them share."""
    bodies = [body.expandtabs(4).rstrip() for _, body in lines]
    indent = min((len(body) - len(body.lstrip()) for body in bodies if body.strip()), default=0)
    return tuple(f"{marker} {body[indent:]}" for (marker, _), body in zip(lines, bodies, strict=True))


def opening_lines(files: Sequence[dict[str, str]]) -> tuple[str, ...]:
    """The first non-blank lines of a change's first hunk, as its page shows them before an answer."""
    hunk = parse_patch([files[0]])[0][0]
    lines = [line for line in hunk if line.line_type in ("+", "-", " ") and line.value.strip()][:CODE_LINES]
    return marked([(line.line_type, line.value) for line in lines])


def site_card() -> Card:
    """The card for every address that is not a case or a journey, with the first journey's first change as its code."""
    featured = journeys()[0].cases[0]
    return Card(
        kind="site",
        key="site",
        title=SITE_TITLE,
        description=SITE_DESCRIPTION,
        headline=SITE_HEADLINE,
        subline=SITE_SUBLINE,
        code=opening_lines(featured.files),
        code_label=featured.files[0]["path"],
        steps=0,
        image_alt="LiCode. Your agent writes fast. Your judgment decides what ships.",
    )


def journey_card(journey: Journey) -> Card:
    return Card(
        kind="journey",
        key=journey.key,
        title=journey.title,
        description=journey.destination,
        headline=journey.title,
        subline=journey.destination,
        code=(),
        code_label=f"{len(journey.cases)} cases · {journey.language}",
        steps=len(journey.cases),
        image_alt=f"LiCode journey: {journey.title}",
    )


def case_card(case: Case) -> Card:
    title = plain(case.title)
    journey = journey_of(case)
    position = journey.position(case.key)
    return Card(
        kind="case",
        key=case.key,
        title=title,
        description=f"Case {position} of {len(journey.cases)} in {journey.title}. Make the call on LiCode.",
        headline=title,
        subline=f"{journey.title} · case {position} of {len(journey.cases)}",
        code=opening_lines(case.files),
        code_label=case.files[0]["path"],
        steps=0,
        image_alt=f"LiCode case: {title}",
    )


def investigation_card(case: AuthoredCase) -> Card:
    lines = marked([(" ", line) for line in case.proposed_source.splitlines()[:CODE_LINES]])
    return Card(
        kind="investigation",
        key=case.key,
        title=case.question,
        description="An authored pending change. Predict, run a check, make the call.",
        headline=case.question,
        subline=f"Investigate · {case.reviewed_path}",
        code=lines,
        code_label=case.reviewed_path,
        steps=0,
        image_alt=f"LiCode investigation: {case.question}",
    )


def matched_card(path: str) -> Card | None:
    if found := JOURNEY_PATH.match(path):
        journey = find_journey(found.group(1))
        if journey is None:
            return None
        return journey_card(journey)
    if found := CASE_PATH.match(path):
        case = practice.find_case(found.group(1))
        if case is None:
            return None
        return case_card(case)
    if found := INVESTIGATION_PATH.match(path):
        case = find_case(found.group(1))
        if case is None:
            return None
        return investigation_card(case)
    return None


def card_for_path(path: str) -> Card:
    """The card for an address. Anything that is not a known case or journey gets the site card."""
    found = matched_card(path)
    if found is not None:
        return found
    return site_card()


def all_cards() -> list[Card]:
    cards = [site_card()]
    for journey in journeys():
        cards.append(journey_card(journey))
        cards.extend(case_card(case) for case in journey.cases)
    cards.extend(investigation_card(case) for case in authored_cases())
    return cards


def page_title(card: Card) -> str:
    """The browser tab's first title. The screen sets the same title once it renders, so the two never disagree."""
    match card.kind:
        case "site":
            return SITE_TITLE
        case "journey" | "case" | "investigation":
            return f"{plain(card.title)} · {SITE_NAME}"
        case _:
            assert_never(card.kind)


def meta(attribute: str, name: str, content: str) -> str:
    return f'<meta {attribute}="{name}" content="{escape(content, quote=True)}" />'


def head_tags(card: Card, path: str, origin: str | None) -> str:
    """Every tag a crawler reads. Image and page addresses must be absolute, so they need the public origin."""
    tags = [
        f"<title>{escape(page_title(card))}</title>",
        meta("name", "description", card.description),
        meta("property", "og:site_name", SITE_NAME),
        meta("property", "og:type", "website"),
        meta("property", "og:title", card.title),
        meta("property", "og:description", card.description),
        meta("name", "twitter:card", "summary_large_image"),
        meta("name", "twitter:title", card.title),
        meta("name", "twitter:description", card.description),
    ]
    if origin is not None:
        image = f"{origin}/og/{card.image_name}"
        tags.extend(
            (
                meta("property", "og:url", f"{origin}{path}"),
                meta("property", "og:image", image),
                meta("property", "og:image:width", str(IMAGE_WIDTH)),
                meta("property", "og:image:height", str(IMAGE_HEIGHT)),
                meta("property", "og:image:alt", card.image_alt),
                meta("name", "twitter:image", image),
            )
        )
    return "\n    ".join(tags)


def main() -> None:
    print(json.dumps([{**asdict(card), "image_name": card.image_name} for card in all_cards()], indent=2))


if __name__ == "__main__":
    main()
