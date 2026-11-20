# Deployment

A push to `main` runs `.github/workflows/ci-cd.yml`. The job builds the image, runs both test suites against it under the hardened `compose.yaml`, and streams the image with the two Compose files over SSH to the host named by the `DEPLOY_HOST` secret. There `licode-deploy` loads the release, starts it as Compose project `licode`, and checks `/api/health` before marking it current. The job ends by requesting `https://licode.agentfolio.cloud/api/health` through Cloudflare. Pull requests run the build and tests only. A push or pull request that changes files only under `curator/` skips this workflow, so it neither tests LiCode nor deploys. `.github/workflows/curator.yml` runs the curator's offline suite for changes under `curator/`, to the case contract `app/case_contract.py`, to the harness and to `requirements.txt`. The image leaves `curator/` out.

## Request path

A request reaches the app in four hops. Cloudflare terminates TLS and sends it through the `personal-projects` tunnel to the host's `cloudflared` service. That service forwards it to `127.0.0.1:3001`, where the `gateway` container proxies it to the app. The app joins only internal networks. It can reach Postgres and `gateway` and has no route to the internet.

The gateway is Caddy, defined once in `compose.yaml` with its Caddyfile inline, so development, CI and production run the same configuration. It refuses a request body over 256 KB with 413 before the app parses it, so a large body cannot stall other users. It adds `Content-Security-Policy: frame-ancestors 'none'` and `X-Frame-Options: DENY` to every response outside `/runtime/`, where the runner frame sends its own policy. The header loads account photos from Google's and GitHub's image hosts, so any future `img-src` directive must allow `https://*.googleusercontent.com` and `https://avatars.githubusercontent.com`. The page's first script is inline in `frontend/index.html` and sets the theme before the first frame, so any future `script-src` directive must list that script's SHA-256 hash. Each environment's Compose file publishes the gateway on loopback: `compose.override.yaml` on port 8000 for a plain `docker compose up`, the test overlay on 8000, and production on 3001.

Sign-in and monitoring are the two exceptions. Both go through the `egress` container, a Squid proxy pinned by digest that allows HTTPS CONNECT only to `accounts.google.com`, `oauth2.googleapis.com`, `www.googleapis.com`, `github.com`, `api.github.com` and the Sentry organisation's ingest host. They reach it through `LICODE_OUTBOUND_PROXY`. Checks run in the engineer's browser, so the app executes nothing and makes no other outbound request.

Each project on the host publishes one port on 127.0.0.1 and gets one route on the tunnel.

| Loopback port | Project |
| --- | --- |
| 3000 | vocately |
| 3001 | licode |
| 3002 | licode's Umami dashboard, reached only through an SSH tunnel and never routed on the tunnel |

Cloudflare's single rate limiting rule covers paths containing `/commands` or `/reproduce`, the two routes that record runs and every other investigation event. It allows 10 requests per 10 s from one IP. Checks execute in the browser, so the rule bounds writes, and a run needs one `/commands` request after its script is prepared. Extending it to `/api/auth/` would bound sign-in attempts the same way.

## Server layout

| Path on the server | Holds |
| --- | --- |
| `/opt/licode/.env` | `POSTGRES_PASSWORD`, written once at setup, and the sign-in variables |
| `/opt/licode/releases/<commit>/` | The Compose files of the three newest releases |
| `/opt/licode/current` | A link to the live release |
| `/usr/local/bin/licode-deploy` | The only command the `deploy` key can run |

The source of `licode-deploy` is `deploy/licode-deploy` in this repository. `deploy/compose.production.yaml` publishes the gateway on `127.0.0.1:3001` and adds the egress proxy and the internal networks on top of `compose.yaml`.

## Release order

Each deploy starts the database, runs the `migrate` service to upgrade the schema, and only then starts the app, which seeds the corpus. A release without the sign-in variables serves guests only. A release with an incomplete set fails its health check, and the deploy then starts the previous release again. That restart works only when the failed release ran no migration, because every release refuses a database at any revision but its own. Set the sign-in variables in `/opt/licode/.env` before merging a release that should offer sign-in.

The release that moves checks into the browser changes every page's view identity, so pages open during its deploy show one stale-view conflict. After that deploy, a request for `/runtime/pyodide/314.0.7/pyodide.asm.wasm` with `Accept-Encoding: gzip` should answer with `Content-Encoding: gzip` and `Cache-Control: public, max-age=31536000, immutable`. If Cloudflare strips either header, cold visits download 13.5 MB instead of 6.4 MB, or revisits download the runtime again.

## Google sign-in setup

1. Create an OAuth client of type Web application in Google Cloud.
2. Add `https://licode.agentfolio.cloud/api/auth/callback` as an authorized redirect URI, and `https://licode.agentfolio.cloud` under Authorized JavaScript origins so Google shows One Tap there. Add `http://localhost:8000/api/auth/callback` and `http://localhost:8000` as well for a development client.
3. Set the consent screen to request only the `openid`, `email` and `profile` scopes.
4. Put the client id and secret, `LICODE_PUBLIC_ORIGIN` and a new `LICODE_SESSION_SECRET` in `/opt/licode/.env`. Generate the secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
5. Deploy, then sign in once with a real account to confirm the round trip. The automated suites use the controlled provider and never reach Google.

## GitHub sign-in setup

GitHub sign-in needs Google sign-in configured first, because both flows share `LICODE_SESSION_SECRET`.

