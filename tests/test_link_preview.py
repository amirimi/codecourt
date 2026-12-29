import re
import struct
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path

import httpx
import pytest

from app.link_preview import (
    IMAGE_HEIGHT,
    IMAGE_WIDTH,
    MAX_IMAGE_BYTES,
    SITE_PATH_CASE,
    all_cards,
    case_card,
    preview_of,
    preview_tags,
    site_card,
)
from app.link_preview import Card
from app.addresses import CasePage, JourneyPage, indexable_pages
from app.practice import find_case, journeys
from tests.support.browser import BASE_URL


ROOT = Path(__file__).parent.parent
PUBLIC = ROOT / "frontend" / "public"
LOGO = ROOT / "docs" / "assets" / "logo"
LOGO_FILES = {f"{part}-{ground}.svg" for part in ("symbol", "wordmark", "combined") for ground in ("light", "dark", "mono")}
ORIGIN = "https://codecourt.example.test"
PNG_WITHOUT_ALPHA = 2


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


def card(path: str) -> Card:
    return preview_of(indexable_pages()[path]).card


def site() -> Card:
    return site_card()


JOURNEY = journeys()[0]
JOURNEY_CASE = JOURNEY.cases[0]
PAGES = list(indexable_pages().values())
CASE_PAGES = [found for found in PAGES if isinstance(found, CasePage)]
SITE_PAGES = [found for found in PAGES if not isinstance(found, CasePage | JourneyPage)]
PUBLISHED_LINK = "utm_source=linkedin&utm_medium=social&utm_campaign=review-launch"


def test_a_journey_card_carries_its_title_and_destination():
    found = card(f"/journeys/{JOURNEY.key}")
    assert (found.kind, found.title, found.description) == ("journey", JOURNEY.title, JOURNEY.destination)


def test_a_journey_card_counts_one_case_in_the_singular():
    labels = {len(journey.cases): card(f"/journeys/{journey.key}").code_label for journey in journeys()}
    assert labels[1].startswith("1 case · ")
    assert labels[4].startswith("4 cases · ")


def test_a_case_card_names_its_title_without_backticks():
    found = card(f"/cases/{JOURNEY_CASE.key}")
    assert found.kind == "case"
    assert found.title == JOURNEY_CASE.title.replace("`", "")
    assert found.description == f"Case 1 of {len(JOURNEY.cases)} in {JOURNEY.title}. Make the call on CodeCourt."


def test_every_site_page_words_its_own_preview_over_the_shared_card():
    previews = [preview_of(found) for found in SITE_PAGES]
    assert {preview.card for preview in previews} == {site()}
    assert len({preview.title for preview in previews}) == len(SITE_PAGES)
    assert len({preview.description for preview in previews}) == len(SITE_PAGES)


def test_homes_preview_asks_the_question_a_visitor_answers():
    home = preview_of(indexable_pages()["/"])
    assert home.title == "CodeCourt · AI writes the code. You still answer for it."
    assert home.description == "Keep your judgment sharp on real open-source changes."


def test_the_site_card_dates_its_path_from_a_real_case_and_shows_no_code():
    found = site()
    case = find_case(SITE_PATH_CASE)
    assert case is not None
    assert found.dates == ("20 May 2024", "24 May 2024", "29 May 2024", "18 Aug 2025")
    assert len(found.dates) == len(case.unwind)
    assert (found.code, found.code_label, found.steps) == ((), "", 0)


def test_the_site_cards_path_names_only_context_its_case_holds():
    case = find_case(SITE_PATH_CASE)
    assert case is not None
    assert {view.kind for view in case.views} == {"code", "library", "prose"}


def test_only_the_site_card_carries_dates():
    assert [found.kind for found in all_cards() if found.dates] == ["site"]


def card_text(found: Card) -> str:
    words = (found.title, found.description, found.headline, found.subline, found.image_alt)
    return " ".join((*words, *found.code, *found.dates))


def test_no_case_card_reveals_an_echo_its_unwind_or_its_lesson():
    for journey in journeys():
        for case in journey.cases:
            text = card_text(card(f"/cases/{case.key}"))
            for direction in case.directions:
                assert direction.echo not in text
            for event in case.unwind:
                assert event.title not in text
                assert event.text not in text
            assert case.lesson not in text
            assert case.provenance.note not in text


def test_the_site_card_reveals_nothing_of_the_case_its_dates_come_from():
    case = find_case(SITE_PATH_CASE)
    assert case is not None
    text = card_text(site())
    for hidden in (case.title, case.lesson, case.repository, *(event.title for event in case.unwind)):
        assert hidden not in text


def test_tags_are_absolute_and_drop_the_query_string():
    tags = parsed(preview_tags(indexable_pages()[f"/cases/{JOURNEY_CASE.key}"], ORIGIN))
    assert tags.meta["og:url"] == f"{ORIGIN}/cases/{JOURNEY_CASE.key}"
    assert tags.meta["og:image"].startswith(f"{ORIGIN}/og/case-{JOURNEY_CASE.key}-")
    assert tags.meta["og:image:width"] == str(IMAGE_WIDTH)
    assert tags.meta["og:image:height"] == str(IMAGE_HEIGHT)
    assert tags.meta["twitter:card"] == "summary_large_image"
    assert tags.meta["og:site_name"] == "CodeCourt"
    assert tags.meta["og:image:alt"] == tags.meta["twitter:image:alt"] == card(f"/cases/{JOURNEY_CASE.key}").image_alt
    assert tags.meta["og:type"] == "website"


