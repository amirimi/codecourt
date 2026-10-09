"""Before the change a downgrade keeps Authorization. After it the downgrade strips, and so does a same-origin redirect with an explicit default port."""

from pathlib import Path
from urllib.parse import urlparse


class Prepared:
    def __init__(self, url: str) -> None:
        self.url = url
        self.headers = {"Authorization": "Basic secret"}


class Response:
    def __init__(self, url: str) -> None:
        self.request = Prepared(url)


def mixin(source: str):
    namespace = {"urlparse": urlparse, "get_netrc_auth": lambda url: None}
    exec(compile(source, "sessions.py", "exec"), namespace)
    instance = namespace["SessionRedirectMixin"]()
    instance.trust_env = False
    return instance


def kept(source: str, old: str, new: str) -> bool:
    prepared = Prepared(new)
    mixin(source).rebuild_auth(prepared, Response(old))
    return "Authorization" in prepared.headers


def run(case: Path) -> None:
    before = (case / "sessions.before.py").read_text()
    after = (case / "sessions.after.py").read_text()
    assert kept(before, "https://api.example.com/a", "http://api.example.com/b")
    assert not kept(after, "https://api.example.com/a", "http://api.example.com/b")
    assert kept(after, "http://api.example.com/a", "https://api.example.com/b")
    assert not kept(after, "https://api.example.com:443/a", "https://api.example.com/b")
