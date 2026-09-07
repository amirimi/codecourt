# LiCode

![Full-page LiCode walkthrough showing the corpus, complete diff review, locked judgment, full outcome and provenance reveal, archive filters, and personal review patterns](./docs/assets/licode-demo.gif)

_Full-page walkthrough: corpus → review → reveal and provenance → archive → personal patterns._

LiCode is a persistent code-review application for practising senior engineers accountable for code they approve—including code an AI wrote. It presents a real change from public repository history, asks for a Merge, Request changes, or Need more context judgment, and only then reveals the recorded outcome, live response counts, and a reusable review motif. It is not a course, tutorial, puzzle, or game.

Its claim is deliberately narrow: the changes are real, their provenance is inspectable, and the call happens before hindsight. It does not claim to train or improve review skill. Anonymous browser cookies retain a personal history; PostgreSQL shares aggregate response data across concurrent users.

## Architecture

FastAPI exposes JSON endpoints and serves the production Vite bundle. The client is React and TypeScript, with Primer React and Primer primitives for the application UI. The one diff component delegates patch rendering to `react-diff-view`; Shiki applies the `github-light` grammar to Go and Python content. SQLAlchemy and PostgreSQL retain anonymous browser sessions, judgments, reflections, and aggregate response data. Docker Compose builds both stages and seeds the hand-authorable YAML corpus at startup.

The API does not send classification, outcome, motif, difficulty, explanation, or provenance with the pre-judgment item payload. Those fields exist only in the locked reveal response. Fixture hunk bodies are wrapped as standard multi-file git patches and validated with `unidiff` before they reach the client.

## Two visual registers

- **Tool** — the item page and every code surface use a white, dense Primer/GitHub register. The diff has the width; supporting prose is chrome. Section labels here are 12px semibold sans in the muted foreground colour, the way a GitHub sidebar labels Reviewers and Assignees. Nothing in this register is set in serif or in monospace uppercase.
- **Publication** — the home page, archive, reflection, reveal, and personal view use serif display type, monospace uppercase metadata and generous space. It is applied at two strengths. Browsing surfaces (home, archive, settings) sit on a near-white warm canvas so the listed changes, not the ground, are what the eye lands on. The surfaces where LiCode speaks after a call — reflection, reveal, personal — sit on full warm paper. Spending paper only there widens the change at the moment of judgment instead of tinting the whole product.

The transition is the judgment: the user works in a familiar review tool, locks a decision, and receives the record in a publication voice.

A register is applied by one class on the `PageLayout` root: `register-tool` paints the white surface, `register-publication` paints the canvas and adds the page's outer breathing room, and `register-voice` alongside it swaps the canvas for paper. Nothing else in a screen decides which register it is in.

## Layout system

Every screen composes from Primer's own layout primitives. `PageLayout` supplies the page skeleton, `PageLayout.Header` the masthead or subhead, `PageLayout.Content` the main column, and `PageLayout.Pane` the rail. `Stack` handles every vertical and horizontal run inside those regions, `PageHeader` renders the item page's title area, and `Heading`, `Text`, `Label`, `Link` and `Button` carry the rest. Primer React 38 exports no `Box` and no `sx` prop, so a layout decision is a primitive with props, never a bespoke grid.

The three page shapes are:

| Screen | Container | Header | Content | Pane |
| --- | --- | --- | --- | --- |
| Item | `full` | repository, title, file summary | the diff at full width | review rail, `position="end"`, sticky |
| Home, Archive | `xlarge` | masthead | featured item and change list | facets, `position="end"` |
| Reflection, Reveal, Settings | `medium` or `large` | masthead | one column | none |

`PageLayout` accepts only `none`, `condensed` and `normal` for its own padding, so publication pages pass `padding="none"` and take their outer spacing from `register-publication`. Padding is never set through a class on a `Stack`; Primer's own padding rule owns that property, so a padded surface is a plain element wrapping a `Stack`.

