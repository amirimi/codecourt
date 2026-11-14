"""Fallback templates state only typed fields of the claims they bind (section 9, "Repair")."""

from curator.domain.templates import beat_template, response_template
from tests.composing import material
from tests.reference_episode import reference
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


def test_responses_state_the_merge_and_keep_existing_states_the_result_before_the_change_when_the_code_existed():
    first = first_material()
    first_claims = claims_of(first)
    accept = response_template(first.episode, first.cut, first_claims, "accept")
    keep_absent = response_template(first.episode, first.cut, first_claims, "keep_existing")
    assert accept is not None and accept[0].template.startswith("{pr:4718} was merged on {date:") and len(accept[0].claims) == 1
    assert keep_absent == accept
    second = material(reference(), 1)
    keep = response_template(second.episode, second.cut, claims_of(second), "keep_existing")
    assert keep is not None and keep[0].template.startswith("Before the change, `should_strip_auth(") and keep[0].template.endswith("returns `True`.")
