"""Journey quality, section 11: the signals code computes for every plan, and one editorial read through the model.

Neither ever changes a gate's result. The signals are recorded in the bundle, and a value that cannot be known is None
with its reason in `missing`. The editorial read returns flags, each with the text it refers to, and in auto mode a plan
flagged `answer_given_away` or `incoherent_order` is delivered in shadow so that a person reads it first.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import curator
from curator.domain.code_shape import changed_line_count
from curator.domain.contracts import (
    Claim,
    Cut,
    EditorialFlag,
    EditorialFlagKind,
    Evidence,
    Frozen,
    JourneyPlan,
    Probe,
    QualitySignals,
    StructuralQuery,
    Usage,
)
from curator.domain.observed import executed
from curator.domain.evidence_text import (
    blob_path,
    blob_revision,
    blob_version,
    excerpt_sides,
    excerpt_text,
    version_text,
)
from curator.domain.gates import (
    correcting_cut_of,
    discriminating_probes,
    introducing_cut_of,
)
from curator.domain.plan_reading import (
    after_sentences,
    before_views,
    code_exhibits,
    plan_cut,
    shown_excerpts,
)
from curator.domain.policy import Mode
from curator.services.ports import Model, ModelRequest

PROMPTS = Path(curator.__file__).parent / "prompts"
EDITORIAL_PROMPT = PROMPTS / "editorial.md"
SHADOW_FLAGS: frozenset[EditorialFlagKind] = frozenset({"answer_given_away", "incoherent_order"})
TEST_PATH = re.compile(r"(^|/)tests?[/_.]|_test\.|test_")
EDITORIAL_TOKENS = 2000
EDITORIAL_SECONDS = 120.0
SECONDS_PER_DAY = 86400


class EditorialAnswer(Frozen):
    flags: tuple[EditorialFlag, ...]


def review_records(evidence: Evidence, number: int | None) -> list[dict]:
    records = []
    for version in evidence.episode.versions:
        if version.kind != "review" or number is None or f"/pull/{number}" not in version.url:
            continue
        raw = evidence.texts.get(version.object_sha256)
        if raw is None:
            continue
        try:
            records.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return records


def subject_number(evidence: Evidence, cut: Cut) -> int | None:
    version = evidence.episode.version(cut.subject)
    if version is None or not version.native_id.isdigit():
        return None
    return int(version.native_id)


def approval(evidence: Evidence, cut: Cut, missing: dict[str, str]) -> tuple[bool | None, bool | None]:
    if cut.code is None:
        missing["accepted_by_project"] = "the cut compares no revisions"
        missing["approved_by_other"] = "the cut compares no revisions"
        return None, None
    records = review_records(evidence, subject_number(evidence, cut))
    if not records:
        missing["accepted_by_project"] = "no stored review record names the pull request"
        missing["approved_by_other"] = "no stored review record names the pull request"
        return None, None
    approvals = [record for record in records if record.get("state") == "APPROVED" and record.get("commit_id") == cut.code.reviewed]
    subject = evidence.episode.version(cut.subject)
    author = None
    if subject is not None:
        author = subject.author
    others = [record for record in approvals if (record.get("user") or {}).get("login") not in (None, author)]
    return bool(approvals), bool(others)


def own_tests_agree(evidence: Evidence, cut: Cut, missing: dict[str, str]) -> bool | None:
    asserted = [probe for probe in evidence.episode.probes if probe.asserted is not None]
    if cut.code is None or not asserted:
        missing["own_tests_agree"] = "no probe carries what its test asserts"
        return None
    reviewed = cut.code.reviewed
    values = [
        found.value == probe.asserted
        for probe in asserted
        for found in evidence.episode.observations
        if found.probe_id == probe.id and found.revision == reviewed and found.outcome == "value"
    ]
    if not values:
        missing["own_tests_agree"] = "no probe gave a value at the reviewed revision"
        return None
    return all(values)


def test_blobs(evidence: Evidence, revision: str) -> dict[str, str]:
    found = {}
    for version in evidence.episode.versions:
        if version.kind != "blob" or blob_revision(version) != revision or not TEST_PATH.search(blob_path(version)):
            continue
        text = version_text(evidence, version)
        if text is not None:
            found[blob_path(version)] = text
    return found


def first_string(probe: Probe) -> str | None:
    return next((arg for arg in probe.args if isinstance(arg, str)), None)


def untested_input_claim(evidence: Evidence, cut: Cut, probes: tuple[Probe, ...]) -> Claim | None:
    """The `absence` claim that no test file at the reviewed revision holds a discriminating input, or None when one
    does or nothing can be searched."""
    if cut.code is None:
        return None
    tests = test_blobs(evidence, cut.code.reviewed)
    if not tests:
        return None
    for probe in probes:
        argument = first_string(probe)
        if argument is None or any(argument in text for text in tests.values()):
            continue
        query = StructuralQuery(pattern=re.escape(argument), paths=tuple(sorted(tests)), revision=cut.code.reviewed, found=False)
        return Claim(
            id=f"cl_untested_{probe.id}",
            kind="absence",
            text=f"No test file at {cut.code.reviewed[:8]} holds the input {argument}.",
            refs=(),
            observations=(),
            event=None,
            query=query,
            available_by=None,
        )
    return None


def input_untested(evidence: Evidence, plan: JourneyPlan, missing: dict[str, str]) -> bool | None:
    cut = introducing_cut_of(plan, evidence)
    probes = discriminating_probes(plan, evidence)
    if cut is None or cut.code is None or not probes:
        missing["input_untested"] = "the plan has no discriminating probe at a reviewed revision"
        return None
    if not test_blobs(evidence, cut.code.reviewed):
        missing["input_untested"] = "the evidence holds no test file at the reviewed revision"
        return None
    return untested_input_claim(evidence, cut, probes) is not None


def report_signals(evidence: Evidence, plan: JourneyPlan, missing: dict[str, str]) -> tuple[bool | None, int | None]:
    episode = evidence.episode
    report = next((event for event in episode.events if event.kind == "reported"), None)
    fix = correcting_cut_of(plan, evidence)
    if report is None:
        missing["independent_report"] = "the episode records no report"
        missing["days_to_report"] = "the episode records no report"
        return None, None
    reporter = episode.version(report.subject)
    fixer = None
    if fix is not None:
        fixer = episode.version(fix.subject)
    independent = None
    if reporter is None or fixer is None or reporter.author is None or fixer.author is None:
        missing["independent_report"] = "the report's or the correction's author is unknown"
    else:
        independent = reporter.author != fixer.author
    introducing = introducing_cut_of(plan, evidence)
    releases = [event for event in episode.events if event.kind == "released" and introducing is not None and introducing.boundary <= event.at <= report.at]
    days = None
    if releases:
        days = int((report.at - min(event.at for event in releases)).total_seconds() // SECONDS_PER_DAY)
    else:
        missing["days_to_report"] = "no release held the change before the report"
    return independent, days


def alternative_voiced(evidence: Evidence, cut: Cut | None, comments: int | None, reviewers: int | None) -> bool | None:
    """Whether someone other than the author commented in review before the boundary, which a repair nobody
    questioned lacks. Code cannot tell an objection from agreement, so a comment by another reviewer counts."""
    if cut is None or comments is None or reviewers is None:
        return None
    return comments > 0 and reviewers > 0


def review_depth(evidence: Evidence, cut: Cut | None, missing: dict[str, str]) -> tuple[int | None, int | None]:
    number = None
    if cut is not None:
        number = subject_number(evidence, cut)
    if cut is None or number is None:
        missing["review_comments"] = "the cut's subject is not a pull request"
        missing["reviewers"] = "the cut's subject is not a pull request"
        return None, None
    subject = evidence.episode.version(cut.subject)
    author = None
    if subject is not None:
        author = subject.author
    before = [
        version
        for version in evidence.episode.versions
        if version.kind in ("review", "review_comment")
        and f"/pull/{number}" in version.url
        and version.created_at is not None
        and version.created_at <= cut.boundary
    ]
    comments = sum(1 for version in before if version.kind == "review_comment")
    reviewers = len({version.author for version in before if version.author and version.author != author})
    return comments, reviewers


def reading_cost(plan: JourneyPlan, evidence: Evidence) -> tuple[int, int, int]:
    at_entry, on_request = 0, 0
    for exhibit in plan.exhibits:
        excerpt = evidence.excerpt(exhibit.ref)
        if exhibit.kind not in ("code", "view") or excerpt is None:
            continue
        lines = len((excerpt_text(evidence, excerpt.after) or "").splitlines())
        if exhibit.disclose == "entry":
            at_entry += lines
        elif exhibit.disclose == "on_request":
            on_request += lines
    changed = 0
    for excerpt in code_exhibits(plan, evidence):
        before = ""
        if excerpt.before is not None:
            before = excerpt_text(evidence, excerpt.before) or ""
        changed += changed_line_count(before, excerpt_text(evidence, excerpt.after) or "")
    return at_entry, on_request, changed


def observed_lines(evidence: Evidence, observation_ids: tuple[str, ...]) -> set[tuple[str, int]]:
    """The executed lines of the named observations, each in the blob of its probe's target file."""
    lines: set[tuple[str, int]] = set()
    for found in evidence.episode.observations:
        probe = next((candidate for candidate in evidence.episode.probes if candidate.id == found.probe_id), None)
        if found.id not in observation_ids or probe is None:
            continue
        for path, ran in executed(probe, found).items():
            version = blob_version(evidence.episode, path, found.revision)
            if version is not None:
                lines |= {(version.id, line) for line in ran}
    return lines


