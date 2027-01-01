# Curator

Rulebook version: 4

The curator reconstructs an engineering episode from a project's public history, plans a journey through it, and renders that plan as CodeCourt track cases with their evidence. A run searches a repository for merged pull requests that a later pull request fixed or reverted, observes each such pair's behaviour table, takes each behaviour change that the later pull request undid as a seed, fetches and snapshots its sources, assembles the episode, plans the journey from typed claims, validates every gate in this document, renders the plan through the adapter for the current case format, and opens a pull request for the owner to read. A candidate that fails a gate is dropped with a machine-readable reason, and nobody repairs it by hand.

The family it builds is a change that one function's later history undid. Its evidence is executable: the curator runs the project's own code at every revision that changed the function, and a challenge exists only where a later revision flips what the change did, or reverts it. Later families rest on other evidence, and [section 3](#3-families) says what the architecture keeps open for them.

The rules here supersede the 19 October Phase 2 text and the 31 October curator plan wherever they differ. [The curator's history](curator-history.md) records each difference with its reason, in its section 1, and the checks the reference build rests on, in its section 2. Sections keep their numbers, so the rules start at section 3. An implementation agent builds what is written here and changes this file in the same pull request when a rule has to change.

## Terms

| Term | Meaning |
| --- | --- |
| Episode | The connected history the curator reconstructs around one seed: pull requests, issues, reviews, commits, releases, the relationships between them, and the evidence gathered about them |
| Journey plan | What a reader goes through in one episode: beats in order, what each shows and when, the actions offered, and any decision. It names no screen and no file format |
| Journey | One plan as a reader meets it. In the current app that is one case and its Unwind |
| Adapter | Code that renders a plan into one application format. `codecourt_case` renders the case folder that `app/practice.py` loads |
| Track | An ordered list of journeys in one language, as `app/practice.py` already defines it. The curator fills each of its tracks from one repository |
| Cut | One point in an episode where a reader may take a position: the subject they take it on, the revisions it compares when it shows code, and the moment after which nothing may be shown before the decision |
| Family | A class of journey defined by the evidence its central claim rests on. A family is one record in a registry and is enabled for publication on its own |
| Probe | One input to one function, with the output observed at one or more pinned revisions. The evidence of the first families |
| Shadow delivery | The one way a challenge reaches CodeCourt: a pull request the owner merges or closes |

## 3. Families

A family is one record in `curator/domain/families.py`. It names the kinds of evidence its central claim may rest on, the evidence builders that run before any model request, how its cuts are chosen, the skeleton of its plan, and the gates it adds to the universal ones. The pipeline reads the registry and holds no family name in its own code. Adding a family adds a record, its evidence builder, its skeleton and its acceptance table, and leaves the stages, the store, the contracts and the adapter as they are.

Three families are built. A change's trajectory picks `lineage` or `held`, and a review comment that a pull request answered with a change picks `revised`. They are where the work starts, and they do not bound what the curator may produce.

| Family | Seeded by | The reader meets | The central claim rests on |
| --- | --- | --- | --- |
| `lineage`, a change one function's history later undid | `fixed`, `reverted` | A change as it was merged, with a context on what the code is for | An observation: rows of the function's table that flip at the change and flip again at a later change, or a later commit that reverts the change |
| `held`, a change one function's history kept | `held` | The same | An observation: rows that flip at the change and keep their value through every later change to the newest one |
| `revised`, a change its review corrected | `revised` | The change as one reviewer saw it, before it merged | An observation: a test of the merged version that passes at the pull request's base, fails at the commit the reviewer commented on, and passes as merged |

A seed is one behaviour change with its consequence, read from the table in [Lineage and tables](#lineage-and-tables). The journey's cut is the pull request that holds the change's commit, compared with its own base. The consequence's pull request is cut too, with the journey's cut as its prerequisite, so the evidence gates can compare the two. That second cut is never composed, and the consequence becomes a challenge of its own only when a still later change undid it. A function's challenges form one journey in commit order, and a journey of one challenge is allowed.

A held seed is the change's own pull request, and its one cut has no consequence beside it. A held challenge ends with the change merged and nothing after it, which gives the reader little to learn, so the catalogue keeps only a few. A held change becomes a seed only when three things are true. It outlived something: a later change to the function ran on it, or it is the newest change and was committed at least 90 days before the run's clock. Its pull request carries a judgement a reader can test: a review or comment written before the merge by someone other than the author and no bot, or a test diff that rewrites an existing assertion. And the whole catalogue in the tree, every repository and every hand-written case counted, holds fewer than seven held cases. A case counts as held when its record's outcome is `merged`.

A revised seed is one review comment, named to `curator build` as `<path>::<function>@pr<number>#r<comment>`. The build reads the comment and the commit it was written on, runs the merged version's tests at the pull request's base, at that commit and at the merged head, and stops with `no_discriminating_probe` when no test breaks at the commit and passes as merged. The reader decides at the moment of the comment. The comment, everything sent in the same review and everything written later are kept back until the decision. A person picks the comment, because code cannot tell an objection to behaviour from a remark on style. The family starts disabled in `policy.yaml`, and the owner enables it after judging its first challenge.

Rulebook 3 built F1, the change, and F2, the correction, from a fix seed, with F3, a lone repair, when the pair could not be built. The owner read an F3 that passed every gate and could not tell what it asked, and its reveal restated merge dates. Rulebook 4 deleted all three. The lineage family covers what F1 showed, finds it without walking back from a fix, and has no time window.

### What the registry must be able to hold

None of the situations below is built in M0 through M6. Each is listed with the evidence that would warrant its central claim, to show that none of them needs a probe and that the contracts in [section 5](#5-contracts) already carry what it needs.

| Situation | The central claim would rest on | How its plan differs |
| --- | --- | --- |
| Kept as proposed, a constructive approval | Observation or structural: the change's own tests fail at its base and pass at its head, and its members are unchanged on the default branch after a stated interval. Recorded: no corroborated correction | The reveal confirms what was accepted |
| Justified complexity, an architectural tradeoff | Attributed: the constraints and positions participants stated, each quoted. Structural: what the code does to meet the constraint | The options are positions participants held. None is confirmed. The reveal shows what was chosen and what it cost |
| Evolving requirements | Recorded and attributed: two dated versions of a stated requirement, and the change that followed | More than one cut. Later beats disclose the changed requirement |
| A multi-stage decision | Any of the above, stage by stage | Several decisions in order, each with its own boundary |
| A situation with no decision | Recorded, structural or attributed | Entry, exploration and reveal, with no decision beat |

Two limits apply to those rows today. The `codecourt_case` adapter shows a plan with exactly one decision of two to four options, so a plan with none or several validates and stays unpublished until an adapter or the app can show it. And a family is enabled only after its own acceptance table is added to this file, and it starts disabled.

### Limits of the first build

A profile's `language` is Python or Go. The harness runs Python alone, so every row of a Go table is one of a change's own tests, run on the second tier.

Out of scope: cases written for CodeCourt without a real change; drawing, which stays with the illustrator; and the model-subject experiment Phase 2 describes, which can read a journey's files and bundle without anything further from the curator.

## 4. Architecture

A run passes through four trust zones in order: collect, sandbox, compose, publish. Each zone is a separate process with its own credentials, and data crosses between them only as validated files in the store.

| Zone | Does | Holds | Never has |
| --- | --- | --- | --- |
| Collect | Discovers seeds, reads the GitHub APIs and git, snapshots sources | A read-only GitHub token for public data | The model key, the publish token, any upstream code in execution |
| Sandbox | Runs probes on upstream code in a disposable container | Nothing | Any credential, any network during a run, a writable source mount |
| Compose | Builds cuts, plans the journey with the model, validates, renders the case folder | The model key | The publish token, upstream code in execution |
| Publish | Runs CodeCourt's fixture check and tests, renders cards, opens and merges the pull request | A token that can write contents and pull requests in this repository only | The model key, upstream code in execution |

The curator is a worker inside this repository, started on a schedule or by hand. Nothing runs between runs, and no service is deployed.

### Three records

Work moves through three representations. Each is written by one layer and read by the next.

| Record | Holds | Written by | Knows nothing of |
| --- | --- | --- | --- |
| `Episode` | What happened: versions, relationships, events, and the evidence a family gathered | `fetch`, `assemble` and the family's evidence builders | Readers, prose, any format |
| `JourneyPlan` | What a reader goes through: beats, what each discloses and when, actions, decisions, and prose bound to claims | `plan` | Files, screens, the four directions |
| Case folder | What the app loads today | The `codecourt_case` adapter | Anything a later format needs |

The gates of history, time and prose are checked on the episode and the plan. Only the adapter's own gates read the case folder. A second application format is a second adapter over the same plans.

### Package

`curator/` is a `uv` project at the repository root, laid out as `illustrator/` is. It never imports `app`. It is given a CodeCourt checkout as `--codecourt` and reads it only through `app/case_contract.py`, which it loads by path. The contract names the case format version, the slot limits, the sentence counting rules, the evidence harness, the fixture check and the delivery tests. The curator reads and writes fixture files and runs CodeCourt's own checks as subprocesses, so CodeCourt decides whether a draft is acceptable.

```text
curator/
  pyproject.toml
  curator/
    policy.yaml                  budgets, enabled families, model, prices
    profiles/<owner>-<repo>.yaml one repository profile each
    domain/     contracts.py families.py rules.py runs.py plan.py placeholders.py elision.py cut.py budget.py outcome.py ...
      gates/    context.py central_claim.py sources.py code_excerpts.py timeline.py prose.py catalogue.py family.py
                adapter.py registry.py, one module per rule group
    adapters/   store.py github_rest.py github_graphql.py git_objects.py model.py sandbox.py tests_sandbox.py go_sandbox.py codecourt_contract.py
                codecourt_environment.py codecourt_case.py delivery.py package_data.py
    services/   fetch.py assemble.py lineage.py table.py build.py validate.py evaluate.py write.py deliver.py
                rulebook.py runs.py funnel.py reference.py ...
      compose/  session.py options.py frame.py reveal.py reviews.py repair.py assembly.py plan.py, one module per stage
    commands/   wiring.py building.py records.py and one module per command
    prompts/    frame.md reveal.md review_blind.md review_reveal.md editorial.md, templates rendered by rulebook.py
    sandbox/    Dockerfile run_probes.py tier2/ go/
    cli.py      arguments and dispatch
  tests/        unit tests, golden/ captured responses, acceptance/
app/case_contract.py           the case contract, standard library only, loaded by path
app/evidence_harness.py        the tier-1 harness, standard library only, run by path
```

Dependencies are `httpx`, `pydantic`, `pyyaml` and the repository's own `inference` package, which sends one structured request to a model on the owner's subscription through Pydantic AI. `domain/` holds pure functions and frozen models and imports nothing from `adapters/`. `services/` receives adapters through protocols, so every test runs with fakes and no network.

### Commands

A command that spends or delivers writes a run manifest to the store, which `curator status` prints and `curator replay` rebuilds. Every command that renders, checks or delivers cases takes the CodeCourt checkout as `--codecourt`.

| Command | Does |
| --- | --- |
| `curator lineage <profile> --path <file> --limit <count>` | Ranks the profile's functions by the interest of their history, from git alone. `--path` reads one file and may repeat. `--replay` answers from the store |
| `curator table <profile> <path>::<function> --codecourt <checkout>` | Observes one function's behaviour table on both sandbox tiers and prints each behaviour change with its trajectory. `--replay` answers from the store |
| `curator search <profile>` | Finds the profile's pairs of merged pull requests where the later one fixes or reverts the earlier, as [the correction search](#correction-search) describes, and prints each link, each pair, each mention it dropped with the reason, and the count at each stage. `--replay` answers from the store |
| `curator search --repository <owner/name> --branch <branch> --package-root <dir> --test-root <dir> --language python --since 2019-01-01` | Searches a repository with no profile yet the same way. `--language go` reads a Go repository, to see whether a profile is worth writing. `--package-root` and `--test-root` may repeat, so a package that moved under `src/` can name both its roots |
| `curator scan <profile>` | Settles every pull request the repository merged or closed since `policy.yaml`'s date, as [the scan](#the-scan) describes, and writes each one's outcome, each link and each piece to the store. A stopped scan resumes where it was. `--replay` answers from the store |
| `curator archive <profile> --delete-clone` | Packs a scanned repository into [an archive](#the-archive) and checks that the archive alone gives the whole scan back. With `--delete-clone` it then deletes the clone, its test environments and the package cache |
| `curator screen <profile> --show <piece>` | Drops the pieces of an archived repository that teach nothing, by the rules [the screen](#the-screen) lists, and writes each one's reason. With `--show` it prints that piece's page and changes nothing |
| `curator label` | Serves a page on this machine, at `127.0.0.1:8765`, where the owner labels their share of [the Worth judge](#the-worth-judge)'s gold set. It runs until it is stopped |
| `curator measure` | Asks the Worth judge about every gold piece and checks its answers against the bar in `policy.yaml` |
| `curator judge <profile>` | Asks the Worth judge about each piece the screen left and writes its answers. It refuses a judge that has not met its bar |
| `curator figures` | Counts the store's results into [the figures](#the-figures) behind the Curator dashboard and prints the file's path. `curator scan` and `curator archive` do the same at every step |
| `curator build <profile> <path>::<function> --tree <fixtures> --codecourt <checkout>` | Builds each behaviour change of one function that has a consequence, from the store alone, and writes the cases that pass every gate into the fixture tree. Given a pair as `curator search` prints it, the build tables only the pair's two merge commits and builds only the correction |
| `curator build <profile> <path>::<function> --tree <fixtures> --codecourt <checkout> --live --spend <dollars>` | The same build reading GitHub, running Docker and calling the model, which may cost at most `--spend` US dollars, 3 by default |
| `curator run <profile> --tree <fixtures> --codecourt <checkout> --spend <dollars>` | The development run: searches the profile's corrected pairs, then tables and builds them live, most direct link first, until the spend is used up |
| `curator replay <run> --codecourt <checkout>` | Rebuilds a recorded build from the store alone, from the fixture tree it started from, at the time it read and with the tracks CodeCourt had published then, and checks that it writes the same cases byte for byte |
| `curator status [run]` | Prints the funnel, which counts the stage and reason each function's latest attempt ended at and the challenges delivered, then one line per recent run and per eval. Given a run or eval, prints it in full: its command, spend against cap, model, policy and prompt hashes, each candidate's outcome and reason, each journey's outcome and editorial flags, the cases it wrote, and where each function ended |
| `curator status --bar` | Checks every line of the bar from the run records and eval reports: the latest live eval on the current policy and prompts agrees on outcome, option roles, kept hunks and beats; three delivered challenges from two repositories under one policy and prompts hash, a byte-for-byte replay, their cost, and no cache miss whose prefix changed or that nothing explains. Exits 1 when a line is not met |
| `curator eval <run> --runs <count> --spend <dollars> --codecourt <checkout>` | Rebuilds a recorded build `--runs` times, 3 by default, each from its own copy of the store, replaying the recorded replies at no cost, and compares the builds |
| `curator eval <run> --runs <count> --spend <dollars> --codecourt <checkout> --live` | The same eval with the model called afresh in every build and everything else answered from the copies. Each build may cost at most `--spend` over `--runs` US dollars |
| `curator eval --complete <eval> --spend <dollars> --codecourt <checkout>` | Rebuilds only the eval's builds that spent out, missed the store or met the model's usage limit, at an equal share of a new spend, refusing when the policy, prompts or model changed |
| `curator eval --against <earlier> <later>` | Sets two evals of one recorded build side by side, marking each field stable, moved or unsettled, and names the inputs that differ. With either eval incomplete the comparison is marked partial |
| `curator deliver --tree <fixtures> --via claude-code --codecourt <checkout>` | Opens one pull request with the two oldest challenges in the tree that are not yet on `main` or in an open curator pull request, with model-drafted search copy, after CodeCourt's checks pass in a worktree. Nothing merges |
| `curator record reference --codecourt <checkout> --spend <dollars>` | Builds the reference live into the store, reusing every reply it already holds and reading the store's full clone as it stands. The store is then frozen into `tests/golden/reference-build` |

### Reading an eval

An eval rebuilds one recorded build N times. Each build copies the run's store, restores the fixture tree the run started from, and runs the build with GitHub, git and the sandbox answered from its copy and the clock stopped at the store's recording time. With `--live` the copy drops the model's replies, so the model answers afresh. Without it every build replays the recorded replies. Code then compares the builds and writes a report into the store and, as JSON, into `curator/evals/<eval>.json`, which is committed.

Code matches every element across builds by an identity fixed before the model answered: a journey by its seed and family, a decision by its cut, an option by its role, a beat by its skeleton id, a slot by its name, a claim by its id, a citation by its version, and a gate by its rule id. Each complete build is compared with the first complete one.

| Report part | What it holds |
| --- | --- |
| Builds | Each build's state, its attempt, its run, its spend, its cost and cache figures by stage, and its cache misses with their causes. A build is complete, spent out with the stage it stopped at, a store miss with the question the store could not answer, or limited with the time the model's usage limit resets. No build starts after a limited one |
| Differences | Each difference with its build, its field, its kind (`added`, `removed`, `changed`, `reordered`, `narrowed`, `widened`), both values, and whether it decides the verdict |
| Quality | Per build, the templated slots, the editorial flags, the refusals by gate or review rule, and the model requests by stage |
| Inputs | The source run, N, whether the model was live, the policy and prompt hashes, and the model |
| Verdict | `incomplete` when any build did not complete, `disagree` when a deciding difference remains, `agree` otherwise |

An added or removed option, beat, slot, claim or cited version decides the verdict, and so does a changed outcome, stop, gate result, templated slot, editorial flag kind or kept hunk. The same version cited at other lines, a new order and a different sentence count are reported and decide nothing. Phrasing is never compared, and the slot texts sit beside the differences for reading.

A request misses the prompt cache when it writes cached tokens for a block an earlier request of the same build already sent. A block is a stage's rules, with the brief of one plan's cut and family for a stage that repairs. Code compares the miss with the latest earlier request that sent the block and gives it one cause: `prefix_changed` when the block's bytes differ, `provider_changed` when another provider served that request, `lifetime_lapsed` when more than five minutes passed since it, and `unexplained` otherwise. `curator status` shows each run's requests by provider, its cache figures and its misses the same way.

`--against` reads two evals of one source run. A field both evals held at one value is stable when the values match and moved when they differ, and unsettled when either eval varied within itself. Three builds can show that two configurations differ, never why, so the report names the inputs that differ and claims no cause. When either eval is incomplete the comparison is marked partial. Its header names each eval's complete builds and the state of each other build, each field stands on the complete builds alone, and a partial comparison meets no line of the bar. An eval with no complete build is refused.

### Where it runs

The commands run on the owner's machine, and `flock` on `$CURATOR_HOME/lock` keeps one writer. `.github/workflows/curator.yml` runs the offline suite for every change under `curator/`, to the case contract, to the harness, to `requirements.txt` and to this file. It spends no money and reaches no network beyond installing packages. No scheduled run exists yet.

### Store

The store is a directory, `$CURATOR_HOME`, with content-addressed objects and append-only JSON Lines journals. It has no database. One episode holds at most 300 artifact versions, so a journal read into memory is enough.

```text
$CURATOR_HOME/
  objects/<aa>/<sha256>         raw bytes, exactly as fetched
  versions.jsonl                one ArtifactVersion per line, appended
  seeds.jsonl                   one Seed per line, with its latest state
  runs/<run_id>/manifest.json   RunManifest
  runs/<run_id>/jobs/<key>.json one stage result per job key
  runs/<run_id>/calls.jsonl     every request sent to the live model: its cached block, provider, cache figures and cost
  bundles/<sha256>.json         every bundle that passed validation
  plans/<sha256>.json           every plan that passed its gates, rendered or not
  audits.jsonl                  fidelity audits and human readings
```

For unattended runs the directory is a clone of the private repository `codecourt-curator-store`. Each job pulls before it starts and pushes when it ends, and a push that is not a fast-forward stops the run, which is the second guard against two writers. Objects named by a published bundle are kept for good. Objects named only by runs older than 90 days are removed by `curator status --collect`, and the repository is rewritten to one commit when it passes 1 GB.

The store is reached through one protocol with five operations: `put_object(bytes) -> sha256`, `get_object(sha256) -> bytes`, `record_version(ArtifactVersion)`, `versions(filter) -> Iterator[ArtifactVersion]`, and `commit_job(run_id, key, result)`, which writes to a temporary name and renames. Moving the store to object storage later replaces one adapter.

### Jobs and replay

A job key is the SHA-256 of the stage name, the hashes of its inputs in a canonical order, the hash of `policy.yaml`'s `model` section, the prompt file's hash and the model identifier. A stage first looks for its key under any run and reuses the stored result. A model reply is stored as the bytes received. Every request sent to the live model is journalled with the block its cached prefix holds, that prefix's SHA-256, the time it was sent, the provider that served it and its cache reads and writes, and the run's manifest carries the journal. A request that fails after it was sent is journalled with how it failed. It is charged at the usage its reply reported, or at its reservation when the reply reported none, as a timeout does. The charge counts against the episode's budget and `--spend`. A run that stops resumes from the last committed job, and `replay` needs nothing but the store.

## 5. Contracts

`curator/domain/contracts.py` holds these models. All are frozen, carry `schema_version: 1`, and refuse unknown fields. A value that is not known is `None` with a reason beside it, never a default. `Frozen` is the base model the illustrator defines in `domain/frozen.py`, and `Json` is any JSON value.

```python
class ArtifactVersion(Frozen):
    id: str                       # "av_" + first 16 hex of sha256(provider, repository, kind, native_id, version_key)
    provider: Literal["git", "github", "archive", "web"]
    repository: str | None        # "psf/requests", the name on the day it was fetched
    kind: Literal["commit", "blob", "tag", "pull", "issue", "issue_comment", "review", "review_comment",
                  "timeline_event", "advisory", "document"]
    native_id: str                # a hash, "sessions.py@<commit>", a number, a comment id, a URL
    version_key: str              # the hash for git, sha256 of the body for text, "edit:<time>" for a recovered edit
    url: str                      # the address a reader opens
    author: str | None            # a login. Never rendered in anything a learner reads
    agent: Literal["none", "platform_agent", "self_reported", "unknown"]
    object_sha256: str
    text_sha256: str | None       # of the normalised text, for kinds that hold text
    created_at: datetime | None   # as the source states it
    edited_at: datetime | None
    fetched_at: datetime
    available_by: datetime | None # the earliest moment this exact version is proven to have existed
    availability_basis: Literal["git_object_at_event", "never_edited", "edit_history", "archive_event",
                                "quoted_by", "unknown"]
    availability_refs: tuple[str, ...]   # ids of the versions that prove it
    complete: bool                # every page was read
    use: Literal["excerpt", "quote", "metadata_only"]
    license: str | None           # an SPDX identifier, or the policy class that set `use`


class EvidenceRef(Frozen):
    version_id: str
    start: int                    # character offsets into the normalised text, or 1-based lines for a blob
    end: int
    sha256: str                   # of the selected text, so a citation resolves to stored bytes


class Relationship(Frozen):
    source: str                   # version ids
    target: str
    kind: Literal["references", "closes", "contains", "reviews", "introduces", "corrects", "reverts", "releases"]
    state: Literal["explicit", "corroborated", "proposed", "rejected"]
    method: Literal["timeline", "closing_keyword", "commit_message", "ancestry", "behaviour", "tag_contains"]
    basis: tuple[str, ...]        # EvidenceRef hashes or observation ids


class Probe(Frozen):
    id: str
    target: str                   # "requests/sessions.py::SessionRedirectMixin.rebuild_auth"
    args: tuple[Json, ...]        # literals, and {"$ns": {...}} for an object with attributes
    self_attrs: dict[str, Json]   # attributes set on the instance for a method. Empty for a probe from a test
    read: str                     # "return", or an expression over args such as "'Authorization' in args[0].headers"
    asserted: Json | None         # what the test it came from asserts. Read only as a quality signal
    origin: Literal["test_diff", "report", "generated"]
    origin_ref: EvidenceRef | None


class Observation(Frozen):
    id: str
    probe_id: str
    revision: str                 # a 40-character commit, or "excerpt:<file sha256>"
    outcome: Literal["value", "raised", "absent", "unharnessable", "harness_error", "timeout"]
    value: Json | None            # the canonical JSON of what `read` gave
    exception: str | None         # the exception's type name
    lines: tuple[int, ...]        # upstream line numbers the run executed in the target's file
    harness_sha256: str
    image: str                    # the sandbox image digest
    repeats: int                  # identical runs in fresh containers


class Claim(Frozen):
    id: str
    kind: Literal["recorded_fact", "observation", "structural", "attributed_position", "absence", "interpretation"]
    text: str                     # for the reviewer and the bundle. Never served
    refs: tuple[EvidenceRef, ...]
    observations: tuple[str, ...]
    event: str | None             # the HistoryEvent this fact comes from
    available_by: datetime | None


class HistoryEvent(Frozen):
    id: str
    kind: Literal["opened", "reviewed", "objected", "revised", "merged", "released", "reported", "disclosed",
                  "reverted", "closed"]
    at: datetime
    at_basis: Literal["api_event", "git_committer", "tag_notes", "advisory"]
    subject: str                  # a version id
    number: int | None            # a pull request or issue number
    release: str | None           # a tag name


class CodeRevisions(Frozen):
    reviewed: str                 # the commit a reader sees as the change
    base: str                     # the merge base of `reviewed` with its target branch
    teaching_base: str            # what the excerpt's before side is cut from. Equal to base unless C3 holds


class Cut(Frozen):
    id: str
    family: str                   # a key in the family registry
    subject: str                  # the version id of what the reader takes a position on: a pull request, an issue, a commit
    code: CodeRevisions | None    # None for a cut that compares no revisions
    boundary: datetime            # nothing later is disclosed before the decision
    boundary_basis: str           # the event id that fixes it
    admitted: tuple[str, ...]     # version ids available by the boundary
    excluded: tuple[tuple[str, str], ...]   # version id and reason
    prerequisite: str | None      # the cut whose Unwind this one may assume


class Episode(Frozen):
    id: str
    profile: str
    seed: str
    versions: tuple[str, ...]
    relationships: tuple[Relationship, ...]
    events: tuple[HistoryEvent, ...]
    probes: tuple[Probe, ...]
    observations: tuple[Observation, ...]
    attribution: Attribution | None   # None for a family that does not attribute by behaviour
    cuts: tuple[Cut, ...]
    horizon: date                 # how far the history was read


class Sentence(Frozen):
    template: str                 # prose with placeholders, as the model wrote it
    rendered: str                 # after placeholders were filled
    claims: tuple[str, ...]


class Exhibit(Frozen):
    id: str
    kind: Literal["code", "view", "quote", "event", "observation"]
    ref: str                      # the id of an Excerpt, EvidenceRef, HistoryEvent or Observation
    disclose: Literal["entry", "on_request", "after_decision"]
    available_by: datetime | None # may be None only when `disclose` is "after_decision"


class Option(Frozen):
    role: str                     # one of the family's option roles
    label: str
    detail: str
    cites: tuple[EvidenceRef, ...]   # the shown lines the detail is true of
    grounding: Literal["proposed_change", "existing_code", "participant", "counterfactual"]
    response: tuple[Sentence, ...]   # shown after the decision. Compares with what happened and grades nothing


class Decision(Frozen):
    id: str
    cut: str                      # the cut whose boundary governs what may be disclosed before it
    question: str | None
    options: tuple[Option, ...]   # two or more. Never graded


class Beat(Frozen):
    id: str
    phase: Literal["entry", "explore", "decide", "reveal", "after"]
    exhibits: tuple[str, ...]     # Exhibit ids, in the order shown
    prose: dict[str, tuple[Sentence, ...]]   # slots such as "title", "situation", "text", "aside"
    event: str | None             # the HistoryEvent a reveal or after beat tells
    cites: tuple[EvidenceRef, ...]   # lines of shown code this beat points at
    decision: str | None          # set on a decide beat


class JourneyPlan(Frozen):
    id: str
    family: str
    episode: str
    cuts: tuple[str, ...]
    exhibits: tuple[Exhibit, ...]
    beats: tuple[Beat, ...]       # in the order a reader meets them
    decisions: tuple[Decision, ...]   # none, one or several
    central_claim: str            # the claim the journey exists to show
    payoff: tuple[Sentence, ...]  # what is worth keeping
    target: str                   # the adapter whose slot limits the prose was written to


class OptionRole(Frozen):
    key: str                      # "accept" for the lineage family
    response_claims: frozenset[str]   # the claim kinds a response in this role may be bound to


class FamilySpec(Frozen):
    key: str
    central_claim_kinds: frozenset[str]   # the claim kinds that may warrant the central claim
    evidence: tuple[str, ...]     # evidence builders that run before any model request, by name
    cut_rule: str                 # the function that chooses the journey's cut
    consequence_rule: str         # the function that chooses the consequence's cut, recorded for the evidence gates and never composed
    skeleton: str                 # the function that lays out beats, events and disclosure
    option_roles: tuple[OptionRole, ...]  # the positions this family's decisions offer. Empty for a family with none
    gates: tuple[str, ...]        # gate ids added to the universal ones
    outcome_words: tuple[str, ...]   # words gate T4 refuses in this family's prose before a decision


class Bundle(Frozen):
    rulebook: int
    family: str
    case: str
    revision: int
    plan: JourneyPlan                        # every served sentence is in here with its claims
    adapter: str                             # "codecourt_case@1"
    cuts: tuple[Cut, ...]
    versions: tuple[ArtifactVersion, ...]
    excerpts: tuple[Excerpt, ...]            # file, upstream path, revision, kept line ranges, sha256
    relationships: tuple[Relationship, ...]
    events: tuple[HistoryEvent, ...]
    probes: tuple[Probe, ...]                # empty for a family without them
    observations: tuple[Observation, ...]
    claims: tuple[Claim, ...]
    gates: tuple[GateResult, ...]            # id, passed, detail
    review: tuple[Finding, ...]              # rule, verdict, cited evidence
    quality: QualitySignals                  # section 11. Recorded, and never a gate
    usage: Usage                             # requests, bytes, tokens, seconds, cost
    model: str
    horizon: date
```

`Attribution` holds `result`, `regressed` or `introduced_with_target`, the commit where the table saw the behaviour begin, the pull request it belongs to, and the number of revisions the table holds. `Excerpt`, `GateResult`, `Finding`, `Usage`, `Seed` and `RunManifest` are flat records whose fields are the ones named beside them. `QualitySignals` and `QualityRecord` are defined in [section 11](#11-journey-quality). A `Sentence` shown before a decision may have no claims, because the blind review and the citation check cover it. Every sentence shown after one has at least one.

The generic records name no screen, no pull request and no number of options. A cut's subject can be any version, and a cut that shows no code has no `CodeRevisions`. An option's `role` must be one of its family's `option_roles`, and the family's skeleton decides how many decisions a plan holds and which roles each offers. Which exhibits precede a decision follows from beat order: an exhibit is disclosed before decision D when it is shown at entry or on request in a beat before D's `decide` beat. The constraints of F1 and F2, such as one decision with one option per role and a cut on a merged pull request, live in their family records and skeletons. The four directions live only in the `codecourt_case` adapter.

The stages are functions with these signatures. Each reads and writes only what its signature names.

```python
def discover(profile: Profile, since: date, budget: Budget) -> list[Seed]: ...
def fetch(request: SourceRequest, store: Store, budget: Budget) -> SourceResult: ...
def assemble(seed: Seed, family: FamilySpec, store: Store, sandbox: Sandbox) -> Episode | Abstain: ...
def cut(episode: Episode, family: FamilySpec) -> tuple[Cut, ...] | Abstain: ...
def distil(episode: Episode, cut: Cut, capacity: Capacity) -> Excerpts | Abstain: ...
def plan(episode: Episode, cuts: tuple[Cut, ...], family: FamilySpec, writer: Writer, limits: SlotLimits) -> JourneyPlan | Abstain: ...
def review(plan: JourneyPlan, evidence: Evidence, reviewer: Reviewer) -> tuple[Finding, ...]: ...
def validate(plan: JourneyPlan, episode: Episode, family: FamilySpec, policy: Policy) -> tuple[GateResult, ...]: ...
def evaluate(plan: JourneyPlan, episode: Episode, reader: Reviewer) -> QualitySignals: ...
def render(plan: JourneyPlan, episode: Episode, adapter: Adapter) -> CaseDraft | Unrendered: ...
def write(draft: CaseDraft, bundle: Bundle, tree: Path) -> None: ...

# evidence builders, run inside `assemble` when the family's record names them
def propose_probes(fix: PullSnapshot, policy: Policy) -> tuple[Probe, ...]: ...
def observe(probes: tuple[Probe, ...], revisions: tuple[str, ...], sandbox: Sandbox) -> tuple[Observation, ...]: ...
def attribute(probe: Probe, fixed: str, sandbox: Sandbox, limits: Limits) -> Attribution: ...
```

`SourceResult.status` is one of `complete`, `partial`, `not_found`, `forbidden`, `unsupported` or `retry_at`. `Abstain` carries one reason from the list in [section 10](#10-gates) and the gate that produced it. A budget that runs out gives `budget_paused`, which is never read as complete. When an episode's budget runs out, a development run records `budget_paused` against that change and goes on to the next function. When the repository's table budget runs out, the run records it against the function it stopped at and ends, and the functions after it stay untabled.

An `Adapter` has four operations: `capacity()`, the most a plan may hold for this format; `limits()`, the length of each prose slot; `render(plan, episode)`, which returns a draft or `Unrendered` with a reason; and `check(tree)`, which runs the format's own checks. `distil` reads the capacity and the writers read the limits, so a plan is composed for one target and names it.

## 6. Sources and time

The collector reads a repository in a fixed order: the blobless clone, then the seed's pull request and its collections, then the issues and pull requests those name, then tags and release notes. Every response is stored before anything reads it, and every collection is paged to its end or marked partial.

### Repository profile

A profile is written once when a repository is added. It is policy, reviewed like code, and no per-case work goes into it.

```yaml
repository: psf/requests
previous_names: [kennethreitz/requests, requests/requests]
language: python
default_branch: main
package_roots: [requests, src/requests]
test_roots: [tests]
history_file: HISTORY.md
tag_pattern: "v*"
bug_labels: [Bug, Regression]
license: Apache-2.0
window: {since: 2017-01-01}
stdlib_allow: [urllib.parse, re, collections, functools, itertools, posixpath, ipaddress, base64, codecs, string]
tracks:
  - key: requests-credentials
    paths: [requests/sessions.py, requests/auth.py, requests/adapters.py, requests/utils.py, requests/models.py]
    topics: [python, requests, http, http-client]
    themes:
      authentication: [auth, credential, password, netrc]
      tls: [tls, ssl, certificate]
      unicode: [unicode, utf-8, encoding]
default_track: requests-credentials
```

A path in `paths` matches with and without each package root's `src/` prefix. An episode whose changed files match no track's paths goes to `default_track`, and `curator status` counts those by path so the owner can see which track to add.

### What is fetched

| Source | How | Notes |
| --- | --- | --- |
| Commits, trees, tags, blobs | `git clone --filter=blob:none --no-checkout`, then blobs on demand by path and commit | Hooks, submodules and external diff are off. `refs/pull/<n>/head` is fetched for each pull request. A commit named by a review but absent from every ref is fetched by hash, and a failure is recorded as a gap |
| A pull request | REST: the pull request, its commits, files, reviews, review comments, issue comments and timeline | Six collections. `per_page=100`. The commit list stops at 250 and the file list at 3,000, and reaching either marks the collection partial |
| An issue | REST: the issue, its comments and timeline | |
| Edit state | GraphQL: `lastEditedAt`, `includesCreatedEdit` and `userContentEdits` for each body and comment the journey uses | Fetched only for text that will be shown or quoted |
| Advisories | REST: the repository's published security advisories | |
| Release notes | The release's own section of the history file at each tag's commit | Never the default branch's copy, and never another release's section |
| External documents | A reader exists for a URL on a host in `policy.yaml`. No build calls it yet, so no case holds an external document | Fetched once, at most 256 KB of text, redirects to private addresses refused. Always after-call evidence |

Requests to GitHub are serial. A response with an `ETag` is revalidated, `Retry-After` and the rate-limit reset are obeyed and the next attempt time is stored, and a search that reports incomplete results or reaches 1,000 is split by date.

### When a version was available

Every version gets `available_by` from the first rule that applies. A version with basis `unknown` is never admitted to a cut.

| Basis | Applies to | Rule |
| --- | --- | --- |
| `git_object_at_event` | Commits and the blobs and trees under them | The earliest API event that names the commit: a review's `submitted_at` with its `commit_id`, a review comment's `created_at` with its `original_commit_id`, a `committed` or `head_ref_force_pushed` timeline event, or the merge. An ancestor of such a commit is available by the same moment at the latest. Author and committer dates prove nothing and are never used |
| `never_edited` | Bodies and comments with `lastEditedAt` null | The current text is the original. Available at `created_at` |
| `edit_history` | Edited text whose `userContentEdits` entries carry the text of each edit | Each recovered text is its own version, available at that edit's time |
| `archive_event` | Text found in the public events archive | The event's payload holds the body as it stood when the event fired. Available at the event's time. Built in M7 and off until probe P3 passes |
| `quoted_by` | A span another unedited comment quotes | Only the quoted span, available at the quoting comment's time |
| `unknown` | Edited text with no recoverable history | Excluded from every cut whose boundary is before `lastEditedAt`. Usable after a decision as the current text with its retrieval date |

A pull request's title as of a moment is the `to` of the last `renamed` timeline event at or before it, or the `from` of the first one after it, or the current title when there is none.

### Admitted view

The admitted view of a cut is what the blind stage may read. It holds the diff between `teaching_base` and `reviewed`; the full text of the changed files at both; the test files the pull request changed, at `reviewed`; the messages of the pull request's commits up to `reviewed`; the title as of the boundary; and the bodies of the pull request and its linked issues when their version is available by the boundary. For an F2 cut it also holds the prerequisite cut's events and quotes dated before the boundary. It holds nothing else, and every item names its version id.

## 7. Evidence for the lineage family: probes and observation

This section is the evidence the lineage family rests on. The sandbox takes probes and revisions and returns observations. Three steps run in order: the table gives the probes, the sandbox observes them at every revision that changed the function, and the observations at the consequence's base and head make the central claim.

### The harness

`app/evidence_harness.py` is one file that uses only the standard library. It is run by path, `python -I app/evidence_harness.py probes.json <files>`, by the sandbox against upstream blobs and by CodeCourt's own test against a case's excerpt, so both execute the same code the same way.

The harness never imports the project. For a target such as `requests/sessions.py::SessionRedirectMixin.rebuild_auth` it parses the file and builds one synthetic module:

1. The member the target names, and every member of the same class or module that it references, found by walking names and `self.<name>` attributes to a fixed point.
2. Each module-level assignment those members read, when its value is a literal or is built only from names in this list.
3. Each name those members use that the file imports, anywhere at module level including inside `if` and `try`. An import from a module in the profile's `stdlib_allow` is kept. An import from a module of the same package is followed, at most two hops, and resolved by these same rules, so `from .utils import DEFAULT_PORTS` brings a literal and `from .compat import urlparse` ends at `urllib.parse`.
4. Every other free name is bound to a sentinel. A run that touches a sentinel is `unharnessable`, and a run that never reaches one is unaffected by it.

A method runs on an instance of a synthetic class that holds only the kept methods, with `self_attrs` set and no `__init__` called. Arguments are JSON literals, and `{"$ns": {...}}` becomes an object with those attributes. `from __future__ import annotations` heads the module, so an annotation never needs a name that was left out.

Before anything runs, the synthetic module must pass an AST policy: no import beyond step 3, no `global` or `nonlocal`, no name or attribute that starts with two underscores, and no call to `eval`, `exec`, `compile`, `open`, `input`, `breakpoint`, `delattr`, `vars`, `globals` or `locals`. `getattr`, `setattr` and `hasattr` are allowed only with a literal name that passes the underscore rule. The module runs with the forbidden builtins removed. A refusal is `unharnessable` with the node that caused it.

Each probe runs under a line trace limited to the synthetic module, with a 10 second limit. The observation records what `read` gave, or the exception's type, and the upstream line numbers that ran.

### The sandbox

`curator/sandbox/Dockerfile` builds an image with one CPython and the harness, pinned by digest in `policy.yaml`. Each batch of probes runs in a new container: no network, a read-only root, the blobs mounted read-only, a non-root user, 1 GiB of memory, one CPU, and 120 seconds for the batch. Every observation the journey depends on is run twice in separate containers, and values that differ make it `unstable`. The container's output is one JSON file, validated against `Observation` before anything reads it.

### The second tier

The second tier runs a fix's own tests when the harness ends with `no_discriminating_probe` or `unharnessable`, and always for Go, as [Go tests](#go-tests) describes. For Python it runs in this order. Probe proposal takes the test functions the fix added, then those whose code it changed, at most 16, as pytest node ids. Each revision the tests run at gets an environment read from its own files. A provisioning container resolves that environment to exact pins, from wheels and the one source build the policy names, and installs it. A test container then lays the fix's test files over the revision's tree and runs the tests under a line trace.

- **Environment.** Runtime requirements come from `pyproject.toml`, `setup.cfg` and the literal values of `setup.py`, which is read by AST and never run. Test requirements come from the first source that has any: the profile's `test_requirements`, the conventional requirement files, a root `requirements.txt` that names pytest, then tox's base test environment, then the noxfile's test sessions, then `tests_require` with the extras and dependency groups named `test`, `tests` or `testing`, then those named `dev`. A requirement line naming the project expands to its own requirements and the extras it asks for, because the project is never installed. The extras the profile's `test_extras` names join them too, for a project whose CI installs an extra that no test source lists, such as anyio's `trio` backend. It is imported from its source root, with stand-in metadata so `importlib.metadata` finds it. A version module the build backend would generate, which `pyproject.toml` names under hatch's `vcs` hook or `setuptools_scm` and older projects name in `setup.py`'s `use_scm_version`, gets a stand-in when the tree lacks it, so urllib3 imports. The stand-in module and metadata carry the version the environment pins the project itself at, as pytest's does, because pytest's own configuration asks for at least 2.0. Every other project stands in at 0.0.0. The stand-in carries the project's own `pytest11` entry points, read from the same three files, so pytest registers a plugin the project ships, such as anyio's. A `src` layout also has the tree root on its import path after `src/`, so top-level test helpers such as urllib3's `dummyserver` import. `pytest` is always added.
- **Interpreter and date.** The image holds CPython 3.8 to 3.12. A revision gets the newest one released at least 90 days before its committer date that its `python_requires` admits, or the oldest it admits when none is that old. Nothing is installed that was published after the end of the revision's date in UTC, so a release of that same day counts, or after six months past the interpreter's release when that is later, because packages ship wheels for an interpreter after it comes out. uv offers nothing older than 3.8.
- **Resolution.** `uv pip compile --only-binary :all:` resolves every requirement at once. `policy.yaml`'s `tests_sandbox.source_builds` names the packages that may build from source, each as `name==version`, and uv is held to that version. It holds `forbiddenfruit==0.1.4`, which aiohttp's 2025 tests need through `blockbuster` and which ships no wheel. A profile's `source_builds` adds more for its own repository, each with its release date, and one applies only to a revision of that day or later. Requests names `flasgger==0.9.7.1`, because its tests' local HTTP server cannot import the last `flasgger` wheel with Flask 3, and `markupsafe==2.0.1`, because Flask 1 needs a version with no wheel for Python 3.11. When that fails it keeps pytest, adds each other requirement in turn and drops those that no longer resolve, so one requirement with no wheel costs only the tests that import it. A spec where pytest does not resolve stops the candidate with `environment_unresolved`. Revisions whose specs resolve to the same pins share one environment, kept under `$CURATOR_HOME/environments` up to 30 GiB and evicted least recently used.
- **Runs.** Every provisioning container joins the network of one lasting container, `curator-network`, because a network each would add and remove an interface on the host for every install and reset the host's open connections. It ends after a day and the next install starts another. Provisioning has network and runs the code of no package outside `source_builds`, because everything else installs from wheels. A source build's `setup.py` runs with network and can write to the shared wheel cache, in a container with no credentials and no capabilities, so each addition to the list is a reviewed policy change. The image holds `git` for projects whose tests run it, such as Sphinx. Test runs keep the harness's container rules with 2 GiB of memory, 60 seconds a test and 300 a batch. pytest runs with the project's own configuration, its `addopts` cleared except for the `-p` options that load a plugin or turn one off, and `PytestUnknownMarkWarning` ignored from pytest 4.5, which names it, because a change's test file can use a mark the older revision does not register. A test function's result is `passed`, `failed` with the exception's type and the first line of its message, `errored` for a failure in setup, collection or a skip, `timeout`, or `absent` when the revision does not hold it. pytest runs with `--continue-on-collection-errors`, so a file that cannot be collected marks only its own tests `errored` and the batch's other files still run. A session that stops before any test is `errored` with the last error its output names, or with its last line when it names none. Parametrised cases count as one result, failed when any case failed. `used` holds the lines the test ran in each file of the revision, the overlay excluded.
- **Discriminating.** A test discriminates when it fails at the fix's base with an exception other than `TypeError`, `AttributeError`, `NameError`, `ImportError` or `ModuleNotFoundError`, and passes at its head. A `TypeError` whose message is not about the call's arguments counts, since a test can fail on wrong data with one.

A tier-2 case cannot rerun its tests on its own files, so its `evidence/check.py` holds it to what the curator proved upstream, as [section 12](#12-what-the-adapter-writes) says.

### Go tests

A Go batch runs in this order. Each test belongs to the nearest `go.mod` above it. A provisioning container downloads that module's dependencies into a cache. A test container then lays the fix's test files over the revision's tree, compiles each package's tests once, and runs each test alone, twice.

- **Tests.** A test is a function named `Test…` that takes one `*testing.T`, or a method of that shape. A method runs as a subtest of the function in its own package that names a value of its type, as grpc-go's `RunSubTests(t, s{})` and testify's `suite.Run` do. Its probe's target is `<path>::<Type>.<Method>`. Subtests count as one result, failed when any failed.
- **Modules.** `go mod download` runs with network, compiles nothing and runs no downloaded code. Every revision adds to one cache under `$CURATOR_HOME/go-modules`, because a published version never changes, and the cache is emptied before a download once it passes 6 GiB. All of a repository's module files are laid down, since one module may replace another by its directory. Go workspaces are off.
- **Toolchain.** `policy.yaml`'s `go_sandbox.go` names the one toolchain every revision runs on, with `GOTOOLCHAIN=local` and vet off. A revision with no `go.mod` above the test, or whose `go` directive names a newer Go, is unobserved.
- **Runs.** A container has no network, a read-only root, 2 GiB of memory and one processor, which is what the server allows. A batch takes two of them. The first has 900 seconds to compile the tests, and the second has 300 to run them, with 60 a test. Both work in a volume that is deleted after the batch. Compiling runs none of the repository's code, so what Go compiled is kept in a second volume and the next revision compiles only what changed. The container that runs the tests does not mount it. A package that does not compile in time reads `timeout`.
- **Failed builds.** Go compiles all of a package's test files together, so one that names a symbol the revision lacks stops them all. The compiler names the file of each error. A test in that file is `errored` with `build`, and its table cell reads `failed build`. A test in any other file of the package is unobserved. So is one whose file lacks only a package from outside the repository, or is declared twice.
- **Results.** A failure carries `panic` or `fatal error` as its exception when the test crashed, and none otherwise. Its detail is the last message the test logged from a test file. `used` holds the covered lines of every module built from the revision's tree, which are the test's own module and those its `go.mod` replaces with a directory. Any other module of the repository comes from its published version, whose lines differ, and is left out. Concurrent code rarely covers the same lines twice, so runs agree when their outcome and exception do, and `used` keeps the lines every agreeing run covered. A crashed test writes no coverage.
- **Excerpts.** A Go file's units are its declarations, each without the comment above it. A function cut to its hunks keeps both brackets of every block around a shown line, and its markers read `// [12 lines not shown]`. A marker before a closing bracket takes the indentation of the lines it stands for, and a shown function keeps the blank line above its comment.

### Probes from the table

A harness row of the table is one probe: the literal arguments a tested change's own new test lines pass to the function, on the file the consequence changed. A tests row is the change's own test function, laid over each revision with the change's test files. At the consequence's base and head every harness row is observed, so the rows that did not flip stand as controls, and the tests rows that flip again at the consequence are observed with them. A probe whose value differs between the two, both deciding, is discriminating, and a seed with none stops with `no_discriminating_probe`.

### Attribution

The table names the commit where the behaviour began: the cut, where its rows flipped. The attribution is `introduced_with_target` when a row was `absent` at the cut's parent, which means the change created the function, and `regressed` otherwise. The cut commit's pull request is the merged one whose merge commit or head it is, read from the commit-to-pulls endpoint. When none is, it is the lowest-numbered merged one that holds it among its commits, and a commit that belongs to none stops with `fix_without_introducer`. No walk runs, and no window applies.

## 8. From episode to cut

`assemble` turns a seed into an episode with deterministic steps, and `cut` picks the revisions a reader will compare. No model is involved. Steps 1, 6 and 7 are the same for every family. Steps 2 to 5 are the lineage family's evidence builders, `table` and `report`, and another family's record names its own in their place. The fix in these steps is the consequence's pull request. The held family's builder, `held_table`, reads the change's own pull request in step 1, observes its rows at its own base and head, records `contains` and `introduces` with no `corrects`, observes the discriminating probes at the newest change to the function, and finds no report. The revised family's builder, `review`, reads the change's own pull request in step 1 and the review comment in it. It observes the merged version's tests at the commit the comment was written on and at the merged head, and keeps those that ran the function the comment points at. That commit's version is available from the comment's own time, because the comment names it.

1. Read the fix and what it closes. Closing keywords in its body and commit messages, and `connected` and `cross-referenced` timeline events, give `closes` and `references` relationships, state `explicit`.
2. Take the table's rows as probes and observe them at the fix's base and head ([section 7](#7-evidence-for-the-lineage-family-probes-and-observation)).
3. Attribute the behaviour to the cut commit, and read its pull request in full, with the issues it closes.
4. Record `introduces` from that pull request to the behaviour and `corrects` from the fix to it, state `corroborated`, method `behaviour`. When the fix's text also names the pull request, a second `references` relationship is `explicit`.
5. Find the report: an issue the fix closes, an advisory that names the fix, or failing both the fix's own description. The episode records whether someone other than the fix's author wrote it. A fix with no quotable statement of what was wrong drops the candidate with `no_report`.
6. Map releases. For each merge, the first tag by creation date that contains it, and that version's section of the history file at the tag. The section starts at the heading that names exactly that version, in Markdown, underlined, bold or followed by a date, and ends at the next heading that names a version. A history file with no such heading says nothing of the release, which is then known only by its tag and told by no beat. A `released` event's date is the date the section's heading states, or the tag's commit date in UTC when it states none.
7. Derive the outcome for each cut's record.

| Record outcome | Condition |
| --- | --- |
| `merged_then_fixed` | The reviewed change was merged, and a `corrects` relationship from a later merged change is `corroborated` |
| `merged_then_reverted` | The same, and the correcting change's commit message matches `^Revert "` or names the merge after `This reverts commit` |
| `revised_before_merge` | The journey's cut is a commit of a pull request that the same pull request's later cut revises |
| `merged` | The change was merged, and no `corrects` or `reverts` relationship to it is `corroborated` up to the horizon |
| `closed_by_maintainer`, `superseded`, `abandoned` | Not produced by any family |

### The two cuts

| Field | The journey's cut, rule `introducing_change` | The consequence's cut, rule `consequence` |
| --- | --- | --- |
| `subject` | The pull request that holds the cut commit | The consequence's pull request |
| `code.reviewed` | Its head at merge: the merge's second parent, or `refs/pull/<n>/head` for a squash or rebase merge | The consequence's head, found the same way |
| `code.base` | `git merge-base reviewed <first parent of the merge>` | The same, for the consequence |
| `code.teaching_base` | `code.base` | `code.base` |
| `boundary` | The merge event's time | The consequence's merge event's time |
| `prerequisite` | None | The journey's cut |

The consequence's cut is recorded so that gates E2 and E7 compare the change's reviewed revision with the consequence's. It is never composed. The held family names no consequence rule, so its episode holds the journey's cut alone, and the gates read that cut as both the change and the revision it is compared by. The case's `record.base` holds `teaching_base`, because the loader defines it as the commit the excerpt can be rebuilt from.

The revised family cuts one pull request twice.

| Field | The journey's cut, rule `reviewed_commit` | The merged version's cut, rule `revision` |
| --- | --- | --- |
| `subject` | The pull request | The same pull request |
| `code.reviewed` | The commit the comment was written on | The head at merge |
| `code.base` | `git merge-base reviewed <first parent of the merge>` | The commit the comment was written on |
| `code.teaching_base` | `code.base` | `code.base` |
| `boundary` | The comment's time | The merge event's time |
| `prerequisite` | None | The journey's cut |

The second cut reads only the files the pull request changed, because the branch may have taken in other work between the two commits. The journey's cut excludes the comment, every other comment sent with it and the review's body, although they were available at the boundary.

### Distilling

`distil` chooses the code a plan's exhibits show, by rule. The rule below selects by the discriminating probe's path, which is how the lineage family selects. A family without probes selects by the lines its central claim cites, under the same elision rules. The counts in steps 1, 3 and 5 are the capacity of `codecourt_case`, read from the adapter.

1. The changed files of the pull request that contain a member the discriminating probe executed at `reviewed`, at most two, ranked by executed lines.
2. In each, the kept members: every member the pull request changed, plus every member a kept member needs to parse and to run the probes. Everything else at module or class level is removed, and so is a module docstring. When the journey's evidence is harness probes, kept members stay whole unless step 4 cuts them, because the case reruns them on its own files. When it is tests, a kept member is cut to its hunks by the rule below. A line both revisions hold is then shown on both sides when either side needs it, so the diff marks only what the pull request wrote. A class both revisions hold keeps its header on both sides. When one side shows the class and no member of it both revisions hold, both sides also keep the class's first shared member, cut to its signature when the journey's evidence is tests.
3. The excerpts must fit the adapter's capacity. For `codecourt_case` the diff, which the loader builds from the two excerpts, may hold at most 60 changed lines, and each excerpt at most 240 lines.
4. When the changed members do not fit, those the probes never executed are removed, furthest from an executed member in the file first, and each is named in the provenance note. When the executed members alone do not fit and the evidence is harness probes, each kept member is cut to its signature, its changed lines with their context, every line a run executed or the harness used, and the headers of the blocks around them, and each longer run of other lines is marked as tests excerpts are. A member whose cut would not parse stays whole, because the case reruns it. When that still does not fit, the candidate stops with `over_capacity`, and the note names the limit and the measured size. That is a limit of the adapter and no judgement of the episode, which stays in the store.
5. Views, at most three, in this order while room remains: `caller`, the nearest member in the same package that calls a changed member and is not itself shown, cut from `reviewed`; `tests`, the test functions in the pull request's changed test files that name a changed member, cut from `reviewed`; `library`, a member of another package that the discriminating probe's path crosses, when the profile lists that package. Each view is at most 80 lines and elision-only.

A whole kept member is never edited, so an excerpt for harness probes runs the lines upstream ran. The curator writes no prose of its own into an exhibit. A requirement or a report reaches the reader as a quote: after the decision in F1 and F2, and at entry in F3.

### Hunks inside a member

A case whose evidence is tests cannot rerun them on its own files, so nothing requires its members whole. The whole-member rule existed for the harness, which reached 1 of 100 unseen fixes. What the original reviewer read was a diff with context, and the excerpt shows the same. Inside a kept member, on each side, these lines are always shown:

- Its decorators and its first line through the end of its signature.
- Every line the pull request changed, and three lines either side of it.
- Every line gate E7 names.
- The header line of every block that encloses a shown line, such as its `if`, `for`, `try`, `with` or `except`.

A run of eight or more other lines is replaced by one marker line, `# [N lines not shown]`, at the indentation of the next shown line, where N is the run's length. A shorter run stays. Every changed hunk of a kept member is shown, including hunks the tests ran the same on both sides, so the excerpt does not single out the lines that later mattered. The provenance note names each member that holds a marker.

The capacity is the one every excerpt meets: 60 changed lines and 240 lines an excerpt. A change that still does not fit stops with `over_capacity`.

### Lineage and tables

Rulebook 4 draws challenges from one function's history. `curator lineage` reads it from a full bare clone of the repository, with no model and no sandbox. Then `curator table` observes the function's behaviour table on both tiers, and code gives every behaviour change its trajectory.

1. `lineage` lists every function under the profile's package roots at the head of the default branch. A function changes in a commit when its syntax tree, docstrings removed, differs from the parent's. A change is tested when its commit edits a test line that names the function.
2. The ranking orders functions by four keys in turn, each counted from the profile's `window.since`: a revert in the lineage, a tested change that deletes or changes an assertion naming the function, a tested change within 365 days of another, and the number of tested changes. A function with no tested change is left out. The ranking helps pick a function to table or build by hand, and `curator run` builds the correction search's pairs instead.
3. `table` takes the function's changes since the horizon, the latest 11 at most, after the revision before the first of them. Its rows are the literal arguments each tested change's own new test lines pass to the function, 24 at most.
4. The harness observes every row at every revision. A cell holds only what the build counts as deciding, so an error a changed signature would give is left unobserved. A method's instance skips `__init__` in the harness and raises `AttributeError` there for that reason. A test that cannot import a name from the revision's own tree, or a module of the profile's own packages, reads `failed ImportError` or `failed ModuleNotFoundError`, because a change's test file laid over an older revision cannot import the name the change added, and the row then flips where the change adds it. An import the environment cannot satisfy stays unobserved. A failing test's cell names its exception and its message, such as `failed AssertionError: assert False is True`, so a change from one failure to another shows. A repeat counts only when it gave the same message. A test that fails for a missing name or argument before a change, and is observed at that change and at no earlier column, reads `absent` before it, because the change brought what the test calls. When the harness observes none of a change's rows, the second tier runs that change's own test functions at every revision instead.
5. Every row is also observed at each revision's first parent. A row flips at a revision when it holds an observed value there and at that parent, and the two differ. A revision where a row flips is a behaviour change. Commits between two of the function's changes can change what a row returns without touching the function, and comparing with the parent leaves them out, so a flip is the change that a pull request's own base and head show.
6. A row's behaviour began at a change C when it flips there. Each such row is followed on its own to the first later revision L that touches it: the row flips at L and its value at L's parent still equals its value at C. L reverts C when it is a commit that names C after `This reverts commit`, fixes it when the touched row comes from L's own test diff, and changes it again otherwise. A row no later change touches holds when it keeps its value at the newest column, and is unknown when it is unobserved there. C takes the strongest trajectory any row reaches, in the order `reverted`, `fixed`, `changed_again`, then `held` unless a row is `unknown`, and its consequence is the L that gave it.
7. A fix or a revert is a change of its own, so the same rules give it a trajectory, and the chain runs on until a link is `held`, `changed_again` or `unknown`. A chain longer than `policy.yaml`'s `lineage.chain`, four, ends `unknown`. A change that was fixed or reverted seeds a lineage build, and a change that held may seed a held build under the rule in [section 3](#3-families). `curator table` and `curator run` print each change's trajectory and chain, and a run ends with the count of each per repository. The counts check the rules and set no target.

`policy.yaml`'s `lineage` section caps the revisions and rows of a table, the sandbox seconds every table of one repository may spend together, and the links of a chain. The reference table is `should_strip_auth` in Requests: twelve rows flip where pull request 4718 created it, four of 4851's own test rows flip again at pull request 4851, so 4718 is `fixed` by 4851, and 4851 is `held`.

### Correction search

`curator search` finds the pairs a run builds. GitHub lists the repository's merged pull requests, git reads what each one changed, their text and the issues the candidate fixes name are read for links to an earlier pull request, and git keeps the links whose two changes fit a challenge.

1. GitHub lists every closed pull request oldest first, and the search keeps those merged since the profile's `window.since` whose merge commit sits on the default branch.
2. Git reads each merge commit against its first parent. Every function under the package roots whose syntax tree it creates or changes is an edit, with the lines the commit changes in the function's file. An edit is tested when the commit edits a test line that names the function.
3. A pull request is a candidate fix when it makes a tested edit of at most 60 changed lines to a function that an earlier pull request edited within 60 lines.
4. Every merged pull request is read for links to an earlier one. A revert link is git's `This reverts commit` naming the earlier merge or head commit, or the `Reverts <repository>#N` body GitHub writes. A named link is a line of the fix's title, body or merge message that names the earlier pull request by number, URL or sha beside a correction word: `regression`, `revert`, `broke`, `broken`, `breaking`, `introduced` or `caused by`, in any form. An issue link is the same line inside an issue the fix names, and only issues a candidate fix names are fetched.
5. A link becomes a pair for each function both pull requests edited within 60 lines, when either edits a test. When the fix edits a test that names the function, the pair's table takes its rows from the tests that name it. Otherwise it takes them from every test either change edited, since a test can reach a function without naming it, and the run shows which ones did. A pair several links give keeps the most direct, and pairs come revert first, then named, then issue, newest fix first.

The report counts every mention, which is one pull request linked to an earlier one however many links say so. A mention that makes no pair is listed as `dropped` with the first of these rules it fails:

| Reason | Meaning |
| --- | --- |
| `not_earlier` | The pull request it names merged at the same time or later |
| `fix_edits_no_function` | The later pull request edits no function of the package |
| `earlier_edits_no_function` | The earlier pull request edits no function of the package |
| `no_shared_function` | The two edit no function in common |
| `over_sixty_lines` | In every shared function's file, one side changes more than 60 lines |
| `no_edited_test` | Neither pull request edits a test |
| `copied_fix` | The later pull request copies to another branch the earlier one itself, or a fix that already makes a pair with the earlier one. A copy's title calls itself a backport and names the original first, or repeats the original's title with its number |

A pair's key is `<path>::<function>@<earlier merge commit>..<later merge commit>`. `curator table` and `curator build` take it in place of a function, and table only the two merge commits after the earlier one's parent. A change that held in a pair's table builds nothing, since the pair exists for its correction. In a pair's table the later commit fixes the earlier one whenever it flips back a row that began there, even a row the earlier change's own tests brought, because the link already names the correction. A function's own table keeps the rule in item 6 of [Lineage and tables](#lineage-and-tables). The reference pair is #6644 then #7315 in Requests, linked through issue #6711, whose body names #6644 as the change that introduced the break.

The search reads Python and Go, as the profile's `language` names. Python files are read with Python's `ast`, and Go files with tree-sitter's Go grammar. A Go function is named by itself and a method as `Receiver.Method`. Two versions of a Go function are the same when their tokens match with comments dropped, and a Go file with a syntax error has no functions. A Go test file ends in `_test.go`, and a file under `vendor` or `testdata` is not the project's source. A package root of `.` holds the whole repository, which suits Go's layout.

`policy.yaml`'s `search` section caps one search, and one run of a scan, at 20,000 GitHub requests and 4 GiB of stored responses. A rerun asks about every stored page again and counts each one, so a cap below a repository's total would never let it finish. GitHub allows 5,000 requests an hour, so a search that GitHub asks to wait past five minutes stops and says when to rerun. The list is paged oldest first, so a rerun revalidates every stored page by its ETag and downloads only new ones. On a large repository GitHub takes too long over some pages of 100 and answers them with a server error every time. After three such errors the list is read again in pages of 50, then of 25.

### The scan

`curator scan` reads a repository once and keeps every piece a later case can start from. It lists the pull requests closed since `policy.yaml`'s `scan.since`, links each merged one to the earlier changes it may correct, and runs its own tests to prove which one it corrects. A fix the tests do not prove is mapped to its bug by its own words. The scan then reads what people wrote on the rest. No model is called. The results are `pulls.jsonl`, `closed.jsonl`, `links.jsonl`, `pieces.jsonl` and `bugs.jsonl` under `scans/<owner>-<name>/` in the store.

A merged pull request that changes a function in at most 60 lines is linked, strongest link first:

| Link | Names |
| --- | --- |
| `revert`, `named`, `issue` | The pull request a text names, as in the [correction search](#correction-search) |
| `mentioned` | A pull request the fix's text names without blaming it, when both change one function |
| `lines` | The pull requests that last wrote the lines this one removes or rewrites, the one with the most lines first. `git blame` follows first parents and looks past spacing and moves within a file. Blank lines and comments are left out |
| `function` | The last pull request to change the same function in at most 60 lines. It answers for a fix that only adds lines, and for lines a reformatting rewrote |
| `search` | The pull request where the fix's test goes from passing to failing, found by halving the function's history. It runs only when no link broke the test, and stops after `scan.revisions` revisions |

At most `scan.links` earlier pull requests are tried. A test decides when it fails at the fix's parent and passes at the fix. It then runs on either side of the earlier change.

| Before the change | After the change | Result |
| --- | --- | --- |
| Passes | Fails | `broke` |
| Fails, or the revision lacks what it tests | Fails | `incomplete` |
| Any | Passes, or the revision lacks what it tests | `not_the_cause` |
| Cannot run | Fails | `unproven` |

A revert is proven by the earlier change's own tests, which pass only while the change stood. A cause that broke the test comes before one that left it failing. Among causes that left it failing, the one that brought what the test calls comes first, then the one that last wrote the replaced lines. A cause that brought it and is too large, or shares no function with the fix, ends the search with that outcome. Whether an `incomplete` cause wrote the behaviour is a question for a reader, so the scan keeps every small one.

A fix's test file often imports a name an earlier revision lacks, and the whole file then fails to load. Its tests run again with each missing import held to the tests that need it, and with the Python files beside it that the revision lacks. A test that needs the missing name says nothing about the change. A missing attribute counts the same way, except on a plain value such as an `int` or on something the test file's own class sets, where the code handled a value wrongly and the test failed. A run whose packages could not be installed is never recorded, so the next scan asks for it again.

Every merged pull request ends with one outcome:

| Outcome | Meaning |
| --- | --- |
| `piece` | A test proves the earlier change, and both change one function in at most 60 lines |
| `stated` | No test proves it, its own words or labels map it to a bug, and an earlier change of at most 60 lines can be shown |
| `cause_too_large` | The proven cause changes more than 60 lines |
| `cause_shares_no_function` | The proven cause changes none of the functions the fix does |
| `not_the_cause` | No earlier change in the window caused what the fix corrects |
| `unproven` | The tests cannot say. The reason is `no_tests`, `new_interface`, `passes_before_the_fix`, `fails_after_the_fix`, `flaky`, `environment`, `time`, `crash` or `skipped` |
| `copied_fix` | It copies another pull request to this branch |
| `first_edit` | No earlier pull request in the window touched what it changes |
| `no_small_edit` | It changes more than 60 lines in every function's file |
| `edits_no_function` | It changes no function of the package |

A merged pull request is mapped to a bug when it changes a function in at most 60 lines and one of these holds. The first that holds is recorded with the words that show it.

| Mapped by | When |
| --- | --- |
| `closes` | It closes an issue in words, such as "Fixes #12". Hidden template comments do not count, and neither does the number of a pull request |
| `label` | Its own label starts a word with "bug" or "regression" |
| `title` | Its title starts with "fix" or "revert" |

An issue labelled as a feature or an enhancement removes the pull request. `bugs.jsonl` holds one line for each bug, keyed by the issue it closes, with every pull request that fixes it in merge order.

A mapped fix that no test proves is paired with the first of these:

1. The last pull request that already fixed the same issue.
2. A pull request its own text blames or reverts.
3. A pull request its text names or an issue blames, when both change one function in at most 60 lines. One issue can list many bugs, so the shared function is what ties the two.
4. The pull request that last wrote the most replaced lines. When code older than the window wrote more of them, there is no pair.

The pair becomes a `stated` piece only when the earlier change is small enough to show. A revert whose text names what it takes back is kept at any size when both change one function. The tests still have the last word. No pair is made when one shows which change broke the behaviour, and a change is passed over when every deciding test passes right after it.

Three more kinds of piece rest on what people wrote:

| Piece | Kept when |
| --- | --- |
| `review` | Someone other than the author opened a review thread on a function the pull request changes, and a merged test fails at the commit they read and passes as merged |
| `debate` | A review thread on a changed function holds at least 4 comments from at least 2 people, bots left out |
| `rejected` | A person opened the pull request, it changes a function, it closed without merging, and an owner, member or collaborator other than the author had answered |

`policy.yaml`'s `scan` section sets the first day, the links tried, the revisions searched, the tests taken from one change and the sandbox seconds of one scan. A scan that spends its seconds stops, and a rerun goes on from there because every test run is in the store.

### The archive

`curator archive` turns a finished scan into a store of its own under `archive/<owner>-<name>/`, so the clone can go. It works in four steps:

1. It reads from the clone every file changed by each commit a piece rests on, on both sides of the change. An unproven fix and the earlier changes it was linked to are read too, so they can be tried elsewhere later.
2. It replays the scan over the whole store and copies each answer the replay reads: GitHub's pages, git's answers, file contents and test results. `changes.jsonl` lists the files with their hashes.
3. It rebuilds the scan and every listed file from the archive alone, with no clone, network or Docker. Both must match.
4. It writes `scanned.json`. `curator scan` refuses a repository that has one, and `--replay` still answers.

An archive that fails step 3 is packed once more. If it fails again, the command names what is missing and keeps the clone. Nothing replaces an earlier archive until the new one passes.

`--delete-clone` then deletes the repository's clone, the test environments its scan used and the package cache. Every repository shares that cache, so the flag is meant for a machine that holds one repository at a time.

### The screen

`curator screen` goes through an archived repository's pieces in order and drops each one that cannot teach anything. It reads the archive alone, with no clone, network or model. The first rule a piece fails drops it:

| Reason | Dropped when |
| --- | --- |
| `same_code` | A change the reader would be asked about leaves the parsed code as it was, once comments, docstrings and type hints are removed |
| `no_reason_given` | A rejected pull request where no maintainer wrote a comment of at least 12 words of their own |
| `duplicate` | Another rejected pull request names the same issue, and maintainers wrote more on that one |

`screen.jsonl`, beside the scan's results, holds one line for each piece with its reason, or none while it waits for the Worth judge. A dropped piece stays in the archive.

`--show <piece>` prints a piece as the page the judge and the owner read. The page holds what the authors wrote, the code and test changes, what people wrote, and how the two changes are connected. People appear as `author`, `maintainer` or `reader`, without their names. Long parts are cut at a line, and the page says how many lines were left out.

### The Worth judge

One model request decides whether a piece the screen left is worth a reader's time. The judge reads the piece's page and nothing else. Its prompt is `prompts/worth.md`, followed by the examples in `judges/worth.yaml`, each one a real piece with the answer it should get.

The judge replies in a fixed order, so it finds its evidence before it answers: one to three quotes, the call, the deciding fact, the lesson, its reason, then `take`, `leave` or `unsure`. Code looks for every quote on the page. A piece is taken only when the answer is `take`, each quote is found and all three parts are written. `worth.jsonl`, beside `screen.jsonl`, holds every reply and why its piece was dropped:

| Reason | Dropped when |
| --- | --- |
| `quote_missing` | A quote is not on the page |
| `not_worth_it` | The judge answered `leave` |
| `unsure` | The judge answered `unsure`, or answered `take` without the call, the deciding fact or the lesson |

The judge decides nothing until it is measured. `judges/worth-gold.yaml` holds pieces labelled before the judge read them, and none of them is an example. The owner labels a share of them on the page `curator label` serves, which never receives the label already there, and the owner's answer counts. Each answer is saved as it is given to `judges/worth/labels.txt` in the store, one line for a piece with its repository, key, answer and comment, separated by tabs. A piece the owner cannot tell is left out of the measurement. `curator measure` then asks the judge about each piece once. The judge qualifies when it keeps and drops at least the shares `policy.yaml` sets and the owner's share is labelled. Changing the prompt, an example, the model or how a page is laid out changes the judge's version, and a new version has to be measured again.

### The figures

The **Curator** dashboard in Grafana shows which step each repository is in and what each step read, kept and dropped. `curator scan` and `curator archive` feed it in three steps:

1. They add a line to `steps.jsonl`, beside the scan's results, when a step starts, ends, stops or fails. While fixes are proven they also replace `progress.json`, at most every 30 seconds.
2. After each of these, code counts the results of every repository in the store and replaces `curator.prom` in one move.
3. Prometheus reads that file through `node-exporter`, and Grafana draws it.

`CURATOR_FIGURES` names the folder the file goes to. Without it the file goes to `figures/` in the store.

A step is stopped when it can go on at the next run, for instance after GitHub asks the scan to wait. It is failed when the curator itself broke. A process that is killed outright records neither, so its step keeps showing as running, and the age of the figures turns red after 15 minutes.

A scan writes its links, pieces and unmerged pull requests at its end, so those panels leave a running repository out. A repository scanned before steps were recorded takes its steps from the files it left. Labels hold repository names and fixed names from the code, and never a title or a comment. Each way a pull request can end has one line, so the lines of a finished repository add up to the pull requests it read.

## 9. Planning the journey

`plan` builds the journey in three steps. The family's skeleton fixes the beats, the events and what each discloses, by code. `frame` writes what the reader meets before the decision. `reveal` writes what follows it. A blind review checks the first half and a second review checks every later sentence against its evidence, and the adapter then renders the plan as a case folder. A refused sentence is repaired alone, by the rules under [Repair](#repair), and a journey stops only when a slot with no fallback is refused through both rounds. Each model request returns structured output held to a schema, and code checks every reference in it.

The model is Claude Sonnet 5.5 at effort `medium`, reached through the published `claude` binary on the owner's subscription, as `routes.claude_code.model` names it. `policy.yaml`'s `model` section still names the model `anthropic/claude-sonnet-5.5` and an OpenRouter address. Its hash is part of every job key, so the section stays as it was when the first replies were recorded, and nothing connects to the address. `routes` sits outside that section, so editing it keeps every recorded reply answering. Every journalled request records its route, its cache reads and writes and its provider, and a request on the subscription is priced at list price and marked as not billed. Its cache writes last five minutes and are priced at that rate. Requests recorded through OpenRouter keep that route and the provider that served them. Both reviews are separate requests that never see the writer's prompt. A review can refuse a draft and can never approve a claim: every factual gate in [section 10](#10-gates) is decided by code.

### The plan

A plan is beats in the order a reader meets them. Each beat has a phase, the exhibits it shows, its prose slots, and for a `decide` beat a decision.

| Phase | What the beat does | What it may disclose |
| --- | --- | --- |
| `entry` | Puts the reader in the situation: the change and the code | Exhibits available by the boundary of the next decision's cut |
| `explore` | Offers more to open: a caller, the tests, a library member | The same, each opened on request |
| `decide` | Asks for a position among options. Never graded, and the reader may pass it | The same |
| `reveal` | Tells what happened first after the boundary | Anything in the episode |
| `after` | Tells one later event | Anything in the episode |

An exhibit is one thing shown: a code excerpt, a view, a quote, an event or an observation. Its `disclose` field says when: at entry, on request, or only after the decision. The time gates read that field, so what may be seen when is enforced on the plan, whatever format shows it later.

A plan may hold no decision, one, or several, and a decision holds two or more options. Those are the plan's limits. What the current app can show is the adapter's, at the end of this section.

### The skeletons

Code builds the skeleton from the episode, so the model never chooses which beats or events exist, their order, their dates or their kinds. Code also decides which options the decision offers, and writes every beat that tells only a merge or a release.

| Beat | The lineage family, `merged_then_corrected` | The held family, `merged_then_held` | The revised family, `revised_then_merged` |
| --- | --- | --- | --- |
| `entry` | The change as merged: the excerpts from `distil`, the title as of the boundary, the situation and the context | The same | The change as the reviewer saw it, the title as of the comment, the situation and the context |
| `explore` | The views from `distil` | The same | The same |
| `decide` | One decision with two to four committed options: `accept` and `keep_existing` always, `accept_narrower` when a participant proposed a narrower change and code finds hunks for it, and `request` when a participant demanded something before the merge | The same | One decision with three committed options: `accept`, `keep_existing` and `request` |
| `reveal` | The first release that holds the change when one precedes the report, else its merge | The change's merge | The reviewer's comment, quoted |
| `after` | The report. The advisory, when one exists. The consequence's release, else its merge, or its revert | The first release that holds the change, when its notes are quotable. Code writes the end state at the newest change to the function into the last beat's aside | The merge of the revised change, then the first release that holds it, when its notes are quotable. Code writes what the same test did in the merged version into the last beat's aside |

A result at the newest change that too few runs agreed on is left out of the episode. A result at a cut's base or head that too few runs agreed on stops the build with E2 before its first model request. A held skeleton stops with `unknown` when no discriminating probe was observed at the newest change. Its payoff states what made the change safe to merge, drawn from the central claim. The family record's `lesson` says so to the reveal and to the second review.

Every `reveal` and `after` beat carries at least one quote exhibit. A release quotes the history file at its tag. A merge quotes the pull request's body. A beat that tells only a merge or a release is written by code alone: its tab, title and text come from the event's templates, its quote is the first sentence of its source that names no one and fits the quote limit, a sentence naming the change's pull request first, and it has no aside or cite. A sentence of a release's section is quoted up to the credit that closes it, such as `by @name in [#1](...)`. A sentence of links, numbers and paths alone is quoted only when it names the change's pull request. A sentence the case's title holds is never quoted, because CodeCourt shows the title before the decision. It is no fallback, it is sent to no review, and the gates hold it like any other beat, so T1 refuses one before the decision that tells an event after the boundary. The model writes the situation, the context, the other beats, the responses and the payoff. The report beat quotes the report and cites a line that a discriminating probe executed. The last beat's `aside` may say whether the changed lines still stand on the default branch at the horizon, bound to a `structural` claim.

### Before the decision

Code first decides the options from the remarks the cut admits, written before the merge by participants other than the pull request's author and no bot. The pull request's reviews, review comments and comments are read with their GraphQL edit state, so one never edited is admitted at its creation, and an edited one without recovered history is not. Code reads no family, trajectory or later change, so the same evidence gives the same options in every family.

- `request` needs an engineering question still open at the cut that the evidence can inform. It must be a review comment holding a demand marker ("should", "please", "could you", "can you", "would you mind", "would you", "we want", "need to", "needs to", "must"). Its line must still stand at the pull request's head, since GitHub gives an outdated comment no line, and a discriminating probe must have run that line at the reviewed revision. A review or comment with no line is history alone and offers nothing. The option quotes the first such sentence.
- A family that requires `request` offers it with no participant's words, since the demand that answers it is kept back. The model words it as a counterfactual that names the part of the code to rework and says nothing of what is wrong there.
- `accept_narrower` needs a sentence in a review or review comment holding a narrowing marker ("for this patch", "focus on", "split", "separate pull request", "separate PR", "follow-up", "follow up", "out of scope", "for now"). Code then judges partial versions through the change's entry points: the discriminating probes observed both before the change, where their target was present, and at its head. A probe whose target the change introduced calls a helper no caller reached, so it judges nothing. Code keeps the smallest proper subset of hunks, first in number order, whose partial version parses, gives the whole change's result on an input where the change differs from the code before it, and differs from the whole change on another. It runs at most 15 partial versions. With no entry point or no such subset, the option does not exist.

`frame` receives the admitted view and the options code offers, and returns the entry beat's `topic`, `area`, `situation` and `context`, and each offered option's label and detail. Each detail cites a shown line, and code checks the line is shown. The context holds at most three sentences and 400 characters. It says what the code is for and how callers reach it, resting on the shown code and views, so a reader new to the project can follow the decision. The attrs 675 reading needed two such facts that the 120-character situation could not hold.

| Role | Label and detail, from the admitted view | Response, written after by `reveal` |
| --- | --- | --- |
| `accept` | Always. The change as proposed, described by what it ships and why | What the change fixed, from the observation at its head, and what shipped with it that a later change fixed or reverted |
| `keep_existing` | Always. The code before the change, and why | What the change would have fixed that stays broken, from the observation at `teaching_base` and the report |
| `accept_narrower` | Only from a participant's proposal, and only as a partial version that behaves unlike both the old code and the whole change through the change's entry points. Ships exactly the hunks code kept, and the label and detail name what ships and what is left out | What the partial version returned when it ran: code applies the kept hunks to the base and runs the discriminating probes on it |
| `request` | Only from a review comment's demand still open at the cut, on a line a discriminating probe ran. The option quotes the sentence code found, and the label and detail ask for exactly that | What the participant asked for, and that the behaviour at `teaching_base` stays live until the request is met |

Each response binds at least one `observation`, `absence` or `attributed_position` claim, and gate R1 refuses one that binds only recorded facts. A response that only restated a merge or a release date was the empty reveal the owner read in attrs 675.

A narrower option and a request have grounding `participant`. The model words only the options code offers: code drops any other, and an offered option still refused after the repairs stops the journey with `review_refused_twice` like any frame slot. The roles, which of them are required, and the claim kinds each response may use are the `option_roles` of the lineage record. No option's cost is shown before the decision: each response states it after, and U5 refuses a response that states only a gain or only a loss when its claims hold both.

The blind review receives the plan's content before the decision exactly as a reader meets it: the entry and explore beats with their exhibits and slots, and each option's label and detail. It receives nothing else. It answers `yes`, `no` or `unsure` on each of these, citing the text it means:

- B1. Nothing names a failure, a verdict, or what happened later.
- B2. The situation says what the code did and what the change does, and both statements are true of the cited lines.
- B3. Each option is an action a reviewer of this change could take, and its detail is true of the code.
- B4. Each option is a committed position, and no two ship the same thing. Shipping the change and keeping the code before it are enough on their own.
- B5. A reader new to the project could say, from the entry content alone, what the code is for and what the decision changes.

### After the decision

`reveal` receives the episode, the cuts, the skeleton, what `frame` wrote, and a numbered list of claims. Code builds the claims first:

| Claim kind | Built from | A sentence bound to it may say |
| --- | --- | --- |
| `recorded_fact` | A history event, or a relationship in state `explicit` or `corroborated` | That the event happened, when, and in which release |
| `observation` | One or more observations of one probe | What the code returned for that input at that revision, and that a line ran |
| `structural` | A query over pinned blobs with its pattern and scope: a member's presence, a call's receiver, a changed range | What the code contains or calls at that revision |
| `attributed_position` | An `EvidenceRef` into an issue, comment, advisory or release note | That the source says it, with the source named. The same beat must show a quote from that source |
| `absence` | A query over pinned blobs that found nothing, with its pattern and scope | That those files do not contain it |
| `interpretation` | Nothing | Allowed only in the payoff |

The lineage family uses every kind but `structural`, which is defined now so that a family resting on what the code contains needs no change to the contracts.

`reveal` returns, for each `reveal` and `after` beat, its `tab`, `title`, `text` and `aside`; the quote it shows, as a span selected by offsets that code copies from the stored version; the shown lines it cites, which code checks; each option's response; and the payoff.

### Placeholders

The writer never types a number, a date or a reference. It writes placeholders, and code renders them from typed fields in the style the existing cases use.

| Placeholder | Renders as |
| --- | --- |
| `{pr:4851}` | "Pull request 4851" at the start of a sentence, "pull request 4851" elsewhere |
| `{issue:4850}` | "Issue 4850" or "issue 4850" |
| `{release:v2.20.1}` | "Requests 2.20.1", from the profile's project name and the tag |
| `{date:E3}` | "29 October 2018", from event E3 |
| `{interval:E1,E3}` | "Eleven days later" or "eleven days later", computed from the two events |
| `{advisory:A1}` | The advisory's CVE identifier, or its GHSA identifier when it has none |

A template that names a pull request, issue, event or advisory outside the episode is refused.

### The second review

The second review receives each sentence with its claims, each claim with its evidence text or observation, and the quotes. For every sentence it answers whether the claims support it, citing the claim. For the journey it answers:

- U1. No sentence outside the payoff says more than its claims hold. The payoff binds the `interpretation` claim and is judged by U3 and U4.
- U2. Each response says what its own option would have shipped, kept or waited for, compares that with what happened, and grades nothing. A response that only restates what the change did or when it merged is `no`.
- U3. The payoff follows from the central claim.
- U4. The payoff could be acted on in another codebase.

A `no` sends the draft back once. An `unsure` passes and is listed at the top of the pull request.

### Repair

Checks and reviews locate each refusal to one slot. Repair runs per stage, `frame` then `reveal`, in at most two rounds. One real error in one sentence then costs that sentence, where rulebook 2 let it cost the journey.

1. The writer receives only the refused slots, each with its reasons, and the rest of the draft as fixed context. Every slot that was not refused keeps its text byte for byte.
2. Code runs the stage's gates on the new text. The review then judges the changed slots, and the journey-level rules again where the changed text bears on them.
3. A slot still refused after the second round takes its fallback.

| Slot | Fallback |
| --- | --- |
| A `reveal` or `after` beat's `text` | A template over the beat's event: "{pr:N} was merged on {date:E}.", "{release:T} shipped it on {date:E}.", "{issue:N} was opened on {date:E}." The beat's quote carries the rest |
| A beat's `tab` and `title` | The event's kind, with its date or release |
| An `aside` | Dropped |
| An option's response | What the code the option stands for returned: "Shipping it, `call` returns X; after pull request N, the same call returned Y" for `accept`, "Keeping the old code, …" for `keep_existing`, "In the narrower version, …" for `accept_narrower`, and "Until the request was met, …" for `request` |
| `topic`, `area`, `situation`, an option's label or detail | None. `frame` returns three candidates for each, and code keeps the first that passes its checks. A slot refused through both rounds stops the journey with `review_refused_twice` |
| The payoff | None. It stops the journey the same way |

A template states only typed fields of its claims. It is bound to them, passes the prose gates by construction, since an observation binds its probe's call and the value as Python prints it, and is sent to no review. The bundle records which slots are templated, and [section 11](#11-journey-quality) counts them.

### Rendering to the current case format

The `codecourt_case` adapter renders a validated plan as the case folder of [section 12](#12-what-the-adapter-writes). It is the only code that knows `case.yaml`, the directions or Unwind.

| The adapter declares | Value |
| --- | --- |
| Capacity | Exactly one decision, with two to four options whose roles map onto the directions, `accept` and `keep_existing` always among them. At most two files and three views, a quote disclosed at entry counting as a view. A diff of at most 60 changed lines, 240 lines an excerpt, 80 a view |
| Events it can show | `reviewed`, `merged`, `released`, `disclosed`, `reverted`, and `reported`, which it writes as `broke` |
| Slot limits | Situation 120 characters. Option label 40, detail 90, response 200. Beat tab 32, title 60, text 320, aside 240. Quote 320. Payoff 200. Two sentences at most in each. A quote disclosed at entry may run to 1,500 characters, as a saved source does |

| `case.yaml` field | From the plan |
| --- | --- |
| `key` | `<repository name>-<pull number>-<slug of the title as of the boundary>`, at most 80 characters |
| `repository`, `language` | The profile |
| `title`, `topic`, `area`, `situation` | The entry beat's slots. The title is the pull request's title as of the boundary |
| `files`, `views` | The code and view exhibits, in order. A quote disclosed at entry is written as a Markdown view labelled by its source, such as "Issue 4850", holding the quoted paragraphs and nothing else |
| `directions`: `carry`, `keep`, and `narrow` or `hold` when offered | The options with role `accept`, `keep_existing`, `accept_narrower` and `request`, through a table the adapter holds: label, detail, and the response as `echo` |
| `unwind[]` | One entry per `reveal` and `after` beat, in order: `date` and `kind` from its event, `tab`, `title`, `text` and `aside` from its slots, `sources` from its quote exhibits, `cites` from its citations |
| `taken` | `hold` when the record's outcome is `revised_before_merge`, else `carry` |
| `lesson` | The payoff |
| `provenance` | `kind: adapted`, the pull request, and a note built from the excerpt map: the files, the members shown, and each changed member left out |
| `record` | The cuts and the episode. `review_notes` and `later` are one templated line per event |
| `revision` | 1, then one more for each republication |

A plan the adapter cannot show comes back `Unrendered` with one reason: `no_decision`, `several_decisions`, `options_do_not_map`, `over_capacity` or `event_kind_unsupported`. Such a plan has passed its gates. It is kept under `plans/`, counted by `curator status`, and published when an adapter or an app change can show it. F1 and F2 plans always fit, because their skeleton is one decision with one option for each of the four roles the adapter maps.

## 10. Gates

A journey is published only when every gate that applies to it holds. Gates come in three sets: universal gates on the episode and the plan, which every family meets; family gates, which a family's record names; and adapter gates on the rendered case. `check` is decided by code, `observe` by the sandbox, and `review` by a model request that can only refuse. Each gate's failure is an abstention reason of the same name, stored with the candidate and counted by `curator status`.

The gates decide whether a journey is true to its history and says no more than its evidence. None decides whether it is worth reading. [Section 11](#11-journey-quality) evaluates that apart.

Every gate, review rule and editorial flag is one record in `curator/curator/domain/rules.py`, naming its id, what it requires and what enforces it. The tables below are rendered from those records, and each prompt states its rules in the words its record holds for that prompt. A test refuses a rule id that code, a prompt or these tables name without a record.

### The central claim

Every plan names the one claim it exists to show. What may warrant that claim is the family's choice, and that it is warranted is universal.

| Gate | Rule | By |
| --- | --- | --- |
| W1 | The plan names a central claim, and its kind is one the family's record allows | check |
| W2 | The central claim resolves: an observation that gave the same result twice, a structural or absence query that gives its recorded result against the stored blobs, a recorded event, or an attributed span that resolves and is quoted in the plan. An `interpretation` is never a central claim | check |

### Sources

| Gate | Rule | By |
| --- | --- | --- |
| S1 | Every `EvidenceRef` and every excerpt resolves to stored bytes with the recorded hash | check |
| S2 | Every collection the journey reads a fact from was paged to its end | check |
| S3 | Code is shown only from a repository whose profile names an OSI licence, and text is quoted only from a version whose `use` allows it. `policy.yaml` sets `use` by source class: repository code `excerpt`; issues, pull requests, comments, release notes and advisories `quote`; anything else `metadata_only` | check |

### Code

| Gate | Rule | By |
| --- | --- | --- |
| C1 | Every line of every code and view exhibit appears, in order, in the upstream blob at its declared revision. A marker line is exempt, and its count equals the upstream lines between its neighbours | check |
| C2 | What was removed is whole module-level statements and whole class members, and, in a journey whose evidence is tests, the runs inside a kept member that [section 8](#8-from-episode-to-cut) allows. Every shown line is byte-identical to upstream. A line of a member, or a class header, that both revisions hold is shown on both sides or on neither. A journey whose evidence is harness probes holds no marker | check |
| C5 | Every excerpt without a marker parses | check |
| C6 | Every member the pull request changed in a shown file and the excerpt leaves out is named in the provenance note | check |
| C7 | Every member that holds a marker is named in the provenance note | check |

C4 of rulebook 1, the size of the working set, is now the adapter's capacity, gate L0.

### Time

| Gate | Rule | By |
| --- | --- | --- |
| T1 | Every exhibit disclosed before a decision, and every version in that decision's admitted view, has `available_by` at or before its cut's boundary, on a basis other than `unknown` | check |
| T2 | The input manifest of the `frame` job and of the blind review is a subset of the admitted view plus this rulebook | check |
| T3 | Nothing in the prose before a decision is known only from later. That covers an identifier, number, version, issue or pull request number, or advisory identifier that occurs in a later version of the episode and in no admitted one. It also covers a run of two or more content words, lowercased with stop words and a plural `s` removed, that occurs in a commit message, title, or first 500 characters of a body dated after the boundary and in no admitted text | check |
| T4 | The prose before a decision holds none of the words its family's record lists, or their inflections, except inside the title as of the boundary, inside code and inside a quote. The lineage family lists: bug, fix, leak, vulnerable, regression, broke, broken, wrong, unsafe, flaw, revert, CVE | check |
| T5 | The blind review answers `yes` to B1 through B5 | review |

The content before a decision is every exhibit and slot of the plan that is disclosed at entry or on request, with the options' labels and details. For `codecourt_case` it must equal what the app serves before a kept call: the title, topic, situation, repository, language, each direction's key, label and detail, each view, the diff, and the link preview card's text. A test renders that content for every case on `main` and compares it with what `app/case_payloads.py` serves.

### Prose

| Gate | Rule | By |
| --- | --- | --- |
| P1 | Every slot is within the target adapter's limits of length and sentences | check |
| P2 | Every placeholder resolves to a typed field of this episode | check |
| P3 | Every number in rendered prose came from a placeholder, or occurs in a bound evidence span, a bound probe, or the shown code | check |
| P4 | Every span in backticks occurs in the shown code, in a bound probe's arguments or value, or in a bound evidence span | check |
| P5 | No login or personal name of anyone in the episode appears in anything served | check |
| P6 | Every sentence shown after a decision is bound to at least one claim of a kind its slot allows | check |
| P7 | Every quote is an exact span of its stored version, within the adapter's quote limit, and the saved source holds it | check |
| P8 | The second review answers `yes` on every sentence and on U1 through U5 | review |
| P9 | The payoff holds no repository name, file path, or identifier from the shown code | check |
| P10 | Each option's response is bound only to the claim kinds its role's `response_claims` allows. For the lineage family those are the rows in [section 9](#9-planning-the-journey) | check |
| P11 | No sentence states that something does not exist or was not done, unless it is bound to an `absence` claim | review, check |

### The catalogue

| Gate | Rule | By |
| --- | --- | --- |
| K1 | No published case reviews the same pull request at the same cut, or shares half of its changed lines | check |

### The lineage family

These are the gates the lineage record names: E1 to E8 and R1. The held record names E1, E2, E3, E5 and R1. E4, E6 and E8 read a report the held family does not have, and E7 compares the change with a consequence it does not have. Rulebook 3's E9 and E10 went with F2 and F3.

| Gate | Rule | By |
| --- | --- | --- |
| E1 | At least one discriminating probe | observe |
| E2 | Every observation the journey depends on gave the same result in two fresh containers | observe |
| E3 | Attribution is `regressed` or `introduced_with_target`, and its commit belongs to the reviewed pull request | observe |
| E4 | The report beat cites a line that a discriminating probe executed at `reviewed` | check |
| E5 | For harness probes, the harness builds its synthetic module from the excerpt alone, and the probes give the same values against the excerpt as against the upstream blobs, on both sides. For tests, every member of a shown file that the reviewed pull request changed and a discriminating test ran at `reviewed` is kept, and every hunk the pull request changed in a kept member is shown | observe, check |
| E6 | A sentence that says what the report describes is bound to an `attributed_position` claim into the report, and a sentence that says what the code does is bound to an `observation`. The two are joined only when the fix closes the report, by a `closes` relationship in state `explicit` | check |
| E7 | Every line whose execution differs between the reviewed and the consequence's revision, for the discriminating probe, is a shown line | observe, check |
| E8 | A quotable source states what was wrong: the issue the fix closes, an advisory, or the fix's own description | check |
| R1 | Every option's response binds an `observation`, an `absence` or an `attributed_position` claim, so none restates only a merge or a release | check |

Five rules of rulebook 1 are no longer gates. The project's approval and its own tests agreeing, the untested input, the report's author, and the reading cost are recorded as signals in [section 11](#11-journey-quality). The minimum of three changed lines is gone, because a one-line change can carry the whole lesson. A change that matches no track goes to the profile's default track.

### The revised family

The revised record names E1, E2, E3, E5, E7 and R1, and these two of its own. E4, E6 and E8 read a report it does not have.

| Gate | Rule | By |
| --- | --- | --- |
| V1 | The decision turns on a review comment by someone other than the pull request's author and no bot. The cut shows the commit it was written on, at the moment it was written, with the line it points at, and admits nothing of that review | check |
| V2 | The merged version changes the function that comment points at, and a discriminating test ran that function at the commit the reviewer saw | observe, check |

### The adapter: `codecourt_case`

| Gate | Rule | By |
| --- | --- | --- |
| L0 | The plan is within the adapter's capacity and uses only events it can show. A plan that is not comes back `Unrendered` and is kept | check |
| L1 | The case contract's fixture check passes on the tree, `python -m app.check_fixtures --root <tree>` today | check |
| L2 | `evidence/check.py` passes for each new case under CodeCourt's test | check |
| L3 | The fixture tests the case contract names pass in the delivery's worktree | check |
| L4 | Link preview cards are rendered, and no stale image remains | check |

### Reasons that are not a gate

A candidate can also stop before any gate is reached. These reasons are stored and counted the same way: `family_not_enabled`, the trajectories `changed_again` and `unknown`, `held` when the selection rule refuses the change, `fix_without_introducer`, `no_discriminating_probe`, `unharnessable`, `environment_unresolved`, `no_report`, `no_admissible_report`, `over_capacity`, `source_gap` with the missing version, `budget_paused`, `model_limited` when the model route's usage limit ends the run, `model_refused`, `review_refused_twice`, `editorial_unread` when the editorial read of a journey whose gates passed gives no usable reply. Delivery refuses a challenge with `case_exists` or stops a branch with `search_copy` or `touches_catalogue`, under [section 13](#13-publication-audit-and-withdrawal).

## 11. Journey quality

Three things are evaluated apart and recorded apart: whether a journey is true to the history, whether its central claim is warranted, and whether it is worth a reader's time. The gates settle the first two. This section is the third, in three steps of rising cost: signals that code computes for every plan, one editorial read by the model for every plan, and a human reading of a sample. Reader figures join them once a journey is live.

Only the last two say anything about readers. The signals and the editorial read are screens, and nothing in this document treats either as evidence that engineers will engage.

### Signals

`evaluate` computes these for every plan and stores them in the bundle as `QualitySignals`. Each was considered as a gate and refused, because it would drop journeys worth having.

| Signal | Records | Why it is not a gate |
| --- | --- | --- |
| `accepted_by_project` | Whether a review approved the reviewed revision, and whether the approver was someone other than its author | A change merged without a review can still be worth reading |
| `own_tests_agree` | Whether probes from the change's own tests give, at the reviewed revision, the value those tests assert | A harness that cannot reach a test says nothing about the change |
| `input_untested` | Whether no call to the target in any test at the reviewed revision passes the discriminating arguments. When true it also builds the `absence` claim a `defer` response may use | A tested input whose expected value later changed is a requirement that moved, and that is a journey too |
| `independent_report` | Whether someone other than the fix's author reported the consequence | A maintainer's own catch is still a catch |
| `days_to_report` | Days from the release that held the change to the report | |
| `review_depth` | Review comments and distinct reviewers before the boundary | |
| `reading_cost` | Lines shown at entry, lines behind exploration, changed lines | Short and long changes both teach |
| `options_grounded` | How many options come from a participant and how many are counterfactual | |
| `mechanism_shown` | The share of the lines the central claim cites that the entry beat shows | |
| `templated_slots` | Which slots took a fallback template | A flat sentence that is true beats a lost journey. Whether it reads well is for the human reading |

A family without probes leaves the probe-based signals empty.

### The editorial read

One model request per plan, after its gates pass, reads the plan as a reader would meet it: first the content before the decision alone, then the whole. It returns flags, each with the text it refers to.

| Flag | Raised when |
| --- | --- |
| `question_unclear` | It cannot say in one sentence what the reader is deciding |
| `answer_given_away` | It names what happened from the content before the decision, and cites what told it. A history the model remembers raises this too, and the flag does not tell the two apart |
| `options_overlap` | Two options would ship the same thing |
| `no_stake` | Nothing in the plan says what depended on the change |
| `payoff_restates` | The payoff repeats the reveal and gives no rule a reader could carry |
| `incoherent_order` | A beat relies on something a later beat shows |

A flag never fails a gate, never promotes a plan and never blocks delivery. Each flag heads the delivery's pull request with the text it quotes, beside every templated slot, and the owner's reading decides. The read catches defects a careful editor would catch. It measures nothing about readers.

### The human reading

A reader takes the journey as the app shows it, on the site or for a shadow pull request on the local stack from its branch, before opening its bundle, and answers four questions with yes or no and one sentence each.

| Question | Asked as |
| --- | --- |
| Coherent | Could you say what you were deciding, and follow what happened? |
| Interesting | At the decision, did you want to know what happened? |
| Substantive | Did taking a position need reasoning about the code, beyond reading the diff's words? |
| Worth exploring | Would you open a second journey like this one, or send this one to a colleague? |

A journey is worth presenting when Coherent and Substantive are yes and at least one of the other two is. The answers are a `QualityRecord`: the case, its revision, the reader, the four answers, the four sentences and the date. The reader is the owner until others are invited, and every record names its reader, so one person's taste stays visible as one person's.

Every delivered journey is read.

### Readers

Reader figures and `curator audit` were never built and are no longer planned. [The curator's history](curator-history.md#3-what-the-refactor-removed) records them.

### What the results change

| Result | Effect |
| --- | --- |
| Signals, flags and templated slots | They head the pull request and block nothing |
| Thirty human readings | `curator status` prints, for each signal and flag, how often it agreed with worth presenting. Before that table exists no signal or flag is described as predicting quality, and after it only by that table |

A quality result never alters a gate's result, and a gate's result never counts as quality. A journey can be true and dull, and the records keep the two apart.

## 12. What the adapter writes

The `codecourt_case` adapter renders a plan to a draft, and `write` puts these files in the case folder and nothing else.

```text
app/fixtures/cases/<key>/
  case.yaml
  <name>.before.py, <name>.after.py     one pair per shown file
  <view files>
  sources/<kind>-<id>.md                the paragraphs that hold each quote, at most 1,500 characters each
  evidence/check.py                     the standard script, the same bytes in every curated case
  evidence/probes.json                  the probes and the value each gave on each side
  evidence/bundle.json                  the Bundle
```

`evidence/check.py` holds only `run(case)`, and `probes.json` names the tier its evidence came from. For harness probes, `run` runs `app/evidence_harness.py` on `probes.json` against the case's own files and asserts each recorded value. For tests, `probes.json` records each discriminating test's result upstream on each side, with the exception and message of a failure, how many runs agreed, and the SHA-256 of each shown file. `run` then asserts that each shown file still has those bytes, that every result agreed in at least two runs, and that each test gave a different result on the two sides, by its outcome or by the exception or message it failed with. `bundle.json` is never served. A family without probes writes no `check.py` and no `probes.json`, and its bundle is its evidence.

A saved source holds the paragraphs its quotes touch. From a list it holds only the items they touch, and from release notes it opens with the release's heading. It is named for what it is, `issue-4850.md`, `pull-4851.md`, `HISTORY-v2.20.1.md`, and its URL in `case.yaml` is the permanent one: an issue or pull request address, or a `blob/<tag commit>/` address for release notes.

`write` then places the case. Every track CodeCourt's `main` holds is closed, because the curator adds to the catalogue and never edits it. A key under `moved` in `journeys.yaml` is closed too, because its address redirects to the track that took its cases. The case goes to the first open track whose paths match, or to the profile's `default_track`, and a closed or full track continues as the next numbered one. The next Requests challenge therefore opens `requests-credentials-5`, because CodeCourt lists `requests-credentials` and has retired 2 to 4. When the track does not exist it creates the file from its first case, adds it to `journeys.yaml`, and derives `service` as up to four `def` lines that the new cases show, most shared first. A profile only groups cases, so none of its words reach a page. The track takes the profile's `topics`, and each of its `themes` only when one of the theme's words appears in what the cases show. A track holds at most eight cases, and a ninth starts `<key>-2` with words of its own.

## 13. Publication, audit and withdrawal

`deliver` commits a batch of new challenges, proves it against CodeCourt, and opens a pull request that the owner merges or closes. The curator adds to the catalogue on `main` and never edits it. An audit after publication can withdraw a case.

### Delivery

`curator deliver --tree <dir> --via claude-code` takes the challenges builds wrote into a fixture tree. It skips any already on `main` with the same bundle or in an open curator pull request, and it blocks one whose key `main` holds with another bundle with `case_exists`. Editorial flags and templated slots block nothing. It then puts the oldest two on a branch, checks them with CodeCourt's own code, and opens one pull request. The owner reviews each challenge on CodeCourt and merges or closes the pull request. Nothing reviews curator output in artifacts or HTML previews.

1. Fetch `main` and create `curator/<date>-<first case>` in a worktree under the store, so the owner's checkout is never touched. Copy each challenge into `app/fixtures`, place it as `write` does outside every track `main` holds, and commit each as one commit.
2. Add the search copy and render the link-preview cards with `python -m app.link_preview` and `frontend/scripts/render-og.mjs`, committing both with each challenge. The model drafts the words through the route `--via` names. One request per new case returns its search copy, from the case's `case.yaml` and repository. One request per new track returns the journey's title, destination, introduction and search copy, from what its cases show before a call. Each entry is held to the contract's `MAX_SEARCH_TITLE` and `MAX_SEARCH_DESCRIPTION`. An answer past a limit is asked once more with the overrun named, and a second overrun or a refusal stops the delivery with `search_copy`. The entries go at the end of their sections in `app/search_copy.yaml`, and a case's entry is dated the delivery day. A new track's entry is drafted with the last challenge, once every chosen case has joined the track. `curator/domain/journey_copy.py` then checks the journey's words against its cases. Unsupported subjects, outcomes the cases hold back, wrong counts, numerals in a title and near copies of a published journey stop the delivery, after one repair request that names them. What only a person can judge becomes a question at the top of the pull request. The branch may change no existing file besides `app/fixtures/journeys.yaml` and `app/search_copy.yaml`, and any other change stops the delivery with `touches_catalogue`. Then run `python -m app.check_fixtures`, each case's evidence check, and the tests that read fixtures: `test_check_fixtures`, `test_search_copy`, `test_journey_evidence`, `test_link_preview` and `test_practice`, leaving out the link-preview tests that call a running app. They run from the worktree in an environment `uv` builds from its `requirements.txt` under the store, so the owner's virtual environment is never changed. A failure stops the delivery with its output, and nothing is pushed. The onboarding tests need the browser stack and run in CI.
3. Push, and open one pull request with the owner's `gh` session. Its body opens with the review notes: per challenge, every editorial flag with the text it quotes, every templated slot and every `unsure` review answer. It then lists, per challenge, the function, the change's pull request and the two commits its cut compares, the consequence's pull request and its two commits, the table's rows with what each returned at those four commits, every gate with its result, each review answer, the quality signals and the model cost.
4. Stop there. `.gitattributes` marks each case's `evidence/bundle.json` as generated, so GitHub collapses it and the diff shows what a reader sees. The owner merges or closes it. A merge deploys to production like any change, which serves as the review environment while the owner is its only user. A challenge that falls short is closed, never edited. Closing the pull request, or a later one of the owner's that removes a case, withdraws it.
`policy.yaml`'s `delivery` names the repository, the base branch, the remote and the number of challenges one pull request carries, two today. The local worktree and branch are removed after every delivery.

### Modes

Auto mode, which would have merged a pull request once CI passed, was never built and is removed. [The curator's history](curator-history.md#3-what-the-refactor-removed) records it.

### Fidelity audit

The auditor checks the published case against its bundle, after the human reading so that the reading is not coloured by it. Each of these is a critical defect.

| Defect |
| --- |
| A served statement is false |
| Something before the decision reveals what happened |
| A quote is not the source's words, or is attributed to the wrong source |
| A behaviour or a fact about the code is claimed beyond what its evidence holds |
| Shown code is not what upstream held |

The audit follows the same sample as the human reading. One critical defect withdraws the case and marks for audit every published case built with the same prompt and policy hashes. Two reports of "the record is wrong" from different accounts mark a case for a fidelity audit within seven days.

Ten clean journeys say little about the rate: with no defect in ten independent journeys the one-sided 95% upper bound on the defect rate is 26%, in thirty it is 9.5%, and in sixty 4.9%. The gates carry the weight. The audit exists to catch a failure the gates share.

### Revision and withdrawal

The curator never rebuilds or revises a case on `main`. A later discovery about a published case is the owner's to act on, and a case is withdrawn by a pull request of the owner's that removes it.

## 14. Changes to CodeCourt

Six changes to the app make curated cases publishable without hand edits. The coordinator owns all of them.

| Change | What | Needed for |
| --- | --- | --- |
| A1 | `app/evidence_harness.py`, with tests that run the reference probes against the two redirect fixtures | M1 |
| A2 | `tests/test_track_evidence.py` finds every `*/evidence/check.py` instead of a fixed list, and requires one for every case whose `evidence/bundle.json` holds probes | M4 |
| A3 | `case.yaml` accepts `revision` (default 1), `corrections` (date, revision, text of at most 240 characters) and `withdrawn` (date, text). `case_attempts` gains a nullable `case_revision`, set on new calls. An attempt on an older revision shows the correction under Unwind's heading. A track file accepts `withdrawn`, a list of case keys that stay loadable, are served only to an owner who kept a call on them, and count in no listing, total, card or suggestion | M5 |
| A5 | A view accepts an optional `origin` URL, the blob at its commit, shown behind **Source** | M4 |
| A6 | Event kinds `objected` and `revised`, each with a pictograph, in `app/practice.py`, `frontend/src/types.ts` and `pictographs.tsx` | M7 |

`tests/test_check_fixtures.py` asserts "9 cases in 2 tracks". A2 changes it to count the folders.

## 15. Acceptance

Routine tests run offline against captured responses in `curator/tests/golden/`. A separate canary with a credential reads the live API weekly and reports drift, and it never rewrites the golden files.

### The reference episode

The seed is `psf/requests` pull request 4851. The retriever receives the seed and the profile. A test holds the expectations below, which the retriever never sees.

| Expectation | Value |
| --- | --- |
| Fix head, pull-request base, merge | `ea9436a5d6a5934a906e91202349aabf9af75d15`, `7c812e919b3cd3267c2159be96ad63fff3dd1260`, `eaab47f033cae3bd443abb6707dfc30ae3482c36` |
| Closed issue | 4850 |
| Probes from the test diff | Twelve on `should_strip_auth`: the four rows of `test_should_strip_auth_default_port`, and eight older assertions in the same file |
| Discriminating probes | The four rows: `https://example.com:443/foo` to `https://example.com/bar`, `http://example.com:80/foo` to `http://example.com/bar`, `https://example.com/foo` to `https://example.com:443/bar`, `http://example.com/foo` to `http://example.com:80/bar`. Each strips at `7c812e91` and keeps at `ea9436a5` |
| Controls | The eight older assertions, with equal values at `857e9b7a`, `7c812e91` and `ea9436a5` |
| Attribution | `introduced_with_target` at `857e9b7ac20c3accf4cc328f594aecb8b6a644a6`, where `should_strip_auth`'s table saw the rows flip from `absent`. It belongs to pull request 4718 |
| Introducing pull request, head, base, merge | 4718, `857e9b7a…`, `dd754d13de250a6af8a68a6a83a8b4419fd429c6`, `c45d7c49ea75133e52ab22a8e9e13173938e36ff` |
| Linked issue of 4718 | 4716 |
| Releases | `v2.20.0` at `bd840450c0d1e9db3bf62382c15d96378cc3a056`, notes dated 2018-10-18. `v2.20.1` at `6cfbe1aedd56f8c2f9ff8b968efe65b22669795b`, notes dated 2018-11-08 |
| Journey's cut | `reviewed` `857e9b7a…`, `base` and `teaching_base` `dd754d13…`, outcome `merged_then_fixed` |
| Consequence's cut | `reviewed` `ea9436a5…`, `base` and `teaching_base` `7c812e91…`, outcome `merged`, never composed |
| Harness | Every cell of the table in [section 2 of the history](curator-history.md#2-what-was-verified-while-writing-this), with `rebuild_auth` as the target and `'Authorization' in args[0].headers` read after the call |
| Beats after the decision | `reveal`: `released` 2018-10-18. `after`: `reported` 2018-10-29, rendered as `broke`, then `released` 2018-11-08 |
| Shown members | `rebuild_auth` and `should_strip_auth` in `requests/sessions.py` |

The review timestamps recorded on 31 October, 2018-09-14 12:07:27 UTC for `857e9b7a` and 2018-10-29 12:48:17 UTC for `ea9436a5`, are checked by the canary and are not part of the offline test. Git gives the merges at 12:08:04 and 12:48:36 UTC on those days.

### Tests by component

| Component | A test must show |
| --- | --- |
| Store | A second `put_object` of the same bytes writes nothing. A job interrupted before its rename leaves no result, and the rerun commits one. A journal replays to the same state. A second writer is refused |
| Sources | Pagination to the end, a capped list marked partial, an `ETag` revalidation, 403 and 429 with a stored retry time, a missing commit recorded as a gap, a redirect to a private address refused. A body edited after the boundary gets basis `unknown` and is excluded, and the same body unedited is admitted at its creation time. A renamed title resolves to its text as of the boundary |
| Harness | The reference table, cell for cell. A target with an unresolved name is `unharnessable`. Each forbidden node is refused by name. A loop that never ends is `timeout`. An annotation that names a missing class does not fail the run |
| Table | `should_strip_auth`'s reference table: twelve rows flip where pull request 4718 created it, four flip again at pull request 4851, and the 2019 cell the harness could not run stays unobserved. Cells follow each observation's probe whatever order a batch returns |
| Cut and distil | The reference cuts. C1 and C2 fail when one line of an excerpt is altered, when a statement inside a function is removed, and when a member is reordered. The existing `netrc-hostname-lookup` files fail C1, and the three other Requests cases pass. For a tests journey, a 200-line member with one changed hunk is cut to its signature, the enclosing headers, the hunk with three lines of context, and markers. A marker with a wrong count fails C1, a line that ran differently and is not shown fails E7, a marker in a harness journey fails C2, and a marked member the provenance note does not name fails C7 |
| Frame | The job's input manifest equals the admitted view. A fake writer that returns "Treat default ports as equal first" for the journey's cut fails T3. A situation containing "leak" fails T4. The existing `redirect-auth-root-uri` requirements view fails C1 when offered as a view |
| Reveal | A template with a typed number fails P3. A placeholder for an issue outside the episode fails P2. A quote with one word changed fails P7. A report beat citing a line the probe did not execute fails E4. A sentence saying no test existed, with no `absence` claim, fails P11. A login in a response fails P5 |
| Validate | Each gate has one test where it passes and one where its failure is the abstention reason. Removing issue 4850 from the store makes the report fall back to the fix's description and sets `independent_report` false. Removing that description too gives `no_report`. A changed byte in a stored object fails S1 |
| Write | The reference case, written into a copy of the fixtures without the hand-written redirect cases, passes `python -m app.check_fixtures`, and its `evidence/check.py` passes. With the case present, K1 drops it. Writing twice changes nothing |
| Publish | A batch already delivered opens no second pull request. A failed CI run merges nothing. A push after the checked commit is not merged. Withdrawal leaves an owner's kept call readable |
| Security | Text in an issue body that addresses the model changes no tool, URL, policy or gate. A probe whose arguments try to reach a file or the network observes nothing and fails closed. A drawing or markup in a quote is served as text |
| Families | No stage's code names a family. A test registers a stub family whose central claim is an `attributed_position` and whose record names no evidence builder and no family gate. A hand-built episode and plan for it pass every universal gate, and no lineage gate is evaluated. The same plan with an `interpretation` as its central claim fails W2. A family that `policy.yaml` does not enable gives `family_not_enabled` |
| Plan | The lineage skeleton gives the beats of [section 9](#9-planning-the-journey) for the reference episode. An exhibit disclosed at entry whose version is dated after the boundary fails T1. A plan with no decision validates, and so does a plan with two |
| Adapter | The reference plan renders to one case, with its context. Plans with no decision, with two decisions, with five options, and with an `objected` event each come back `Unrendered` with their reason and are stored under `plans/`. A slot over its limit fails P1 before rendering. No module outside `adapters/codecourt_case.py` and `services/write.py` contains the words `carry`, `echo` or `unwind` as a field name |
| Quality | Signals are computed for the reference plan, with `input_untested` true. An editorial flag changes no gate's result and blocks no delivery. A reading with Coherent answered no is not worth presenting |
| Gate R1 | A response bound only to a merge fails R1, and a refused response's template states the consequence's observed result |
| Repair | A draft with one refused sentence sends back that slot alone, and every other slot's text is byte-identical afterwards. A slot refused through both rounds takes its template, which passes P2 to P7 and is sent to no review. A refused `aside` is dropped. A refused payoff stops the journey. `templated_slots` names each templated slot, and the delivery's pull request lists each one first |

### The unseen run

The unseen run can be made once, so it waits. It starts only after the development profiles have produced, with policy and prompts frozen, at least three journeys that pass every gate, from at least two repositories, where a pair counts as one and an F3 as one. The second tier was tuned on five development repositories and reached 66 of 100 of their fixes against 25 of 100 unseen ones, 20 of those 25 in one repository. So `agronholm/anyio` and `pallets/quart` join the development profiles first, and the tier meets asynchronous test suites there, with no rule tuned on an unseen result.

`curator run` then goes once over six profiles: `urllib3/urllib3`, `encode/httpx`, `pallets/werkzeug` and `Kludex/starlette`, whose reach probe P4 has measured, and `pallets/jinja` and `python-jsonschema/jsonschema`, which nothing has read. Each has a window from 2019, and the budget is 60 seeds and 15 US dollars across the six. Policy and prompts are frozen before it starts. The run must report the count at every gate, every abstention reason, and the cost per journey that passed, with the two unread profiles reported apart. It succeeds with at least three journeys from at least two repositories that pass every gate with no hand edit and are judged worth presenting in a human reading, counted as above. With fewer, expansion stops, the report says which gate removed the most candidates, and the next change is to that gate's reach, and never to hand repair.

## 16. Budgets and policy

`policy.yaml` holds these defaults. They are starting values to measure in the unseen run, and none is a measured result.

| Limit | Per episode |
| --- | --- |
| HTTP requests, retries included | 150 |
| Artifact versions | 300 |
| Stored source bytes | 20 MiB |
| Size of one fetched body | 1 MiB, larger bodies are stored and never passed whole to the model |
| Sandbox | 5 minutes of CPU, 10 seconds a probe, 16 probes a case. The second tier adds 20 minutes of test runs, provisioning included |
| Tables | 12 revisions and 24 rows a table, 10 tables a run, and 3,600 sandbox seconds for every table of one repository together, from `policy.yaml`'s `lineage` section |
| Model requests | 30, counting repair rounds. An episode yields one journey, needing frame, the blind review, reveal, the second review and the editorial read, with at most two repair rounds each of frame and reveal. A repair round sends only the refused slots, so it is small |
| Model tokens | 160,000 in and 24,000 out |
| Active time, waits excluded | 15 minutes |
| Cost | 1.50 US dollars, reserved before the first model request from the price table in `policy.yaml` |

A candidate reaches the model only after every `check` and `observe` gate that reads no prose holds: the source and code gates, T1, K1, and the family's evidence gates, which for the lineage family are E1 to E3, E7 and E8. A behaviour change with no consequence stops before any of them, with no model request. The model's cost is paid only for candidates that already have their evidence. The editorial read is one request more, and it runs only for plans that passed their gates.

Every candidate's requests, bytes, tokens, seconds and cost are logged whether it passes or not, and `curator status` reports cost per published journey over all of them.

## 17. Security

- Upstream code runs only in the sandbox, after the AST policy, with no network and no credential. The same policy guards `evidence/check.py` when CodeCourt's CI runs it.
- Everything fetched is data. Issue bodies, comments, commit messages and file contents are passed to the model inside delimiters as quoted material, and the model's reply is accepted only as schema-valid data whose every reference code resolves. The model has no tools.
- A URL is fetched only when it is on the host allowlist. Redirects are followed by hand, each hop checked against the allowlist and refused for a private, loopback or link-local address. No credential is sent to any host but GitHub's API.
- Paths written under a case folder are built from a fixed pattern and a slug of `[a-z0-9-]`. A name from upstream is never used as a path.
- The publish token can write contents and pull requests in this repository and nothing else. It exists only in the publish zone.
- Quotes are served as text. The loader already refuses markup in drawings, and the curator writes no drawing.

## 18. Milestones and work packages

The milestones M0 to M7, the split among four workers and the feasibility probes P1 to P5 planned the first build. They are kept in [the curator's history](curator-history.md#4-the-first-build-plan), where the labels elsewhere in this document point.

## 19. Assumptions and limits

- The harness reaches functions whose behaviour follows from their arguments and simple object state. Code that needs I/O, concurrency, a framework's runtime or a C extension is out of reach of the harness. The second tier reaches it when the project's tests run from wheels on an interpreter from 3.8, and how much real history that leaves is what P4 and the unseen run measure.
- The second tier runs old code on a newer interpreter and newer packages than it was written for. Tests written before 2019 often use pytest features that pytest 4 removed, and no pytest older than that runs on 3.8. A test runs against the newest pytest of its date even where the project pinned an older one, and a deprecation the project's configuration turns into an error then stops it.
- A tier-2 case proves less on its own than a harness case. CodeCourt cannot rerun the project's tests, so its check confirms that the shown files are the bytes the curator verified and that the recorded runs agreed.
- Attribution finds where a probe's value began. It does not show that the introducing change is the only cause, and a journey's prose says what the code returns for an input and what a source reported, never why a maintainer acted.
- Choosing which members to show uses the later fix, because the probe that selects them comes from it. Rule 2 of distilling keeps every changed member in the file so the failing one does not stand alone, and E7 and C6 record what the choice left out. A reader still gets a narrower view than the original reviewer had.
- The model has read the public history of well-known projects. T2 keeps later text out of the blind stage's input, and T3 and T4 catch what the model brings from memory only when it surfaces as a token or a listed word. The blind review and the audit are the remaining checks.
- A force-pushed commit was readable by hash eight years later in the one case tried. GitHub does not promise that, and a missing commit is a recorded gap that drops the cut.
- Quoting short spans of public issues and release notes with a link follows the practice of the existing cases. The policy classes in S3 are defaults set by the owner, and nothing here is legal advice.
- Whether engineers return to these journeys is not something the curator can establish. The gates make a journey true and bounded. The human readings of [section 11](#11-journey-quality) are the only evidence of interest, and they start at zero. Neither the signals nor the editorial read stands in for them.
- The situations in [section 3](#3-families) beyond F1, F2 and F3 have contracts and gates that admit them, and no evidence builder, skeleton or acceptance table. The stub-family test shows the pipeline does not exclude them. It does not show that any of them yields good journeys.
- A plan's prose is written to one adapter's slot limits. A second adapter with other limits needs `frame` and `reveal` run again. The episode, its evidence and the skeleton are reused.
- F3 may read as an obvious approval. No gate can tell, and only the human reading's Substantive answer does. If most F3 journeys read that way, the family is disabled in `policy.yaml` and the pair stands alone.
- Hunks sharpen what distilling already does, which is to choose the excerpt with the later fix in hand. Showing every changed hunk of a kept member limits that and does not remove it.
- A templated sentence is true and flat. How many a journey can carry before it stops being worth reading is not known, and the third in [section 11](#11-journey-quality) is a starting value.

## 20. Implementation record

Building M0 to M2 against `main` at `0152ac25` changed the rules below. Each entry names what this document said, what the code does, and why. Every other rule stands as written.

### Facts corrected

| Was | Is | Evidence |
| --- | --- | --- |
| `3fbdd888` is the first reviewed commit of pull request 4718 | `f8b45f02`, an earlier amend with the same parent and message, was reviewed first, at 2018-06-28 18:09:25 UTC. `3fbdd888` was reviewed from the next day | Probe P2, `curator/tests/golden/feasibility/answers.yaml` |
| The review timestamps of 31 October are unverified | `857e9b7a` was approved at 2018-09-14 12:07:27 UTC and `ea9436a5` at 2018-10-29 12:48:17 UTC | The same capture |
| Pull request 4851 closes issue 4850 | No closing keyword and no `connected` event link them. The comment posted when 4850 was closed reads "Going to close now that #4851 is merged." | `curator/tests/golden/requests-4851` |
| `encode/starlette` | The repository is now `Kludex/starlette`, and the old name answers 301. Its profile is `profiles/kludex-starlette.yaml` with the old name under `previous_names` | GitHub's answer on 13 November 2026 |

### Rules changed

| Section | Change | Reason |
| --- | --- | --- |
| 5 | `Episode.versions` holds the `ArtifactVersion` records, not their ids | The time gates are pure functions and read each version's availability |
| 5 | New records: `Evidence` (the episode, excerpts, the probes run against the excerpt alone, claims, and text by hash), `Composition` (a plan with its review findings and input manifests), `InputManifest`, `CatalogueEntry`, `SourceRequest`, `PullSnapshot`, `IssueSnapshot`, `TimelineEntry`, `RecordedResponse`, `GitAnswer`, `CaseDraft`, `Capacity`, `SlotLimits`. `validate` takes a `Composition` and `Evidence`, and `render` takes `Evidence` | The section 5 signatures named records it never defined, and a gate needs the review findings and manifests beside the plan |
| 5 | `Observation.used` maps each upstream file the synthetic module read to the line ranges it kept | The walk probes only commits that change a file the module read, and an excerpt must keep the imports and assignments its probes run through |
| 4 | The store keeps two more journals: `requests.jsonl`, every HTTP exchange, and `git/<repository>.jsonl`, every git answer with blob bytes as objects. Its protocol has more than five operations | `curator replay` and the offline suite answer from the store alone, which needs the exchanges themselves |
| 6 | A profile names its `project`, such as "Requests" | `{release:v2.20.1}` renders from it |
| 8, step 1 | An issue is also closed by the fix, `explicit` by `timeline`, when a comment posted within a minute of the issue's `closed` event names the fix | The reference episode links its report to its fix only this way, and E6 needs the link |
| 8, step 4 | `corrects` and `reverts` target the behaviour's commit, as step 4 says, and `curator/domain/relations.py` resolves a change's correction through its `introduces` relationship. A release records `releases` to the merge commit and to the pull request | The skeleton and the outcome derivation read the relationship one way |
| 8 | Before a cut is chosen, every probe is observed at the revisions it may compare, and a blob version is recorded for each file it shows or the harness read there | C3 compares probe values at both bases, and distilling ranks members by the lines executed at `reviewed` |
| 9, B4 | The options differ in what would ship, or in when the decision is taken | `defer` ships no new code, like `keep_existing`, and the blind review refused it under the old wording |
| 9 | The cached prefix holds each stage's own rules, not this whole file. `InputManifest.rulebook_sha256` is the hash of the stage's system prompt | Sections 2 and 15 carry the reference episode's hindsight, such as "Treat default ports as equal first", which would break T2 |
| 12 | A case may hold `evidence/<stem>.<side>.py`, an elision-only excerpt of a module the harness followed but the case does not show, cut to whole statements | `requests/compat.py` supplies `urlparse`. Without it the excerpt alone cannot run, and E5 fails |
| 12 | `revision` is not written to `case.yaml` | The loader refuses the field until A3 |
| 18 | The coordinator wrote the store and the git adapter in M0 | Workers B and C needed both before worker A could start |
| 18 | Discovery and the four unseen profiles moved to M1, and P5 to M4 | P4 needs discovery and the profiles. P5 needs the publish token, which M4 creates |
| 16 | Model requests per episode rose from 10 to 20 | Ten is the bare minimum for an F1 and F2 pair with no retry, and the reference build reached it with F2's reveal unreviewed |
| 10, P2 | A `{date:…}` or `{interval:…}` placeholder must name an event that a claim bound to its sentence records | A placeholder for the wrong event rendered a wrong release date that only the second review caught. Code now makes that sentence unwritable, as section 9 intends |
| 10, P9 | The payoff may not name the repository as `owner/name`, the project as a capitalised name or in backticks, a shown file, or an identifier written as code. A project or identifier that is also an ordinary word, such as "requests" or "url", stays usable as the word | A case-insensitive match refused a payoff about HTTP requests |
| 9, 10 | Frame runs T3 and T4, and reveal runs P2 to P7, P9 to P11, E4 and E6, on their own drafts with the gates' own functions, before the reviews are paid for. A failure goes back to the writer as the one retry | Gates that only validation applied dropped drafts the retry could have fixed |
| 9 | Frame returns three candidates for every slot, best first, and code keeps the first of each that passes its own checks. A detail carries its option's cites and grounding | The model counted characters poorly and lost both attempts to a situation of 126 characters. Rulebook 3 asks for three candidates of every frame slot |
| 9, P8 | An `unsure` from the second review passes P8 and heads the pull request | P8 required `yes`, and every delivery is read by the owner |
| 9, B1 and B2 | The blind review judges B2 by truth, not completeness, and B1 treats a true statement of behaviour as no verdict | The reviewer refused true situations for leaving out a branch, and true descriptions of the old behaviour as hints |
| 9, U1 | U1 covers every sentence but the payoff, which U3 and U4 judge | The second review refused a general rule in the payoff for covering more than the one observed case, which is what a payoff states |
| 5 | A reference into code selects lines. A reference into quotable text, release notes included, selects characters | Section 5 said lines for any blob, and release notes are blobs that are quoted |
| 8, step 6 | A `released` event's subject is the release notes version at the tag when the history file has a section for it there, else the tag | A release beat quotes the history file, and a tag is not quotable under S3. Without a section, the whole file reached the model, and eight function pairs of Kombu and Pydantic stopped at the token limit |
| 7, 18 | The second sandbox tier was built ahead of M3 instead of in M7, as P4 required | P4 reached 1 of 100 unseen fixes with the harness |
| 5 | `Probe` gains `tier` and `overlay`, the fix's test files at its head. A test probe's `target` is its pytest node id. `Observation` gains `detail` and `environment`, and its outcomes gain `passed`, `failed` and `errored`. For a test, `used` holds the lines it ran in each file. New records `EnvironmentSpec` and `EnvironmentLock` | A test has no arguments or value, and its answer depends on its environment |
| 7 | An environment is shared by the revisions whose specs resolve to the same pins. The tier-2 spec said revisions would share one while their dependency inputs were unchanged | Sharing by pins does not depend on the order the walk meets revisions, so a replay gives the same environments |
| 7 | Dependencies resolve as of the later of the revision's date and six months after its interpreter's release | Before 3.8 had wheels, a 2018 revision of Requests resolved nothing on it |
| 7 | `ImportError` and `ModuleNotFoundError` join the exceptions that never discriminate, on both tiers | A test that cannot import its module says nothing about the code's behaviour |
| 9 | An observation claim of a test rests on the test's own lines too, and the reveal may say what the test passes in and asserts | A sentence could otherwise say only that a named test failed |
| 7 | On the walk, a test that its commit's own environment cannot run is run again in the start's environment | A test dependency that packaging added later made every older commit error, and the confound check stopped the walk at the commit that added it |
| 10, W2 | A central observation of a test may be `passed` or `failed` | W2 asked for `value` or `raised`, which only the harness gives |
| 9 | The code listing a model reads marks with `=` each line whose text stands on another shown line too, and the prompts say such a line cannot be cited | Frame cited such lines twice in a row and lost a journey to the duplicate-cite check |
| 7 | The dependency reader follows tox's base test environment, with its factor conditions and `{env:NAME:default}` substitutions, and the test sessions of a noxfile. It evaluates `setup.py` values built by `+`, by string-keyed lookups and by assignments to a key | packaging, attrs and marshmallow declared their test requirements only there, and their tests could not import `pretend`, `hypothesis` or `simplejson` |
| 10, T3 | A single letter is not a content word | "f string" in a description of f-strings matched a later commit title and refused a true situation |
| 9, 10 | Frame runs P11 on its own text and refuses any statement of absence, and P11 reads "none of", not a bare "none" | Reveal was refused twice for a frame sentence it cannot change, and "the default port or none" was read as an absence |
| 9 | A sentence about what a source reported says no more than the quoted words hold | The second review refused a paraphrase of issue 4716 that went past its quote |
| 9 | An observation says that a line ran by what the line does, never by its number | Reveal typed line numbers from a claim and failed P3 twice |
| 16 | A family whose prerequisite journey failed stops with E9 before composing | Section 16 sends a candidate to the model only after its non-prose gates hold, and E9 is one |
| 10, E5 | For tests, E5 asks that the members the reviewed pull request changed and a discriminating test ran are kept, and that every changed line in them is shown. The tier-2 spec asked for every member the test ran, shown whole | A Click test runs most of `core.py`, and two of the first three development builds stopped `over_capacity` under the wider rule. Rulebook 3 cuts kept members to their hunks |
| 4 | A change to `policy.yaml` or a prompt changes every model job key, so the reference build was rebuilt live and frozen again | The job key holds the policy's hash by design |
| 3, 7 | Assembly runs each evidence builder once, in the order the families first name it, and a builder's stop ends only the families that name it. The report is found before the walk | F3 names no walk, so a walk that ends outside the window leaves F3 to build. A fix with no report stops before the walk is paid for |
| 5 | The episode records its discriminating probes in `Episode.discriminating`, and no stage reads them from the attribution | F3 has no attribution to read them from |
| 8 | F3's cut has a rule of its own, `correction_alone`: the fix against its own base, with no prerequisite. This document said the F2 column | F2's rule needs the F1 cut as its prerequisite |
| 8 | Gate E7 and distil compare the same two revisions, named by the cut's place in its pair: the introducing change's reviewed revision and the fix's, or a lone fix's base and head | One rule serves F1, F2 and F3 and both stages |
| 8 | A marker sits at the indentation of the shown line right after its run, or of the last shown line before it when the run ends its member. C1 reads a marker as exactly its count when member lines follow it. A marker line counts toward the diff when its count differs between the sides | A run that ends its member has no next shown line in it, and the next shown line may be another member's |
| 8, step 5 | Planning reads the one report assembly recorded, the fix's description included | `report_of` read only issues the fix closes, so marshmallow 2102 stopped `no_report` at plan although assembly had found its description |
| 9 | A repair round asks for a whole draft, and code keeps only the refused slots from it | One schema serves the draft and the repair, and every other slot keeps its text by construction |
| 9 | A review refusal is located by the text it cites. B4 rewrites every option it cites but the first. A refusal that cites no slot rewrites the slots its rule judges: B2 the situation, any other every slot. Every refusal of the last review is repaired, even of a slot an earlier review passed | T5 and P8 read the last review's findings, and the first build that kept an earlier approval stopped at P8 |
| 9 | The brief tells both writer and blind review whether the reader already meets the failure, and the frame brief lists the family's T4 words. Rulebook 2's B1 text had a sentence split around the rest of the rule, and it is rewritten whole | B1 and T4 differ by family |
| 10, T4 | A family's record lists every word form it refuses. F2 and F3 list only the past forms of an outcome: merged, landed, released, shipped, reverted and reverting | An option label such as "Merge `should_strip_auth`" names the action under decision, so "merge" stays allowed |
| 11 | `alternative_voiced` is recorded for every plan, as whether someone other than the author commented in review before the boundary | Code cannot tell an objection from agreement in a comment |
| 9 | After templating, a templated sentence has no review finding, every other sentence keeps the verdict its text was given, and a rule refused only for sentences that took templates no longer holds against the journey | P8 read the refusal of a sentence that a template had replaced, and stopped a journey whose every shown sentence held |
| 9, 10 | Frame runs P3 and P4 on every candidate of every slot, against the shown code | Reveal refused both attrs 675 journeys for a frame label in backticks that no shown code held, which reveal cannot repair |
| 10, P1 to P5 | The entry's title, the pull request's own as of the boundary, is held to none of the writer's slot and prose rules | packaging 1299 stopped at P1 for a 62-character title, and click 3434 at P3 for a title that names an issue number |
| 8 | A tests journey keeps every member that holds a line E7 names, cut to its hunks | Two F3 journeys composed and then stopped at E7 for lines that ran differently in members the fix did not change |
| 9 | Templating reads the last round that reached a review, and a slot whose text changed after that review takes its template too, so no sentence is served unreviewed | attrs 675's last round stopped at a code check before its review, and P8 then found no answer to U1 to U4 |
| 9 | A slot the gates refuse after templating, because the last round stopped before reaching that check, takes its template too | attrs 675 typed release numbers in a tab and a title that the last round never reached with P3 |
| 9 | A report beat's text template also binds the claim its quote opens with, and `keep_existing` falls back to what was merged when the probed code did not exist before the change | A template that bound only the event's date failed E6, and the reference F1 has no result before its change |
| 9, 16 | Frame and reveal send their brief as a block the provider caches, and a repair round's previous draft and reasons after it, so a repair reads the brief at the cache price. The job key holds both as one text, so recorded replies still answer | Reveal read 300 thousand input tokens and frame 157 thousand over six seeds, most of them the same brief sent again on a repair round at the full price |
| 9 | A release whose notes are not found at its tag is told by no beat, and F1 reveals the merge in its place | A beat that quotes a tag fails S3, and click 3504's F3 stopped there |
| 9, claims | The `input_untested` absence query reads a parametrize table by its argument names, so a test row passes an input when the call's named argument takes that row's value | The query compared each whole row, input and expected result together, with the input alone. requests 7309 passed every gate with a false absence: four rows at the reviewed revision passed exactly the probe's input |
| 16 | A journey whose cut and excerpts K1 refuses stops before composing | With the pair published, F1 stopped on K1 and F3 would have composed the same fix only to stop on K1 at validation |
| 3, 19 | F3 is disabled in `policy.yaml`, and rulebook 4 replaces the families with one function's history | The owner read attrs 675, an F3 that passed every gate, and could not tell what it asked. Its reveal restated merge dates, as section 19 foresaw for an obvious approval |
| 4 | The job key holds the hash of `policy.yaml`'s `model` section, the only policy fields a model request reads. The recorded replies were moved to the new keys, with no request made | Disabling F3 changed the whole file's hash, and every recorded reply stopped answering |
| 8, 16 | `curator lineage` and `curator table` read a function's history and its behaviour table, and pick the behaviour changes with a consequence | The owner judged a standalone repair a waste of focus. Fable proposed one function's history as the unit, and the lineage spike measured it |
| 3, 7, 8 | One family, `lineage`, replaces F1, F2 and F3. Its seed is a behaviour change from a function's table with its consequence, and its evidence builder `table` takes the table's rows as probes and attributes the behaviour to the cut commit with no walk | The owner judged a standalone repair a waste of focus, and the table finds what F1 showed without a window |
| 8, 10 | The consequence's cut is recorded beside the journey's and never composed, and every cut compares against its own base. C3, E9, E10, the fallback chain and the teaching-base check are gone | They existed for F2 and F3 |
| 9, 10 | Every option's response binds an observation, an absence or a quoted position, R1 refuses one that binds only recorded facts, and the fallback template states the consequence's observed result | The attrs 675 reveal restated merge dates in three of four responses |
| 9, 12 | The entry gains a context of at most three sentences and 400 characters, written by `frame` and judged by B5, and the adapter writes it as the case's `context` | The attrs 675 question needed two facts about the decorator that no slot could hold |
| 16 | `policy.yaml` drops the attribution limits and gains `lineage`: 12 revisions and 24 rows a table, 10 tables a run, 3,600 sandbox seconds per repository | The walk is gone, and a table's sandbox time serves every challenge on its function |
| 8 | A table observes each revision's first parent, and a row flips where the revision and its parent differ | Comparing with the function's previous change counted the commits between the two. In the first development run, 22 of 25 seeds stopped with `no_discriminating_probe` because the consequence's own base already held the new result |
| 7 | A commit's pull request is the merged one whose merge commit or head it is, before any that only holds it | A commit can sit in an unrelated pull request, such as a merge of branches, and the lowest number picked one |
| 8 | The second tier runs one change's test files at a time, so tests rows from several changes run in one batch per overlay | A consequence whose rows came from two changes stopped on an assertion |
| 8 | A table cell holds only what the build would count as deciding, so an error a changed signature would give is unobserved. A `TypeError` whose message is known counts as a changed signature only when the message is about the call's arguments | The table counted a test failing with a `TypeError` as a flip, and the build then refused the same observation as a possible signature change. Click's pager seed stopped with `no_discriminating_probe` although the test failed on bytes against text |
| 9 | Compose checks a quote's length with CodeCourt's own sentence count, the one P7 applies | Compose counted two sentences where CodeCourt counted four, so the repair never said what P7 refused. Two packaging seeds stopped on P7 twice |
| 10 | E6 refuses a report beat in its text slot | E6 named the beat, which locates to its quote, so a repair that fixed the text was discarded. Two seeds stopped on E6 twice |
| 9 | The defer response's fallback binds the absence the evidence holds, and with none the slot has no fallback | The fallback bound the consequence's observation, which P10 refuses for defer. Four seeds stopped on it |
| 7, 8 | The episode holds each test row's origin, its test file at the change whose tests the table laid over the revision | An observation claim about a test row cited a blob no step recorded, and packaging 607 stopped on S1 and S2 after passing every other gate |
| 13 | Shadow delivery runs before M4: `curator deliver` opens the pull request with the owner's `gh` session, from a worktree, after CodeCourt's checks pass there, and carries two challenges. The bundle records the function | The owner reviews curator output on CodeCourt, and rulebook 4 builds one challenge per behaviour change. The checks need only CodeCourt's interpreter, so the owner's stack is never restarted |
| 12, 13 | Delivery rewrites the stats file's journey lists, renders the cards and runs the tests that read fixtures before the push. CodeCourt's tests pin only the hand-written catalogue and check curated cases, those holding `evidence/bundle.json`, by rule | The first delivery, #85, failed CI on the catalogue pins, the stats file and the missing cards |
| 12 | CodeCourt's tests that edit the catalogue copy it without curated evidence bundles | The app container's `/tmp` holds 64 MB, and #87 filled it, because about sixty tests each copied the 187 KB bundle the app never reads |
| 8 | Every behaviour change gets a trajectory by fixed rules, followed row by row, and a fix or a revert is followed on to today as a chain. A failing test's cell names its exception. Only `fixed` and `reverted` seed a build | Packaging 607, the first delivered challenge, told a refactor (#1347) as its correction and missed the real fix (#1301), whose test failed with `Failed` before 607 and with `IndexError` after it |
| 9 | A report that is a pull request's own description is told as opened, and U2 refuses a response that says nothing about its own option. The reveal prompt asks each response to start from what its option would have shipped, kept or waited for | Packaging 607's reveal said a pull request "was reported", and its `narrow` response restated the merge date |
| 8, 9 | The reveal tells each later link of the chain as its own beat, and the brief says what each link did to the one before. A chain that held ends on a sentence code writes from an observation at the newest change to the function | The owner asked that a fix or revert be followed to today, so a reader learns whether the last version lived up |
| 9 | With no absence claim, the defer response's fallback quotes the shortest fitting sentence of the consequence's own description, after "Waiting would have held the change". A draft refused only for length gets one more repair round, and the refusal shows the rendered sentence | Packaging 607's defer response could not meet P10, R1, U2 and the length limit at once. Each repair fixed one and broke another |
| 7 | A release section ends at the next header whether its date follows a bracket, as Requests writes it, or a dash, as packaging does | Packaging's changelogs were quoted whole, 538 sentences in one brief, which spent the episode's input-token cap |
| 13 | `curator deliver` delivers a curated case the base holds as an update when its rebuilt bundle differs, replacing the folder whole | Packaging 607 was rebuilt under the trajectory rules and had to replace its live case |
| 3, 9, 12 | A decision offers two to four committed options. `accept` and `keep_existing` always appear. `accept_narrower` appears only as hunks the frame names, which code builds and runs, and `request` only in a participant's own words. `defer` is gone. Every response states its option's cost, U5 refuses a one-sided one, and CodeCourt accepts two to four directions | The owner read packaging 607 and found that a narrower version and a hold let a reader avoid committing, while the outcome always vindicated them and their own costs were never shown |
| 15 | The reference build is `should_strip_auth`'s table: 4718 `fixed` by 4851 gives one journey, and 4851 stops as `held` | The reference stays the Requests episode, reached from the function's history |
| 7 | A Go package's tests are compiled once with `go test -c`, and each test then runs from that binary. The Go spec said `go test -run` with `-json` for each test | One compile serves every test of the package and both runs of each, within the batch limit |
| 7 | Go revisions share one module cache. The Go spec said one cache for each `go.sum` | A published module version never changes, so a shared cache holds the same files once |
| 7 | A method that a Go suite runs as a subtest counts as a test | grpc-go's tests are mostly methods, and it holds 82 of the 187 pairs the Go search found |
| 7 | Runs of a Go test agree on their outcome and exception, and `used` keeps the lines every agreeing run covered | Concurrent code covers different lines in each run |
| 8, C2 | A line both revisions hold is shown on both sides of an excerpt or on neither, and C2 checks it | Gate E7 adds members that only ran differently, and they reached the after side alone. Four cases on `main` showed unchanged functions as added code, and the false additions stopped a 12-line change at 112 lines |
| 8 | A failing test's cell holds its message as well as its exception, and a test whose name or argument a change brought reads `absent` before it | Sphinx #12514 turned one failing assertion into another, and the table read both as `failed AssertionError`. Of 62 pairs lost at the tests, 7 show their correction under this rule |
| 8 | A pair qualifies when either pull request edits any test, where the fix had to edit a test line naming the function | The name check dropped 165 of 783 mentions, because a test can reach a function through a public call. Over 21 repositories the pairs of pull requests rise from 80 to 216. Of 20 new ones drawn at random, 8 showed their correction in the sandbox |
| 8 | A fix copied to another branch makes no pair when it copies the earlier change itself, or a fix that already makes the same pair | Over 21 repositories this drops 30 of 216 pairs of pull requests, 29 of them in aiohttp, and saves their sandbox time. A copy that holds the only link to the change it corrects still makes a pair |
| 12 | `evidence/check.py` compares the message of a failing test as well as its outcome, and `probes.json` records it | Sphinx #12514 fails on both sides of its change with another message. The table counted that as a change, and the check compared outcomes alone and refused the case at L2 after the model had run |
| 3, 8, 9, 10 | The revised family tells a change its review corrected before the merge, with gates V1 and V2 | Over 22 repositories, 261 pull requests with a review comment before a small change to the same function were tested. In 70 a test breaks at the commit the reviewer saw and passes as merged, and neither the pair search nor the function tables can see one |
| 9, E2 | A result too few runs agreed on stops the build before the model at a cut's base or head, and is left out at the newest change | Starlette #1422's test gave its recorded result in one run of two. E2 refused the case for it after the model had run |

### Feasibility answers

| Probe | Answer | Consequence |
| --- | --- | --- |
| P1 | Yes. Each `userContentEdits` entry holds the full text as of that edit | `edit_history` may be built |
| P2 | Yes, for pull request 4718. All six review and comment commit ids were fetched by hash | A family may cut at a review revision where they resolve |
| P3 | Yes, in the one case tried. The archive holds issue 4850's body at `opened`, under `requests/requests` | `archive_event` may be built in M7 |
| P4 | 1 of 100. 91 fixes gave no probe, 8 gave probes the harness could not run, and the one reached gave no discriminating probe | The second sandbox tier moves ahead of the unseen run. M3 waits for it |
| P4, second tier | 25 of 100, 20 with a discriminating test. werkzeug gave 20 of 25, urllib3 4, starlette 1 and httpx 0. Most misses are tests whose environment cannot import a module or start pytest | The bar of one in five is met, and the unseen run may start. The development profiles gave 66 of 100 |
| M2b, repair | 50 of the 53 development fixes with a discriminating test fit as F3. One has no admissible report and two pass the capacity. None stops with `no_report` | F3 reaches nearly every fix the pair could not |
| M2b, hunks | 2 of the 13 development size stops fit with hunks. One is `unharnessable`, and the rest add or rewrite 67 to 563 lines | Hunks help little for F1, and F3 carries those fixes |
| P5 | Not asked yet | It needs the publish token of M4 |

The answers and their evidence are in `curator/tests/golden/feasibility/`.
