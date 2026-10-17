"""The excerpt before the change hands example.com's .netrc login to a URL whose host is evil.com, and after it no longer does."""

import tempfile
from netrc import NetrcParseError, netrc
from pathlib import Path
from urllib.parse import urlparse

URL = "http://example.com:@evil.com/"


def lookup(source: str, netrc_path: str):
    namespace = {
        "urlparse": urlparse,
        "netrc": netrc,
        "NetrcParseError": NetrcParseError,
        "find_netrc_file": lambda: netrc_path,
    }
    exec(compile(source, "utils.py", "exec"), namespace)
    return namespace["get_netrc_auth"]


def run(case: Path) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".netrc", delete=False) as handle:
        handle.write("machine example.com login alice password s3cret\n")
    assert urlparse(URL).hostname == "evil.com"
    before = lookup((case / "utils.before.py").read_text(), handle.name)
    after = lookup((case / "utils.after.py").read_text(), handle.name)
    assert before(URL) == ("alice", "s3cret")
    assert after(URL) is None
    assert after("http://example.com/") == ("alice", "s3cret")