def test_without_a_public_origin_only_the_text_is_written():
    tags = parsed(preview_tags(indexable_pages()["/"], None))
    assert tags.meta["og:title"] == site().title
    assert "og:image" not in tags.meta
    assert "og:url" not in tags.meta
    assert "twitter:image" not in tags.meta


def test_preview_text_is_escaped_inside_its_attribute():
    first = CASE_PAGES[0]
    hostile = 'Break "out" <script>alert(1)</script> & more'
    page = CasePage(replace(first.journey, cases=(replace(first.case, title=hostile),)), replace(first.case, title=hostile))
    rendered = preview_tags(page, ORIGIN)
    assert "<script>" not in rendered
    assert parsed(rendered).meta["og:title"] == hostile


def png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n", path.name
    return struct.unpack(">II", header[16:24])


def test_every_card_has_a_rendered_image_of_the_right_size_and_weight():
    cards = all_cards()
    assert len(cards) == 1 + sum(1 + len(journey.cases) for journey in journeys())
    for found in cards:
        image = PUBLIC / "og" / found.image_name
        assert image.is_file(), f"{found.image_name} is missing. Run the card render script."
        assert png_size(image) == (IMAGE_WIDTH, IMAGE_HEIGHT)
        assert image.stat().st_size < MAX_IMAGE_BYTES


def test_no_stale_card_images_are_left_behind():
    expected = {found.image_name for found in all_cards()}
    assert {path.name for path in (PUBLIC / "og").glob("*.png")} == expected


def test_the_repository_preview_has_the_size_and_weight_github_accepts():
    image = ROOT / "docs" / "assets" / "repository-preview.png"
    assert png_size(image) == (1280, 640)
    assert image.stat().st_size < 1_000_000


def test_the_icons_have_their_sizes_and_the_apple_icon_fills_its_square():
    assert png_size(PUBLIC / "apple-touch-icon.png") == (180, 180)
    assert (PUBLIC / "favicon.ico").read_bytes()[6:8] == bytes((32, 32))
    colour_type = (PUBLIC / "apple-touch-icon.png").read_bytes()[25]
    assert colour_type == PNG_WITHOUT_ALPHA


def test_every_logo_file_is_outlined_and_none_needs_a_font():
    assert {path.name for path in LOGO.glob("*.svg")} == LOGO_FILES
    for path in (*LOGO.glob("*.svg"), PUBLIC / "favicon.svg", PUBLIC / "logo.svg"):
        source = path.read_text()
        assert "<text" not in source, path.name
        assert "font" not in source, path.name
    assert png_size(LOGO / "symbol-512.png") == (512, 512)


def test_the_header_draws_the_combined_logo():
    outlines = re.compile(r' d="([^"]+)"')
    assert outlines.findall((PUBLIC / "logo.svg").read_text()) == outlines.findall((LOGO / "combined-light.svg").read_text())


def test_an_image_name_changes_when_its_text_changes():
    first = site()
    changed = replace(first, headline="Something else")
    assert changed.image_name != first.image_name
    assert re.fullmatch(r"site-site-[0-9a-f]{10}\.png", first.image_name)


@pytest.mark.parametrize("found", PAGES, ids=lambda found: found.path)
def test_a_served_page_carries_its_preview_with_and_without_campaign_tags(found):
    expected = preview_of(found)
    for suffix in ("", f"?{PUBLISHED_LINK}"):
        tags = page(f"{found.path}{suffix}")
        assert tags.meta["og:title"] == tags.meta["twitter:title"] == expected.title
        assert tags.meta["og:description"] == tags.meta["twitter:description"] == expected.description
        assert tags.meta["og:site_name"] == "CodeCourt"
        assert tags.links["canonical"] == tags.meta["og:url"] == f"{BASE_URL}{found.path}"
        assert tags.meta["og:image"] == tags.meta["twitter:image"] == f"{BASE_URL}/og/{expected.card.image_name}"
        assert tags.meta["og:image:alt"] == expected.card.image_alt
        assert tags.links["icon"] == "/favicon.svg"


@pytest.mark.parametrize("found", CASE_PAGES, ids=lambda found: found.path)
def test_every_cases_image_is_served_at_its_size(found):
    image = httpx.get(f"{BASE_URL}/og/{case_card(found.case).image_name}", timeout=10)
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert struct.unpack(">II", image.content[16:24]) == (IMAGE_WIDTH, IMAGE_HEIGHT)


@pytest.mark.parametrize("path", ["/history", "/nowhere", "/cases/no-such-case"])
def test_a_page_not_for_search_is_served_with_only_the_sites_name(path):
    tags = parsed(httpx.get(f"{BASE_URL}{path}", timeout=10).text)
    assert tags.meta["og:title"] == "CodeCourt"
    assert {"og:url", "og:image", "og:description", "twitter:image"}.isdisjoint(tags.meta)


def test_the_card_image_is_served_as_a_png():
    image = httpx.get(f"{BASE_URL}/og/{site().image_name}", timeout=10)
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"


@pytest.mark.parametrize(
    "path, media",
    [
        ("/favicon.ico", "image/"),
        ("/favicon.svg", "image/svg+xml"),
        ("/logo.svg", "image/svg+xml"),
        ("/apple-touch-icon.png", "image/png"),
    ],
)
def test_the_icons_are_served_as_images(path, media):
    response = httpx.get(f"{BASE_URL}{path}", timeout=10)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(media)
    assert b"<html" not in response.content[:200].lower()


@pytest.mark.parametrize("path", ["/", f"/cases/{JOURNEY_CASE.key}", f"/journeys/{JOURNEY.key}"])
def test_a_page_answers_a_head_request(path):
    response = httpx.head(f"{BASE_URL}{path}", timeout=10)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
