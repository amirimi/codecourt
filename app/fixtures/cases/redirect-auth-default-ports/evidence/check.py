"""After the follow-up, a written default port and no port keep Authorization on the same scheme, and downgrades still strip."""

from pathlib import Path
from urllib.parse import urlparse


def strip(source: str):
    namespace = {"urlparse": urlparse, "DEFAULT_PORTS": {"http": 80, "https": 443}}
    body = "\n".join(line for line in source.splitlines() if not line.startswith("from "))
    exec(compile(body, "sessions.py", "exec"), namespace)
    return namespace["SessionRedirectMixin"]().should_strip_auth


def run(case: Path) -> None:
    before = strip((case / "sessions.before.py").read_text())
    after = strip((case / "sessions.after.py").read_text())
    assert before("https://example.com:443/a", "https://example.com/b")
    assert not after("https://example.com:443/a", "https://example.com/b")
    assert not after("http://example.com:80/a", "http://example.com/b")
    assert after("http://example.com:443/a", "http://example.com/b")
    assert after("https://example.com:443/a", "http://example.com:80/b")
    assert not after("http://example.com/a", "https://example.com/b")
