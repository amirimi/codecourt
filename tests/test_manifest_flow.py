import os
from uuid import uuid4

import httpx
import psycopg


BASE_URL = "http://127.0.0.1:8000"
COOKIE = "licode_session"
FIRST_ITEM = "grpc-xds-cache-retention"
SECOND_ITEM = "django-message-header-parser"
PROMPT = (
    "These items come from every project in the archive. Paste a go.mod or "
    "requirements.txt and we'll pull from libraries you actually import."
)
PRIVACY = "No account. The manifest itself is not stored."


def database_url() -> str:
    return os.environ["DATABASE_URL"].replace(
        "postgresql+psycopg://",
        "postgresql://",
    )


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
        connection.execute(
            "DELETE FROM sessions WHERE id = ANY(%s)",
            (list(session_ids),),
        )


def test_manifest_prompt_timing_inline_match_settings_and_stack_filter():
    session_id = str(uuid4())
    client = httpx.Client(
        base_url=BASE_URL,
        cookies={COOKIE: session_id},
        timeout=10,
    )

    try:
        first_item = client.get(f"/items/{FIRST_ITEM}")
        first_item.raise_for_status()
        assert 'data-decision="merge"' in first_item.text
        assert PROMPT not in first_item.text

        first_reveal_url = complete_item(client, FIRST_ITEM)
        first_reveal = client.get(first_reveal_url)
        first_reveal.raise_for_status()
        assert PROMPT not in first_reveal.text

        second_item = client.get(f"/items/{SECOND_ITEM}")
        second_item.raise_for_status()
        assert 'data-decision="merge"' in second_item.text
        assert PROMPT not in second_item.text

        second_reveal_url = complete_item(client, SECOND_ITEM)
        second_reveal = client.get(second_reveal_url)
        second_reveal.raise_for_status()
        assert PROMPT in second_reveal.text
        assert second_reveal.text.index(PROMPT) > second_reveal.text.index(
            'class="reveal-next"'
        )
        assert PRIVACY in second_reveal.text
        assert 'rows="7"' in second_reveal.text
        assert "Never ask again" in second_reveal.text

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

        assert PROMPT not in client.get(second_reveal_url).text

        archive = client.get("/archive")
        archive.raise_for_status()
        assert "Your stack (4)" in archive.text
        assert 'href="/archive?stack=1"' in archive.text

        stack_archive = client.get("/archive?stack=1")
        stack_archive.raise_for_status()
        assert "4 items match." in stack_archive.text
        assert stack_archive.text.count('class="row-link"') == 4
        assert stack_archive.text.count("?stack=1") >= 4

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
        assert scoped.json()["next_url"] == (
            "/items/requests-root-uri-auth/why?stack=1"
        )
        scoped_reflection = client.post(
            f"/api/judgments/{scoped.json()['judgment_id']}/reflection?stack=1",
            json={"reason": None, "confidence": None},
        )
        scoped_reflection.raise_for_status()
        scoped_reveal = client.get(scoped_reflection.json()["reveal_url"])
        scoped_reveal.raise_for_status()
        assert (
            'id="next-item" href="/items/requests-chunked-response-thread?stack=1"'
            in scoped_reveal.text
        )

        settings = client.get("/settings")
        settings.raise_for_status()
        for expected in (
            "Current manifest",
            "3 direct dependencies",
            "django",
            "pytest",
            "requests",
            "View parsed manifest",
            "Clear manifest",
            PRIVACY,
        ):
            assert expected in settings.text

        with psycopg.connect(database_url()) as connection:
            stored = connection.execute(
                "SELECT direct_dependencies, matched_packages, "
                "manifest_prompt_dismissed FROM sessions WHERE id = %s",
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
        replaced_settings = client.get("/settings")
        replaced_settings.raise_for_status()
        assert "1 direct dependency" in replaced_settings.text
        assert "<code>google.golang.org/grpc</code>" in replaced_settings.text

        with psycopg.connect(database_url()) as connection:
            replaced_stored = connection.execute(
                "SELECT direct_dependencies, matched_packages "
                "FROM sessions WHERE id = %s",
                (session_id,),
            ).fetchone()
        assert replaced_stored == (
            ["google.golang.org/grpc"],
            ["google.golang.org/grpc"],
        )

        cleared = client.delete("/api/manifest")
        cleared.raise_for_status()
        assert cleared.json() == {"cleared": True}
        assert "No manifest for this browser." in client.get("/settings").text
        assert "Your stack (" not in client.get("/archive").text
        assert PROMPT not in client.get(second_reveal_url).text

        assert client.get("/relevance").status_code == 404
        nav = client.get("/archive").text
        assert '>Relevance</a>' not in nav
        assert 'href="/settings">Settings</a>' in nav
    finally:
        client.close()
        delete_sessions(session_id)


def test_manifest_prompt_can_be_dismissed_for_the_session():
    session_id = str(uuid4())
    client = httpx.Client(
        base_url=BASE_URL,
        cookies={COOKIE: session_id},
        timeout=10,
    )

    try:
        complete_item(client, FIRST_ITEM)
        second_reveal_url = complete_item(client, SECOND_ITEM)
        assert PROMPT in client.get(second_reveal_url).text

        dismissed = client.post("/api/manifest/dismiss")
        dismissed.raise_for_status()
        assert dismissed.json() == {"dismissed": True}
        assert PROMPT not in client.get(second_reveal_url).text
    finally:
        client.close()
        delete_sessions(session_id)
