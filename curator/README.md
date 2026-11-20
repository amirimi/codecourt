# Curator

The curator rebuilds an engineering episode from a project's public history and renders it as LiCode track cases. A build takes one merged fix through these stages in order:

1. **Assemble.** Read the fix and what it closes, propose probes from its test diff, run them at the fix's base and head in a sandbox, find the report, walk the history back to the commit where the behaviour began, and map releases. When the harness finds no probe that tells base from head, the second tier runs the fix's own tests instead, each revision in an environment resolved from wheels as of its date. A walk that stops ends the pair, and the fix goes on alone.
2. **Cut.** Choose the revisions each family compares: the change as merged (F1), then its correction (F2). When F1 stops, or F2's prose is refused through both repair rounds, the fix is cut alone as a repair (F3), against its own base.
3. **Distil.** Cut the shown code from the upstream blobs by elision alone. When the evidence is the fix's own tests, a kept function shows its changed hunks with context, and each longer run of other lines becomes one marker line.
4. **Compose.** `frame` writes what the reader meets before the decision from the admitted view alone, a blind review checks it, `reveal` writes what follows with every sentence bound to claims, and a second review checks that. A refused sentence is rewritten alone, up to twice, and a reveal sentence still refused takes a template built from its claim.
5. **Validate.** Every gate in [docs/curator.md](../docs/curator.md) section 10, decided by code.
6. **Write.** Render each journey that passed as a case folder, prove them against LiCode's own fixture check and evidence check in a scratch copy, then write them into the target tree.

The rulebook is [docs/curator.md](../docs/curator.md). Section 20 records where the code departs from earlier text and why.

## Set up

You need [uv](https://docs.astral.sh/uv/), Docker, the GitHub CLI signed in, and a LiCode checkout. Live builds also need an OpenRouter key in your shell.

```sh
cd licode/curator
uv sync
docker build -f curator/sandbox/Dockerfile -t curator-sandbox ..
docker build -f curator/sandbox/tier2/Dockerfile -t curator-tier2 ..
export OPEN_ROUTER_API_KEY=...
```

Both images are pinned by their digests in `curator/policy.yaml`, under `sandbox` and `tests_sandbox`. Rebuilding one changes its digest, and the policy must name the new one. The second tier keeps installed environments under the store's `environments/`, at most 30 GiB, and a full clone of each repository under `clones/`.

## The LiCode checkout

The curator reads a LiCode checkout only through its case contract, `app/case_contract.py`, which names the case format version, the slot limits, the sentence counting rules, the evidence harness, the fixture check and the tests a delivery runs. Every command that renders, checks or delivers cases takes the checkout as `--licode <path>`. A checkout whose case format this curator does not support is refused before any work, with both versions named.

LiCode's checks run in LiCode's own interpreter, which the curator builds with `uv` from the checkout's pinned requirements under the store's `licode-environment/`. The owner's virtual environment is never read, so a worktree needs no link to one.

## Commands

Run from `curator/`, where `--licode ..` names the checkout around it. `--store` defaults to `$CURATOR_HOME`, else `~/.local/share/licode-curator`.

| Command | Does |
| --- | --- |
| `uv run python -m curator lineage <profile>` | Ranks every function of the profile's package by the interest of its history, from git alone. `--path` reads one file |
| `uv run python -m curator table <profile> <path>::<function> --licode ..` | Observes one function's behaviour table on both sandbox tiers and prints each behaviour change with its trajectory, and for a fix or a revert its chain to today |
| `uv run python -m curator build <profile> <path>::<function> --tree <fixtures> --licode ..` | Tables one function, then builds each behaviour change with a consequence live and writes the cases that pass every gate into a fixture tree. `--spend` caps the model's cost, 3 US dollars by default |
| `uv run python -m curator build <profile> <path>::<function> --tree <fixtures> --replay --licode ..` | The same build answered from the store alone: no network, no Docker, no model |
| `uv run python -m curator run <profile> --tree <fixtures> --licode ..` | The development run: ranks the profile's functions, then tables and builds the top ten until `--spend` is used up |
| `uv run python -m curator deliver --tree <fixtures> --licode ..` | Opens one pull request with the two oldest challenges in the tree that are not yet on `main` or in an open curator pull request, after it rewrites the stats file, renders the cards, and LiCode's checks and fixture tests pass in a worktree. It needs `uv`, Node and the frontend's installed packages. Run it with `GITHUB_TOKEN` unset, so `gh` uses your own session. Nothing merges |

Publishing is not built. Nothing here opens a pull request, merges or deploys.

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
uv run python -m curator --store /tmp/store build psf-requests src/requests/sessions.py::SessionRedirectMixin.should_strip_auth --tree /tmp/fixtures --replay --licode ..
```

## Tests

`uv run pytest -q` runs the offline suite against recorded responses and the LiCode checkout at `..`, which `--licode <path>` replaces. `uv run pytest -q -m live` adds the tests that read GitHub, run Docker or call the model.