def mechanism_shown(plan: JourneyPlan, evidence: Evidence, missing: dict[str, str]) -> float | None:
    claim = evidence.claim(plan.central_claim)
    cited: set[tuple[str, int]] = set()
    if claim is not None:
        cited |= {(ref.version_id, line) for ref in claim.refs for line in range(ref.start, ref.end + 1)}
        cited |= observed_lines(evidence, claim.observations)
    if not cited:
        missing["mechanism_shown"] = "the central claim cites no lines"
        return None
    entry = {exhibit.ref for beat in plan.beats if beat.phase == "entry" for exhibit_id in beat.exhibits if (exhibit := plan.exhibit(exhibit_id)) is not None}
    shown = {
        (side.blob_version, line)
        for excerpt in shown_excerpts(plan, evidence)
        if excerpt.id in entry
        for side in excerpt_sides(excerpt)
        for start, end in side.kept
        for line in range(start, end + 1)
    }
    return round(len(cited & shown) / len(cited), 4)


def signals(plan: JourneyPlan, evidence: Evidence) -> QualitySignals:
    """Every signal of section 11 for one plan. A family without probes leaves the probe-based signals empty."""
    missing: dict[str, str] = {}
    cut = plan_cut(plan, evidence)
    accepted, approved_by_other = None, None
    agree = None
    if cut is None:
        missing["accepted_by_project"] = "the plan names no cut"
        missing["approved_by_other"] = "the plan names no cut"
        missing["own_tests_agree"] = "the plan names no cut"
    else:
        accepted, approved_by_other = approval(evidence, cut, missing)
        agree = own_tests_agree(evidence, cut, missing)
    independent, days = report_signals(evidence, plan, missing)
    comments, reviewers = review_depth(evidence, cut, missing)
    at_entry, on_request, changed = reading_cost(plan, evidence)
    options = [option for decision in plan.decisions for option in decision.options]
    return QualitySignals(
        accepted_by_project=accepted,
        approved_by_other=approved_by_other,
        own_tests_agree=agree,
        input_untested=input_untested(evidence, plan, missing),
        independent_report=independent,
        days_to_report=days,
        review_comments=comments,
        reviewers=reviewers,
        lines_at_entry=at_entry,
        lines_on_request=on_request,
        changed_lines=changed,
        options_from_participants=sum(1 for option in options if option.grounding == "participant"),
        options_counterfactual=sum(1 for option in options if option.grounding == "counterfactual"),
        mechanism_shown=mechanism_shown(plan, evidence, missing),
        templated_slots=plan.templated,
        alternative_voiced=alternative_voiced(evidence, cut, comments, reviewers),
        missing=missing,
    )


