"""Fallback templates state only typed fields of the claims they bind (section 9, "Repair")."""

from curator.domain.claims import event_text, told_kind
from curator.domain.contracts import Claim, EvidenceRef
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
    accept = response_template(first.episode, first.cut, first_claims, "accept", 200)
    keep_absent = response_template(first.episode, first.cut, first_claims, "keep_existing", 200)
    assert accept is not None and accept[0].template == "After a later change, the same call returned False."
    assert len(accept[0].claims) == 1
    assert keep_absent == accept


def test_the_defer_response_binds_an_absence_its_role_allows_and_has_no_template_without_one():
    first = first_material()
    plain = tuple(claim for claim in claims_of(first) if claim.kind != "absence")
    assert response_template(first.episode, first.cut, plain, "defer", 200) is None
    absence = Claim(id="claim_absence", kind="absence", text="No test calls it with these inputs.", refs=(), observations=(), event=None, query=None, available_by=None)
    with_absence = (*plain, absence)
    drafted = response_template(first.episode, first.cut, with_absence, "defer", 200)
    assert drafted is not None
    assert drafted[0].claims == (len(with_absence),)
    assert drafted[0].template == "No test at the reviewed revision passes the inputs this change was probed with."


def test_a_report_that_is_a_pull_request_s_own_description_is_told_as_opened():
    first = first_material()
    reported = next(event for event in first.episode.events if event.kind == "reported")
    assert told_kind(first.episode, reported) == "reported"
    pull = next(version for version in first.episode.versions if version.kind == "pull")
    own = reported.model_copy(update={"subject": pull.id})
    assert told_kind(first.episode, own) == "opened"
    assert event_text(first.episode, own).startswith("Event opened: pull request")


def test_with_no_absence_the_defer_response_quotes_the_shortest_fitting_sentence_of_the_fix_s_description():
    first = first_material()
    plain = tuple(claim for claim in claims_of(first) if claim.kind != "absence")
    pull = next(version for version in first.episode.versions if version.kind == "pull" and version.native_id == "4851")

    def said(text: str, start: int) -> Claim:
        return Claim(id=f"claim_{start}", kind="attributed_position", text=f"pull request 4851 says: {text}", refs=(EvidenceRef(version_id=pull.id, start=start, end=start + len(text), sha256="0" * 64),), observations=(), event=None, query=None, available_by=None)

    quoted = (*plain, said("This keeps the header for default ports.", 0), said("A longer sentence about the same default ports that still fits.", 50), said("Fixes #4850.", 120), said("Same `x`.", 140))
    drafted = response_template(first.episode, first.cut, quoted, "defer", 200)
    assert drafted is not None
    assert drafted[0].template == 'Waiting would have held the change; {pr:4851} later said: "Same `x`."'
    assert drafted[0].claims == (len(plain) + 4,)
