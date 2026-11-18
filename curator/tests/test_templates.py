"""Fallback templates state only typed fields of the claims they bind (section 9, "Repair")."""

from curator.domain.contracts import Claim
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


def test_responses_state_what_the_consequence_observed_and_never_a_merge_date_alone():
    first = first_material()
    first_claims = claims_of(first)
    accept = response_template(first.episode, first.cut, first_claims, "accept")
    keep_absent = response_template(first.episode, first.cut, first_claims, "keep_existing")
    assert accept is not None and accept[0].template == "After a later change, the same call returned False."
    assert len(accept[0].claims) == 1
    assert keep_absent == accept


def test_the_defer_response_binds_an_absence_its_role_allows_and_has_no_template_without_one():
    first = first_material()
    plain = tuple(claim for claim in claims_of(first) if claim.kind != "absence")
    assert response_template(first.episode, first.cut, plain, "defer") is None
    absence = Claim(id="claim_absence", kind="absence", text="No test calls it with these inputs.", refs=(), observations=(), event=None, query=None, available_by=None)
    with_absence = (*plain, absence)
    drafted = response_template(first.episode, first.cut, with_absence, "defer")
    assert drafted is not None
    assert drafted[0].claims == (len(with_absence),)
    assert drafted[0].template == "No test at the reviewed revision passes the inputs this change was probed with."
