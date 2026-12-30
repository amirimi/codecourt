"""A change its review corrected: the key that names it, its table and cuts, what its skeleton tells, what its claims and
templates say, and the outcome its record holds. The reference episode stands in for one pull request seen twice, with
pull request 4718's head as the commit a reviewer commented on and pull request 4851's head as the merged revision."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from curator.adapters.github_payloads import ApiReviewComment
from curator.adapters.package_data import profile_file
from curator.domain.claims import observation_claims
from curator.domain.consequence import Revised, revision_of
from curator.domain.contracts import Cut, HistoryEvent, Objection, Observation, Probe, sha256_text
from curator.domain.corrections import ReviewKey, parsed_key, review_key
from curator.domain.cut import CUT_RULES, CutFacts, SeenCommit
from curator.domain.families import LINEAGE, REVISED
from curator.domain.offers import offer
from curator.domain.outcome import Abstain
from curator.domain.plan import SKELETONS, Skeleton
from curator.domain.policy import LineagePolicy
from curator.domain.profile import load_profile
from curator.domain.readers import unit_at
from curator.domain.relations import revised_in_review
from curator.domain.table import Row, Table
from curator.domain.templates import beat_template, end_state_template, response_template
from curator.services.assemble import derive_outcomes
from curator.services.briefs import Material, framing_lines, telling_lines, title_line
from curator.services.compose.plan import material_claims
from curator.services.cuts import cut_facts, own_files
from curator.services.observe import PackageFiles
from curator.services.remarks import same_review
from curator.services.table import RepositoryBudget, ReviewedCommits, TableBuilder, review_table
from tests.composing import material
from tests.reference_episode import reference
from tests.sources_support import FakeGit, commit_info
from tests.test_lineage import HistoryGit
from tests.test_table_tiers import BlindSandbox, observed

BASE, SEEN, HEAD = "b" * 40, "5" * 40, "f" * 40
COMMENT = "This drops the header when the default port is written out."
WRITTEN = datetime(2018, 9, 14, 12, 8, tzinfo=UTC)


def review_material() -> Material:
    """The reference pair as one pull request that a reviewer commented on before it merged."""
    found = material(reference(), 0)
    first, second = found.episode.cuts
    pull = found.episode.version(first.subject)
    assert pull is not None and first.code is not None
    digest = sha256_text(COMMENT)
    comment = pull.model_copy(update={"id": "av_comment", "kind": "review_comment", "native_id": "9", "author": "a-reviewer", "text_sha256": digest, "created_at": WRITTEN, "available_by": WRITTEN})
    event = HistoryEvent(id="ev_comment", kind="reviewed", at=WRITTEN, at_basis="api_event", subject=comment.id, number=4718, release=None)
    objection = Objection(version=comment.id, event=event.id, commit=first.code.reviewed, path="requests/sessions.py", line=132, withheld=(comment.id,))
    seen = first.model_copy(update={"family": REVISED.key, "boundary": WRITTEN, "boundary_basis": event.id})
    merged = second.model_copy(update={"family": REVISED.key, "subject": first.subject})
    episode = found.episode.model_copy(update={
        "versions": (*found.episode.versions, comment),
        "events": (*found.episode.events, event),
        "cuts": (seen, merged),
        "objection": objection,
    })
    return found.model_copy(update={"episode": episode, "cut": seen, "family": REVISED, "texts": {**found.texts, digest: COMMENT}})


def laid_out(found: Material) -> Skeleton:
    laid = SKELETONS[REVISED.skeleton](found.episode, found.cut, REVISED, found.excerpts, found.texts)
    assert isinstance(laid, Skeleton), laid
    return laid


def review_of(cells: dict[str, tuple[str, str, str]]) -> Table:
    revisions = (BASE, SEEN, HEAD)
    rows = tuple(Row(key=key, label=key, introduced_by=HEAD, tier="tests", args=(), test=None) for key in cells)
    values = {(key, revision): value for key, found in cells.items() for revision, value in zip(revisions, found, strict=True)}
    return Table(lineage="app.py::f", revisions=revisions, parents={SEEN: BASE, HEAD: SEEN}, paths=dict.fromkeys(revisions, "app.py"), tested=(HEAD,), rows=rows, cells=values)


def facts(prerequisite: Cut | None) -> CutFacts:
    seen = SeenCommit(commit=SEEN, base=BASE, title="As opened", at=WRITTEN, event="ev_comment", withheld=("av_comment",))
    return CutFacts(subject="av_pull", subject_title="As merged", reviewed=HEAD, base="c" * 40, boundary=WRITTEN + timedelta(days=5), boundary_event="ev_merge", prerequisite=prerequisite, seen=seen)


@dataclass
class BreakingSuite:
    """Fails every test at one commit and passes it everywhere else."""

    broken: str
    asked: list[tuple[str, ...]] = field(default_factory=list)

    def observe(self, probes: tuple[Probe, ...], revisions: tuple[str, ...]) -> tuple[Observation, ...]:
        self.asked.append(revisions)
        found = []
        for revision in revisions:
            outcome = "passed"
            if revision == self.broken:
                outcome = "failed"
            found.extend(observed(probe, revision, outcome) for probe in probes)
        return tuple(found)


@dataclass
class MergeGit(FakeGit):
    bases: dict[tuple[str, str], str]

    def merge_base(self, left: str, right: str) -> str | None:
        return self.bases.get((left, right))


def test_a_review_s_table_runs_the_merged_tests_at_the_base_the_seen_commit_and_the_head():
    git = HistoryGit(
        texts=dict.fromkeys(("c1", "c2", "c3"), "def strip(url):\n    return True\n"),
        tests={"c3": ("", "def test_strip():\n    assert strip('https://a')\n")},
        order=("c1", "c2", "c3"),
    )
    profile = load_profile(profile_file("psf-requests")).model_copy(update={"package_roots": ("pkg",), "test_roots": ("tests",)})
    suite = BreakingSuite(broken="c2")
    limits = LineagePolicy(revisions=12, inputs=24, sandbox_seconds=60, chain=4)
    builder = TableBuilder(git=git, profile=profile, sandbox=BlindSandbox(), files=PackageFiles(git=git, roots=("pkg",)), tier=suite, limits=limits, repeats=2, budget=RepositoryBudget(seconds=60))
    table = review_table(builder, "pkg/mod.py", "strip", ReviewedCommits(base="c1", seen="c2", head="c3", head_base="c1"))
    assert table.revisions == ("c1", "c2", "c3")
    assert suite.asked == [table.revisions]
    found = revision_of(table, 12, 345)
    assert found is not None and (found.cut, found.revision) == ("c2", "c3")
    assert [row.label for row in table.rows if row.key in found.rows] == ["tests/test_mod.py::test_strip"]


def test_the_cut_s_facts_place_the_reviewer_on_the_commented_commit_with_its_own_merge_base():
    found = review_material()
    pull = reference().introducing
    objection = found.episode.objection
    assert objection is not None and pull.merge_commit is not None
    merge = commit_info(pull.merge_commit, ("m" * 40, HEAD), "Merge")
    git = MergeGit(known={pull.merge_commit: merge}, heads={}, bases={(HEAD, "m" * 40): "c" * 40, (objection.commit, "m" * 40): BASE})
    placed = cut_facts(found.episode, pull, None, git)
    assert not isinstance(placed, Abstain) and placed.seen is not None
    assert (placed.reviewed, placed.base) == (HEAD, "c" * 40)
    assert (placed.seen.commit, placed.seen.base, placed.seen.at, placed.seen.withheld) == (objection.commit, BASE, WRITTEN, objection.withheld)
    assert own_files(pull, placed) is None
    assert own_files(pull, placed.model_copy(update={"prerequisite": found.cut})) == frozenset(entry.path for entry in pull.files)
    unreadable = cut_facts(found.episode, pull, None, MergeGit(known={pull.merge_commit: merge}, heads={}, bases={(HEAD, "m" * 40): "c" * 40}))
    assert isinstance(unreadable, Abstain) and unreadable.reason == "source_gap"


def test_a_line_belongs_to_the_smallest_function_that_holds_it():
    source = "class Pool:\n    limit = 1\n\n    def get(self):\n        return self.limit\n\n\ndef free():\n    pass\n"
    inner, outer = unit_at("pkg/pool.py", source, 5), unit_at("pkg/pool.py", source, 8)
    assert inner is not None and inner.name == "Pool.get"
    assert outer is not None and outer.name == "free"


def test_a_review_key_names_the_function_the_pull_request_and_the_comment_and_no_other_key_does():
    assert review_key("pkg/mod.py::Client.send@pr12#r345") == ReviewKey(path="pkg/mod.py", member="Client.send", pull=12, remark=345)
    assert review_key("pkg/mod.py::Client.send") is None
    assert review_key(f"pkg/mod.py::Client.send@{'a' * 40}..{'b' * 40}") is None
    assert parsed_key("pkg/mod.py::Client.send") == ("pkg/mod.py", "Client.send", None)


def test_a_revision_is_the_rows_that_break_at_the_commit_the_reviewer_saw_and_pass_as_merged():
    failed = "failed AssertionError: assert None"
    table = review_of({"broke": ("passed", failed, "passed"), "new": (failed, failed, "passed"), "kept": ("passed", "passed", "passed"), "worse": ("passed", "passed", failed)})
    assert revision_of(table, 12, 345) == Revised(cut=SEEN, revision=HEAD, pull=12, remark=345, rows=("broke",), flipped_at_cut=("broke",))


def test_a_review_whose_revision_corrects_no_test_gives_no_change():
    assert revision_of(review_of({"kept": ("passed", "passed", "passed")}), 12, 345) is None


def test_the_reader_s_cut_is_the_commit_the_reviewer_saw_at_the_moment_of_the_comment():
    choice = CUT_RULES[REVISED.cut_rule](facts(None))
    assert (choice.code.reviewed, choice.code.base, choice.code.teaching_base) == (SEEN, BASE, BASE)
    assert (choice.title, choice.boundary, choice.boundary_event, choice.withheld) == ("As opened", WRITTEN, "ev_comment", ("av_comment",))
    assert choice.prerequisite is None


def test_the_second_cut_compares_the_merged_head_with_the_commit_the_reviewer_saw():
    assert REVISED.consequence_rule is not None
    first = review_material().cut
    choice = CUT_RULES[REVISED.consequence_rule](facts(first))
    assert (choice.code.reviewed, choice.code.base, choice.code.teaching_base) == (HEAD, SEEN, SEEN)
    assert (choice.title, choice.prerequisite, choice.withheld) == ("As merged", first.id, ())


def test_a_review_s_withheld_versions_are_the_comment_those_sent_with_it_and_the_review_s_body():
    pull = review_material().episode.versions[0]

    def comment(identifier: int, review: int | None):
        payload = {"id": identifier, "node_id": "n", "user": None, "body": "text", "path": "app.py", "original_commit_id": SEEN, "commit_id": SEEN, "created_at": WRITTEN, "updated_at": WRITTEN, "html_url": "u", "pull_request_review_id": review}
        return pull.model_copy(update={"id": f"av_{identifier}"}), ApiReviewComment.model_validate(payload)

    held = (comment(1, 70), comment(2, 70), comment(3, 71))
    reviews = (pull.model_copy(update={"id": "av_body", "native_id": "70"}), pull.model_copy(update={"id": "av_other", "native_id": "71"}))
    assert same_review(held, reviews, held[0][1]) == ("av_1", "av_2", "av_body")
    alone = comment(4, None)
    assert same_review((*held, alone), reviews, alone[1]) == ("av_4",)


def test_the_skeleton_reveals_the_comment_which_the_model_writes_then_code_tells_the_merge_and_the_release():
    found = review_material()
    laid = laid_out(found)
    told = [(beat.phase, found.episode.event(beat.event or "").kind, beat.by_code) for beat in laid.told()]
    assert told == [("reveal", "reviewed", False), ("after", "merged", True), ("after", "released", True)]
    assert laid.told()[0].quote_source == "av_comment"


def test_every_option_is_offered_without_a_participant_s_demand():
    found = review_material()
    offered = offer(REVISED, found.episode, found.cut, found.texts, found.anchors)
    assert (offered.required, offered.request, offered.proposal) == (("accept", "keep_existing", "request"), None, None)


def test_claims_say_the_reviewer_saw_the_commit_and_never_that_it_merged_so():
    found = review_material()
    texts = [claim.text for claim in observation_claims(found.episode, found.cut)]
    assert any("the commit of pull request 4718 the reviewer saw" in text for text in texts)
    pair = material(reference(), 0)
    assert not any("the reviewer saw" in claim.text for claim in observation_claims(pair.episode, pair.cut))


def test_the_templated_responses_state_the_seen_result_and_the_revised_one():
    found = review_material()
    claims = material_claims(found, laid_out(found))
    accept = response_template(found.episode, found.cut, claims, "accept", 200)
    request = response_template(found.episode, found.cut, claims, "request", 200)
    assert accept is not None and accept[0].template.startswith("Shipping it, `")
    assert accept[1].template.startswith("Once the change was revised, ")
    assert request is not None and request[0].template.startswith("With the change revised, `")
    ending = end_state_template(found.episode, claims)
    assert ending is not None and ending[0].template.startswith("In the merged version, ")
    comment = found.episode.event("ev_comment")
    assert comment is not None
    text = beat_template(found.episode, comment, claims, "text", None)
    assert text is not None and text[0].template.startswith("A reviewer commented on {pr:4718} on {date:")


def test_the_record_says_the_change_was_revised_before_it_merged():
    found = review_material()
    seen, merged = found.episode.cuts
    outcomes = {outcome.cut: outcome.outcome for outcome in derive_outcomes(found.episode, found.episode.cuts)}
    assert outcomes[seen.id] == "revised_before_merge"
    assert outcomes[merged.id] != "revised_before_merge"
    assert revised_in_review(seen, found.episode.cuts) and not revised_in_review(merged, found.episode.cuts)


def test_only_a_revised_change_changes_what_the_writer_is_told():
    assert framing_lines(LINEAGE) == [] == telling_lines(LINEAGE)
    assert framing_lines(REVISED) == ["This decision:", REVISED.framing]
    assert telling_lines(REVISED) == ["The beats and responses:", REVISED.telling]
    assert title_line(review_material()).startswith("The change's title while it was under review: ")
    assert title_line(material(reference(), 0)).startswith("The change's title when it was merged: ")
