from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Protocol
from urllib.parse import urlencode


TOPIC_TAXONOMY = (
    "concurrency",
    "resource lifecycle",
    "error handling",
    "API contracts and compatibility",
    "data and transactions",
    "security",
    "performance",
    "testing",
    "observability",
)

FACETS = (
    ("topic", "Topic"),
    ("motif", "Motif"),
    ("language", "Language"),
    ("project", "Project"),
    ("tier", "Tier"),
)

FIELD_BY_FACET = {
    "topic": "topics",
    "motif": "motifs",
    "language": "languages",
    "project": "projects",
    "tier": "tiers",
}


class FilterableItem(Protocol):
    topics: Sequence[str]
    motif: str
    language: str
    repository: str
    difficulty_tier: int


@dataclass(frozen=True)
class ReviewScope:
    topics: tuple[str, ...] = ()
    motifs: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()
    projects: tuple[str, ...] = ()
    tiers: tuple[str, ...] = ()

    @classmethod
    def from_query(cls, query: Any) -> ReviewScope:
        def values(key: str) -> tuple[str, ...]:
            raw = query.getlist(key) if hasattr(query, "getlist") else query.get(key, ())
            if isinstance(raw, str):
                raw = (raw,)
            return tuple(dict.fromkeys(value.strip() for value in raw if value.strip()))

        return cls(
            topics=values("topic"),
            motifs=values("motif"),
            languages=values("language"),
            projects=values("project"),
            tiers=values("tier"),
        )

    @property
    def active(self) -> bool:
        return any(self.selected(key) for key, _ in FACETS)

    @property
    def query_string(self) -> str:
        pairs = [
            (key, value)
            for key, _ in FACETS
            for value in self.selected(key)
        ]
        return urlencode(pairs)

    def url(self, path: str) -> str:
        return f"{path}?{self.query_string}" if self.query_string else path

    def selected(self, facet: str) -> tuple[str, ...]:
        return getattr(self, FIELD_BY_FACET[facet])

    def normalized(self, items: Sequence[FilterableItem]) -> ReviewScope:
        allowed = {
            "topic": TOPIC_TAXONOMY,
            "motif": _distinct(item.motif for item in items),
            "language": _distinct(item.language for item in items),
            "project": _distinct(item.repository for item in items),
            "tier": _distinct(str(item.difficulty_tier) for item in items),
        }
        values = {
            FIELD_BY_FACET[key]: tuple(value for value in self.selected(key) if value in allowed[key])
            for key, _ in FACETS
        }
        return ReviewScope(**values)

    def toggled(self, facet: str, value: str) -> ReviewScope:
        field = FIELD_BY_FACET[facet]
        selected = list(self.selected(facet))
        if value in selected:
            selected.remove(value)
        else:
            selected.append(value)
        return replace(self, **{field: tuple(selected)})

    def matches(self, item: FilterableItem, ignore: str | None = None) -> bool:
        for facet, _ in FACETS:
            if facet == ignore:
                continue
            selected = self.selected(facet)
            if selected and not set(selected).intersection(item_values(item, facet)):
                return False
        return True


def item_values(item: FilterableItem, facet: str) -> tuple[str, ...]:
    if facet == "topic":
        return tuple(item.topics)
    if facet == "motif":
        return (item.motif,)
    if facet == "language":
        return (item.language,)
    if facet == "project":
        return (item.repository,)
    if facet == "tier":
        return (str(item.difficulty_tier),)
    raise ValueError(f"Unknown facet: {facet}")


def matching_items(
    items: Sequence[FilterableItem], scope: ReviewScope
) -> list[FilterableItem]:
    return [item for item in items if scope.matches(item)]


def facet_groups(
    items: Sequence[FilterableItem], scope: ReviewScope, archive_path: str = "/archive"
) -> list[dict[str, object]]:
    values_by_facet = {
        "topic": TOPIC_TAXONOMY,
        "motif": _distinct(item.motif for item in items),
        "language": _distinct(item.language for item in items),
        "project": _distinct(item.repository for item in items),
        "tier": tuple(sorted(_distinct(str(item.difficulty_tier) for item in items), key=int)),
    }
    groups = []
    for key, label in FACETS:
        options = []
        for value in values_by_facet[key]:
            count = sum(
                scope.matches(item, ignore=key) and value in item_values(item, key)
                for item in items
            )
            options.append(
                {
                    "value": value,
                    "label": f"Tier {value}" if key == "tier" else value,
                    "count": count,
                    "selected": value in scope.selected(key),
                    "href": scope.toggled(key, value).url(archive_path),
                }
            )
        groups.append({"key": key, "label": label, "options": options})
    return groups


def selected_filters(scope: ReviewScope) -> list[dict[str, str]]:
    labels = dict(FACETS)
    return [
        {
            "facet": labels[key],
            "value": f"Tier {value}" if key == "tier" else value,
            "href": scope.toggled(key, value).url("/archive"),
        }
        for key, _ in FACETS
        for value in scope.selected(key)
    ]


def _distinct(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(set(values), key=str.casefold))
