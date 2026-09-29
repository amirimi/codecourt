# Contributing to LiCode

Start the stack with `docker compose up --build` as the [README](README.md#quickstart) describes, then run the tests, work on the frontend, or edit the practice corpus as below. Every push to `main` that passes CI deploys to production, as the [deployment guide](docs/deploy.md) explains.

## Run the tests

With the stack running:

```sh
docker compose exec app python -m pytest -q
cd frontend
npm ci
npm test
npm run build
npm run test:e2e
```

- The Python suite runs inside the app container against its database.
- `npm run test:e2e` drives the running stack with Playwright at `http://127.0.0.1:8000`. Set `PLAYWRIGHT_BASE_URL` to use another port. It launches Chrome from `/usr/bin/google-chrome` or `PLAYWRIGHT_CHROMIUM_EXECUTABLE` when either exists, and otherwise needs `npx playwright install chromium` once.
- Set `LICODE_SHOTS` to a directory to save the investigation screenshots used in the docs.

CI runs the Python suite and `npm test` on every pull request, and the image build runs `npm run build`. The browser suite runs locally only.

## Work on the frontend

```sh
cd frontend
npm run dev
```

Vite serves the client with hot reload on port 5173 and proxies `/api` to the stack on port 8000.

## Edit the practice corpus

The practice changes, motifs and team cohort live in `app/fixtures/items.yaml`. The app container mounts that directory read-only, so reload an edit without rebuilding:

```sh
docker compose exec app python -m app.reseed
```

Reseeding deletes every local session, judgment, carry and investigation. For a fresh database volume, run `docker compose down -v` and start again. The [authoring guide](docs/authoring.md) has the fixture format and the rules startup enforces.

## Configuration

The defaults need no `.env` file. `.env.example` lists the four overrides, which are `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` and `APP_PORT`. Compose health checks use `start_interval`, which needs Docker Engine 25 or newer.

## Project layout

```text
app/              FastAPI backend, seeding, statistics and the investigation engine
app/cases/        Per-case logic for the authored investigations
app/fixtures/     The practice corpus in items.yaml and the two authored cases
frontend/src/     React and TypeScript client built on Primer React
frontend/e2e/     Playwright browser journeys
tests/            pytest suite
deploy/           Production Compose override and the server deploy script
docs/             Guides and screenshots
```

The backend runs Python 3.12 with FastAPI, SQLAlchemy and PostgreSQL 16. The frontend is React 19 and TypeScript with Primer React, react-diff-view and Shiki, built by Vite on Node 22.

## Guides

| Guide | Covers |
| --- | --- |
| [Product guide](docs/product.md) | Every practice screen, from Home through the reveal, carry, patterns, team and archive filters |
| [Pending-change investigation](docs/investigation.md) | The workbench, bound calls, staleness, execution limits and exported checks |
| [Design](docs/design.md) | UI principles, the two visual registers, page layouts and the shared diff renderer |
| [Architecture](docs/architecture.md) | Backend modules, what the API withholds before a call, and what the tests cover |
| [Authoring practice items](docs/authoring.md) | The `items.yaml` format and the rules startup enforces |
| [Deployment](docs/deploy.md) | CI/CD, the server layout, rollback and the request path through Cloudflare |

## Planned and not built

- A `licode inspect --base main` command that opens a diff from your own repository
- Running arbitrary repositories, repository indexing, remote providers and model suggestions
- Engineer-written claims and free-form tests
- Sharing kept checks beyond the browser that made them, and a bulk export of all activity
