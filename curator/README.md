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

You need [uv](https://docs.astral.sh/uv/), Docker, the GitHub CLI signed in, and LiCode's own environment at `../.venv` for the fixture check. Live builds also need an OpenRouter key in your shell.

```sh
cd licode/curator
uv sync
docker build -f curator/sandbox/Dockerfile -t curator-sandbox ..
docker build -f curator/sandbox/tier2/Dockerfile -t curator-tier2 ..
export OPEN_ROUTER_API_KEY=...
```

Both images are pinned by their digests in `policy.yaml`, under `sandbox` and `tests_sandbox`. Rebuilding one changes its digest, and the policy must name the new one. The second tier keeps installed environments under the store's `environments/`, at most 30 GiB, and a full clone of each repository under `clones/`.

## Commands

Run from `curator/`. `--store` defaults to `$CURATOR_HOME`, else `~/.local/share/licode-curator`.

| Command | Does |
| --- | --- |
| `uv run python -m curator build psf-requests 4851 --tree <fixtures>` | Builds one fix live and writes its pair into a fixture tree when every gate holds |
| `uv run python -m curator build psf-requests 4851 --tree <fixtures> --replay` | The same build answered from the store alone: no network, no Docker, no model |
| `uv run python -m curator discover <profile>` | Adds candidate fixes to the store and prints them in priority order |
| `uv run python -m curator lineage <profile>` | Ranks every function of the profile's package by the interest of its history, from git alone. `--path` reads one file |
| `uv run python -m curator table <profile> <path>::<function>` | Observes one function's behaviour table on both sandbox tiers and prints each behaviour change with its consequence or `no_consequence` |
| `uv run python -m curator feasibility <profile>... [--tiers 1]` | Probe P4: how many discovered fixes either tier reaches. `--tiers 1` runs the harness alone |

Publishing is not built. Nothing here opens a pull request, merges or deploys.

## The reference build

The reference episode is psf/requests pull request 4851. Its passing build is frozen in `tests/golden/reference-build`, and the acceptance test replays it offline:

```sh
uv run pytest -q tests/acceptance/test_reference_build.py
```

To replay it by hand into a copy of the fixtures without the two hand-written redirect cases, which would otherwise drop the pair under K1:

```sh
cp -r tests/golden/reference-build /tmp/store
cp -r ../app/fixtures /tmp/fixtures
rm -r /tmp/fixtures/cases/redirect-auth-root-uri /tmp/fixtures/cases/redirect-auth-default-ports
sed -i '/redirect-auth-root-uri/d; /redirect-auth-default-ports/d' /tmp/fixtures/journeys/requests-credentials.yaml
uv run python -m curator --store /tmp/store build psf-requests 4851 --tree /tmp/fixtures --replay
(cd .. && .venv/bin/python -m app.check_fixtures --root /tmp/fixtures)
```

## The second tier on the reference episode

`tests/golden/requests-4851-tests` holds the reference episode assembled with the harness switched off, so the fix's own test does the work. The acceptance test replays it, and the recording tool rebuilds it with Docker and the network:

```sh
uv run pytest -q tests/acceptance/test_tests_tier.py
uv run python -m tests.golden.record_tests_tier <blobless clone of psf/requests> <curator home>
```

## Tests

`uv run pytest -q` runs the offline suite against recorded responses. `uv run pytest -q -m live` adds the tests that read GitHub, run Docker or call the model.