1. Register an OAuth app under GitHub's Developer settings, with `https://licode.agentfolio.cloud` as the homepage and `https://licode.agentfolio.cloud/api/auth/github/callback` as the callback URL. Leave Device Flow off.
2. Generate a client secret and put it with the client id in `/opt/licode/.env` as `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`. The secret goes nowhere else.
3. Deploy, then sign in once with a real GitHub account to confirm the round trip. The automated suites use the controlled GitHub on port 9500 and never reach GitHub.

An OAuth app has one callback URL, so a development stack that wants real GitHub needs its own app.

[Configuration](../CONTRIBUTING.md#configuration) lists every variable and the combinations that stop the app from starting.

## Monitoring setup

Sentry receives crashes and unexpected errors from the API and the page. Umami counts visits, and Sentry only failures.

1. In the `licode` organisation on sentry.io, in the EU region, create two projects: `licode-api` for Python with FastAPI, and `licode-web` for React.
2. Put each project's DSN in `/opt/licode/.env` as `LICODE_API_DSN` and `LICODE_WEB_DSN`.
3. Create an organisation auth token that can write releases and add it as the `SENTRY_AUTH_TOKEN` repository secret. CI uploads the page's source maps with it on every deploy, and a failed upload never blocks the deploy.
4. The egress proxy allows only the organisation's ingest host, `o4512227526115328.ingest.de.sentry.io`, in `deploy/compose.production.yaml`. A new organisation needs that line changed in the same release as its DSNs.
5. Deploy, then raise one test event from each side. If none arrives, the ingest host in the allowlist doesn't match the DSNs.

Events carry the release, the route, the error and its stack trace, and the browser from the User-Agent. Cookies, other headers, request bodies, query strings, local variables, IP addresses and identities are removed before an event leaves. The page's DSN reaches the browser in a `<meta>` tag, and the browser posts its reports to `/api/monitoring`. That route forwards only envelopes for `licode-web`, at most 200 KB each and 30 a minute per browser. The same failure is reported at most once an hour by the API and once per page load by the browser, so a crash loop can't spend the free plan's 5,000 monthly errors. Tracing is off.

Built source maps never ship. The image build injects debug IDs into the page's scripts, keeps a copy of the maps in the `sourcemaps` build stage for CI, and deletes them from the image.

## Analytics setup

Umami runs only with the `analytics` Compose profile, so a release deploys whether or not these steps are done. Do them in this order, because Umami starts with a known default login.

1. Add these lines to `/opt/licode/.env`, generating each secret with `openssl rand -hex 32`:

   ```sh
   COMPOSE_PROFILES=analytics
   UMAMI_DB_PASSWORD=<generated>
   UMAMI_APP_SECRET=<generated>
   ```

2. Deploy any release. The `analytics-setup` step creates the `umami` role and database on the existing Postgres server, then Umami starts. No page loads the tracker yet.
3. From your machine, open the dashboard through an SSH tunnel and log in as `admin` with the password `umami`:

   ```sh
   ssh -L 3002:127.0.0.1:3002 <server>
   ```

   Then open `http://localhost:3002`. Adding `LocalForward 3002 127.0.0.1:3002` to the host in `~/.ssh/config` opens the tunnel with every `ssh`.
4. Change the admin password at once, under Settings, Profile.
5. Add a website named LiCode with the domain `licode.agentfolio.cloud`, and copy its website ID.
6. Add `LICODE_UMAMI_WEBSITE_ID=<website id>` to `/opt/licode/.env` and deploy again. Every page now loads the tracker from `/insights/s.js`.

The gateway forwards only `/insights/s.js` and `/insights/e` to Umami and answers 404 for every other `/insights/` path. The dashboard is published only on `127.0.0.1:3002`, and the tunnel route points at port 3001 alone, so the dashboard is never reachable from the internet. Umami reads the visitor's address from Cloudflare's `CF-Connecting-IP` header and has no route to the internet itself. Its data lives in the `umami` database in the same Postgres volume as LiCode's.

Umami drops visits from browsers that identify as automated, such as headless Chrome. Checks with a scripted browser need an ordinary user agent before they appear in the dashboard.

## Logs

Every service rotates its log at 10 MB and keeps five files, so no container holds more than 50 MB of logs. `compose.yaml` sets this once in `x-logging`, and a test fails if a service lacks it. The server's `/etc/docker/daemon.json` sets the same default for containers started outside Compose. Docker reads that file only when it starts, and a container keeps the log settings it was created with, so an older container needs recreating to pick it up.

Read a service's logs with `docker logs licode-app-1`, adding `--since 1h` to narrow them.

## Rollback and manual commands

A release that fails its health check is stopped and the deploy starts the live release again. The live release refuses to start when the failed release migrated the database. A release that migrates therefore deploys while someone watches, after a `pg_dump` of the production database, and a failure ships forward. To roll back a release that ran no migration, re-run an earlier successful workflow run from the Actions tab.

Rolling back past a migration means running its downgrade before starting the older release. `0012_case_attempts` renames `journey_attempts` to `case_attempts`, drops `journey_key` and moves resume paths from `/journeys/<journey>/<case>` to `/cases/<case>`. Its downgrade restores both from the journeys that release shipped. Downgrading `0008_account_identities` restores the issuer and subject columns from each Google identity and deletes accounts that only have GitHub. Guests first seen after `0002_accounts` lose their browser link while an older release is live, because that release issues a new UUID cookie in place of their opaque token. Renaming `sessions` to `owners` is a later contract step, once rolling back past this release is no longer needed.

A manual Compose command on the server must name the project and the env file, because any other project name starts an empty database:

```sh
cd /opt/licode/current
RELEASE=$(basename "$(readlink /opt/licode/current)") docker compose -p licode --env-file /opt/licode/.env \
  -f compose.yaml -f compose.production.yaml logs app
```
