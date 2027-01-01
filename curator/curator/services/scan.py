"""`curator scan`: every pull request a repository merged since a date gets one outcome (docs/curator.md, "The scan").
Git says what each one edited, `linking` names the earlier changes it may correct, and `proving` runs its tests."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time

from curator.domain.bugs import Mapped
from curator.domain.conversation import ClosedPull, Comment, LineComment
from curator.domain.corrections import MergedPull, PullIndex, copied_from
from curator.domain.profile import Profile, Source
from curator.domain.scan import ClosedLine, Outcome, Piece, PieceResult, Reason, Scan, ScannedLink, ScannedPull, SpokenPiece, StatedFix
from curator.services.bugs import BugMap, Candidate, Edited, stated_fix
from curator.services.lineage import FileChanges, History
from curator.services.linking import Landed, Linker, Suspects, fixed_functions, function_history
from curator.services.ports import GitObjects
from curator.services.proving import Proof, Prover, Trial
from curator.services.search import Edits, Issues, on_branch
from curator.services.stocking import Conversations, Rejections, Reviews


REVERT_TITLE = "Revert"


@dataclass(frozen=True)
class Judged:
    """One pull request's outcome with the links tried for it, the piece it makes and the earlier changes its tests clear."""

    pull: ScannedPull
    links: tuple[ScannedLink, ...] = ()
    piece: Piece | StatedFix | None = None
    cleared: frozenset[int] = frozenset()


@dataclass(frozen=True)
class Settled:
    """One judged pull request and its place among the merged ones a scan goes through."""

    judged: Judged
    number: int
    total: int


def landed_pulls(git: GitObjects, profile: Profile, pulls: tuple[MergedPull, ...], since: date) -> Landed:
    source = profile.source
    history = History(git=git, source=source)
    kept = (pull for pull in pulls if pull.merged_at.date() >= since and on_branch(git, pull.merge_commit, source.default_branch))
    return Landed(
        pulls=tuple(sorted(kept, key=lambda pull: (pull.merged_at, pull.number))),
        edits=Edits(git=git, source=source, history=history, sizes=FileChanges(git=git)),
        history=history,
    )


def untried(landed: Landed, index: PullIndex, later: MergedPull) -> Outcome | None:
    """Why a pull request is no fix to try, read from git alone, or None when its tests should run."""
    if not landed.functions(later):
        return "edits_no_function"
    if copied_from(later, index):
        return "copied_fix"
    if not fixed_functions(landed, later):
        return "no_small_edit"
    return None


def small_functions(landed: Landed, earlier: MergedPull, later: MergedPull) -> tuple[str, ...]:
    """The functions both pull requests change in a small way."""
    return tuple(sorted(set(fixed_functions(landed, earlier)) & set(fixed_functions(landed, later))))


def piece_of(landed: Landed, trial: Trial, result: PieceResult, later: MergedPull) -> Piece | None:
    earlier = landed.pull(trial.link.earlier)
    functions = small_functions(landed, earlier, later)
    if not functions:
        return None
    return Piece(later=later.number, earlier=earlier.number, kind=trial.link.kind, result=result, functions=functions, later_commit=later.merge_commit, earlier_commit=earlier.merge_commit, rows=trial.rows)


def unfit_cause(landed: Landed, trial: Trial, later: MergedPull) -> Outcome:
    if landed.functions(landed.pull(trial.link.earlier)).keys() & set(fixed_functions(landed, later)):
        return "cause_too_large"
    return "cause_shares_no_function"


def brought(trial: Trial) -> bool:
    """Whether what the test calls did not exist before a change and was already wrong after it."""
    return any(row.before == "absent" and row.after == "fail" for row in trial.rows)


def caused(landed: Landed, proof: Proof, later: MergedPull) -> tuple[Outcome, Piece | None] | None:
    """What the proven cause makes, or None when no change is one. A change that was reverted or broke the behaviour is
    the cause whatever its size. One that left it unsolved counts only when it is small and edits the same function,
    since a large edit, such as a reformatting, fails the same test without having tried to pass it. The one that
    brought what the test calls comes first and is the cause whatever its size, then the one that wrote the replaced
    lines."""
    results: tuple[PieceResult, ...] = ("reverted", "broke")
    for result in results:
        for trial in proof.having(result):
            piece = piece_of(landed, trial, result, later)
            if piece is None:
                return unfit_cause(landed, trial, later), None
            return "piece", piece
    unsolved = sorted(proof.having("incomplete"), key=lambda trial: (not brought(trial), trial.link.kind != "lines"))
    for trial in unsolved:
        piece = piece_of(landed, trial, "incomplete", later)
        if piece is not None:
            return "piece", piece
        if brought(trial):
            return unfit_cause(landed, trial, later), None
    return None


