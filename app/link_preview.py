"""Link preview cards: what a chat or social app shows when someone pastes a CodeCourt link.

These apps read the first HTML response and never run JavaScript, so the server writes the tags into `index.html`.
A case and a journey each have a card. Every other page shares the site card's image and words its own title and
description from `app/search_copy.yaml`. A card carries only what its page shows before an answer. Every card has an image rendered ahead of time from `frontend/og/card.html`, named by a digest of the card's
content, so a changed card gets a new image address and no crawler cache can pair new text with an old picture.

Run `python -m app.link_preview` to print every card as JSON for the render script.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date
from html import escape
from typing import Literal, assert_never

from app.addresses import AboutPage, CasePage, HomePage, IndexablePage, JourneyPage, JourneysPage, LanguagePage, SitePage
from app.patches import parse_patch
from app.practice import Case, Journey, find_case, journey_of, journeys
from app.search_copy import SITE_NAME, PageCopy, search_copy


TEMPLATE_VERSION = 5
IMAGE_WIDTH = 2400
IMAGE_HEIGHT = 1260
MAX_IMAGE_BYTES = 300_000
CODE_LINES = 5
SITE_HEADLINE = "AI writes the code. You still answer for it."
SITE_PATH_CASE = "shared-ssl-context"

CardKind = Literal["site", "journey", "case"]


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
    dates: tuple[str, ...]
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


def printed_date(iso: str) -> str:
    """An ISO date as Unwind prints it, such as 20 May 2024."""
    day = date.fromisoformat(iso)
    return f"{day.day} {day:%b %Y}"


def path_dates() -> tuple[str, ...]:
    """When each event of the site card's case happened, with nothing about what the events were."""
    case = find_case(SITE_PATH_CASE)
    assert case is not None, f"The site card dates its path from {SITE_PATH_CASE}."
    return tuple(printed_date(event.date) for event in case.unwind if event.date is not None)


def site_card() -> Card:
    """The card every site page shares, in Home's words, beside the path from a change and its context to a call and
    the dates of what followed."""
    home = search_copy().share("home")
    return Card(
        kind="site",
        key="site",
        title=home.title,
        description=home.description,
        headline=SITE_HEADLINE,
        subline=home.description,
        code=(),
        code_label="",
        steps=0,
        dates=path_dates(),
        image_alt=f"{SITE_NAME}. {SITE_HEADLINE}",
    )


def case_count(journey: Journey) -> str:
    if len(journey.cases) == 1:
        return "1 case"
    return f"{len(journey.cases)} cases"


def journey_card(journey: Journey) -> Card:
    return Card(
        kind="journey",
        key=journey.key,
        title=journey.title,
        description=journey.destination,
        headline=journey.title,
        subline=journey.destination,
        code=(),
        code_label=f"{case_count(journey)} · {journey.language}",
        steps=len(journey.cases),
        dates=(),
        image_alt=f"CodeCourt journey: {journey.title}",
    )


def case_card(case: Case) -> Card:
    title = plain(case.title)
    journey = journey_of(case)
    position = journey.position(case.key)
    return Card(
        kind="case",
        key=case.key,
        title=title,
        description=f"Case {position} of {len(journey.cases)} in {journey.title}. Make the call on CodeCourt.",
        headline=title,
        subline=f"{journey.title} · case {position} of {len(journey.cases)}",
        code=opening_lines(case.files),
        code_label=case.files[0]["path"],
        steps=0,
        dates=(),
        image_alt=f"CodeCourt case: {title}",
    )


@dataclass(frozen=True)
class Preview:
    """What a pasted link shows: the page's own words over a card's image."""

    title: str
    description: str
    card: Card


def worded(copy: PageCopy) -> Preview:
    return Preview(title=copy.title, description=copy.description, card=site_card())


def drawn(card: Card) -> Preview:
    return Preview(title=card.title, description=card.description, card=card)


def preview_of(page: IndexablePage) -> Preview:
    copy = search_copy()
    match page:
        case HomePage():
            return worded(copy.share("home"))
        case JourneysPage():
            return worded(copy.share("journeys"))
        case AboutPage():
            return worded(copy.share("about"))
        case SitePage() | LanguagePage():
            return worded(copy.share(page.key))
        case JourneyPage():
            return drawn(journey_card(page.journey))
        case CasePage():
            return drawn(case_card(page.case))
        case _:
            assert_never(page)


def all_cards() -> list[Card]:
    cards = [site_card()]
    for journey in journeys():
        cards.append(journey_card(journey))
        cards.extend(case_card(case) for case in journey.cases)
    return cards


def meta(attribute: str, name: str, content: str) -> str:
    return f'<meta {attribute}="{name}" content="{escape(content, quote=True)}" />'


def image_address(card: Card, origin: str) -> str:
    return f"{origin}/og/{card.image_name}"


def preview_tags(page: IndexablePage, origin: str | None) -> str:
    """The tags a chat or social app reads. Image and page addresses must be absolute, so they need the public origin."""
    preview = preview_of(page)
    card = preview.card
    tags = [
        meta("property", "og:site_name", SITE_NAME),
        meta("property", "og:type", "website"),
        meta("property", "og:title", preview.title),
        meta("property", "og:description", preview.description),
        meta("name", "twitter:card", "summary_large_image"),
        meta("name", "twitter:title", preview.title),
        meta("name", "twitter:description", preview.description),
    ]
    if origin is not None:
        image = image_address(card, origin)
        tags.extend(
            (
                meta("property", "og:url", f"{origin}{page.path}"),
                meta("property", "og:image", image),
                meta("property", "og:image:width", str(IMAGE_WIDTH)),
                meta("property", "og:image:height", str(IMAGE_HEIGHT)),
                meta("property", "og:image:alt", card.image_alt),
                meta("name", "twitter:image", image),
                meta("name", "twitter:image:alt", card.image_alt),
            )
        )
    return "\n    ".join(tags)


def main() -> None:
    print(json.dumps([{**asdict(card), "image_name": card.image_name} for card in all_cards()], indent=2))


if __name__ == "__main__":
    main()
