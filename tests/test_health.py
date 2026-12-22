import os
from uuid import uuid4

import httpx
import psycopg

from app.config import CONFIG


BASE_URL = "http://127.0.0.1:8000"
COOKIE = "codecourt_session"


def database_url() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


def test_health_reports_ok_once_the_database_answers():
    response = httpx.get(f"{BASE_URL}/api/health", timeout=10)

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "release": CONFIG.release}
    assert response.headers["x-robots-tag"] == "noindex"
    assert response.headers["cache-control"] == "no-store"


def test_a_health_probe_records_no_browser_session():
    session_id = str(uuid4())

    response = httpx.get(f"{BASE_URL}/api/health", cookies={COOKIE: session_id}, timeout=10)
    response.raise_for_status()

    assert "set-cookie" not in response.headers
    with psycopg.connect(database_url()) as connection:
        recorded = connection.execute("SELECT count(*) FROM sessions WHERE id = %s", (session_id,)).fetchone()
    assert recorded == (0,)