def unproved(proof: Proof) -> tuple[Outcome, Reason | None]:
    if proof.unshown == "cannot_run":
        return "unproven", proof.obstacle
    if proof.unshown is not None:
        return "unproven", proof.unshown
    if any(trial.verdict == "unproven" for trial in proof.trials):
        return "unproven", proof.obstacle or "flaky"
    return "not_the_cause", None


def recorded_links(landed: Landed, suspects: Suspects, proof: Proof) -> tuple[ScannedLink, ...]:
    """Every link of a fix with what its tests said, one found by search included."""
    verdicts = {trial.link.earlier: trial for trial in proof.trials}
    links = {link.earlier: link for link in (*suspects.links, *(trial.link for trial in proof.trials))}
    commits = {pull.number: pull.merge_commit for pull in landed.pulls}
    found: list[ScannedLink] = []
    for earlier, link in links.items():
        trial = verdicts.get(earlier)
        verdict = None
        if trial is not None:
            verdict = trial.verdict
        found.append(ScannedLink(later=link.later, earlier=earlier, commit=commits[earlier], kind=link.kind, evidence=link.evidence, dropped=None, verdict=verdict))
    return (*found, *suspects.dropped)


@dataclass
class Scanner:
    landed: Landed
    linker: Linker
    prover: Prover
    since: date
    index: PullIndex = field(init=False)
    bugs: BugMap = field(init=False)

    def __post_init__(self) -> None:
        self.index = PullIndex(pulls=self.landed.pulls)
        self.bugs = BugMap(landed=self.landed, linker=self.linker, index=self.index, issues=self.linker.issues, repository=self.linker.source.repository)

    def line(self, pull: MergedPull, outcome: Outcome, reason: Reason | None) -> ScannedPull:
        return ScannedPull(number=pull.number, title=pull.title, merged_at=pull.merged_at, merge_commit=pull.merge_commit, functions=tuple(sorted(self.landed.functions(pull))), outcome=outcome, reason=reason)

    def stated_revert(self, later: MergedPull, bug: Mapped) -> StatedFix | None:
        """The pull request a revert's own title and text say it takes back, when both edit one function of any size."""
        if not later.title.startswith(REVERT_TITLE):
            return None
        for link in self.linker.by_text(later):
            earlier = self.landed.pull(link.earlier)
            functions = tuple(sorted(self.landed.functions(earlier).keys() & self.landed.functions(later).keys()))
            if functions:
                return stated_fix(self.landed, later, bug, Candidate(earlier=earlier.number, kind=link.kind, link=link.evidence), Edited(later=functions, earlier=functions))
        return None

    def mappable(self, later: MergedPull, outcome: Outcome) -> bool:
        """Whether a pull request may join the map of bugs: it changes a function in a small way, or is a revert."""
        match outcome:
            case "edits_no_function" | "copied_fix":
                return False
            case "no_small_edit":
                return later.title.startswith(REVERT_TITLE)
            case _:
                return True

    def judged(self, later: MergedPull) -> Judged:
        """The tests decide first. A fix they do not prove stands on its words when those map it to a bug. A pull
        request joins the map when it changes a function in a small way or takes another back."""
        found = self.tested(later)
        if not self.mappable(later, found.pull.outcome):
            return found
        bug = self.bugs.mapped(later)
        if bug is None:
            return found
        judged = found
        if found.piece is None:
            judged = self.stated(later, bug, found)
        if judged.piece is not None:
            self.bugs.add(later, bug, judged.piece.earlier, found.piece is not None)
        elif found.pull.outcome != "no_small_edit":
            self.bugs.add(later, bug, None, False)
        return judged

    def stated(self, later: MergedPull, bug: Mapped, found: Judged) -> Judged:
        piece = self.stated_revert(later, bug)
        if piece is None and found.pull.outcome != "no_small_edit":
            piece = self.bugs.stated(later, bug, found.links, found.cleared)
        if piece is None:
            return found
        return Judged(pull=found.pull.model_copy(update={"outcome": "stated", "reason": None}), links=found.links, piece=piece)

    def tested(self, later: MergedPull) -> Judged:
        outcome = untried(self.landed, self.index, later)
        if outcome is not None:
            return Judged(pull=self.line(later, outcome, None))
        suspects = self.linker.suspects(later, datetime.combine(self.since, time(), UTC))
        if not suspects.links and not function_history(self.landed, later):
            return Judged(pull=self.line(later, "first_edit", None), links=suspects.dropped)
        proof = self.prover.prove(later, suspects.links)
        links = recorded_links(self.landed, suspects, proof)
        cleared = frozenset(trial.link.earlier for trial in proof.trials if trial.cleared)
        cause = caused(self.landed, proof, later)
        if cause is None:
            unproven, reason = unproved(proof)
            return Judged(pull=self.line(later, unproven, reason), links=links, cleared=cleared)
        proven, piece = cause
        return Judged(pull=self.line(later, proven, None), links=links, piece=piece, cleared=cleared)


