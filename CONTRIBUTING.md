# Contributing to CodeCourt

Start the stack with `docker compose up --build` as the [README](README.md#quickstart) describes, then run the tests, work on the frontend, edit the practice corpus or change the schema as below. Every push to `main` that passes CI deploys to production, as the [deployment guide](docs/deploy.md) explains.

## Run the tests

The suites need the test overlay, which adds a controlled OpenID provider in place of Google:

```sh
docker compose -f compose.yaml -f compose.test.yaml up --build --wait
docker compose -f compose.yaml -f compose.test.yaml exec app python -m pytest -q
cd frontend
npm ci
npm test
npm run build
npm run test:e2e
```

- The Python suite runs inside the app container against its database. It calls the app directly at `127.0.0.1:8000` inside the container, and `tests/test_gateway.py` calls Caddy at `http://gateway:8080`, which `CODECOURT_TEST_GATEWAY_URL` overrides.
- `npm run test:e2e` drives the running stack and its overlay with Playwright at `http://127.0.0.1:8000`, through the Caddy gateway. Set `PLAYWRIGHT_BASE_URL` to use another port. It launches Chrome from `/usr/bin/google-chrome` or `PLAYWRIGHT_CHROMIUM_EXECUTABLE` when either exists, and otherwise needs `npx playwright install chromium` once. The `light` project runs every journey with a light system scheme. The `dark` project runs the layout, Home, Journey and onboarding journeys again in Midnight, and `--project=light` skips it.
- Set `CODECOURT_SHOTS` to a directory to save the journey screenshots.

CI runs the Python suite and `npm test` on every pull request that changes anything outside `curator/`, and the image build runs `npm run build`. The curator's own suite runs in a separate workflow, as the [deployment guide](docs/deploy.md) describes. CI also runs the browser checks of the public pages, `public-document`, `gated-outcome` and `analytics`, and the rest of the browser suite runs locally only.

## Sign in locally

The test overlay also lets you sign in without Google. It runs the controlled provider at `http://127.0.0.1:9400` and points the app at it in the test environment, the only one that accepts a provider other than Google. Open the app at `http://127.0.0.1:8000` and avoid `localhost`, because the callback and cookies are bound to the `127.0.0.1` origin.

## Work on the frontend

```sh
cd frontend
npm run dev
```

Vite serves the client with hot reload on port 5173 and proxies `/api` to the stack on port 8000.

## Render the link preview cards

After changing a case, a journey or `frontend/og/card.html`, render the cards again from the running stack and commit the images:

```sh
docker compose exec -T app python -m app.link_preview > /tmp/cards.json
cd frontend
node scripts/render-og.mjs /tmp/cards.json
```

[Authoring](docs/authoring.md#link-preview-cards) explains when the images change names.

## Edit the cases

Cases live in `app/fixtures/cases/` and journeys in `app/fixtures/journeys/`. The app container mounts that directory read-only and reads it at start, so `docker compose restart app` loads an edit without rebuilding. For a fresh database volume, run `docker compose down -v` and start again. The [authoring guide](docs/authoring.md) has the case format and the rules startup enforces.

## Keep a LiCode database

A checkout made before the rename holds its database in the `licode_licode-data` volume, and CodeCourt starts on an empty one. To keep the old rows, stop the old stack, copy the volume, then give the role the default password:

```sh
docker compose -p licode down
deploy/move-state licode_licode-data codecourt_codecourt-data
docker compose -p codecourt up --detach --wait database
docker compose -p codecourt exec -T database psql -U codecourt -d codecourt -c "ALTER ROLE codecourt PASSWORD 'codecourt'"
```

Compose names the project after the checkout directory, so rename the directory to `codecourt` or pass `-p codecourt` each time. Skip the last command when `.env` sets `POSTGRES_PASSWORD`, because the role keeps its password.

## Configuration

The defaults need no `.env` file and serve guests only, because `production` is the default environment and no sign-in variables are set. `.env.example` lists the overrides. Compose health checks use `start_interval`, which needs Docker Engine 25 or newer.

`app/config.py` reads these variables once at start. Secrets belong in the server's `/opt/codecourt/.env` or a local `.env`, and never in git or the image.

| Variable | Meaning |
| --- | --- |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | The database name and credentials, each `codecourt` by default |
| `APP_PORT` | The loopback port the gateway publishes for a plain `docker compose up`, 8000 by default |
| `CODECOURT_ENVIRONMENT` | `production` (default), `development` or `test` |
| `CODECOURT_PUBLIC_ORIGIN` | The exact origin browsers use, such as `https://codecourt.org`. The callback is built from it, and forwarded headers are never trusted. Production requires HTTPS. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | The Google OAuth web client |
| `CODECOURT_SESSION_SECRET` | At least 32 random characters. It signs the ten-minute `codecourt_oauth` cookie that holds Authlib's state, nonce and PKCE verifier. |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | The GitHub OAuth app. Optional, and it needs the Google sign-in variables. |
| `CODECOURT_OIDC_METADATA_URL` | Test environment only. Points sign-in at the controlled provider. |
| `CODECOURT_GITHUB_PUBLIC_BASE`, `CODECOURT_GITHUB_INTERNAL_BASE` | Test environment only. Point GitHub sign-in at the controlled GitHub, as the browser and the server reach it. |
| `CODECOURT_OUTBOUND_PROXY` | `http://host:port` of a forward proxy for Google and GitHub sign-in only. The production override sets it to the `egress` container. |
| `CODECOURT_UMAMI_WEBSITE_ID` | The website's UUID from the Umami dashboard. Setting it adds the tracker to every page and needs `CODECOURT_PUBLIC_ORIGIN`. The test overlay sets a placeholder, so journeys can check events against a stub tracker. |
| `CODECOURT_API_DSN`, `CODECOURT_WEB_DSN` | The Sentry DSNs of `codecourt-api` and `codecourt-web`. Set both or neither. With both, the API reports its errors and the page reports through `/api/monitoring`. |
| `CODECOURT_RELEASE` | The release monitoring reports. Compose sets it from `RELEASE`, the image tag, so it is never set by hand. |
| `COMPOSE_PROFILES` | `analytics` starts Umami and its database setup, `dashboards` starts Grafana and its setup, and `metrics` starts Prometheus and its two exporters. Separate them with commas. `metrics` needs `dashboards`. Without a profile its containers never run. |
| `UMAMI_DB_PASSWORD`, `UMAMI_APP_SECRET` | Umami's database password and its token secret, each from `openssl rand -hex 32`. Needed only with the `analytics` profile. |
| `GRAFANA_DB_PASSWORD` | The password of Grafana's database role, from `openssl rand -hex 32`. Needed only with the `dashboards` profile. |
| `GRAFANA_OWNER_EMAIL` | The one Google account that can open Grafana. Needed only with the `dashboards` profile, along with the Google client. |
| `METRICS_DB_PASSWORD` | The password of the PostgreSQL exporter's role, from `openssl rand -hex 32`. Needed only with the `metrics` profile. Setting it adds the system dashboards to Grafana. |
| `CODECOURT_FIGURES` | The folder `deploy/host/server_report.py` writes to and `node-exporter` reads. It defaults to `/var/lib/codecourt-figures`. |

With none of the three sign-in variables set, the server serves guests only and `POST /api/auth/login` answers 503. The app and the migrator both refuse to start on a partial sign-in set, an HTTP origin in production, a short secret, or a metadata override outside the test environment. Without the two GitHub variables the server offers Google only, and every GitHub route answers 404. Setting one without the other, or setting them without Google sign-in, stops the app from starting. The [deployment guide](docs/deploy.md#google-sign-in-setup) walks through the Google client and GitHub app setup.

## Change the schema

Write a new revision against a migrated database, then review the generated operations and write any data step by hand:

```sh
docker compose run --rm --no-deps --user "$(id -u)" -v "$PWD/app/migrations:/workspace/app/migrations" \
  migrate alembic revision --autogenerate -m "describe the change"
docker compose up --build
```

The [architecture guide](docs/architecture.md#migrations) explains how the runner treats empty, legacy and drifted databases.

## Project layout

```text
app/              FastAPI backend, accounts, statistics and the server-rendered pages
app/migrations/   Alembic revisions and the frozen baseline
app/fixtures/     The cases and the journeys that order them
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
| [Product guide](docs/product.md) | Every practice screen, from Home through journeys, cases and Unwind to History |
| [Design](docs/design.md) | UI principles, the two visual registers, page layouts and the shared diff renderer |
| [Accounts and ownership](docs/accounts.md) | Guest and account credentials, claiming the guest at sign-in, export and deletion |
| [Architecture](docs/architecture.md) | Backend modules, migrations, what the API withholds before a call, and what the tests cover |
| [Authoring cases](docs/authoring.md) | The case and journey formats and the rules startup enforces |
| [Curator rulebook](docs/curator.md) | How the curator builds a case from a project's history, its gates, its commands and its case contract with CodeCourt |
| [Curator history](docs/curator-history.md) | The decisions that shaped the curator's rulebook and the checks it was written against |
| [Dashboards](docs/deploy.md#dashboards-setup) | The owner's Grafana dashboards, how to change one and how to open them |
| [Deployment](docs/deploy.md) | CI/CD, the request path through Cloudflare, the server layout, release order, Google sign-in setup and rollback |

## Planned and not built

- A `codecourt inspect --base main` command that opens a diff from your own repository
- Running arbitrary repositories, repository indexing, remote providers and model suggestions
- Organisations, invitations, billing, and sign-in providers other than Google
