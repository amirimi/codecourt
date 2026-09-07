# LiCode

LiCode is a persistent code-review application for practising senior engineers. It presents a real change from public repository history, asks for a Merge, Request changes, or Need more context judgment, and only then reveals the recorded outcome, live response counts, and a reusable review motif.

Its claim is deliberately narrow: the changes are real, their provenance is inspectable, and the call happens before hindsight. It does not claim to train or improve review skill. Anonymous browser cookies retain a personal history; PostgreSQL shares aggregate response data across concurrent users.

## Architecture

The application is a FastAPI service with server-rendered Jinja templates, focused vanilla JavaScript, SQLAlchemy, and PostgreSQL. Docker Compose runs the application and database. The item corpus lives in one hand-authorable YAML fixture and is validated and seeded at startup.

## Review flow

The judgment controls are available on arrival at an item. Opening a context card and citing diff lines are optional; the keys of context cards opened before judgment are stored with the locked judgment. The reason and confidence controls appear only afterward, and **Skip both** always reaches the reveal.

Population percentages appear only at five responses. Smaller samples show counts and the existing low-sample message. A scoped run advances directly to the next unjudged item matching its URL filters and returns to the filtered archive when complete.

## One diff renderer

Every page that displays a change imports the same Jinja diff component. `unidiff` parses fixture patches into files and hunks. A locally vendored Prism bundle highlights Go and Python additions and deletions in the browser, while `difflib` identifies word-level changed spans. The component supplies file headers, old/new gutters, addition/deletion totals, evidence-line controls, and expandable unchanged regions.

The two disclosure controls are intentionally separate:

- An arrow or unchanged-line count between hunks reveals more lines from that same file.
- Caller, Test, Issue thread, and Change history cards reveal other artifacts; opened cards are recorded with the judgment.

The table keeps code on one line and scrolls horizontally only when its wide container is insufficient. Prose and headings retain a narrower readable measure.

## Topics and scoped filters

A **motif** is the reviewer thought carried out of a case. Each item has exactly one. A **topic** is the domain in which the change operates; each item has one or more.

The starting topic taxonomy is:

- `concurrency` — interleaving, synchronization, races, and ordering
- `resource lifecycle` — acquisition, ownership, cleanup, and shutdown
- `error handling` — propagation, recovery, retries, and failure behavior
- `API contracts and compatibility` — observable interfaces and compatibility promises
- `data and transactions` — state consistency, caching, persistence, and atomicity
- `security` — trust boundaries, credentials, authorization, and exposure
- `performance` — latency, throughput, allocation, and bounded work
- `testing` — test design, coverage, determinism, and test infrastructure
- `observability` — metrics, logs, traces, and operational signals

The archive combines `topic`, `motif`, `language`, `project`, and `tier` query parameters. Once a dependency manifest has been parsed, `stack=1` adds the **Your stack** facet to the same combination. Repeating one parameter is OR; different facets combine with AND. Facet counts respect every active facet except their own. `tier` means the 1–3 difficulty tier; source fidelity remains the separate `VERBATIM` or `EXCERPTED` field shown on each item.

For example:

```text
/archive?topic=concurrency&topic=security&language=Go&tier=2
```

All item, judgment, reflection, reveal, next-item, and archive links preserve this query string, so the filtered view and its run are shareable.

## Your stack

After the second completed item, the reveal offers an optional, dismissible `go.mod` or `requirements.txt` input. Submission returns matched package names and a direct **Start a run from your stack →** action in place. It never interrupts or gates an item judgment.

The raw manifest is not stored. LiCode retains only normalized direct-dependency names and their matching fixture package names with the anonymous browser session. Settings provides the durable place to view that parsed list, replace it, or clear it. Clearing or choosing **Never ask again** keeps the reveal prompt dismissed for that browser session.

## Fixture format

One item is one YAML block under `items` in `app/fixtures/items.yaml`. Adding an item requires no Python or template change. This fully worked example is based on a live seeded item and uses a shorter valid diff excerpt:

