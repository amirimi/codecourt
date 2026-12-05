# Curator history

Sections 1 and 2 of the curator's rulebook live here: the decisions that shaped it, each with its reason, and the checks it was written against. Section 3 records what the refactor of December 2026 removed, and section 4 holds the plan the first build followed. [The rulebook](curator.md) holds the rules in force and the operating guide, and its other sections keep their numbers.

## 1. Decisions and what changed

The repository moved after both earlier documents were written. `main` at `0152ac25bc095bfcd5a81407510c0e3a53097ee8` (8 November 2026) loads track cases with four ungraded directions, dated Unwind events whose quotes are checked against saved sources, citations by exact text, an optional illustration, and a historical record. It also holds `illustrator/`, a standalone model pipeline with a rulebook, guardians, an independent review and pull-request delivery. No `curator/` package and no `docs/curator.md` existed. The decisions below follow from that state and from the measurements in [section 2](#2-what-was-verified-while-writing-this).

| Earlier proposal | Decision | Reason |
| --- | --- | --- |
| Emit an `EpisodeBundle`, with a partial adapter to a three-answer case that returns `unsupported_projection` for open tradeoffs (31 October) | Keep three records: the episode, a journey plan, and the case folder an adapter renders from the plan for the loader on `main`. The evidence bundle is a file inside the case folder | The loader no longer has a correct answer, so an open tradeoff fits it. The plan stays apart from the case format, so a later format, or a journey the four directions cannot carry, changes an adapter and nothing upstream of it |
| Five curator tables in the production PostgreSQL, with leases (31 October) | A standalone `uv` package beside `illustrator/`, a content-addressed file store, and one writer at a time | The app container has no route to the internet and executes nothing. A schema migration deploys while someone watches. Cases are read from files at start, so nothing the curator stores is needed at serve time. Leases solve contention between workers, and the design has one scheduler |
| Retrieve, interpret with the model, then reproduce a scoped behaviour last (31 October, M1 then M2) | Evidence first. No model request is made for a candidate until the deterministic evidence its family names is in the store. For F1 and F2 that is a discriminating probe whose behaviour is attributed to the reviewed change, and for F3 the discriminating probe alone | A probe run costs about a second and no tokens ([section 2](#2-what-was-verified-while-writing-this)). It removes most candidates before any spend. A family without runnable behaviour meets the same rule with the evidence it names |
| Promote a relationship when a source says so, when lineage corroborates it, or when a reproduction establishes it, with blame as ancestry evidence (both documents) | Behavioural attribution: walk the commit graph back from the fix and find the commit whose probe value differs from every parent's | Blame finds who last touched a line. The walk finds the commit where the behaviour began, and it was demonstrated on the Requests episode |
| A numeric rubric, four dimensions scored 0 to 2, admit at 5 of 8 (31 October) | Named gates for truth, each tied to a piece of evidence, and a separate quality record. No score | The 31 October text called the threshold a policy hypothesis. A gate either holds or names what is missing. Whether a true journey is worth reading is a different question, answered in [section 11](curator.md#11-journey-quality) |
| Recover historical issue and comment text for every cut, the plan's largest stated risk (31 October) | Before a decision a journey shows git objects, the pull request's title as of the cut, and a short situation written from the admitted view. Discussion text is quoted only after the decision | Git objects are immutable and the title's history is in the timeline. The text whose history is hard to recover is no longer needed where time matters |
| Generate text with full hindsight, then validate what the earlier prompt may show (Phase 2 as a risk, 31 October as a rule) | The stage that writes anything shown before a decision receives only the admitted view. Its input manifest is checked against the cut | Isolation by construction can be tested. A filter over hindsight text cannot be shown complete |
| "Keep raw code intact. Excerpt at declared boundaries" (Phase 2) | Elision only, at the granularity of whole module statements and class members, checked mechanically against the upstream blob | Three of the four existing Requests cases already satisfy the check and one does not ([section 2](#2-what-was-verified-while-writing-this)) |
| Factual sentences from fixed templates, free prose later (Phase 2) | Free prose in the loader's bounded slots, with numbers, dates and references entered only as placeholders, every sentence bound to claims, and an independent review | The slots are at most 320 characters and two sentences. Placeholders make a wrong date or number impossible to write, and they keep the voice the existing cases have |
| An immutable catalog with atomic activation (both documents) | A pull request per batch, merged by the curator after CI in auto mode | `main` already deploys on every passing push. The illustrator already delivers by pull request, which is the shadow mode unchanged |
| Two experienced engineers calibrate on 12 development and 20 held-out candidates (31 October) | One auditor, the owner, on a fixed checklist, with the reference episode as an automated test and a shadow run of ten journeys before auto mode | A second engineer is not available. The checklist and counts are in [section 13](curator.md#13-publication-audit-and-withdrawal), and a second auditor can be added without changing anything else |

These parts of the earlier documents stand unchanged: evidence, interpretation and what is shown at a moment are stored apart; a source says what someone stated and never by itself that the statement is true; merge, rejection and revert are events and never ground truth for a reader's reasoning; every snapshot is immutable and addressed by hash; model replay uses recorded responses; GitHub requests are serial per credential; there is no agent swarm, vector index, graph database or general crawl; a candidate that cannot meet its gates abstains.

The supplied `curator.md` that Phase 2 audited was not available when this was written. Its rules are known here only through Phase 2's table.

Rulebook version 2 changed four things in version 1. None of them changes what milestones M0 through M6 deliver.

- A journey plan sits between the episode and the case folder, and the case format is an adapter ([section 9](curator.md#9-planning-the-journey)).
- Families are records that name their own evidence and gates. Probes and attribution are the evidence of F1 and F2 and no longer a condition on every journey ([section 3](curator.md#3-families), [section 10](curator.md#10-gates)).
- Admission rules that dropped a candidate for an incidental reason are gone or became recorded signals: the minimum changed-line count, the report's author, the two-control minimum, the untested-input condition, the project's own tests agreeing, and the missing track.
- Journey quality is evaluated apart from fidelity, with its own record ([section 11](curator.md#11-journey-quality)).

Rulebook version 3 changed six rules after the first 37 development builds gave no complete pair. Thirteen stopped `over_capacity` and eleven `predates_window`, both on the introducing change, and about nine were refused at a prose review.

- A repair, F3, is built from a fix alone when its pair cannot be ([section 3](curator.md#3-families)).
- F2 takes F3's wording of B1 and F3's word list for T4, because the failure it follows is already shown ([section 9](curator.md#9-planning-the-journey)).
- An excerpt whose evidence is tests may leave out unchanged stretches inside a member, each marked ([section 8](curator.md#8-from-episode-to-cut), gates C1, C2 and C7).
- A refused sentence is repaired alone, and after two rounds takes a template built from its claims ([section 9](curator.md#9-planning-the-journey)).
- The attribution window is 48 months.
- The unseen run waits for three passing journeys on the development profiles, and counts journeys of any enabled family ([section 15](curator.md#15-acceptance)).

Rulebook version 4 changed seven rules after the owner read a standalone repair, attrs 675, that passed every gate. It took 15 minutes, never said what it asked, hid its enclosing signature, and revealed only merge dates. The plan is `specs/curator-rulebook-4.md`.

- Candidates start from one function's history, ranked from git alone, and never from a fix ([Lineage and tables](curator.md#lineage-and-tables)).
- One family, `lineage`, replaces F1, F2 and F3, with the fallback chain, gates C3, E9 and E10, the walk, the 48-month window and the `alternative_voiced` signal ([section 3](curator.md#3-families)).
- Every behaviour change gets a trajectory by fixed rules: `reverted`, `fixed`, `changed_again`, `held` or `unknown`. A change that was fixed or reverted is framed by the lineage family, and a change that held by the held family under the selection rule in [section 3](curator.md#3-families). Every other change stops with its trajectory as the reason before any model request.
- Every option's response binds an observation, an absence or a quoted position, and gate R1 refuses one that states only a merge or a release ([section 10](curator.md#10-gates)). The fallback templates follow.
- The entry gains a context of at most three sentences on what the code is for and how callers reach it, and the blind review gains B5 ([section 9](curator.md#9-planning-the-journey)).
- LiCode's diff keeps every enclosing signature in view, so the patch a case serves spans each file whole.
- A model job key hashes only `policy.yaml`'s `model` section.

## 2. What was verified while writing this

These checks ran on 13 November 2026 against a blobless clone of `psf/requests` and the LiCode fixtures. They used git only. The GitHub REST and GraphQL APIs and the public events archive could not be reached from the session, so the review timestamps the 31 October plan recorded are repeated here unverified and marked so.

| Question | Result |
| --- | --- |
| What does a full-history clone cost? | `git clone --filter=blob:none --no-checkout` took 1.3 s and 3.9 MB for 6,496 commits. It grew to 14 MB after tags and the blobs these checks read |
| Can a commit from before a force-push be read? | `3fbdd888a6406108edcf0633637dac8cbff757bc`, the first reviewed commit of pull request 4718, is contained in no ref (`refs/pull/4718/head` is `857e9b7a`). The partial clone fetched it by hash on demand |
| What are the real bases? | The merge of 4718 is `c45d7c49ea75133e52ab22a8e9e13173938e36ff` with parents `dd754d13` and `857e9b7a`. The parent of 4851's head `ea9436a5` is `7c812e919b3cd3267c2159be96ad63fff3dd1260`, 41 commits after `dd754d13`. The fixture `redirect-auth-default-ports` records `857e9b7a` as its base |
| Does that fixture's base change what a reader sees? | No. Between `857e9b7a` and `7c812e91`, `requests/sessions.py` changed in a comment, a docstring and `__getstate__`. Every shown member is byte-identical, and all nine probes return the same values at both |
| Are the existing adapted cases elision-only? | `redirect-auth-root-uri`, `redirect-auth-default-ports` and `shared-ssl-context`: every line of every before and after file appears in order in the upstream blob. `netrc-hostname-lookup`: 17 of 25 lines do not, because it folds the file search into a `find_netrc_file()` that never existed upstream, as its provenance note says |
| Can the behaviour be reproduced without installing anything? | Yes. `rebuild_auth` and `should_strip_auth` were cut from each blob by AST and executed with `urlparse` and that revision's `DEFAULT_PORTS`. Nine probes at five revisions ran in 0.9 s |
| Does the walk find the introducing commit? | Yes. From `7c812e91`, the same-origin strip and the downgrade strip both trace to `3331e2aecdbf575dd60abef4df79c52d78610a83`, the first commit of pull request 4718, in 29 commits probed and 1.7 s. The keep on a same-origin redirect traces to `ea9436a5` |
| Do the release notes at the tags hold the quotes? | `v2.20.0` is `bd840450c0d1e9db3bf62382c15d96378cc3a056` and `v2.20.1` is `6cfbe1aedd56f8c2f9ff8b968efe65b22669795b`. `HISTORY.md` at each tag holds the sentence the fixtures quote. The fixtures link `blob/main/HISTORY.md`, which can change |

The probe table is the reference for the acceptance test in [section 15](curator.md#15-acceptance). `strip` means `rebuild_auth` deleted `Authorization`.

| Probe, old URL to new URL | `dd754d13` | `3fbdd888` | `857e9b7a` | `7c812e91` | `ea9436a5` |
| --- | --- | --- | --- | --- | --- |
| `https://example.com/a` to `https://other.org/b` | strip | strip | strip | strip | strip |
| `https://example.com/a` to `http://example.com/b` | keep | strip | strip | strip | strip |
| `http://example.com/a` to `https://example.com/b` | keep | strip | keep | keep | keep |
| `http://example.com:80/a` to `https://example.com:443/b` | keep | strip | keep | keep | keep |
| `https://example.com:443/a` to `https://example.com/b` | keep | strip | strip | strip | keep |
| `http://example.com/a` to `http://example.com:80/b` | keep | strip | strip | strip | keep |
| `https://example.com:8443/a` to `https://example.com/b` | keep | strip | strip | strip | strip |
| `http://example.com:443/a` to `http://example.com/b` | keep | strip | strip | strip | strip |
| `https://example.com/a` to `https://example.com/b` | keep | keep | keep | keep | keep |

The four rows the fix adds to the project's own test, such as `https://example.com:443/foo` to `https://example.com/bar`, were run the same way: all four strip at `857e9b7a` and `7c812e91` and keep at `ea9436a5`, and the eight older assertions in that test give the same values at all three.

Two things in the table were not in the earlier documents. The same-origin strip that issue 4850 reported is present in the first reviewed commit of June 2018 and in every later revision of the pull request, through a review that discussed ports. And the first reviewed commit stripped `Authorization` on the upgrade from `http` to `https`, which the final revision keeps, so the review's main disagreement is itself a behaviour difference between two retrievable revisions.

The same rules show a leak in the hand-written `redirect-auth-root-uri`. Its `requirements` view tells the reader before the call that "A redirect that stays on the same origin keeps Authorization", and its `narrow` direction is "Treat default ports as equal first". Both state the later fix. The 31 October plan flagged the note. Under [section 10](curator.md#10-gates) the note fails C1, because its lines are in no upstream blob, and the direction fails T3, because "default port" occurs in the fix's commit message and in nothing a reviewer of pull request 4718 could have read.

## 3. What the refactor removed

On 5 December 2026 the owner set LiCode in maintenance mode, and `specs/curator-refactor.md` turned the curator into a pipeline that adds new challenges and never edits the catalogue on `main`. Five things went with that.

- **Auto mode.** It would have merged a delivery once CI passed, after a family qualified on ten audited shadow journeys and a profile on three of its own. Nothing ever qualified, and every delivery is now a pull request the owner merges or closes. `modes`, `auto_qualified` and `auto_episodes_per_week` left `policy.yaml`, and an `unsure` second review passes P8 and heads the pull request.
- **Delivery blocks on editorial flags and templated responses.** Every challenge written on 22 November carried a flag, and three rebuilds of the reference from the same inputs raised flags twice and none once. Both now head the pull request as review notes.
- **Updates to delivered cases.** A rebuilt case whose key `main` held replaced that folder whole. Delivery now refuses it with `case_exists`, writes new cases outside every track `main` holds, and stops a branch that changes any other existing file with `touches_catalogue`.
- **Revision and correction of published cases.** A later discovery is the owner's to act on.
- **Reader figures and `curator audit`.** Neither was built.

## 4. The first build plan

The rulebook's section 18 held this plan until the refactor. The milestone and probe labels the rulebook still uses point here.

The coordinator freezes the contracts and captures the reference episode's responses. Four workers then build against the same files in parallel, the coordinator joins them, and publication comes only after the unseen run. M0 through M6 build F1, F2 and F3 and nothing else.

| Milestone | Work | Done when |
| --- | --- | --- |
| M0 | `contracts.py` with the plan and family records, the registry holding F1 and F2, `policy.yaml`, the Requests profile, the abstention reasons, golden captures of every response the reference episode needs, and probes P1 to P3 below | The contracts load the golden files, P1 to P3 have recorded answers, and the stub-family test of [section 15](curator.md#15-acceptance) passes against hand-built records |
| M1 | Store, sources, the harness (A1), the sandbox, probe proposal from test diffs, attribution, `assemble`, discovery, the four profiles of the unseen run, then probe P4 | From the seed alone and offline, the reference table, attribution, relationships, events and releases match [section 15](curator.md#15-acceptance), and P4 has a recorded answer |
| M2 | `cut`, `distil`, the F1 and F2 skeleton, `frame`, `reveal`, both reviews, `validate`, the signals and the editorial read, the `licode_case` adapter, `write` | The two reference plans validate and render into a scratch copy of the fixtures from which the two hand-written redirect cases were removed, so K1 does not drop them. The cases pass `check_fixtures`, and each mutation test in the table fails its gate |
| M2b | Rulebook 3 on the development profiles: F3, hunks inside a member, repair by slot with fallbacks, the 48-month window, and the two asynchronous development profiles | Two replays with no model report how many of the 53 discriminating development fixes fit as F3, how many of them stop with `no_report`, and how many of the 13 size stops fit with hunks. Every rulebook 3 prompt change is made before the reference pair is recorded again, once. Then, with policy and prompts frozen, development yields three passing journeys from two repositories, a pair counting as one. After the first 10 journeys composed under rulebook 3, the build stops and reports the pass count, the cost per composed journey, and the refusals by slot, and spends nothing further when none of the 10 passed. Development model spend is capped at 20 US dollars in all, the unseen run keeps its own 15, and an episode keeps its 1.50 |
| M3 | The unseen run, after M2b | The run's report exists and meets its condition, or expansion stops with the report |
| M4 | A2, A4, A5, `deliver` in shadow mode, the workflow, the publish token, then probe P5 | A shadow pull request holding one unseen pair passes CI with no hand edit, the pair loads on the local site, and P5 has a recorded answer |
| M5 | A3, the fidelity audit and human reading records, reader figures, withdrawal, revision | A case is read, audited, withdrawn and revised on the local stack with a kept call still readable |
| M6 | Auto mode for the lineage family on the profiles that meet the conditions of [section 13](curator.md#13-publication-audit-and-withdrawal) | A journey is merged and deployed with nobody acting |
| M7 | Further families from [section 3](curator.md#3-families), each with its record, evidence builder, skeleton and an acceptance table added to this file first. The second sandbox tier, probes from reports and from the model, A6, `archive_event`. A second adapter or an app change, when a family's plans do not fit `licode_case` | Each passes its own acceptance table and starts in shadow |

| Worker | Owns | Builds against |
| --- | --- | --- |
| Coordinator | `contracts.py`, `families.py`, `policy.yaml`, profiles, `cli.py`, `commands.py`, this file, CI, every change under `app/` and `frontend/` | Everything |
| A, store and sources | `adapters/store.py`, `github_rest.py`, `github_graphql.py`, `git_objects.py`, `services/fetch.py`, `discover.py` | The golden captures |
| B, evidence | `app/evidence_harness.py` with the coordinator, `curator/sandbox/`, `adapters/sandbox.py`, `domain/attribution.py`, `services/observe.py`, `assemble.py` | Blobs from the golden clone |
| C, planning | `domain/cut.py`, `elision.py`, `plan.py`, `prose.py`, `adapters/model.py`, `services/compose.py`, `prompts/` | A frozen `Episode` file for the reference episode, and recorded model replies |
| D, validation and delivery | `domain/gates.py`, `services/validate.py`, `evaluate.py`, `adapters/licode_case.py`, `write.py`, `publish.py`, `audit.py`, `adapters/forge.py`, `tests/acceptance/` | Hand-built valid and invalid plans, never C's output as its oracle |

A to D start after M0. B and C use an in-memory store until A's lands. No worker changes a contract. A needed change goes to the coordinator, who changes the contract, this file and the golden files together.

### The feasibility probes

Each probe answers one question that could not be settled from git, and each has a behaviour that holds until it is answered. P1 to P3 need only the GitHub APIs and the events archive, so M0 answers them. P4 needs the harness, the sandbox, probe proposal and discovery, so it runs as the last step of M1, and its answer decides, before M3 starts, whether the second sandbox tier moves ahead of the unseen run. P4 records counts and reasons only: no harness rule changes in response to a P4 failure before the unseen run, so the four repositories stay unseen by the rules. P5 needs the publish token, which exists from M4, and it gates only M6.

| Probe | Question | Until answered | If the answer is no |
| --- | --- | --- | --- |
| P1 | Does `userContentEdits` return the text of each edit for bodies and comments edited since 2018? | `edit_history` is off. Edited text is `unknown` | It stays off. Nothing shown before a decision depends on it |
| P2 | Do reviews and review comments on old pull requests still carry `commit_id` and `original_commit_id` that git can fetch? | F1 and F2 do not need them. They use merge parents | A family that cuts at a review revision is limited to pull requests where they do |
| P3 | Does the public events archive hold the body of an issue or comment as of each event, under the repository's earlier names? | `archive_event` is off | It stays off |
| P4 | How many of 100 fixes with tests in the four unseen repositories have a target the harness can reach? | Unknown yield | Below one in five, the second sandbox tier moves ahead of M3 |
| P5 | Does a pull request opened with the publish token start CI, and can the curator read that run's conclusion for the pushed commit? | Shadow mode only | Auto mode waits for a token that can |
