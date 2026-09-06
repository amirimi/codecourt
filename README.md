# Licode prototype

Licode is a local, persistent review prototype for practising senior engineers: read a real change from public repository history, commit to Merge, Request changes, or Need more context, and only then see what happened, how other reviewers responded, and which reusable review thought the case carries. It has exactly eight seeded items and eight interaction screens; anonymous browser cookies keep personal history while PostgreSQL makes the population numbers shared across concurrent users.

## Framework choice

FastAPI was chosen because a small typed HTTP surface and SQLAlchemy `create_all` keep the persistence layer direct and compact. Server-rendered Jinja templates with focused vanilla JavaScript keep the reveal interaction polished without adding a separate frontend build system or a third service.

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

The next startup recreates the schema and reloads exactly eight items.

## First click-through

1. Start at `/weekly`, the feed-style acquisition view, and open the featured diff.
2. On the item, make one of the three equally weighted judgments; optional context is available but never blocks the choice.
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