def reader_view(plan: JourneyPlan, evidence: Evidence) -> str:
    """The plan as a reader meets it: the content before each decision alone, then everything after."""
    parts = ["<before_the_decision>"]
    for view in before_views(plan, evidence):
        for exhibit in view.exhibits:
            excerpt = evidence.excerpt(exhibit.ref)
            if excerpt is None:
                continue
            for side in excerpt_sides(excerpt):
                parts.append(f"<code path={json.dumps(excerpt.path)} revision={json.dumps(side.revision[:8])}>\n{excerpt_text(evidence, side) or ''}</code>")
        parts.extend(f"[{item.where}] {item.text}" for item in view.shown)
    parts.append("</before_the_decision>")
    parts.append("<after_the_decision>")
    parts.extend(f"[{item.where}] {item.sentence.rendered}" for item in after_sentences(plan))
    parts.append("</after_the_decision>")
    return "\n".join(parts)


def editorial_prompt() -> str:
    return EDITORIAL_PROMPT.read_text()


def editorial_read(plan: JourneyPlan, evidence: Evidence, model: Model) -> tuple[tuple[EditorialFlag, ...], Usage]:
    """One model request reading the plan as a reader would. Its flags never change a gate."""
    request = ModelRequest(
        stage="editorial",
        system=editorial_prompt(),
        content=reader_view(plan, evidence),
        tail="",
        cached=False,
        max_tokens=EDITORIAL_TOKENS,
        seconds=EDITORIAL_SECONDS,
    )
    answer, usage = model.ask(request, EditorialAnswer)
    return answer.flags, usage


def delivery_mode(mode: Mode, flags: tuple[EditorialFlag, ...]) -> Mode:
    """The mode a plan is delivered in: shadow when the profile is in shadow, or when a flag asks a person to read it."""
    match mode:
        case "shadow":
            return "shadow"
        case "auto":
            if any(flag.flag in SHADOW_FLAGS for flag in flags):
                return "shadow"
            return "auto"
