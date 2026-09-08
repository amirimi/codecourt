from dataclasses import dataclass, field

from starlette.datastructures import QueryParams

from app.filtering import ReviewScope, facet_groups, matching_items, stack_filter


@dataclass
class Item:
    topics: list[str]
    motif_name: str
    language: str
    repository: str
    tier: str
    package_names: list[str] = field(default_factory=list)


ITEMS = [
    Item(["concurrency", "observability"], "Ordering is a contract", "Go", "acme/one", "VERBATIM", ["go/one"]),
    Item(["concurrency", "resource lifecycle"], "Follow cleanup", "Go", "acme/two", "EXCERPTED", ["go/two"]),
    Item(["security"], "Trust boundary", "Python", "acme/one", "VERBATIM", ["python-one"]),
]


def test_filters_combine_across_facets_and_or_within_a_facet():
    scope = ReviewScope.from_query(
        QueryParams("topic=concurrency&topic=security&language=Python")
    ).normalized(ITEMS)

    assert matching_items(ITEMS, scope) == [ITEMS[2]]
    assert scope.url("/archive") == (
        "/archive?topic=concurrency&topic=security&language=Python"
    )


def test_unknown_values_are_removed_during_normalization():
    scope = ReviewScope.from_query(
        QueryParams("topic=not-real&tier=UNKNOWN&project=acme%2Fone")
    ).normalized(ITEMS)

    assert scope.topics == ()
    assert scope.tiers == ()
    assert scope.projects == ("acme/one",)


def test_facet_counts_respect_the_other_active_facets():
    scope = ReviewScope(languages=("Go",))
    groups = {group["key"]: group for group in facet_groups(ITEMS, scope)}
    topic_counts = {option["value"]: option["count"] for option in groups["topic"]["options"]}
    project_counts = {option["value"]: option["count"] for option in groups["project"]["options"]}

    assert topic_counts["concurrency"] == 2
    assert topic_counts["security"] == 0
    assert project_counts == {"acme/one": 1, "acme/two": 1}


def test_toggling_a_facet_preserves_the_rest_of_the_shareable_scope():
    scope = ReviewScope(topics=("concurrency",), languages=("Go",))

    assert scope.toggled("tier", "EXCERPTED").url("/items/example") == (
        "/items/example?topic=concurrency&language=Go&tier=EXCERPTED"
    )


def test_stack_filter_combines_with_facets_and_survives_in_the_url():
    scope = ReviewScope.from_query(
        QueryParams("topic=concurrency&stack=1")
    ).normalized(ITEMS, stack_available=True)

    assert matching_items(ITEMS, scope, stack_packages=["go/two"]) == [ITEMS[1]]
    assert scope.url("/archive") == "/archive?topic=concurrency&stack=1"
    assert stack_filter(ITEMS, scope, ["go/two"])["count"] == 1
    groups = {
        group["key"]: group
        for group in facet_groups(ITEMS, scope, stack_packages=["go/two"])
    }
    project_counts = {
        option["value"]: option["count"] for option in groups["project"]["options"]
    }
    assert project_counts == {"acme/one": 0, "acme/two": 1}
    assert scope.toggled("tier", "EXCERPTED").url("/archive") == (
        "/archive?topic=concurrency&tier=EXCERPTED&stack=1"
    )
    assert scope.toggled_stack().url("/archive") == "/archive?topic=concurrency"


def test_stack_filter_is_discarded_until_a_manifest_exists():
    scope = ReviewScope.from_query(QueryParams("stack=1")).normalized(
        ITEMS,
        stack_available=False,
    )

    assert scope.stack is False
    assert matching_items(ITEMS, scope, stack_packages=[]) == ITEMS
