"""The files crawlers ask for by name. Each lists only indexable pages."""

from __future__ import annotations

from xml.sax.saxutils import escape

from app.addresses import CasePage, IndexablePage, indexable_pages
from app.search_copy import search_copy
from app.search_pages import copy_of


def robots(origin: str | None) -> str:
    lines = ["User-agent: *", "Allow: /"]
    if origin is not None:
        lines.extend(("", f"Sitemap: {origin}/sitemap.xml"))
    return "\n".join(lines) + "\n"


def last_modified(page: IndexablePage) -> str:
    if not isinstance(page, CasePage):
        return ""
    modified = search_copy().cases[page.case.key].modified(page.case)
    return f"<lastmod>{modified.isoformat()}</lastmod>"


def sitemap(origin: str) -> str:
    entries = "\n".join(
        f"  <url><loc>{escape(origin + page.path)}</loc>{last_modified(page)}</url>" for page in indexable_pages().values()
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{entries}\n"
        "</urlset>\n"
    )


def llms(origin: str) -> str:
    about = search_copy().pages["about"].description
    lines = ["# LiCode", "", f"> {about}", "", "## Cases", ""]
    for page in indexable_pages().values():
        if isinstance(page, CasePage):
            copy = copy_of(page)
            lines.append(f"- [{copy.title}]({origin}{page.path}): {copy.description}")
    return "\n".join(lines) + "\n"
