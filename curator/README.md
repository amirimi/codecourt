# Curator

The curator rebuilds an engineering episode from a project's public history and renders it as CodeCourt track cases. A build takes one merged fix through these stages in order:

1. **Assemble.** Read the fix and what it closes, propose probes from its test diff, run them at the fix's base and head in a sandbox, find the report, walk the history back to the commit where the behaviour began, and map releases. When the harness finds no probe that tells base from head, the second tier runs the fix's own tests instead, each revision in an environment resolved from wheels as of its date. A walk that stops ends the pair, and the fix goes on alone.
2. **Cut.** Choose the revisions each family compares: the change as merged (F1), then its correction (F2). When F1 stops, or F2's prose is refused through both repair rounds, the fix is cut alone as a repair (F3), against its own base.
3. **Distil.** Cut the shown code from the upstream blobs by elision alone. When the evidence is the fix's own tests, a kept function shows its changed hunks with context, and each longer run of other lines becomes one marker line.
4. **Compose.** `frame` writes what the reader meets before the decision from the admitted view alone, a blind review checks it, `reveal` writes what follows with every sentence bound to claims, and a second review checks that. A refused sentence is rewritten alone, up to twice, and a reveal sentence still refused takes a template built from its claim.
5. **Validate.** Every gate in [docs/curator.md](../docs/curator.md) section 10, decided by code.
6. **Write.** Render each journey that passed as a case folder, prove them against CodeCourt's own fixture check and evidence check in a scratch copy, then write them into the target tree.

The rulebook is [docs/curator.md](../docs/curator.md), and section 20 records where the code departs from earlier text and why. The decisions that shaped it and the checks it was written against are in [docs/curator-history.md](../docs/curator-history.md). Every gate, review rule and editorial flag is one record in `curator/domain/rules.py`, from which the prompts and the rulebook's gate tables are rendered.

## Set up

