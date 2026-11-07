import re
import struct
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from app.cases import authored_cases
from app.db import Item, SessionLocal
from app.link_preview import (
    IMAGE_HEIGHT,
    IMAGE_WIDTH,
    MAX_IMAGE_BYTES,
    Card,
    all_cards,
    card_for_path,
    head_tags,
    page_title,
    site_card,
)
from app.practice import tracks
from tests.support.browser import BASE_URL


PUBLIC = Path(__file__).parent.parent / "frontend" / "public"
ORIGIN = "https://licode.example.test"


class Tags(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}
        self.links: dict[str, str] = {}
        self.titles: list[str] = []
        self.in_title = False

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.titles.append(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "title":
            self.in_title = True
        if tag == "meta":
            name = values.get("property") or values.get("name")
            if name:
                self.meta[name] = values.get("content", "")
        if tag == "link":
            self.links[values.get("rel", "")] = values.get("href", "")


def parsed(html: str) -> Tags:
    tags = Tags()
    tags.feed(html)
    return tags


def page(path: str) -> Tags:
    response = httpx.get(f"{BASE_URL}{path}", timeout=10)
    assert response.status_code == 200, response.text
    return parsed(response.text)


def items() -> list[Item]:
    with SessionLocal() as db:
        return list(db.scalars(select(Item).order_by(Item.sort_order)))


def card(path: str) -> Card:
    with SessionLocal() as db:
        return card_for_path(db, path)


def site() -> Card:
    with SessionLocal() as db:
        return site_card(db)


FIRST_ITEM = "django-message-header-parser"
TRACK = tracks()[0]
TRACK_CASE = TRACK.cases[0]
INVESTIGATION = authored_cases()[0]


def test_an_item_card_asks_its_question_and_names_its_project():
    found = card(f"/items/{FIRST_ITEM}")
    assert found.kind == "item"
    assert found.title == "Should Django parse header parameters with the standard library?"
    assert found.description == "A real change from django/django. Make the call before you see how it ended."
    assert found.code


def test_a_track_card_carries_its_title_and_destination():
    found = card(f"/tracks/{TRACK.key}")
    assert (found.kind, found.title, found.description) == ("track", TRACK.title, TRACK.destination)


def test_a_case_card_asks_its_question_without_backticks():
    found = card(f"/cases/{TRACK_CASE.key}")
    assert found.kind == "case"
    assert found.title == TRACK_CASE.question.replace("`", "")
    assert found.description == f"Case 1 of {len(TRACK.cases)} in {TRACK.title}. Make the call on LiCode."


def test_an_investigation_card_asks_its_question():
    found = card(f"/investigate/{INVESTIGATION.key}")
    assert (found.kind, found.title) == ("investigation", INVESTIGATION.question)


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/archive",
        "/history",
        "/items/no-such-change",
        f"/items/{FIRST_ITEM}/carry",
        "/tracks/no-such-track",
        f"/tracks/{TRACK.key}/no-such-case",
        f"/tracks/{TRACK.key}/{TRACK_CASE.key}",
        "/cases/no-such-case",
        "/investigate/no-such-case",
        "/nowhere",
    ],
)
def test_every_other_path_gets_the_site_card(path):
    assert card(path) == site()


def test_the_site_card_carries_the_pitch():
    found = site()
    assert found.title == "LiCode: don't rubber-stamp AI slop"
    assert found.description == (
        "Agents are eroding your review judgment. Take it back on real changes from prominent open-source projects."
    )


def card_text(found: Card) -> str:
    return " ".join((found.title, found.description, found.headline, found.subline, found.image_alt, *found.code))


def test_no_item_card_reveals_its_outcome_explanation_or_motif():
    with SessionLocal() as db:
        for item in db.scalars(select(Item)):
            text = card_text(card_for_path(db, f"/items/{item.slug}"))
            for withheld in (item.outcome, item.explanation, item.comparison_note, item.motif.name, item.outcome_url):
                assert withheld not in text, item.slug


def test_no_case_card_reveals_an_echo_its_unwind_or_its_lesson():
    for track in tracks():
        for case in track.cases:
            text = card_text(card(f"/cases/{case.key}"))
            for direction in case.directions:
                assert direction.echo not in text
            for event in case.unwind:
                assert event.title not in text
                assert event.text not in text
            assert case.lesson not in text
            assert case.provenance.note not in text


def test_tags_are_absolute_and_drop_the_query_string():
    tags = parsed(head_tags(card(f"/items/{FIRST_ITEM}"), f"/items/{FIRST_ITEM}", ORIGIN))
    assert tags.meta["og:url"] == f"{ORIGIN}/items/{FIRST_ITEM}"
    assert tags.meta["og:image"].startswith(f"{ORIGIN}/og/item-{FIRST_ITEM}-")
    assert tags.meta["og:image:width"] == str(IMAGE_WIDTH)
    assert tags.meta["og:image:height"] == str(IMAGE_HEIGHT)
    assert tags.meta["twitter:card"] == "summary_large_image"
    assert tags.meta["og:site_name"] == "LiCode"
    assert tags.meta["og:type"] == "website"
    assert tags.meta["description"] == tags.meta["og:description"]


