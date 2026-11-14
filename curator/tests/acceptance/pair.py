"""A hand-built, valid pair of journeys for the reference episode: the change of pull request 4718 as merged, and its
correction in pull request 4851. Every line range, observation and sentence here was chosen by hand from the recorded
upstream blobs and the captured GitHub responses, so the tests that read it never take another worker's output as their
oracle. The observed values are the ones section 15 of docs/curator.md lists for `should_strip_auth`."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime

from curator.adapters.git_objects import ReplayGit
from curator.adapters.store import FileStore
from curator.domain.contracts import (
    ZERO_USAGE,
    ArtifactVersion,
    Attribution,
    Beat,
    Claim,
    CodeRevisions,
    Composition,
    Cut,
    CutOutcome,
    Decision,
    Episode,
    Evidence,
    EvidenceRef,
    Excerpt,
    ExcerptSide,
    Exhibit,
    Finding,
    HistoryEvent,
    InputManifest,
    JourneyPlan,
    Observation,
    Option,
    Probe,
    Relationship,
    Sentence,
)
from curator.domain.evidence_text import blob_native_id, kept_text, sha256_of
from curator.domain.families import F1, F2
from tests.conftest import REFERENCE
from tests.golden.blobs import (
    BASE_4851,
    BEFORE_4718,
    BLOBS_STORE,
    COMPAT,
    HEAD_4718,
    HEAD_4851,
    HISTORY,
    REPOSITORY,
    SESSIONS,
    TAG_2_20_0,
    TAG_2_20_1,
    UTILS,
)

API = "https://api.github.com/repos/psf/requests"
FETCHED = datetime(2026, 11, 13, tzinfo=UTC)
MERGE_4718 = datetime(2018, 9, 14, 12, 8, 4, tzinfo=UTC)
REVIEW_4718 = datetime(2018, 9, 14, 12, 7, 27, tzinfo=UTC)
MERGE_4851 = datetime(2018, 10, 29, 12, 48, 36, tzinfo=UTC)
REVIEW_4851 = datetime(2018, 10, 29, 12, 48, 17, tzinfo=UTC)
RELEASE_2_20_0 = datetime(2018, 10, 18, tzinfo=UTC)
RELEASE_2_20_1 = datetime(2018, 11, 8, tzinfo=UTC)
TARGET = f"{SESSIONS}::SessionRedirectMixin.should_strip_auth"
REPORT_QUOTE = "The authorization header is stripped and causing eventually 401 error."
FIX_QUOTE = (
    "Our recent changes around auth stripping to handle downgrade attacks in #4718 broke compatibility for cases like "
    "http://example.com:80 -> http://example.com."
)
STRIP_LINE = 132
DEFAULT_PORT_LINE = 135
PROBE_ARGS = {
    "d1": ("https://example.com:443/foo", "https://example.com/bar"),
    "d2": ("http://example.com:80/foo", "http://example.com/bar"),
    "d3": ("https://example.com/foo", "https://example.com:443/bar"),
    "d4": ("http://example.com/foo", "http://example.com:80/bar"),
    "c1": ("http://example.com/foo", "https://example.com/bar"),
    "c2": ("https://example.com/foo", "http://example.com/bar"),
}
VALUES = {
    "d1": (True, False),
    "d2": (True, False),
    "d3": (True, False),
    "d4": (True, False),
    "c1": (False, False),
    "c2": (True, True),
}
LINES_BEFORE_FIX = {"d1": (120, 121, 122, 128, 132), "c1": (120, 121, 122, 128, 130), "c2": (120, 121, 122, 128, 132)}
LINES_AT_FIX = {"d1": (120, 121, 122, 128, 133, 134, 135, 136, 138), "c1": (120, 121, 122, 128, 130), "c2": (120, 121, 122, 128, 133, 134, 135, 136, 141)}
USED_BEFORE_FIX = {SESSIONS: ((16, 16), (118, 132)), COMPAT: ((37, 71),)}
USED_AT_FIX = {SESSIONS: ((16, 16), (22, 22), (118, 141)), UTILS: ((41, 41),), COMPAT: ((37, 70),)}


@dataclass(frozen=True)
class Journey:
    composition: Composition
    evidence: Evidence


@dataclass(frozen=True)
class Pair:
    first: Journey
    second: Journey


def blob_text(commit: str, path: str) -> str:
    data = ReplayGit(FileStore(BLOBS_STORE), REPOSITORY).blob(commit, path)
    assert data is not None, f"{path} at {commit} was not recorded"
    return data.decode()


def github_document(path: str) -> dict:
    store = FileStore(REFERENCE)
    recorded = store.response("GET", f"{API}/{path}", None)
    assert recorded is not None, f"{path} was not captured"
    return json.loads(store.get_object(recorded.object_sha256))


def blob_record(commit: str, path: str, available: datetime, use: str) -> tuple[ArtifactVersion, str]:
    text = blob_text(commit, path)
    sha = sha256_of(text)
    native = blob_native_id(path, commit)
    version = ArtifactVersion.model_validate(
        {
            "id": f"av_blob_{path.replace('/', '_')}_{commit[:8]}",
            "provider": "git",
            "repository": REPOSITORY,
            "kind": "blob",
            "native_id": native,
            "version_key": commit,
            "url": f"https://github.com/{REPOSITORY}/blob/{commit}/{path}",
            "author": None,
            "agent": "none",
            "object_sha256": sha,
            "text_sha256": None,
            "created_at": None,
            "edited_at": None,
            "fetched_at": FETCHED,
            "available_by": available,
            "availability_basis": "git_object_at_event",
            "availability_refs": (),
            "complete": True,
            "use": use,
            "license": "Apache-2.0",
        }
    )
    return version, text


def discussion_record(path: str, kind: str, number: int) -> tuple[ArtifactVersion, str]:
    document = github_document(path)
    text = document["body"].replace("\r\n", "\n")
    created = datetime.fromisoformat(document["created_at"].replace("Z", "+00:00"))
    version = ArtifactVersion.model_validate(
        {
            "id": f"av_{kind}_{number}",
            "provider": "github",
            "repository": REPOSITORY,
            "kind": kind,
            "native_id": str(number),
            "version_key": sha256_of(text),
            "url": document["html_url"],
            "author": document["user"]["login"],
            "agent": "none",
            "object_sha256": sha256_of(json.dumps(document)),
            "text_sha256": sha256_of(text),
            "created_at": created,
            "edited_at": None,
            "fetched_at": FETCHED,
            "available_by": created,
            "availability_basis": "never_edited",
            "availability_refs": (),
            "complete": True,
            "use": "quote",
            "license": "quote",
        }
    )
    return version, text


@dataclass(frozen=True)
class Sources:
    versions: tuple[ArtifactVersion, ...]
    texts: dict[str, str]

    def get(self, version_id: str) -> ArtifactVersion:
        return next(version for version in self.versions if version.id == version_id)

    def text(self, version_id: str) -> str:
        version = self.get(version_id)
        key = version.object_sha256
        if version.text_sha256 is not None:
            key = version.text_sha256
        return self.texts[key]


def sources() -> Sources:
    records = [
        blob_record(BEFORE_4718, SESSIONS, REVIEW_4718, "excerpt"),
        blob_record(HEAD_4718, SESSIONS, REVIEW_4718, "excerpt"),
        blob_record(BASE_4851, SESSIONS, REVIEW_4851, "excerpt"),
        blob_record(HEAD_4851, SESSIONS, REVIEW_4851, "excerpt"),
        blob_record(BEFORE_4718, COMPAT, REVIEW_4718, "excerpt"),
        blob_record(HEAD_4718, COMPAT, REVIEW_4718, "excerpt"),
        blob_record(BASE_4851, COMPAT, REVIEW_4851, "excerpt"),
        blob_record(HEAD_4851, COMPAT, REVIEW_4851, "excerpt"),
        blob_record(HEAD_4718, UTILS, REVIEW_4718, "excerpt"),
        blob_record(BASE_4851, UTILS, REVIEW_4851, "excerpt"),
        blob_record(HEAD_4851, UTILS, REVIEW_4851, "excerpt"),
        blob_record(TAG_2_20_0, HISTORY, RELEASE_2_20_0, "quote"),
        blob_record(TAG_2_20_1, HISTORY, RELEASE_2_20_1, "quote"),
        discussion_record("pulls/4718", "pull", 4718),
        discussion_record("pulls/4851", "pull", 4851),
        discussion_record("issues/4850", "issue", 4850),
    ]
    texts = {}
    for version, text in records:
        texts[version.text_sha256 or version.object_sha256] = text
    return Sources(versions=tuple(version for version, _ in records), texts=texts)


def blob_id(path: str, commit: str) -> str:
    return f"av_blob_{path.replace('/', '_')}_{commit[:8]}"


def line_ref(found: Sources, version_id: str, start: int, end: int) -> EvidenceRef:
    lines = found.text(version_id).splitlines(keepends=True)
    return EvidenceRef(version_id=version_id, start=start, end=end, sha256=sha256_of("".join(lines[start - 1:end])))


def lines_quote(found: Sources, version_id: str, start: int, end: int) -> EvidenceRef:
    """A quote of release notes by characters: the text of the given lines, without the final line ending."""
    lines = found.text(version_id).splitlines(keepends=True)
    return text_ref(found, version_id, "".join(lines[start - 1:end]).rstrip("\n"))


def text_ref(found: Sources, version_id: str, quote: str) -> EvidenceRef:
    text = found.text(version_id)
    start = text.index(quote)
    return EvidenceRef(version_id=version_id, start=start, end=start + len(quote), sha256=sha256_of(quote))


def side(found: Sources, path: str, commit: str, kept: tuple[tuple[int, int], ...]) -> tuple[ExcerptSide, str]:
    version_id = blob_id(path, commit)
    text = kept_text(found.text(version_id), kept, ())
    return ExcerptSide(revision=commit, blob_version=version_id, kept=kept, sha256=sha256_of(text)), text


def excerpts(found: Sources) -> tuple[tuple[Excerpt, ...], dict[str, str]]:
    texts: dict[str, str] = {}

    def make(path: str, commit: str, kept: tuple[tuple[int, int], ...]) -> ExcerptSide:
        made, text = side(found, path, commit, kept)
        texts[made.sha256] = text
        return made

    first = Excerpt(
        id="ex_4718_sessions",
        kind="change",
        path=SESSIONS,
        name="sessions",
        view=None,
        before=make(SESSIONS, BEFORE_4718, ((16, 16), (93, 96), (231, 253))),
        after=make(SESSIONS, HEAD_4718, ((16, 16), (93, 96), (118, 133), (247, 265))),
        members=("SessionRedirectMixin.should_strip_auth", "SessionRedirectMixin.rebuild_auth"),
        left_out=(),
    )
    second_sessions = Excerpt(
        id="ex_4851_sessions",
        kind="change",
        path=SESSIONS,
        name="sessions",
        view=None,
        before=make(SESSIONS, HEAD_4718, ((16, 16), (22, 22), (93, 96), (118, 132))),
        after=make(SESSIONS, HEAD_4851, ((16, 16), (22, 22), (93, 96), (118, 141))),
        members=("SessionRedirectMixin.should_strip_auth",),
        left_out=(),
    )
    second_utils = Excerpt(
        id="ex_4851_utils",
        kind="change",
        path=UTILS,
        name="utils",
        view=None,
        before=make(UTILS, HEAD_4718, ((37, 39),)),
        after=make(UTILS, HEAD_4851, ((37, 41),)),
        members=("DEFAULT_PORTS",),
        left_out=(),
    )
    caller = Excerpt(
        id="ex_4851_caller",
        kind="view",
        path=SESSIONS,
        name="rebuild_auth",
        view="caller",
        before=None,
        after=make(SESSIONS, HEAD_4851, ((95, 95), (255, 274))),
        members=("SessionRedirectMixin.rebuild_auth",),
        left_out=(),
    )
    return (first, second_sessions, second_utils, caller), texts


def probes() -> tuple[Probe, ...]:
    return tuple(
        Probe(id=key, tier="harness", target=TARGET, args=args, self_attrs={}, read="return", asserted=VALUES[key][1], origin="test_diff", origin_ref=None, overlay=None)
        for key, args in PROBE_ARGS.items()
    )


def observed(probe: str, revision: str, value: bool | None, lines: tuple[int, ...], used: dict) -> Observation:
    outcome = "value"
    if value is None:
        outcome = "absent"
    return Observation.model_validate(
        {
            "id": f"obs_{probe}_{revision[:8]}",
            "probe_id": probe,
            "revision": revision,
            "outcome": outcome,
            "value": value,
            "exception": None,
            "detail": None,
            "lines": lines,
            "used": used,
            "harness_sha256": "0" * 64,
            "image": "sha256:" + "1" * 64,
            "environment": None,
            "repeats": 2,
        }
    )


def observations() -> tuple[Observation, ...]:
    found = []
    for probe, (before, after) in VALUES.items():
        lines_before = LINES_BEFORE_FIX.get(probe, LINES_BEFORE_FIX["d1"])
        lines_after = LINES_AT_FIX.get(probe, LINES_AT_FIX["d1"])
        found.append(observed(probe, BEFORE_4718, None, (), {}))
        found.append(observed(probe, HEAD_4718, before, lines_before, USED_BEFORE_FIX))
        found.append(observed(probe, BASE_4851, before, lines_before, USED_BEFORE_FIX))
        found.append(observed(probe, HEAD_4851, after, lines_after, USED_AT_FIX))
    return tuple(found)


def excerpt_observations(upstream: tuple[Observation, ...], shown: tuple[Excerpt, ...]) -> tuple[Observation, ...]:
    found = []
    for excerpt in shown:
        if excerpt.kind != "change":
            continue
        for made in (excerpt.before, excerpt.after):
            assert made is not None
            for observation in upstream:
                if observation.revision == made.revision:
                    found.append(observation.model_copy(update={"id": f"x{observation.id}_{excerpt.id}", "revision": f"excerpt:{made.sha256}"}))
    return tuple(found)


def events() -> tuple[HistoryEvent, ...]:
    return (
        HistoryEvent(id="Em4718", kind="merged", at=MERGE_4718, at_basis="api_event", subject="av_pull_4718", number=4718, release=None),
        HistoryEvent(id="Er2200", kind="released", at=RELEASE_2_20_0, at_basis="tag_notes", subject=blob_id(HISTORY, TAG_2_20_0), number=None, release="v2.20.0"),
        HistoryEvent(id="Erep", kind="reported", at=datetime(2018, 10, 29, 5, 18, 11, tzinfo=UTC), at_basis="api_event", subject="av_issue_4850", number=4850, release=None),
        HistoryEvent(id="Em4851", kind="merged", at=MERGE_4851, at_basis="api_event", subject="av_pull_4851", number=4851, release=None),
        HistoryEvent(id="Er2201", kind="released", at=RELEASE_2_20_1, at_basis="tag_notes", subject=blob_id(HISTORY, TAG_2_20_1), number=None, release="v2.20.1"),
    )


def cuts() -> tuple[Cut, Cut]:
    first = Cut(
        id="cut_4718",
        family=F1.key,
        subject="av_pull_4718",
        subject_title="Strip Authorization header whenever root URL changes",
        code=CodeRevisions(reviewed=HEAD_4718, base=BEFORE_4718, teaching_base=BEFORE_4718),
        boundary=MERGE_4718,
        boundary_basis="Em4718",
        admitted=("av_pull_4718", blob_id(SESSIONS, BEFORE_4718), blob_id(SESSIONS, HEAD_4718), blob_id(COMPAT, BEFORE_4718), blob_id(COMPAT, HEAD_4718)),
        excluded=(),
        prerequisite=None,
    )
    second = Cut(
        id="cut_4851",
        family=F2.key,
        subject="av_pull_4851",
        subject_title="proper handling for default ports in auth stripping",
        code=CodeRevisions(reviewed=HEAD_4851, base=BASE_4851, teaching_base=HEAD_4718),
        boundary=MERGE_4851,
        boundary_basis="Em4851",
        admitted=(
            "av_pull_4851",
            "av_issue_4850",
            *(blob_id(path, commit) for path in (SESSIONS, UTILS, COMPAT) for commit in (HEAD_4718, BASE_4851, HEAD_4851)),
        ),
        excluded=(),
        prerequisite="cut_4718",
    )
    return first, second


def claims(found: Sources) -> tuple[Claim, ...]:
    def fact(claim_id: str, event: str) -> Claim:
        return Claim(id=claim_id, kind="recorded_fact", text=f"Event {event} happened.", refs=(), observations=(), event=event, query=None, available_by=None)

    return (
        Claim(id="cl_strip", kind="observation", text="should_strip_auth strips a same-origin default-port redirect, and stops after the fix.", refs=(), observations=("obs_d1_857e9b7a", "obs_d1_ea9436a5"), event=None, query=None, available_by=None),
        Claim(id="cl_strip_fixed", kind="observation", text="At the fix, the same redirect keeps the header.", refs=(), observations=("obs_d1_ea9436a5",), event=None, query=None, available_by=None),
        Claim(id="cl_report", kind="attributed_position", text="Issue 4850 reports the stripped header.", refs=(text_ref(found, "av_issue_4850", REPORT_QUOTE),), observations=(), event=None, query=None, available_by=None),
        Claim(id="cl_fix_says", kind="attributed_position", text="Pull request 4851 says the earlier change broke default ports.", refs=(text_ref(found, "av_pull_4851", FIX_QUOTE),), observations=(), event=None, query=None, available_by=None),
        fact("cl_merge_4718", "Em4718"),
        fact("cl_release_2_20_0", "Er2200"),
        fact("cl_reported", "Erep"),
        fact("cl_merge_4851", "Em4851"),
        fact("cl_release_2_20_1", "Er2201"),
        Claim(id="cl_lesson", kind="interpretation", text="Normalise before comparing.", refs=(), observations=(), event=None, query=None, available_by=None),
    )


def said(rendered: str, claims_bound: tuple[str, ...], template: str | None = None) -> Sentence:
    return Sentence(template=template or rendered, rendered=rendered, claims=claims_bound)


def option(role: str, label: str, detail: str, grounding: str, response: tuple[Sentence, ...]) -> Option:
    return Option.model_validate({"role": role, "label": label, "detail": detail, "cites": (), "grounding": grounding, "response": response})


def first_plan(found: Sources, quotes: dict[str, EvidenceRef]) -> JourneyPlan:
    decision = Decision(
        id="dec_4718",
        cut="cut_4718",
        question=None,
        options=(
            option("accept", "Merge `should_strip_auth`", "Strip `Authorization` when the host, scheme or port differs.", "proposed_change", (
                said("Requests 2.20.0 shipped this rule, and a redirect that only drops a written `:443` lost `Authorization`.", ("cl_release_2_20_0", "cl_strip"), "{release:v2.20.0} shipped this rule, and a redirect that only drops a written `:443` lost `Authorization`."),
            )),
            option("accept_narrower", "Strip on a downgrade only", "Compare hostnames as before, and also strip when the scheme changes.", "counterfactual", (
                said("The project merged the wider rule on 14 September 2018.", ("cl_merge_4718",), "The project merged the wider rule on {date:E1}."),
            )),
            option("keep_existing", "Keep the hostname check", "Strip `Authorization` only when the hostname changes.", "existing_code", (
                said("The hostname check stopped at Requests 2.20.0, which shipped the new rule.", ("cl_release_2_20_0",), "The hostname check stopped at {release:v2.20.0}, which shipped the new rule."),
            )),
            option("defer", "Hold for more evidence", "Ask for a test of each redirect the new rule strips.", "counterfactual", (
                said("Pull request 4718 merged on 14 September 2018.", ("cl_merge_4718",), "{pr:4718} merged on {date:E1}."),
            )),
        ),
    )
    exhibits = (
        Exhibit(id="x_code", kind="code", ref="ex_4718_sessions", disclose="entry", available_by=REVIEW_4718),
        Exhibit(id="x_q2200", kind="quote", ref=quotes["release_2_20_0"].sha256, disclose="after_decision", available_by=None),
        Exhibit(id="x_qreport", kind="quote", ref=quotes["report"].sha256, disclose="after_decision", available_by=None),
        Exhibit(id="x_q2201", kind="quote", ref=quotes["release_2_20_1"].sha256, disclose="after_decision", available_by=None),
    )
    strip_line = line_ref(found, blob_id(SESSIONS, HEAD_4718), STRIP_LINE, STRIP_LINE)
    beats = (
        Beat(id="b_entry", phase="entry", exhibits=("x_code",), prose={
            "topic": (said("Redirect credentials", ()),),
            "area": (said("Redirects", ()),),
            "situation": (said("`rebuild_auth` drops `Authorization` on a host change. This change also drops it when the scheme or port differs.", ()),),
        }, event=None, cites=(), decision=None),
        Beat(id="b_decide", phase="decide", exhibits=(), prose={}, event=None, cites=(), decision="dec_4718"),
        Beat(id="b_release", phase="reveal", exhibits=("x_q2200",), prose={
            "tab": (said("Requests 2.20.0 ships it", ("cl_release_2_20_0",), "{release:v2.20.0} ships it"),),
            "title": (said("The new rule reaches a release.", ("cl_release_2_20_0",)),),
            "text": (said("Requests 2.20.0 ships the stricter rule on 18 October 2018.", ("cl_release_2_20_0",), "{release:v2.20.0} ships the stricter rule on {date:E2}."),),
        }, event="Er2200", cites=(), decision=None),
        Beat(id="b_report", phase="after", exhibits=("x_qreport",), prose={
            "tab": (said("Issue 4850", ("cl_report",), "{issue:4850}"),),
            "title": (said("A written default port loses the header.", ("cl_strip",)),),
            "text": (
                said("Issue 4850 reports a 401 after a redirect on the same host.", ("cl_report",), "{issue:4850} reports a 401 after a redirect on the same host."),
                said("For `https://example.com:443/foo` to `https://example.com/bar`, `should_strip_auth` returns `True`.", ("cl_strip",)),
            ),
        }, event="Erep", cites=(strip_line,), decision=None),
        Beat(id="b_release_2", phase="after", exhibits=("x_q2201",), prose={
            "tab": (said("Requests 2.20.1 follows", ("cl_release_2_20_1",), "{release:v2.20.1} follows"),),
            "title": (said("A follow-up release changes the rule.", ("cl_release_2_20_1",)),),
            "text": (said("Ten days later, Requests 2.20.1 ships a narrower comparison.", ("cl_reported", "cl_release_2_20_1"), "{interval:E3,E5}, {release:v2.20.1} ships a narrower comparison."),),
        }, event="Er2201", cites=(), decision=None),
    )
    return JourneyPlan(
        id="plan_4718",
        family=F1.key,
        episode="ep_4851",
        cuts=("cut_4718",),
        exhibits=exhibits,
        quotes=(quotes["release_2_20_0"], quotes["report"], quotes["release_2_20_1"]),
        beats=beats,
        decisions=(decision,),
        central_claim="cl_strip",
        payoff=(said("Compare what a URL means, not how it is spelled, before a credential follows it.", ("cl_lesson",)),),
        target="licode_case",
    )


def second_plan(found: Sources, quotes: dict[str, EvidenceRef]) -> JourneyPlan:
    decision = Decision(
        id="dec_4851",
        cut="cut_4851",
        question=None,
        options=(
            option("accept", "Merge the default-port check", "Treat a default port and no port as equal within one scheme.", "proposed_change", (
                said("Pull request 4851 merged on 29 October 2018, and Requests 2.20.1 shipped it.", ("cl_merge_4851", "cl_release_2_20_1"), "{pr:4851} merged on {date:E4}, and {release:v2.20.1} shipped it."),
            )),
            option("accept_narrower", "Special-case https only", "Treat port 443 as no port on https, and leave http as it is.", "counterfactual", (
                said("The project normalised both schemes at once through `DEFAULT_PORTS`.", ("cl_merge_4851",)),
            )),
            option("keep_existing", "Keep comparing ports as written", "A written default port still counts as a new port.", "existing_code", (
                said("Before this change, `should_strip_auth` returned `True` for `https://example.com:443/foo` to `https://example.com/bar`.", ("cl_strip",)),
            )),
            option("defer", "Hold for a second review", "Ask for another reviewer before merging.", "counterfactual", (
                said("Pull request 4851 merged on 29 October 2018, the day issue 4850 was reported.", ("cl_merge_4851", "cl_reported"), "{pr:4851} merged on {date:E4}, the day {issue:4850} was reported."),
            )),
        ),
    )
    exhibits = (
        Exhibit(id="x_sessions", kind="code", ref="ex_4851_sessions", disclose="entry", available_by=REVIEW_4851),
        Exhibit(id="x_utils", kind="code", ref="ex_4851_utils", disclose="entry", available_by=REVIEW_4851),
        Exhibit(id="x_caller", kind="view", ref="ex_4851_caller", disclose="on_request", available_by=REVIEW_4851),
        Exhibit(id="x_qfix", kind="quote", ref=quotes["fix"].sha256, disclose="after_decision", available_by=None),
        Exhibit(id="x_q2201", kind="quote", ref=quotes["release_2_20_1"].sha256, disclose="after_decision", available_by=None),
    )
    default_line = line_ref(found, blob_id(SESSIONS, HEAD_4851), DEFAULT_PORT_LINE, DEFAULT_PORT_LINE)
    beats = (
        Beat(id="b_entry", phase="entry", exhibits=("x_sessions", "x_utils"), prose={
            "topic": (said("Default ports", ()),),
            "area": (said("Redirects", ()),),
            "situation": (said("`should_strip_auth` compares ports as written. This change treats a written default port as no port.", ()),),
        }, event=None, cites=(), decision=None),
        Beat(id="b_explore", phase="explore", exhibits=("x_caller",), prose={}, event=None, cites=(), decision=None),
        Beat(id="b_decide", phase="decide", exhibits=(), prose={}, event=None, cites=(), decision="dec_4851"),
        Beat(id="b_merge", phase="reveal", exhibits=("x_qfix",), prose={
            "tab": (said("Pull request 4851 merges", ("cl_merge_4851",), "{pr:4851} merges"),),
            "title": (said("Default ports stop counting as a change.", ("cl_fix_says",)),),
            "text": (said("Pull request 4851 merges on 29 October 2018, and `should_strip_auth` then returns `False` for that redirect.", ("cl_merge_4851", "cl_strip_fixed"), "{pr:4851} merges on {date:E4}, and `should_strip_auth` then returns `False` for that redirect."),),
        }, event="Em4851", cites=(default_line,), decision=None),
        Beat(id="b_release", phase="after", exhibits=("x_q2201",), prose={
            "tab": (said("Requests 2.20.1 ships it", ("cl_release_2_20_1",), "{release:v2.20.1} ships it"),),
            "title": (said("The new comparison reaches a release.", ("cl_release_2_20_1",)),),
            "text": (said("Requests 2.20.1 ships the change on 8 November 2018.", ("cl_release_2_20_1",), "{release:v2.20.1} ships the change on {date:E5}."),),
        }, event="Er2201", cites=(), decision=None),
    )
    return JourneyPlan(
        id="plan_4851",
        family=F2.key,
        episode="ep_4851",
        cuts=("cut_4851",),
        exhibits=exhibits,
        quotes=(quotes["fix"], quotes["release_2_20_1"]),
        beats=beats,
        decisions=(decision,),
        central_claim="cl_strip",
        payoff=(said("Normalise what a URL can spell two ways before comparing it.", ("cl_lesson",)),),
        target="licode_case",
    )


def findings() -> tuple[Finding, ...]:
    return tuple(Finding(rule=rule, verdict="yes", cites=(), note="") for rule in ("B1", "B2", "B3", "B4", "U1", "U2", "U3", "U4"))


def manifests(cut: Cut, excerpt_ids: tuple[str, ...]) -> tuple[InputManifest, ...]:
    return tuple(
        InputManifest(stage=stage, cut=cut.id, versions=cut.admitted, excerpts=excerpt_ids, rulebook_sha256="2" * 64)
        for stage in ("frame", "review_blind")
    )


def pair() -> Pair:
    found = sources()
    shown, excerpt_texts = excerpts(found)
    first_cut, second_cut = cuts()
    upstream = observations()
    episode = Episode(
        id="ep_4851",
        profile="psf-requests",
        seed="seed_4851",
        versions=found.versions,
        relationships=(
            Relationship(source="av_pull_4851", target="av_issue_4850", kind="closes", state="explicit", method="closing_keyword", basis=()),
        ),
        events=events(),
        probes=probes(),
        observations=upstream,
        discriminating=("d1",),
        attribution=Attribution(result="introduced_with_target", commit=HEAD_4718, pull=4718, probes=("d1",), probed=29, path=(BASE_4851, HEAD_4718)),
        cuts=(first_cut, second_cut),
        outcomes=(CutOutcome(cut="cut_4718", outcome="merged_then_fixed"), CutOutcome(cut="cut_4851", outcome="merged")),
        horizon=date(2026, 11, 13),
    )
    evidence = Evidence(
        episode=episode,
        excerpts=shown,
        excerpt_observations=excerpt_observations(upstream, shown),
        claims=claims(found),
        texts={**found.texts, **excerpt_texts},
    )
    quotes = {
        "release_2_20_0": lines_quote(found, blob_id(HISTORY, TAG_2_20_0), 20, 21),
        "release_2_20_1": lines_quote(found, blob_id(HISTORY, TAG_2_20_1), 16, 17),
        "report": text_ref(found, "av_issue_4850", REPORT_QUOTE),
        "fix": text_ref(found, "av_pull_4851", FIX_QUOTE),
    }
    first = Composition(plan=first_plan(found, quotes), findings=findings(), manifests=manifests(first_cut, ("ex_4718_sessions",)), usage=ZERO_USAGE, attempts=1)
    second = Composition(plan=second_plan(found, quotes), findings=findings(), manifests=manifests(second_cut, ("ex_4851_sessions", "ex_4851_utils", "ex_4851_caller")), usage=ZERO_USAGE, attempts=1)
    return Pair(first=Journey(composition=first, evidence=evidence), second=Journey(composition=second, evidence=evidence))
