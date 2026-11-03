"""A topic typed by hand: folding it into its canonical tag, refusing text that is no tag or says nothing about the
code, and suggesting the known tag a typo was most likely meant to be. Nothing here asks GitHub."""

from app.topics import Refused, TagTable
from app.typed_topics import Resolved, edit_distance, known_tags, resolve

TABLE = TagTable(
    names={"kubernetes": "Kubernetes", "go": "Go", "python": "Python", "react": "React", "redux": "Redux", "vue": "Vue", "vite": "Vite"},
    aliases={"golang": "go", "k8s": "kubernetes", "ratelimit": "rate-limiting"},
    languages={},
    stop_words=frozenset({"oss"}),
    stop_prefixes=("hacktoberfest",),
)
KNOWN = known_tags(TABLE, frozenset({"llm-gateway"}))


def test_known_tags_are_featured_names_alias_targets_and_counted_tags():
    assert KNOWN == frozenset(
        {"kubernetes", "go", "python", "react", "redux", "vue", "vite", "rate-limiting", "llm-gateway"}
    )


def test_typed_text_folds_into_its_canonical_tag_and_a_known_tag_needs_no_suggestion():
    assert resolve(TABLE, KNOWN, " Golang ") == Resolved(tag="go", suggestion=None)
    assert resolve(TABLE, KNOWN, "ratelimit") == Resolved(tag="rate-limiting", suggestion=None)
    assert resolve(TABLE, KNOWN, "llm-gateway") == Resolved(tag="llm-gateway", suggestion=None)


def test_an_unknown_tag_within_two_edits_of_a_known_one_suggests_it():
    assert resolve(TABLE, KNOWN, "kubernetez") == Resolved(tag="kubernetez", suggestion="kubernetes")
    assert resolve(TABLE, KNOWN, "kuberntes") == Resolved(tag="kuberntes", suggestion="kubernetes")
    assert resolve(TABLE, KNOWN, "llm-gatewy") == Resolved(tag="llm-gatewy", suggestion="llm-gateway")


def test_the_closest_known_tag_wins_and_a_tie_goes_to_the_first_by_name():
    assert resolve(TABLE, KNOWN, "reacts") == Resolved(tag="reacts", suggestion="react")
    assert resolve(TABLE, KNOWN, "redct") == Resolved(tag="redct", suggestion="react")
    assert resolve(TABLE, KNOWN, "vie") == Resolved(tag="vie", suggestion="vite")


def test_an_unknown_tag_far_from_every_known_one_is_added_as_typed():
    assert resolve(TABLE, KNOWN, "terraform") == Resolved(tag="terraform", suggestion=None)


def test_text_outside_the_tag_format_or_a_stop_word_is_refused():
    assert resolve(TABLE, KNOWN, "Not A Tag") == Refused(reason="format")
    assert resolve(TABLE, KNOWN, "") == Refused(reason="format")
    assert resolve(TABLE, KNOWN, "hacktoberfest2024") == Refused(reason="stop_word")
    assert resolve(TABLE, KNOWN, "OSS") == Refused(reason="stop_word")


def test_edit_distance_counts_insertions_deletions_and_substitutions_up_to_a_limit():
    assert edit_distance("kubernetes", "kubernetez", 2) == 1
    assert edit_distance("react", "redct", 2) == 1
    assert edit_distance("redux", "redct", 2) == 2
    assert edit_distance("go", "python", 2) is None
    assert edit_distance("terraform", "kubernetes", 2) is None