You need [uv](https://docs.astral.sh/uv/), Docker, the GitHub CLI signed in, and a CodeCourt checkout. Live builds also need the `claude` binary and a Claude subscription.

```sh
cd codecourt/curator
uv sync
docker build -f curator/sandbox/Dockerfile -t curator-sandbox ..
docker build -f curator/sandbox/tier2/Dockerfile -t curator-tier2 ..
docker build -f curator/sandbox/go/Dockerfile -t curator-go ..
```

### The model

Every model request runs on your subscription, and no API key is ever read. `--via` names the subscription, and `claude-code` is the default and the only one so far. It needs the `claude` binary on `PATH` and a token from `claude setup-token` in `CLAUDE_CODE_OAUTH_TOKEN`:

```sh
claude setup-token
export CLAUDE_CODE_OAUTH_TOKEN=...
```

The curator runs the unmodified binary once per request, through [Pydantic AI](https://ai.pydantic.dev) and a launcher script in `../inference`. The stage's rules replace its system prompt, and tools, settings, MCP servers and sessions are all off. The binary runs in an empty home of its own and sees the token, `PATH` and the launcher's fixed settings alone, so no other secret of your shell and none of your Claude Code settings or memory reach it. Requests go one at a time and count against your plan's usage limits. A request that meets a limit ends `build`, `run`, `eval` and `record reference` with the reset time and exit code 75, after their record is written. An eval keeps its finished builds, and `eval --complete` builds the rest. Every reply already answered replays from the store when you run the command again after the limit resets. Status and eval reports price these requests at list price and mark them as not billed. If you have turned on extra usage in your Claude account, Claude bills it after the limit, and the curator cannot see that. Turn it off to be sure a run never costs money.

Anthropic permits subscription credentials only through Claude Code itself, for your own use ([legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)). Anyone else who runs the curator signs in with their own subscription.

Replies recorded through OpenRouter, which the curator used before, still replay, because the route is not part of the job key.
Both images are pinned by their digests in `curator/policy.yaml`, under `sandbox` and `tests_sandbox`. Rebuilding one changes its digest, and the policy must name the new one. The second tier keeps installed environments under the store's `environments/`, at most 30 GiB, and a full clone of each repository under `clones/`.

## The CodeCourt checkout

The curator reads a CodeCourt checkout only through its case contract, `app/case_contract.py`, which names the case format version, the slot limits, the sentence counting rules, the evidence harness, the fixture check and the tests a delivery runs. Every command that renders, checks or delivers cases takes the checkout as `--codecourt <path>`. A checkout whose case format this curator does not support is refused before any work, with both versions named.

CodeCourt's checks run in CodeCourt's own interpreter, which the curator builds with `uv` from the checkout's pinned requirements under the store's `codecourt-environment/`. The owner's virtual environment is never read, so a worktree needs no link to one.

## Commands

Run from `curator/`, where `--codecourt ..` names the checkout around it. `--store` defaults to `$CURATOR_HOME`, else `~/.local/share/codecourt-curator`.

| Command | Does |
| --- | --- |
| `uv run python -m curator lineage <profile>` | Ranks every function of the profile's package by the interest of its history, from git alone. `--path` reads one file |
| `uv run python -m curator table <profile> <path>::<function> --codecourt ..` | Observes one function's behaviour table on both sandbox tiers and prints each behaviour change with its trajectory, and for a fix or a revert its chain to today |
| `uv run python -m curator search <profile>` | Finds the profile's pairs of merged pull requests where the later one fixes or reverts the earlier, both small and either one tested, and says why every other mention of an earlier pull request was dropped |
| `uv run python -m curator search --repository pallets/flask --branch main --package-root src/flask --package-root flask --test-root tests --since 2019-01-01` | Searches a repository with no profile yet the same way |
| `uv run python -m curator search --repository spf13/cobra --branch main --package-root . --language go --since 2020-01-01` | Searches a Go repository with no profile yet |
| `uv run python -m curator build <profile> <path>::<function> --tree <fixtures> --codecourt ..` | Tables one function, then builds each behaviour change with a consequence from the store alone, and writes the cases that pass every gate into a fixture tree |
| `uv run python -m curator build <profile> <path>::<function> --tree <fixtures> --codecourt .. --live` | The same build reading GitHub, running Docker and calling the model. `--spend` caps the model's cost, 3 US dollars by default |
| `uv run python -m curator run <profile> --tree <fixtures> --codecourt ..` | The development run: searches the profile's corrected pairs, then tables and builds them live until `--spend` is used up |
| `uv run python -m curator replay <run> --codecourt ..` | Rebuilds a recorded build from the store alone and checks that it writes the same cases byte for byte |
| `uv run python -m curator status` | Prints the funnel first: for the latest attempt at each function, how many reached each stage and the reason each stopped, then the challenges written and delivered. One line per recent run and per eval follows. Give a run's id to print that run in full, with where each function ended |
| `uv run python -m curator deliver --tree <fixtures> --via claude-code --codecourt ..` | Opens one pull request with the two oldest challenges in the tree that are not yet on `main` or in an open curator pull request, with their editorial flags, templated slots and unsure review answers listed first, after it rewrites the stats file, adds model-drafted search copy, renders the cards, and CodeCourt's checks and fixture tests pass in a worktree. It needs `uv`, Node and the frontend's installed packages. Run it with `GITHUB_TOKEN` unset, so `gh` uses your own session. Nothing merges |
| `uv run python -m curator eval <run> --runs 3 --codecourt ..` | Rebuilds a recorded build three times from copies of its store and compares the builds. With `--live --spend <dollars>` the model answers afresh in each build. `--complete <eval> --spend <dollars>` rebuilds an eval's incomplete builds, and `--against <earlier> <later>` sets two evals side by side. Reports are written into the store and into `evals/<eval>.json` |
| `uv run python -m curator record reference --codecourt ..` | Builds the reference live into the store, reusing every reply it already holds. `--spend` caps the model's cost, 1 US dollar by default |

`build`, `run`, `replay`, `deliver`, `record reference` and each build of an eval write a run manifest under the store's `runs/<run>/manifest.json`. It names the command, the policy and prompt hashes, the model, the cap and the spend, the fixture tree the run started from, every candidate's outcome with its reason, where each tabled function ended and why, and the cases written. A replay reads its clock from the store, so replaying a replay writes the same bytes.

The curator adds challenges and never edits the ones on `main`. Its cases go into tracks `main` does not hold, such as `requests-credentials-2`. `deliver` refuses a challenge whose key `main` already holds, and stops a branch that changes any existing file besides the journey list and the stats file. Nothing here merges or deploys.

## The reference build

The reference build is `should_strip_auth` in psf/requests: its table gives pull request 4718 a consequence in pull request 4851, and that one journey passes every gate. The build is frozen in `tests/golden/reference-build`, and the acceptance test replays it offline:

```sh
uv run pytest -q tests/acceptance/test_reference_build.py
```

To replay it by hand into a copy of the fixtures without the two hand-written redirect cases, which would otherwise drop the case under K1:

```sh
cp -r tests/golden/reference-build /tmp/store
cp -r ../app/fixtures /tmp/fixtures
rm -r /tmp/fixtures/cases/redirect-auth-root-uri /tmp/fixtures/cases/redirect-auth-default-ports
sed -i '/redirect-auth-root-uri/d; /redirect-auth-default-ports/d' /tmp/fixtures/journeys/requests-credentials.yaml
uv run python -m curator --store /tmp/store build psf-requests src/requests/sessions.py::SessionRedirectMixin.should_strip_auth --tree /tmp/fixtures --codecourt ..
uv run python -m curator --store /tmp/store status
```

A change to `policy.yaml`'s `model` section or to a prompt changes every model job key, so the reference must be recorded again. Copy the frozen store, add a full clone of psf/requests at the commit it was recorded from under `clones/psf-requests.full.git`, record, then freeze the store back:

```sh
cp -r tests/golden/reference-build /tmp/reference
uv run python -m curator --store /tmp/reference record reference --codecourt ..
```

Freeze it by copying `/tmp/reference` over `tests/golden/reference-build` without its `clones/`, `reference/` and `codecourt-environment/` folders, which hold the clone, the scratch fixture tree and CodeCourt's interpreter.

## Tests

`uv run pytest -q` runs the offline suite against recorded responses and the CodeCourt checkout at `..`, which `--codecourt <path>` replaces. `uv run pytest -q -m live` adds the tests that read GitHub, run Docker or call the model.