def test_without_a_public_origin_only_the_text_is_written():
    tags = parsed(head_tags(site(), "/", None))
    assert tags.meta["og:title"] == site().title
    assert "og:image" not in tags.meta
    assert "og:url" not in tags.meta
    assert "twitter:image" not in tags.meta


def test_card_text_is_escaped_inside_its_attribute():
    hostile = Card(
        kind="site",
        key="site",
        title='Break "out" <script>alert(1)</script> & more',
        description="d",
        headline="h",
        subline="s",
        code=(),
        code_label="",
        steps=0,
        image_alt="a",
    )
    rendered = head_tags(hostile, "/", ORIGIN)
    assert "<script>" not in rendered
    assert parsed(rendered).meta["og:title"] == hostile.title


def png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n", path.name
    return struct.unpack(">II", header[16:24])


def test_every_card_has_a_rendered_image_of_the_right_size_and_weight():
    with SessionLocal() as db:
        cards = all_cards(db)
    assert len(cards) == 1 + len(items()) + sum(1 + len(track.cases) for track in tracks()) + len(authored_cases())
    for found in cards:
        image = PUBLIC / "og" / found.image_name
        assert image.is_file(), f"{found.image_name} is missing. Run the card render script."
        assert png_size(image) == (IMAGE_WIDTH, IMAGE_HEIGHT)
        assert image.stat().st_size < MAX_IMAGE_BYTES


def test_no_stale_card_images_are_left_behind():
    with SessionLocal() as db:
        expected = {found.image_name for found in all_cards(db)}
    assert {path.name for path in (PUBLIC / "og").glob("*.png")} == expected


def test_an_image_name_changes_when_its_text_changes():
    first = site()
    changed = replace(first, headline="Something else")
    assert changed.image_name != first.image_name
    assert re.fullmatch(r"site-site-[0-9a-f]{10}\.png", first.image_name)


@pytest.mark.parametrize(
    "path",
    ["/", f"/items/{FIRST_ITEM}?topic=security", f"/tracks/{TRACK.key}", f"/cases/{TRACK_CASE.key}"],
)
def test_served_pages_carry_their_card(path):
    tags = page(path)
    expected = card(path.split("?")[0])
    assert tags.meta["og:title"] == expected.title
    assert tags.meta["og:url"] == f"{BASE_URL}{path.split('?')[0]}"
    assert tags.meta["og:image"] == f"{BASE_URL}/og/{expected.image_name}"
    assert tags.links["icon"] == "/favicon.svg"


def test_the_card_image_is_served_as_a_png():
    image = httpx.get(f"{BASE_URL}/og/{site().image_name}", timeout=10)
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"


@pytest.mark.parametrize(
    "path, media",
    [("/favicon.ico", "image/"), ("/favicon.svg", "image/svg+xml"), ("/apple-touch-icon.png", "image/png")],
)
def test_the_icons_are_served_as_images(path, media):
    response = httpx.get(f"{BASE_URL}{path}", timeout=10)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(media)
    assert b"<html" not in response.content[:200].lower()


@pytest.mark.parametrize("path", ["/", f"/items/{FIRST_ITEM}", f"/tracks/{TRACK.key}"])
def test_a_page_answers_a_head_request(path):
    response = httpx.head(f"{BASE_URL}{path}", timeout=10)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/", "LiCode: don't rubber-stamp AI slop"),
        ("/archive", "LiCode: don't rubber-stamp AI slop"),
        (f"/items/{FIRST_ITEM}", "Should Django parse header parameters with the standard library? · LiCode"),
        (f"/tracks/{TRACK.key}", f"{TRACK.title} · LiCode"),
        (f"/cases/{TRACK_CASE.key}", f"{TRACK_CASE.question.replace('`', '')} · LiCode"),
        (f"/investigate/{INVESTIGATION.key}", f"{INVESTIGATION.question} · LiCode"),
    ],
)
def test_a_served_page_has_one_title_naming_it(path, expected):
    tags = page(path)
    assert tags.titles == [expected]


def test_no_page_title_reveals_an_outcome_or_an_answer():
    with SessionLocal() as db:
        for item in db.scalars(select(Item)):
            title = page_title(card_for_path(db, f"/items/{item.slug}"))
            for withheld in (item.outcome, item.explanation, item.motif.name):
                assert withheld not in title
        for track in tracks():
            for case in track.cases:
                title = page_title(card_for_path(db, f"/cases/{case.key}"))
                assert all(direction.echo not in title for direction in case.directions)
                assert all(event.title not in title for event in case.unwind)
        assert "abc123" not in page_title(card_for_path(db, "/checks/abc123"))
