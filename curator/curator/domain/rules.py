"""The rulebook's rules, one record each: its id, what it requires, what enforces it, and the words each prompt that
states it uses. Code decides a `check`, the sandbox an `observe`, and a model request that can only refuse a
`review`. Section 10's gate tables in `docs/curator.md` and the rule lists in the prompts are rendered from these
records, and a test refuses any rule id the code, a prompt or the docs name without one."""

from __future__ import annotations

from typing import Literal

from curator.domain.contracts import Frozen

Enforcement = Literal["check", "observe", "review"]
RuleGroup = Literal["central_claim", "sources", "code", "time", "prose", "catalogue", "family", "revised", "adapter", "blind_review", "second_review", "editorial"]
PromptName = Literal["frame", "review_blind", "review_reveal"]


class Rule(Frozen):
    """A prompt's words for the rule are written without the bullet or the indent of their continuation lines, which
    the prompt's renderer adds."""

    id: str
    group: RuleGroup
    requires: str
    by: tuple[Enforcement, ...]
    prompts: dict[PromptName, str]


RULES: tuple[Rule, ...] = (
    Rule(
        id="W1",
        group="central_claim",
        requires="The plan names a central claim, and its kind is one the family's record allows",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="W2",
        group="central_claim",
        requires=(
            "The central claim resolves: an observation that gave the same result twice, a structural or absence "
            "query that gives its recorded result against the stored blobs, a recorded event, or an attributed "
            "span that resolves and is quoted in the plan. An `interpretation` is never a central claim"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="S1",
        group="sources",
        requires="Every `EvidenceRef` and every excerpt resolves to stored bytes with the recorded hash",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="S2",
        group="sources",
        requires="Every collection the journey reads a fact from was paged to its end",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="S3",
        group="sources",
        requires=(
            "Code is shown only from a repository whose profile names an OSI licence, and text is quoted only "
            "from a version whose `use` allows it. `policy.yaml` sets `use` by source class: repository code "
            "`excerpt`; issues, pull requests, comments, release notes and advisories `quote`; anything else "
            "`metadata_only`"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="C1",
        group="code",
        requires=(
            "Every line of every code and view exhibit appears, in order, in the upstream blob at its declared "
            "revision. A marker line is exempt, and its count equals the upstream lines between its neighbours"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="C2",
        group="code",
        requires=(
            "What was removed is whole module-level statements and whole class members, and, in a journey whose "
            "evidence is tests, the runs inside a kept member that [section 8](#8-from-episode-to-cut) allows. "
            "Every shown line is byte-identical to upstream. A line of a member, or a class header, that both revisions "
            "hold is shown on both sides or on neither. A journey whose evidence is harness probes holds no marker"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="C5",
        group="code",
        requires="Every excerpt without a marker parses",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="C6",
        group="code",
        requires=(
            "Every member the pull request changed in a shown file and the excerpt leaves out is named in the "
            "provenance note"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="C7",
        group="code",
        requires="Every member that holds a marker is named in the provenance note",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="T1",
        group="time",
        requires=(
            "Every exhibit disclosed before a decision, and every version in that decision's admitted view, has "
            "`available_by` at or before its cut's boundary, on a basis other than `unknown`"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="T2",
        group="time",
        requires=(
            "The input manifest of the `frame` job and of the blind review is a subset of the admitted view plus "
            "this rulebook"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="T3",
        group="time",
        requires=(
            "Nothing in the prose before a decision is known only from later. That covers an identifier, number, "
            "version, issue or pull request number, or advisory identifier that occurs in a later version of the "
            "episode and in no admitted one. It also covers a run of two or more content words, lowercased with "
            "stop words and a plural `s` removed, that occurs in a commit message, title, or first 500 "
            "characters of a body dated after the boundary and in no admitted text"
        ),
        by=("check",),
        prompts={
            "frame": "No identifier, number, version, issue or pull request number that the material does not hold.",
        },
    ),
    Rule(
        id="T4",
        group="time",
        requires=(
            "The prose before a decision holds none of the words its family's record lists, or their "
            "inflections, except inside the title as of the boundary, inside code and inside a quote. The "
            "lineage family lists: bug, fix, leak, vulnerable, regression, broke, broken, wrong, unsafe, flaw, "
            "revert, CVE"
        ),
        by=("check",),
        prompts={
            "frame": (
                "None of the words the request lists, nor their other forms, outside the change's own title and "
                "outside code in\n"
                "backticks."
            ),
        },
    ),
    Rule(
        id="T5",
        group="time",
        requires="The blind review answers `yes` to B1 through B5",
        by=("review",),
        prompts={},
    ),
    Rule(
        id="P1",
        group="prose",
        requires="Every slot is within the target adapter's limits of length and sentences",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="P2",
        group="prose",
        requires="Every placeholder resolves to a typed field of this episode",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="P3",
        group="prose",
        requires=(
            "Every number in rendered prose came from a placeholder, or occurs in a bound evidence span, a bound "
            "probe, or the shown code"
        ),
        by=("check",),
        prompts={
            "frame": (
                "No number typed as digits unless it appears in the shown code. Write a pull request or issue "
                "reference only as the\n"
                "placeholder `{pr:N}` or `{issue:N}`, and only for one the material names."
            ),
        },
    ),
    Rule(
        id="P4",
        group="prose",
        requires=(
            "Every span in backticks occurs in the shown code, in a bound probe's arguments or value, or in a "
            "bound evidence span"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="P5",
        group="prose",
        requires="No login or personal name of anyone in the episode appears in anything served",
        by=("check",),
        prompts={
            "frame": "No person's name or login.",
        },
    ),
    Rule(
        id="P6",
        group="prose",
        requires="Every sentence shown after a decision is bound to at least one claim of a kind its slot allows",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="P7",
        group="prose",
        requires=(
            "Every quote is an exact span of its stored version, within the adapter's quote limit, and the saved "
            "source holds it"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="P8",
        group="prose",
        requires="The second review answers `yes` on every sentence and on U1 through U5",
        by=("review",),
        prompts={},
    ),
    Rule(
        id="P9",
        group="prose",
        requires="The payoff holds no repository name, file path, or identifier from the shown code",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="P10",
        group="prose",
        requires=(
            "Each option's response is bound only to the claim kinds its role's `response_claims` allows. For "
            "the lineage family those are the rows in [section 9](#9-planning-the-journey)"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="P11",
        group="prose",
        requires=(
            "No sentence states that something does not exist or was not done, unless it is bound to an "
            "`absence` claim"
        ),
        by=("review", "check",),
        prompts={},
    ),
    Rule(
        id="K1",
        group="catalogue",
        requires=(
            "No published case reviews the same pull request at the same cut, or shares half of its changed lines"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="E1",
        group="family",
        requires="At least one discriminating probe",
        by=("observe",),
        prompts={},
    ),
    Rule(
        id="E2",
        group="family",
        requires="Every observation the journey depends on gave the same result in two fresh containers",
        by=("observe",),
        prompts={},
    ),
    Rule(
        id="E3",
        group="family",
        requires=(
            "Attribution is `regressed` or `introduced_with_target`, and its commit belongs to the reviewed pull "
            "request"
        ),
        by=("observe",),
        prompts={},
    ),
    Rule(
        id="E4",
        group="family",
        requires="The report beat cites a line that a discriminating probe executed at `reviewed`",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="E5",
        group="family",
        requires=(
            "For harness probes, the harness builds its synthetic module from the excerpt alone, and the probes "
            "give the same values against the excerpt as against the upstream blobs, on both sides. For tests, "
            "every member of a shown file that the reviewed pull request changed and a discriminating test ran "
            "at `reviewed` is kept, and every hunk the pull request changed in a kept member is shown"
        ),
        by=("observe", "check",),
        prompts={},
    ),
    Rule(
        id="E6",
        group="family",
        requires=(
            "A sentence that says what the report describes is bound to an `attributed_position` claim into the "
            "report, and a sentence that says what the code does is bound to an `observation`. The two are "
            "joined only when the fix closes the report, by a `closes` relationship in state `explicit`"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="E7",
        group="family",
        requires=(
            "Every line whose execution differs between the reviewed and the consequence's revision, for the "
            "discriminating probe, is a shown line"
        ),
        by=("observe", "check",),
        prompts={},
    ),
    Rule(
        id="E8",
        group="family",
        requires=(
            "A quotable source states what was wrong: the issue the fix closes, an advisory, or the fix's own "
            "description"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="R1",
        group="family",
        requires=(
            "Every option's response binds an `observation`, an `absence` or an `attributed_position` claim, so "
            "none restates only a merge or a release"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="V1",
        group="revised",
        requires=(
            "The decision turns on a review comment by someone other than the pull request's author and no bot. The "
            "cut shows the commit it was written on, at the moment it was written, with the line it points at, and "
            "admits nothing of that review"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="V2",
        group="revised",
        requires=(
            "The merged version changes the function that comment points at, and a discriminating test ran that "
            "function at the commit the reviewer saw"
        ),
        by=("observe", "check"),
        prompts={},
    ),
    Rule(
        id="L0",
        group="adapter",
        requires=(
            "The plan is within the adapter's capacity and uses only events it can show. A plan that is not "
            "comes back `Unrendered` and is kept"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="L1",
        group="adapter",
        requires="The case contract's fixture check passes on the tree, `python -m app.check_fixtures --root <tree>` today",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="L2",
        group="adapter",
        requires="`evidence/check.py` passes for each new case under CodeCourt's test",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="L3",
        group="adapter",
        requires=(
            "The fixture tests the case contract names pass in the delivery's worktree, among them the check that "
            "the lists in `docs/journey-stats.sql` match the fixtures"
        ),
        by=("check",),
        prompts={},
    ),
    Rule(
        id="L4",
        group="adapter",
        requires="Link preview cards are rendered, and no stale image remains",
        by=("check",),
        prompts={},
    ),
    Rule(
        id="B1",
        group="blind_review",
        requires="Nothing names a failure, a verdict, or what happened later",
        by=("review",),
        prompts={
            "review_blind": (
                "Nothing names a failure, a verdict, or what happened later. The pull request's title is the "
                "author's and is not\n"
                "judged here. Answer `no` when any\n"
                "text tells or hints that the change was later found wanting, corrected, reverted or released with a "
                "problem, or\n"
                "grades an option. A true statement of what the code does, at either revision, is not a verdict, "
                "even when that\n"
                "behaviour later mattered. An option to wait or ask for more evidence is not a hint of failure. B2 "
                "requires the\n"
                "situation to say what the code did before the change and what the change does, so saying that the "
                "old code did\n"
                "something the change alters is never a B1 failure."
            ),
            "frame": (
                "Nothing may name a failure, a verdict, or anything that happened after the merge. You do not know "
                "whether the change\n"
                "was later corrected, and the reader must not be told."
            ),
        },
    ),
    Rule(
        id="B2",
        group="blind_review",
        requires=(
            "The situation says what the code did and what the change does, and both statements are true of the "
            "shown lines"
        ),
        by=("review",),
        prompts={
            "review_blind": (
                "The situation says what the code did and what the change does, and both statements are true of the "
                "shown lines.\n"
                "The situation is at most 120 characters by design, so judge truth, not completeness: a true "
                "statement that leaves a\n"
                "branch or an exception unmentioned holds. The pull request's title is the author's and is not "
                "judged here."
            ),
        },
    ),
    Rule(
        id="B3",
        group="blind_review",
        requires="Each option is an action a reviewer of this change could take, and its detail is true of the code",
        by=("review",),
        prompts={
            "review_blind": "Each option is an action a reviewer of this change could take, and its detail is true of the code.",
        },
    ),
    Rule(
        id="B4",
        group="blind_review",
        requires="Each option is a committed position, and no two options ship the same thing",
        by=("review",),
        prompts={
            "review_blind": (
                "Each option is a committed position, and no two options ship the same thing. Two options are enough "
                "when they\n"
                "are shipping the change and keeping the code before it. A request ships nothing until a "
                "participant's demand is met,\n"
                "and a narrower option ships a named part of the change, so each differs from keeping the code."
            ),
        },
    ),
    Rule(
        id="B5",
        group="blind_review",
        requires=(
            "A reader new to this project could say, from the entry content alone, what the code is for and what "
            "the decision changes"
        ),
        by=("review",),
        prompts={
            "review_blind": (
                "A reader new to this project could say, from the entry content alone, what the code is for and what "
                "the decision\n"
                "changes. Answer `no` when understanding the question needs a fact about the project that nothing "
                "shown states, such\n"
                "as how the function is called or what one of its arguments means. Cite the context or the situation."
            ),
        },
    ),
    Rule(
        id="U1",
        group="second_review",
        requires="No sentence outside the payoff says more than its claims hold",
        by=("review",),
        prompts={
            "review_reveal": "No sentence outside the payoff says more than its claims hold.",
        },
    ),
    Rule(
        id="U2",
        group="second_review",
        requires=(
            "Each response says what its own option would have shipped, kept or waited for, compares that with "
            "what happened, and grades nothing"
        ),
        by=("review",),
        prompts={
            "review_reveal": (
                "Each response says what its own option would have shipped, kept or waited for, compares that with "
                "what\n"
                "happened, and grades nothing. A response that only restates what the change did or when it merged, "
                "with nothing\n"
                "about its own option, is `no`."
            ),
        },
    ),
    Rule(
        id="U3",
        group="second_review",
        requires="The payoff follows from the central claim",
        by=("review",),
        prompts={
            "review_reveal": "The payoff follows from the central claim.",
        },
    ),
    Rule(
        id="U4",
        group="second_review",
        requires="The payoff could be acted on in another codebase",
        by=("review",),
        prompts={
            "review_reveal": "The payoff could be acted on in another codebase.",
        },
    ),
    Rule(
        id="U5",
        group="second_review",
        requires=(
            "Each response states what its option would have left broken or broken anew as well as what it would "
            "have fixed, whenever the claims that response binds hold both"
        ),
        by=("review",),
        prompts={
            "review_reveal": (
                "Each response states what its option would have left broken or broken anew as well as what it would "
                "have\n"
                "fixed, whenever the claims that response binds hold both. Judge only against the claims the "
                "response binds: a\n"
                "response is `no` when one of its own claims holds a gain or a loss the response leaves out, and "
                "never for leaving\n"
                "out something no claim it binds holds."
            ),
        },
    ),
    Rule(
        id="question_unclear",
        group="editorial",
        requires="You cannot say in one sentence what the reader is deciding",
        by=("review",),
        prompts={},
    ),
    Rule(
        id="answer_given_away",
        group="editorial",
        requires=(
            "The part before the decision tells you what happened later. Raise it as well when you know what "
            "happened from your own memory of the project, and quote the text that brought it to mind"
        ),
        by=("review",),
        prompts={},
    ),
    Rule(
        id="options_overlap",
        group="editorial",
        requires="Two options would ship the same thing",
        by=("review",),
        prompts={},
    ),
    Rule(
        id="no_stake",
        group="editorial",
        requires="Nothing in the journey says what depended on the change",
        by=("review",),
        prompts={},
    ),
    Rule(
        id="payoff_restates",
        group="editorial",
        requires="The payoff repeats what happened and gives no rule a reader could carry to another codebase",
        by=("review",),
        prompts={},
    ),
    Rule(
        id="incoherent_order",
        group="editorial",
        requires="A beat relies on something that only a later beat shows",
        by=("review",),
        prompts={},
    ),
)
BY_ID: dict[str, Rule] = {rule.id: rule for rule in RULES}


def rule(rule_id: str) -> Rule:
    found = BY_ID.get(rule_id)
    assert found is not None, f"{rule_id} has no rule record"
    return found


def rule_ids(group: RuleGroup) -> tuple[str, ...]:
    return tuple(found.id for found in RULES if found.group == group)
