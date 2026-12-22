"""The Umami tracker tag, written into every served page when analytics is configured.

The tracker loads from CodeCourt's own address, and the gateway forwards it and its collection path to the Umami
container. `data-domains` keeps it from counting any other host, and `data-before-send` hands every payload to the
page's scrubbing function first, so private identifiers never leave the browser.
"""

from __future__ import annotations

from html import escape
from urllib.parse import urlsplit


TRACKER_PATH = "/insights/s.js"
SCRUB_FUNCTION = "codeCourtScrub"


def tracker_tag(website_id: str | None, origin: str | None) -> str:
    """The script tag, or nothing when analytics is off."""
    if website_id is None or origin is None:
        return ""
    hostname = urlsplit(origin).hostname
    assert hostname is not None, "Configuration accepts only an origin with a hostname."
    attributes = {
        "src": TRACKER_PATH,
        "data-website-id": website_id,
        "data-domains": hostname,
        "data-before-send": SCRUB_FUNCTION,
    }
    rendered = " ".join(f'{name}="{escape(value, quote=True)}"' for name, value in attributes.items())
    return f"<script defer {rendered}></script>"