`frontend/src/styles/app.css` holds what Primer has no primitive for and nothing else: the publication type scale and paper palette, the two register classes, the rail's GitHub-sidebar headings and dividers, the index row used by the home page and the archive, and the three typographic figures (the outcome statement, the two-column pair, the provenance panel). It draws its colours from `@primer/primitives` custom properties. `frontend/src/styles/diff.css` is separate and pins the diff palette; it is not part of this layer.

## The item page

The item page is a main column and a persistent right rail. The diff owns the main column at full container width. The rail is a sticky `PageLayout.Pane` at the end position, offset by the site header, and it holds everything the reviewer needs while reading code: the tier and the elapsed timer, the change's description, the three judgment actions, the cited lines, and the context cards.

The context cards live in the rail rather than under the diff so that opening one never scrolls the code out of view. The judgment actions are three equally weighted buttons in a neutral panel, with no colour coding by outcome, answering to keys 1, 2 and 3.

## UI philosophy

1. This is a review tool, not a learning product. Where ambiguous, do what GitHub does. Familiarity is the feature.
2. Code is the content; everything else is chrome. Code gets width, density and full attention. Prose gets a readable measure. Never one width rule.
3. A capability gets a page only if a user would deliberately navigate to it. Otherwise it appears at the moment it changes what happens next, then gets out of the way. Archive and personal view are destinations. Manifest paste and the “why” box are moments.
4. Never ask for input before delivering value.
5. Nothing is named for what it does to the system. Labels name what the user gets. “Relevance” was a nav item and was removed for this reason.
6. Reveal, never grade. Agreement and disagreement render identically; only the words differ. No color coding by outcome, no celebration, no marking wrong.
7. Honesty over polish in every empty state. “1 response — percentages appear at five”, never a number that isn't earned.

There are no leaderboards, public ranks, points, XP, streaks, or badges. Every item has inspectable public provenance, so a ranked score would be easy to game; that grammar would also misrepresent this as a junior practice product.

## The home page

`/` is the publication frame around a working queue. A serif question and a mono stat strip sit on the canvas; below them the featured change and the corpus appear as white bordered tool surfaces with GitHub's list density — 14px semibold titles, a 12px muted metadata line, and a right-aligned ± tally. One button on the featured card opens its diff. A rail lists topic, language, project and tier facets with counts, each linking into a scoped archive run. Motif is a filter in the archive, never a label on an unjudged item.

Serif is reserved for the page's one question. Everything a reader acts on is set in the UI font at tool density, which keeps the home page from reading as an essay about the product.

The archive is the same object as the home page with a filter applied. Both compose `ChangeList` and `FacetRail`, both keep the facets in the end pane, and both use the same masthead proportions and stat strip, so choosing a facet changes the rows and adds a filter chip without moving anything else. The archive payload therefore carries the same card shape as the home corpus.

A returning browser that loads `/` is redirected to its resume path, so an interrupted run continues where it stopped. The wordmark navigates within the client and always reaches the home page.

## Review flow

The judgment controls are available on arrival at an item. Opening a context card and citing diff lines are optional; the keys of context cards opened before judgment are stored with the locked judgment. Locking a call does not leave the page: the rail's review panel becomes the reason and confidence controls with the diff still on screen, and **Skip both** or Escape reaches the reveal in one action. `/items/<slug>/why` stays as a resume path and renders the item page.

The reveal repeats the change under the record, so the code is never lost at the moment hindsight arrives. Its diff is locked and carries whatever lines the reviewer cited.

Population percentages appear only at five responses. Smaller samples show counts and the existing low-sample message. A scoped run advances directly to the next unjudged item matching its URL filters and returns to the filtered archive when complete. Keys 1/2/3 lock the decision, Escape skips the optional reflection, and Enter opens the next item. The checked-in fixture currently contains eight unique items, so an unfiltered run contains eight—not ten—and never fabricates or silently repeats a judgment.

