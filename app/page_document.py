"""The HTML document for an address: the built page shell with its head tags and, on an indexable page, its text.

A private or missing page names only the site. It asks not to be indexed and declares no address, image or schema.
"""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import assert_never

from fastapi import HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app.addresses import (
    AboutPage,
    Address,
    CasePage,
    HomePage,
    IndexablePage,
    JourneyPage,
    JourneysPage,
    LanguagePage,
    Missing,
    Moved,
    PrivatePage,
    SitePage,
    address_of,
)
from app.analytics import tracker_tag
from app.config import Config
from app.link_preview import meta, preview_tags
from app.monitoring import page_tags
from app.search_copy import SITE_NAME
from app.search_pages import indexable_head, search_page


EMPTY_ROOT = '<div id="root"></div>'
KEEP_ADDRESSES = "<!--email_off-->"
END_KEEP_ADDRESSES = "<!--/email_off-->"
UNINDEXED_HEAD = "\n    ".join(
    (
        f"<title>{escape(SITE_NAME)}</title>",
        meta("name", "robots", "noindex"),
        meta("property", "og:site_name", SITE_NAME),
        meta("property", "og:title", SITE_NAME),
    )
)


class PageDocuments:
    """Documents for one configuration and one built page shell."""

    def __init__(self, index_file: Path, config: Config) -> None:
        self.index_file = index_file
        self.config = config

    def answer(self, path: str, query: str) -> Response:
        address: Address = address_of(path)
        match address:
            case Moved():
                return RedirectResponse(with_query(address.to, query), status_code=301)
            case Missing():
                return HTMLResponse(self.document(UNINDEXED_HEAD, EMPTY_ROOT), status_code=404)
            case PrivatePage():
                return HTMLResponse(self.document(UNINDEXED_HEAD, EMPTY_ROOT))
            case HomePage() | JourneysPage() | AboutPage() | SitePage() | LanguagePage() | JourneyPage() | CasePage():
                return HTMLResponse(self.indexable(address))
            case _:
                assert_never(address)

    def indexable(self, page: IndexablePage) -> str:
        """The page inside the comments that stop Cloudflare rewriting text shaped like an email address, code included."""
        found = search_page(page.path)
        origin = self.config.public_origin
        head = f"{indexable_head(page, origin)}\n    {preview_tags(page, origin)}"
        return self.document(head, f"{EMPTY_ROOT}\n    {KEEP_ADDRESSES}{found.visible}\n    {found.gated}{END_KEEP_ADDRESSES}")

    def document(self, head: str, body: str) -> str:
        shell = self.shell()
        tags = head
        monitoring = page_tags(self.config.monitoring)
        if monitoring:
            tags = f"{tags}\n  {monitoring}"
        tracker = tracker_tag(self.config.umami_website_id, self.config.public_origin)
        page = shell.replace("</head>", f"  {tags}\n  </head>", 1)
        page = page.replace(EMPTY_ROOT, body, 1)
        start, end = page.rsplit("</body>", 1)
        return f"{start}  {tracker}\n  </body>{end}"

    def shell(self) -> str:
        if not self.index_file.is_file():
            raise HTTPException(
                status_code=503,
                detail="Frontend build is missing. Run `npm run build` in frontend/.",
            )
        shell = self.index_file.read_text()
        assert EMPTY_ROOT in shell, "The built page holds an empty root for the server to fill."
        return shell


def with_query(path: str, query: str) -> str:
    if not query:
        return path
    return f"{path}?{query}"
