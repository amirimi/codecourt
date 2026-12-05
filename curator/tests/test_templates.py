"""Fallback templates state only typed fields of the claims they bind (section 9, "Repair")."""

from curator.domain.claims import event_text, told_kind
from curator.domain.contracts import Evidence
from curator.domain.gates.prose import bound_texts
from curator.domain.prose_check import backticked
from curator.domain.templates import beat_template, response_template
from tests.test_compose import claims_of, first_material, number


def test_a_report_beat_text_binds_its_event_and_the_claim_its_quote_opens_with():
    found = first_material()
    claims = claims_of(found)
    reported = next(event for event in found.episode.events if event.kind == "reported")
    quoted = number(claims, "attributed_position", "The authorization header is stripped")
    drafted = beat_template(found.episode, reported, claims, "text", quoted)
    assert drafted is not None
    assert drafted[0].template.startswith("{issue:4850} was opened on {date:")
    assert drafted[0].claims == (number(claims, "recorded_fact", "reported: issue 4850"), quoted)


def test_every_templated_response_states_what_its_option_s_code_returned():
    first = first_material()
    claims = claims_of(first)
    accept = response_template(first.episode, first.cut, claims, "accept", 200)
    keep = response_template(first.episode, first.cut, claims, "keep_existing", 200)
    request = response_template(first.episode, first.cut, claims, "request", 200)
    assert accept is not None and accept[0].template.startswith("Shipping it, `")
    assert "; after {pr:4851}, the same call returned False." in accept[0].template
    assert len(accept[0].claims) == 2
    assert keep is not None and keep[0].template.startswith("Keeping the old code leaves {issue:4716} standing, which said: \"")
    assert request is None or request[0].template.startswith("Until the request was met, `")
    assert response_template(first.episode, first.cut, claims, "accept_narrower", 200) is None


def test_the_narrower_template_states_what_the_partial_version_returned():
    first = first_material()
    head = first.cut.code.reviewed
    copied = tuple(observation.model_copy(update={"revision": "partial:1", "id": f"{observation.id}-partial"}) for observation in first.episode.observations if observation.revision == head)
    episode = first.episode.model_copy(update={"observations": (*first.episode.observations, *copied), "narrower": "partial:1"})
    claims = claims_of(first.model_copy(update={"episode": episode}))
    drafted = response_template(episode, first.cut, claims, "accept_narrower", 200)
    assert drafted is not None and drafted[0].template.startswith("In the narrower version, `")
    assert "the narrower version" in claims[drafted[0].claims[0] - 1].text


def test_a_report_that_is_a_pull_request_s_own_description_is_told_as_opened():
    first = first_material()
    reported = next(event for event in first.episode.events if event.kind == "reported")
    assert told_kind(first.episode, reported) == "reported"
    pull = next(version for version in first.episode.versions if version.kind == "pull")
    own = reported.model_copy(update={"subject": pull.id})
    assert told_kind(first.episode, own) == "opened"
    assert event_text(first.episode, own).startswith("Event opened: pull request")


def test_every_span_a_templated_response_puts_in_backticks_stands_in_what_its_claims_bind():
    first = first_material()
    claims = claims_of(first)
    evidence = Evidence(episode=first.episode, excerpts=first.excerpts.excerpts, excerpt_observations=(), claims=claims, texts=first.texts)
    for role in ("accept", "keep_existing", "request"):
        drafted = response_template(first.episode, first.cut, claims, role, 200)
        if drafted is None:
            continue
        for sentence in drafted:
            pool = bound_texts(evidence, tuple(claims[number - 1].id for number in sentence.claims), ())
            spans = backticked(sentence.template)
            assert all(any(span in text for text in pool) for span in spans), (role, spans)
