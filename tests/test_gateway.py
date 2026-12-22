import os

import httpx
import pytest



GATEWAY_URL = os.environ.get("CODECOURT_TEST_GATEWAY_URL", "http://gateway:8080")
LIMIT_BYTES = 256 * 1000


@pytest.fixture
def gateway():
    with httpx.Client(base_url=GATEWAY_URL, timeout=30) as client:
        me = client.get("/api/me").json()
        client.headers["X-CSRF-Token"] = me["csrf_token"]
        yield client


def topics_body(characters: int) -> bytes:
    return b'{"topics": "' + b"a" * characters + b'"}'


@pytest.mark.parametrize("path", ["/", "/journeys", "/api/health", "/runtime/frame.html"])
def test_every_page_and_the_api_cannot_be_framed_by_another_site(gateway, path):
    response = gateway.get(path)
    assert response.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert response.headers["x-frame-options"] == "DENY"


def test_a_body_over_the_limit_is_refused_before_it_reaches_the_app(gateway):
    oversized = topics_body(LIMIT_BYTES + 1)
    assert gateway.put("/api/account/topics", content=oversized, headers={"Content-Type": "application/json"}).status_code == 413
    chunks = (oversized[index : index + 65_536] for index in range(0, len(oversized), 65_536))
    assert gateway.put("/api/account/topics", content=chunks, headers={"Content-Type": "application/json"}).status_code == 413


def test_a_body_under_the_limit_reaches_the_app(gateway):
    response = gateway.put("/api/account/topics", content=topics_body(200_000), headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert "topics" in response.text
