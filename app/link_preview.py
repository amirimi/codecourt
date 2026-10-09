"""Link preview cards: what a chat or social app shows when someone pastes a LiCode link.

Crawlers read the first HTML response and never run JavaScript, so the server writes these tags into `index.html`.
`card_for_path` picks a case, track or site card from the address. A card carries only what its page shows before an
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

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cases import authored_cases, find_case
from app.cases.model import AuthoredCase
from app.db import Item, SessionLocal
from app.patches import parse_patch
from app.payloads import case_introduction
from app.tracks import Track, TrackCase, find_track, tracks


TEMPLATE_VERSION = 2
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

CardKind = Literal["site", "item", "track", "track_case", "investigation"]

ITEM_PATH = re.compile(r"^/items/([^/]+)/?$")
TRACK_PATH = re.compile(r"^/tracks/([^/]+)/?$")
TRACK_CASE_PATH = re.compile(r"^/tracks/([^/]+)/([^/]+)/?$")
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


def site_card(db: Session) -> Card:
    """The card for every address that is not a case or a track, with the featured change's opening as its code."""
    featured = db.scalar(select(Item).where(Item.featured.is_(True)))
    assert featured is not None, "Seeding guarantees exactly one featured item."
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


def item_card(item: Item) -> Card:
    question = str(case_introduction(item)["heading"])
    return Card(
        kind="item",
        key=item.slug,
        title=question,
        description=f"A real change from {item.repository}. Make the call before you see how it ended.",
        headline=question,
        subline=f"A real change from {item.repository}",
        code=opening_lines(item.files),
        code_label=item.files[0]["path"],
        steps=0,
        image_alt=f"LiCode case: {question}",
    )


def track_card(track: Track) -> Card:
    return Card(
        kind="track",
        key=track.key,
        title=track.title,
        description=track.destination,
        headline=track.title,
        subline=track.destination,
        code=(),
        code_label=f"{len(track.cases)} cases · {track.language}",
        steps=len(track.cases),
        image_alt=f"LiCode track: {track.title}",
    )


def track_case_card(track: Track, case: TrackCase) -> Card:
    question = plain(case.question)
    return Card(
        kind="track_case",
        key=case.key,
        title=question,
        description=f"Case {case.position} of {len(track.cases)} in {track.title}. Make the call on LiCode.",
        headline=question,
        subline=f"{track.title} · case {case.position} of {len(track.cases)}",
        code=opening_lines(case.files),
        code_label=case.files[0]["path"],
        steps=0,
        image_alt=f"LiCode case: {question}",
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


def track_case_for(track_key: str, case_key: str) -> Card | None:
    track = find_track(track_key)
    if track is None:
        return None
    case = track.case(case_key)
    if case is None:
        return None
    return track_case_card(track, case)


def matched_card(db: Session, path: str) -> Card | None:
    if found := ITEM_PATH.match(path):
        item = db.scalar(select(Item).where(Item.slug == found.group(1)))
        if item is None:
            return None
        return item_card(item)
    if found := TRACK_PATH.match(path):
        track = find_track(found.group(1))
        if track is None:
            return None
        return track_card(track)
    if found := TRACK_CASE_PATH.match(path):
        return track_case_for(found.group(1), found.group(2))
    if found := INVESTIGATION_PATH.match(path):
        case = find_case(found.group(1))
        if case is None:
            return None
        return investigation_card(case)
    return None


def card_for_path(db: Session, path: str) -> Card:
    """The card for an address. Anything that is not a known case or track gets the site card."""
    found = matched_card(db, path)
    if found is not None:
        return found
    return site_card(db)


def all_cards(db: Session) -> list[Card]:
    cards = [site_card(db)]
    cards.extend(item_card(item) for item in db.scalars(select(Item).order_by(Item.sort_order)))
    for track in tracks():
        cards.append(track_card(track))
        cards.extend(track_case_card(track, case) for case in track.cases)
    cards.extend(investigation_card(case) for case in authored_cases())
    return cards


def page_title(card: Card) -> str:
    """The browser tab's first title. The screen sets the same title once it renders, so the two never disagree."""
    match card.kind:
        case "site":
            return SITE_TITLE
        case "item" | "track" | "track_case" | "investigation":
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
    with SessionLocal() as db:
        cards = all_cards(db)
    print(json.dumps([{**asdict(card), "image_name": card.image_name} for card in cards], indent=2))


if __name__ == "__main__":
    main()