```yaml
items:
  - id: 5
    slug: grpc-close-outside-pool-lock
    sort_order: 5
    repository: grpc/grpc-go
    package_names:
      - google.golang.org/grpc
    version_context: gRPC-Go v1.75.0
    title: Close the xDS client after releasing the pool lock
    purpose: Prevent nested xDS channel shutdown from calling back into the client pool while its mutex is held.
    language: Go
    topics:
      - concurrency
      - resource lifecycle
    tier: EXCERPTED
    difficulty_tier: 2
    classification: clean
    outcome: It merged and shipped in gRPC-Go v1.75.0.
    motif: Follow cleanup across the ownership boundary
    explanation: Client shutdown can close a transport, whose callbacks can re-enter the xDS client package. Moving only that call beyond the unlock preserves the protected bookkeeping while removing the lock cycle; the cleanup functions remain inside the original critical section.
    commit_url: https://github.com/grpc/grpc-go/commit/eb4a783fd542a46437c1ae952a0141916fd3c7d2
    provenance_label: Inspect the reviewed merge commit
    provenance_placeholder: false
    outcome_url: https://github.com/grpc/grpc-go/blob/v1.75.0/xds/internal/xdsclient/pool.go
    outcome_link_label: See the code in the v1.75.0 release
    comparison_note: "Give up pool lock before closing xdsclient channel, preventing deadlocks with nested xDS channels."
    featured: false
    context_cards:
      - key: caller
        label: Caller
        essential: true
        content: The returned close function decrements a named client’s reference count. A nested xDS resolver can cause transport shutdown to acquire the same pool through a callback.
      - key: test
        label: Test
        content: A companion test builds nested xDS channels and closes them concurrently, exercising the callback path rather than only direct pool use.
      - key: issue
        label: Issue thread
        content: A shutdown hangs only when one xDS channel resolves another. Ordinary clients close normally, which made the lock inversion easy to miss.
      - key: history
        label: Change history
        content: The close path historically performed reference bookkeeping, bootstrap cleanup, and transport close under one mutex. This patch moves the re-entrant operation only.
    files:
      - path: xds/internal/xdsclient/pool.go
        diff: |
          @@ -206,23 +206,27 @@ func (p *Pool) clientRefCountedClose(name string) {
               if client.decrRef() != 0 {
                   p.mu.Unlock()
                   return
               }
               delete(p.clients, name)

          -    client.Close()
               for _, s := range client.bootstrapConfig.XDSServers() {
                   for _, f := range s.Cleanups() {
                       f()
                   }
               }
               for _, a := range client.bootstrapConfig.Authorities() {
                   for _, s := range a.XDSServers {
                       for _, f := range s.Cleanups() {
                           f()
                       }
                   }
               }
               p.mu.Unlock()

          +    // This attempts to close the transport to the management server and could
          +    // theoretically call back into the xdsclient package again and deadlock.
          +    // Hence, this needs to be called without holding the lock.
          +    client.Close()
          +
               xdsClientImplCloseHook(name)
           }
```

Each `diff` is a standard unified-diff body: hunk headers plus lines prefixed with a space, `+`, or `-`. Remove the `diff --git`, `---`, and `+++` headers from `git diff -U12 -- <path>`. Hunk counts must match the body. Wider source context gives the reviewer useful regions to expand.

`classification` accepts `defect`, `clean`, `rejected`, or `unresolved`; unresolved items also provide `argument_for` and `argument_against`. Every source `tier` must be `VERBATIM` or `EXCERPTED`, every item needs a non-empty motif and known topics, and commit/outcome links must be HTTPS. Startup also enforces a roughly 40% clean corpus.

## Run locally

From a clean checkout:

```sh
docker compose up --build
```

Open [http://localhost:8000](http://localhost:8000). The checked-in defaults work without an `.env`; `.env.example` lists the local overrides.

## Reseed after editing YAML

The fixture directory is mounted read-only into the running application container. After saving `app/fixtures/items.yaml`, wipe sessions and judgments and reload the fixture without rebuilding:

```sh
docker compose exec app python -m app.reseed
```

This is intentionally destructive to local review data. For a completely fresh PostgreSQL volume instead, use `docker compose down -v` followed by `docker compose up --build`.

## Verify

With the stack running:

```sh
docker compose exec app pytest -q
```

The suite covers diff parsing and word spans, fixture rendering, combined facet behavior and counts, prompt timing and dismissal, manifest lifecycle and stack-scoped runs, and concurrent aggregate judgments.