## One diff renderer

Every page that displays a change imports the same React `DiffView`. It passes a standard patch to `react-diff-view` for files, hunks, lines, gutters, and word-level edit spans; there is no local row renderer or vendored highlighter. Shiki tokens are supplied through the library's token API. The wrapper adds file summaries, evidence-line controls, sticky headers, and Primer expand-context controls while leaving changed lines permanently visible.

The toolbar carries a Unified and Split control, the same choice GitHub offers on a Files changed tab. Split renders both sides of every hunk with their own gutters and a rule between the panes; the choice is remembered per browser. Diff code is 12px/20px monospace, keeps tabs at four spaces, never wraps, and scrolls horizontally, in either layout. Code is always pure white. The unadapted GitHub values are addition row `#e6ffec`, addition gutter `#ccffd8`, deletion row `#ffebe9`, deletion gutter `#ffd7d5`, word addition `#abf2bc`, word deletion `#ffc1c0`, hunk background `#f6f8fa`, hunk text/gutter text `#656d76`, and border `#d1d9e0`.

The two disclosure controls are intentionally separate:

- An arrow or unchanged-line count between hunks reveals more lines from that same file.
- Caller, Test, Issue thread, and Change history cards reveal other artifacts; opened cards are recorded with the judgment.

The shared component supports multiple files, standard hunk rows, old and new line-number gutters, citations, syntax highlighting on every line kind, and expansion between hunks. Prose and headings retain a narrower readable measure.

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

The archive combines `topic`, `motif`, `language`, `project`, and `tier` query parameters. Once a dependency manifest has been parsed, `stack=1` adds the **Your stack** facet to the same combination. Repeating one parameter is OR; different facets combine with AND. Facet counts respect every active facet except their own. Because difficulty may not appear before judgment, archive `tier` is source fidelity (`VERBATIM` or `EXCERPTED`); the numeric difficulty tier appears only on the reveal.

For example:

```text
/archive?topic=concurrency&topic=security&language=Go&tier=EXCERPTED
```

All item, judgment, reflection, reveal, next-item, and archive links preserve this query string, so the filtered view and its run are shareable.

## Your stack

After the second completed item, the reveal offers an optional, dismissible `go.mod` or `requirements.txt` input. Submission returns matched package names and a direct **Start a run from your stack →** action in place. It never interrupts or gates an item judgment.

The raw manifest is not stored. LiCode retains only normalized direct-dependency names and their matching fixture package names with the anonymous browser session. Settings provides the durable place to view that parsed list, replace it, or clear it. Clearing or choosing **Never ask again** keeps the reveal prompt dismissed for that browser session.

## Fixture format

One item is one YAML block under `items` in `app/fixtures/items.yaml`. Adding an item requires no Python or React change. This fully worked example is based on a live seeded item and uses a shorter valid diff excerpt:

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

Each `diff` is a standard unified-diff body: hunk headers plus lines prefixed with a space, `+`, or `-`. Remove the `diff --git`, `---`, and `+++` headers from `git diff -U12 -- <path>`; the backend restores those headers before parsing and delivery. Hunk counts must match the body. Wider source context gives the reviewer useful regions to expand.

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
cd frontend
npm ci
npm test
npm run build
npm run test:e2e
```

Run the browser suite while the Compose stack is available at port 8000; set `PLAYWRIGHT_BASE_URL` if using another port. It uses installed Chrome when available, or a Playwright-managed Chromium.

The Python suite covers patch parsing, all fixture entries, combined facet behavior and counts, prompt timing and dismissal, manifest lifecycle, stack-scoped runs, route locking, and concurrent aggregates. The frontend suites cover multi-file/hunk/gutter rendering, word/citation behavior, exact diff colors, a complete keyboard run, blind judgment, inline manifest results, URL-preserving archive filters, and the home page's corpus index and one-click entry into a judgment.
