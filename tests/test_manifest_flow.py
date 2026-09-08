import os
from uuid import uuid4

import httpx
import psycopg


BASE_URL = "http://127.0.0.1:8000"
COOKIE = "licode_session"
FIRST_ITEM = "grpc-xds-cache-retention"
SECOND_ITEM = "django-message-header-parser"


def database_url() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


def complete_item(client: httpx.Client, slug: str) -> str:
    judgment = client.post(
        f"/api/items/{slug}/judgments",
        json={
            "decision": "merge",
            "time_to_judgment_ms": 1_000,
            "opened_contexts": [],
            "selected_lines": [],
        },
    )
    judgment.raise_for_status()
    reflection = client.post(
        f"/api/judgments/{judgment.json()['judgment_id']}/reflection",
        json={"reason": None, "confidence": None},
    )
    reflection.raise_for_status()
    return reflection.json()["reveal_url"]


def delete_sessions(*session_ids: str) -> None:
    with psycopg.connect(database_url()) as connection:
        connection.execute("DELETE FROM sessions WHERE id = ANY(%s)", (list(session_ids),))


def test_manifest_prompt_timing_inline_match_settings_and_stack_filter():
    session_id = str(uuid4())
    client = httpx.Client(base_url=BASE_URL, cookies={COOKIE: session_id}, timeout=10)

    try:
        first_item = client.get(f"/api/items/{FIRST_ITEM}").json()
        assert first_item["judgment"] is None
        assert {
            "classification",
            "outcome",
            "motif",
            "difficulty_tier",
            "explanation",
            "commit_url",
            "outcome_url",
        }.isdisjoint(first_item["item"])
        assert all(
            set(card) == {"key", "label"}
            for card in first_item["item"]["context_cards"]
        )

        locked_reveal = client.get(f"/api/items/{FIRST_ITEM}/reveal")
        assert locked_reveal.status_code == 409
        assert locked_reveal.json()["detail"]["item_url"] == f"/items/{FIRST_ITEM}"

        complete_item(client, FIRST_ITEM)
        first_reveal = client.get(f"/api/items/{FIRST_ITEM}/reveal").json()
        assert first_reveal["show_manifest_prompt"] is False

        complete_item(client, SECOND_ITEM)
        second_reveal = client.get(f"/api/items/{SECOND_ITEM}/reveal").json()
        assert second_reveal["show_manifest_prompt"] is True
        assert second_reveal["completed_items"] == 2

        response = client.post(
            "/api/manifest",
            json={"manifest": "Django==5.2\nrequests[socks]>=2.32\npytest==8.4"},
        )
        response.raise_for_status()
        assert response.json() == {
            "dependency_count": 3,
            "matched_package_count": 2,
            "matched_packages": ["django", "requests"],
            "item_count": 4,
            "run_url": "/archive?stack=1",
        }

        assert client.get(f"/api/items/{SECOND_ITEM}/reveal").json()["show_manifest_prompt"] is False

        archive = client.get("/api/archive").json()
        assert archive["stack_filter"] == {"count": 4, "selected": False, "href": "/archive?stack=1"}

        stack_archive = client.get("/api/archive?stack=1").json()
        assert len(stack_archive["items"]) == 4
        assert all(item["url"].endswith("?stack=1") for item in stack_archive["items"])

        scoped = client.post(
            "/api/items/requests-root-uri-auth/judgments?stack=1",
            json={
                "decision": "request_changes",
                "time_to_judgment_ms": 1_000,
                "opened_contexts": [],
                "selected_lines": [],
            },
        )
        scoped.raise_for_status()
        assert scoped.json()["next_url"] == "/items/requests-root-uri-auth/why?stack=1"
        scoped_reflection = client.post(
            f"/api/judgments/{scoped.json()['judgment_id']}/reflection?stack=1",
            json={"reason": None, "confidence": None},
        )
        scoped_reflection.raise_for_status()
        scoped_reveal = client.get(
            "/api/items/requests-root-uri-auth/reveal?stack=1"
        ).json()
        assert scoped_reveal["carry_url"] == "/items/requests-root-uri-auth/carry?stack=1"
        scoped_carry = client.get("/api/items/requests-root-uri-auth/carry?stack=1").json()
        assert scoped_carry["next_url"] == "/items/requests-chunked-response-thread?stack=1"

        settings = client.get("/api/settings").json()["stack"]
        assert settings["configured"] is True
        assert settings["dependencies"] == ["django", "pytest", "requests"]
        assert settings["matched_packages"] == ["django", "requests"]

        with psycopg.connect(database_url()) as connection:
            stored = connection.execute(
                "SELECT direct_dependencies, matched_packages, manifest_prompt_dismissed "
                "FROM sessions WHERE id = %s",
                (session_id,),
            ).fetchone()
        assert stored == (["django", "pytest", "requests"], ["django", "requests"], True)

        replaced = client.post(
            "/api/manifest",
            json={"manifest": "require google.golang.org/grpc v1.75.0"},
        )
        replaced.raise_for_status()
        assert replaced.json() == {
            "dependency_count": 1,
            "matched_package_count": 1,
            "matched_packages": ["google.golang.org/grpc"],
            "item_count": 2,
            "run_url": "/archive?stack=1",
        }
        replaced_settings = client.get("/api/settings").json()["stack"]
        assert replaced_settings["dependencies"] == ["google.golang.org/grpc"]

        cleared = client.delete("/api/manifest")
        cleared.raise_for_status()
        assert cleared.json() == {"cleared": True}
        assert client.get("/api/settings").json()["stack"]["configured"] is False
        assert client.get("/api/archive").json()["stack_filter"] is None
        assert client.get(f"/api/items/{SECOND_ITEM}/reveal").json()["show_manifest_prompt"] is False

        assert client.get("/api/relevance").status_code == 404
    finally:
        client.close()
        delete_sessions(session_id)


def test_manifest_prompt_can_be_dismissed_for_the_session():
    session_id = str(uuid4())
    client = httpx.Client(base_url=BASE_URL, cookies={COOKIE: session_id}, timeout=10)

    try:
        complete_item(client, FIRST_ITEM)
        complete_item(client, SECOND_ITEM)
        assert client.get(f"/api/items/{SECOND_ITEM}/reveal").json()["show_manifest_prompt"] is True

        dismissed = client.post("/api/manifest/dismiss")
        dismissed.raise_for_status()
        assert dismissed.json() == {"dismissed": True}
        assert client.get(f"/api/items/{SECOND_ITEM}/reveal").json()["show_manifest_prompt"] is False
    finally:
        client.close()
        delete_sessions(session_id)