def by_pull[Written: (Comment, LineComment)](comments: tuple[Written, ...], number: Callable[[Written], int]) -> dict[int, tuple[Written, ...]]:
    found: dict[int, list[Written]] = {}
    for comment in comments:
        found.setdefault(number(comment), []).append(comment)
    return {pull: tuple(items) for pull, items in found.items()}


def spoken(line: ClosedLine, comments: tuple[Comment, ...]) -> SpokenPiece:
    return SpokenPiece(piece="rejected", pull=line.number, commit=line.head, functions=line.functions, comments=tuple(comment.url for comment in comments))


def rejected_lines(git: GitObjects, source: Source, texts: Conversations, closed: tuple[ClosedPull, ...], comments: dict[int, tuple[Comment, ...]]) -> tuple[ClosedLine, ...]:
    rejections = Rejections(git=git, source=source, texts=texts, comments=comments)
    found: list[ClosedLine] = []
    for pull in closed:
        outcome, functions = rejections.settled(pull)
        found.append(ClosedLine(number=pull.number, title=pull.title, closed_at=pull.closed_at, head=pull.head, functions=functions, outcome=outcome))
    return tuple(found)


def scan(git: GitObjects, texts: Conversations, profile: Profile, since: date, prover_over: Callable[[Landed], Prover], report: Callable[[Settled], None]) -> Scan:
    source = profile.source
    closed = tuple(pull for pull in texts.closed_pulls() if pull.closed_at.date() >= since)
    landed = landed_pulls(git, profile, tuple(pull.merged for pull in closed if pull.merged is not None), since)
    discussion = by_pull(texts.discussion(since), lambda comment: comment.pull)
    remarks = by_pull(texts.line_comments(since), lambda comment: comment.comment.pull)
    prover = prover_over(landed)
    scanner = Scanner(landed=landed, linker=Linker(git=git, source=source, landed=landed, issues=Issues(texts=texts)), prover=prover, since=since)
    judged: list[Judged] = []
    for number, pull in enumerate(landed.pulls, start=1):
        judged.append(scanner.judged(pull))
        report(Settled(judged=judged[-1], number=number, total=len(landed.pulls)))
    written = {number: (*discussion.get(number, ()), *(item.comment for item in remarks.get(number, ()))) for number in discussion.keys() | remarks.keys()}
    turned_down = rejected_lines(git, source, texts, tuple(pull for pull in closed if pull.merged is None), written)
    on_the_branch = {pull.number for pull in landed.pulls}
    reviews = Reviews(git=git, source=source, landed=landed, prover=prover)
    reviewed = (piece for pull in closed if pull.number in on_the_branch for piece in reviews.pieces(pull, remarks.get(pull.number, ())))
    return Scan(
        repository=profile.repository,
        since=since,
        head=git.head(profile.default_branch),
        pulls=tuple(item.pull for item in judged),
        closed=turned_down,
        links=tuple(link for item in judged for link in item.links),
        pieces=(
            *(item.piece for item in judged if item.piece is not None),
            *reviewed,
            *(spoken(line, written.get(line.number, ())) for line in turned_down if line.outcome == "rejected"),
        ),
        bugs=scanner.bugs.bugs(),
    )
