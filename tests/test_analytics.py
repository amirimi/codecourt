import os

import httpx
import pytest

from app.analytics import tracker_tag
from app.config import CONFIG, ConfigurationError, load_config
from tests.support.browser import BASE_URL


WEBSITE_ID = "3f2b8c1e-4d5a-4b6c-9e7f-0a1b2c3d4e5f"
ORIGIN = "https://codecourt.example.test"
GATEWAY_URL = os.environ.get("CODECOURT_TEST_GATEWAY_URL", "http://gateway:8080")


def test_analytics_stays_off_without_a_website_id():
    assert load_config({}).umami_website_id is None
    assert tracker_tag(None, ORIGIN) == ""


def test_a_website_id_must_be_a_uuid_and_needs_the_public_origin():
    with pytest.raises(ConfigurationError, match="UUID"):
        load_config({"CODECOURT_UMAMI_WEBSITE_ID": "not-an-id", "CODECOURT_PUBLIC_ORIGIN": ORIGIN})
    with pytest.raises(ConfigurationError, match="CODECOURT_PUBLIC_ORIGIN"):
        load_config({"CODECOURT_UMAMI_WEBSITE_ID": WEBSITE_ID})
    config = load_config({"CODECOURT_UMAMI_WEBSITE_ID": WEBSITE_ID.upper(), "CODECOURT_PUBLIC_ORIGIN": ORIGIN})
    assert config.umami_website_id == WEBSITE_ID


def test_the_tracker_loads_from_codecourt_counts_only_codecourt_and_scrubs_first():
    assert tracker_tag(WEBSITE_ID, ORIGIN) == (
        '<script defer src="/insights/s.js" data-website-id="3f2b8c1e-4d5a-4b6c-9e7f-0a1b2c3d4e5f" '
        'data-domains="codecourt.example.test" data-before-send="codeCourtScrub"></script>'
    )


def test_a_served_page_carries_the_tracker_exactly_when_analytics_is_configured():
    page = httpx.get(f"{BASE_URL}/", timeout=10).text
    expected = tracker_tag(CONFIG.umami_website_id, CONFIG.public_origin)
    if expected:
        assert expected in page
        assert page.index(expected) > page.index('type="module"')
    else:
        assert "/insights/" not in page


@pytest.mark.parametrize("path", ["/insights/", "/insights/api/send", "/insights/login", "/insights/s.js/../login"])
def test_the_gateway_exposes_no_other_umami_path(path):
    response = httpx.get(f"{GATEWAY_URL}{path}", timeout=10)
    assert response.status_code == 404


@pytest.mark.parametrize("path", ["/insights/s.js", "/insights/e"])
def test_the_gateway_never_hands_the_tracker_paths_to_the_app(path):
    response = httpx.get(f"{GATEWAY_URL}{path}", timeout=10)
    assert '<div id="root">' not in response.text
