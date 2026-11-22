"""Code decides whether `request` and `accept_narrower` exist, from what participants wrote in the remarks the cut
admits, the same way in every family."""

from datetime import timedelta

from curator.domain.contracts import sha256_text
from curator.domain.families import REGISTRY
from curator.domain.offers import Anchor, offer, sentences
from tests.composing import material
from tests.reference_episode import reference

DEMAND = "We should be explicit here and validate that `Authorization` is not in the request headers."
PROPOSAL = "I think for this patch, we should focus on removing the immediate security risk."


def with_remark(found, kind: str, text: str, author: str, admitted: bool, late: bool = False, anchor: Anchor | None = None):
    """The material with one more remark by `author`, admitted by the cut or held back from it, anchored to a line of
    the change when it is a review comment."""
    pull = found.episode.version(found.cut.subject)
    assert pull is not None
    at = found.cut.boundary - timedelta(days=1)
    if late:
        at = found.cut.boundary + timedelta(days=1)
    digest = sha256_text(text)
    version = pull.model_copy(update={"id": f"av_{kind}_{author}_{late}_{digest[:6]}", "kind": kind, "native_id": "1", "author": author, "text_sha256": digest, "created_at": at, "available_by": at})
    episode = found.episode.model_copy(update={"versions": (*found.episode.versions, version)})
    cut = found.cut
    if admitted:
        cut = cut.model_copy(update={"admitted": (*cut.admitted, version.id)})
    anchors = dict(found.anchors)
    if anchor is not None:
        anchors[version.id] = anchor
    return found.model_copy(update={"episode": episode, "cut": cut, "texts": {**found.texts, digest: text}, "anchors": anchors})


EXECUTED = Anchor(path="requests/sessions.py", line=132)


def offered(found):
    return offer(found.family, found.episode, found.cut, found.texts, found.anchors)


def test_no_participant_remark_offers_only_the_required_roles():
    found = offered(material(reference(), 0))
    assert (found.required, found.request, found.proposal) == (("accept", "keep_existing"), None, None)


def test_an_unresolved_demand_on_a_line_a_discriminating_probe_ran_offers_a_request_quoting_it():
    found = offered(with_remark(material(reference(), 0), "review_comment", f"Thanks for this.\n\n{DEMAND}", "nateprewitt", True, anchor=EXECUTED))
    assert found.request is not None and found.request.sentence == DEMAND
    assert found.proposal is None


def test_a_demand_whose_line_changed_before_the_cut_is_resolved_and_offers_no_request():
    outdated = Anchor(path="requests/sessions.py", line=None)
    assert offered(with_remark(material(reference(), 0), "review_comment", DEMAND, "nateprewitt", True, anchor=outdated)).request is None


def test_a_demand_on_a_test_file_or_a_line_no_probe_ran_offers_no_request():
    first = material(reference(), 0)
    assert offered(with_remark(first, "review_comment", DEMAND, "nateprewitt", True, anchor=Anchor(path="tests/test_requests.py", line=1584))).request is None
    assert offered(with_remark(first, "review_comment", DEMAND, "nateprewitt", True, anchor=Anchor(path="requests/sessions.py", line=40))).request is None


def test_a_demand_in_a_review_or_comment_with_no_line_is_history_alone_and_offers_no_request():
    first = material(reference(), 0)
    assert offered(with_remark(first, "issue_comment", DEMAND, "nateprewitt", True)).request is None
    assert offered(with_remark(first, "review", DEMAND, "nateprewitt", True)).request is None


def test_a_proposal_in_the_review_thread_is_found_and_one_in_an_issue_comment_is_not():
    found = offered(with_remark(material(reference(), 0), "review_comment", PROPOSAL, "sethmlarson", True, anchor=EXECUTED))
    assert found.proposal is not None and found.proposal.sentence == PROPOSAL
    elsewhere = offered(with_remark(material(reference(), 0), "issue_comment", "Let's split it into its own change for now.", "sethmlarson", True))
    assert elsewhere.proposal is None


def test_a_remark_the_cut_does_not_admit_creates_no_option():
    found = offered(with_remark(material(reference(), 0), "review_comment", f"{DEMAND} {PROPOSAL}", "nateprewitt", False, late=True, anchor=EXECUTED))
    assert (found.request, found.proposal) == (None, None)


def test_the_author_and_a_bot_create_no_option():
    first = material(reference(), 0)
    author = first.episode.version(first.cut.subject).author
    assert offered(with_remark(first, "review_comment", DEMAND, author, True, anchor=EXECUTED)).request is None
    assert offered(with_remark(first, "review_comment", DEMAND, "codecov[bot]", True, anchor=EXECUTED)).request is None


def test_the_same_evidence_gives_the_same_options_under_the_lineage_and_held_families():
    found = with_remark(material(reference(), 0), "review_comment", f"{DEMAND} {PROPOSAL}", "nateprewitt", True, anchor=EXECUTED)
    lineage = offer(REGISTRY.families["lineage"], found.episode, found.cut, found.texts, found.anchors)
    held = offer(REGISTRY.families["held"], found.episode, found.cut, found.texts, found.anchors)
    assert lineage == held and lineage.request is not None and lineage.proposal is not None


def test_a_remark_s_sentences_leave_out_code_quoted_lines_and_list_marks():
    text = "> You should not do this.\n\n```python\nshould_strip_auth(a, b)\n```\n- Could you add a test for port 443? Thanks."
    assert sentences(text) == ["Could you add a test for port 443?", "Thanks."]
