# Licode prototype

Licode is a local, persistent review prototype for practising senior engineers: read a real change from public repository history, commit to Merge, Request changes, or Need more context, and only then see what happened, how other reviewers responded, and which reusable review thought the case carries. It has exactly eight seeded items and eight interaction screens; anonymous browser cookies keep personal history while PostgreSQL makes the population numbers shared across concurrent users.

## Framework choice

FastAPI was chosen because a small typed HTTP surface and SQLAlchemy `create_all` keep the persistence layer direct and compact. Server-rendered Jinja templates with focused vanilla JavaScript keep the reveal interaction polished without adding a separate frontend build system or a third service.

## Diff rendering

The item page renders a change the way a pull request does. `unidiff` parses each fixture patch into hunks, Pygments lexes the old and the new side of the file so Go and Python stay highlighted on deletions as well as additions, `difflib` marks the changed span inside a modified line, and Jinja emits the row table of line-number gutters, hunk headers and code. No frontend build system was added for it.

Two controls sit close together and do different things. The `↑` and `↓` arrows on a collapsed band reveal more of the same file. A context card below the diff reveals a different artifact, and which cards you opened before judging is stored with your judgment.

Clicking a line number cites that line as the evidence behind your call. Citations travel with the judgment into `judgments.selected_lines` and reappear on the locked item page. Arrow keys move between line numbers once one has focus, and Enter cites the focused line.

The diff is unified. A split view would need a second renderer, so the prototype does not offer one.

## Fixture format

One item is one hand-written YAML block. Its `files` list names every file the change touches, in the order a reviewer should read them:

```yaml
  - id: 9
    slug: example-change
    sort_order: 9
    repository: django/django
    files:
      - path: django/middleware/cache.py
        diff: |
          @@ -108,2 +108,4 @@ class UpdateCacheMiddleware(MiddlewareMixin):
                   patch_response_headers(response, timeout)
          +        if response.has_header("x-successive-cache"):
          +            return response
                   return response
      - path: tests/cache/tests.py
        diff: |
          @@ -2984,0 +2990,2 @@ def test_all(self):
          +class DuplicateCacheKey(TestCase):
          +    def test_cache_page_conflict(self):
```

Each `diff` holds a standard unified diff body, meaning hunk headers followed by lines prefixed with a space, `+` or `-`. Take the output of `git diff -U12 -- <path>` and drop its `diff --git`, `---` and `+++` lines. The counts in `@@ -a,b +c,d @@` have to match the body, because startup refuses a patch that does not parse and names the item that broke. A blank context line may be written as an empty line.

Wide context is deliberate. The page keeps three unchanged lines beside each change and folds the rest into an expandable band, so a hunk taken with `-U12` gives the reviewer something to expand. Adding an item needs no code change.

`django-cache-sentinel-header` is the seeded change that spans two files, a middleware and its test.

## Run locally

From a clean checkout:

```sh
docker compose up
```

Open [http://localhost:8000](http://localhost:8000). The first app startup creates the three tables and loads `app/fixtures/items.yaml` automatically; no migration command or separate seed step is needed.

The values in `.env.example` are the available local overrides. The checked-in defaults work without creating a `.env` file.

## Reset the database

Stop the stack and remove its PostgreSQL volume, then start it again:

```sh
docker compose down -v
docker compose up
```

The next startup recreates the schema and reloads exactly eight items. The prototype has no migration framework, so a database created before the diff view landed lacks the `judgments.selected_lines` column and needs this reset once.

## First click-through

1. Start at `/weekly`, the feed-style acquisition view, and open the featured diff.
2. On the item, expand context inside a file or open a context card, cite lines by clicking their numbers, then make one of the three equally weighted judgments. None of it blocks the choice.
3. On the post-judgment screen, add one sentence and a confidence tap, or use **Skip both**.
4. Read the reveal, including the live response count, outcome, motif, explanation, and public commit record.
5. Open `/archive` to browse all eight items by motif. Request changes on any item marked as a shipped-clean change to see the separate clean-counterpart reveal.
6. Paste a `go.mod` or `requirements.txt` into `/relevance`, then open the matched item it introduces.
7. Return to `/personal` after a few judgments to see the browser session’s motif map and clean-diff precision.

## Aggregate concurrency check

With the stack running:

```sh
docker compose exec app pytest -q
```

The single integration test submits simultaneous judgments under separate browser identities and verifies that both aggregate views contain every response. It deletes only the temporary sessions it creates.
