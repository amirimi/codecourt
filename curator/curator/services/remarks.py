"""Review comments read back from the page each was stored from: where one sits in its change, the commit it was written
on, and the other versions of the same review."""

from __future__ import annotations

import json

from curator.adapters.github_payloads import ApiReviewComment
from curator.domain.contracts import ArtifactVersion, PullSnapshot
from curator.domain.offers import Anchor
from curator.services.ports import SourceReader, Store


def stored_comment(store: Store, version: ArtifactVersion) -> ApiReviewComment | None:
    """The review comment a version holds, from its stored page."""
    page = json.loads(store.get_object(version.object_sha256))
    items = page
    if isinstance(page, dict):
        items = [page]
    comments = (ApiReviewComment.model_validate(item) for item in items)
    return next((comment for comment in comments if str(comment.id) == version.native_id), None)


def remark_anchors(store: Store, versions: tuple[ArtifactVersion, ...]) -> dict[str, Anchor]:
    """Where each review comment sits in its change."""
    anchors: dict[str, Anchor] = {}
    for version in versions:
        if version.kind != "review_comment":
            continue
        comment = stored_comment(store, version)
        if comment is not None:
            anchors[version.id] = Anchor(path=comment.path, line=comment.line)
    return anchors


def pull_comments(sources: SourceReader, store: Store, pull: PullSnapshot) -> tuple[tuple[ArtifactVersion, ApiReviewComment], ...]:
    """Every review comment of a pull request with its stored version."""
    found = []
    for identifier in pull.review_comments:
        version = sources.version(identifier)
        if version is None:
            continue
        comment = stored_comment(store, version)
        if comment is not None:
            found.append((version, comment))
    return tuple(found)


def same_review(comments: tuple[tuple[ArtifactVersion, ApiReviewComment], ...], reviews: tuple[ArtifactVersion, ...], remark: ApiReviewComment) -> tuple[str, ...]:
    """Every version of the review a comment belongs to: the comment, the others sent with it, and the review's body."""
    review = remark.pull_request_review_id
    held = [version.id for version, comment in comments if comment.id == remark.id or (review is not None and comment.pull_request_review_id == review)]
    held.extend(version.id for version in reviews if review is not None and version.native_id == str(review))
    return tuple(held)
