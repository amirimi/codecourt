# Deployment

A push to `main` runs `.github/workflows/ci-cd.yml`. The job builds the image, runs the test suites and the browser checks of the public pages against it under the hardened `compose.yaml`, and streams the image with the two Compose files over SSH to the host named by the `DEPLOY_HOST` secret. There `codecourt-deploy` loads the release, starts it as Compose project `codecourt`, and checks `/api/health` before marking it current. The job then requests `https://codecourt.org/api/health` through Cloudflare until it names this commit, and tells IndexNow which public pages changed. Before it sends the release, the job checks that its runner can open port 22 on the host. Some GitHub runners cannot, and a rerun on another runner gets through. When that check fails on `main`, `.github/workflows/retry-deploy.yml` runs `deploy/rerun-unreachable`, which reruns the job up to three times, each on a new runner. It stops once an attempt reaches the server or a newer push takes over, and it never reruns a deploy that started. Pull requests run the build and tests only. A push or pull request that changes files only under `curator/` skips this workflow, so it neither tests CodeCourt nor deploys. `.github/workflows/curator.yml` runs the curator's offline suite for changes under `curator/`, to the case contract `app/case_contract.py`, to the harness and to `requirements.txt`. The image leaves `curator/` out.

## Request path

A request reaches the app in four hops. Cloudflare terminates TLS and sends it through the `personal-projects` tunnel to the host's `cloudflared` service. That service forwards it to `127.0.0.1:3001`, where the `gateway` container proxies it to the app. The app joins only internal networks. It can reach Postgres and `gateway` and has no route to the internet.

The gateway is Caddy, defined once in `compose.yaml` with its Caddyfile inline, so development, CI and production run the same configuration. It refuses a request body over 256 KB with 413 before the app parses it, so a large body cannot stall other users. It adds `Content-Security-Policy: frame-ancestors 'none'` and `X-Frame-Options: DENY` to every response. The header loads account photos from Google's and GitHub's image hosts, so any future `img-src` directive must allow `https://*.googleusercontent.com` and `https://avatars.githubusercontent.com`. The page's first script is inline in `frontend/index.html` and sets the theme before the first frame, so any future `script-src` directive must list that script's SHA-256 hash. Each environment's Compose file publishes the gateway on loopback: `compose.override.yaml` on port 8000 for a plain `docker compose up`, the test overlay on 8000, and production on 3001.

Sign-in and monitoring are the two exceptions. Both go through the `egress` container, a Squid proxy pinned by digest that allows HTTPS CONNECT only to `accounts.google.com`, `oauth2.googleapis.com`, `www.googleapis.com`, `github.com`, `api.github.com` and the Sentry organisation's ingest host. The app reaches it through `CODECOURT_OUTBOUND_PROXY` and makes no other outbound request. Grafana reaches it through `HTTPS_PROXY`, for its Google sign-in.

Each project on the host publishes one port on 127.0.0.1 and gets one route on the tunnel.

| Loopback port | Project |
| --- | --- |
| 3000 | vocately |
| 3001 | codecourt |
| 3002 | codecourt's Umami dashboard, reached only through an SSH tunnel and never routed on the tunnel |
| 3003 | codecourt's Grafana dashboards, reached the same way |

Cloudflare's single rate limiting rule allows 10 requests per 10 s from one IP on paths containing `/commands` or `/reproduce`. No route has either path since the investigation workbench left, so the rule limits nothing until it names another path, such as `/api/auth/` for sign-in attempts.

## Server layout

| Path on the server | Holds |
| --- | --- |
| `/opt/codecourt/.env` | `POSTGRES_PASSWORD`, written once at setup, and the sign-in variables |
| `/opt/codecourt/releases/<commit>/` | The Compose files of the three newest releases |
| `/opt/codecourt/current` | A link to the live release |
| `/usr/local/bin/codecourt-deploy` | The only command the `deploy` key can run |
| `/usr/local/bin/codecourt-server-report` | The minute-by-minute report on the server, run by the systemd timer of the same name |
| `/etc/codecourt-server-report.env` | The Sentry address that report goes to |
| `/home/curator` | The curator's own disk: its store, clones, test environments and Docker images |
| `/var/lib/curator-disk.img` | The 26 GB file that disk lives in |
| `/var/lib/codecourt-figures/containers.prom` | The containers' figures and the curator's memory and disk, which `node-exporter` reads |
| `/etc/curator/github-token` | The token a scan reads public GitHub data with |
| `/var/lib/codecourt-figures/curator/` | The curator's own figures, the one folder there its user can write to |

The source of `codecourt-deploy` is `deploy/codecourt-deploy` in this repository, and `codecourt-server-report` is in `deploy/host/`. A deploy updates neither, so install a changed one by hand. `deploy/compose.production.yaml` publishes the gateway on `127.0.0.1:3001` and adds the egress proxy and the internal networks on top of `compose.yaml`.

## Release order

Each deploy starts the database, runs the `migrate` service to upgrade the schema, and only then starts the app, which seeds the corpus. A release without the sign-in variables serves guests only. A release with an incomplete set fails its health check, and the deploy then starts the previous release again. That restart works only when the failed release ran no migration, because every release refuses a database at any revision but its own. Set the sign-in variables in `/opt/codecourt/.env` before merging a release that should offer sign-in.

## Google sign-in setup

1. Create an OAuth client of type Web application in Google Cloud.
2. Add `https://codecourt.org/api/auth/callback` as an authorized redirect URI, and `https://codecourt.org` under Authorized JavaScript origins so Google shows One Tap there. Add `http://localhost:8000/api/auth/callback` and `http://localhost:8000` as well for a development client.
3. Set the consent screen to request only the `openid`, `email` and `profile` scopes.
4. Put the client id and secret, `CODECOURT_PUBLIC_ORIGIN` and a new `CODECOURT_SESSION_SECRET` in `/opt/codecourt/.env`. Generate the secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
5. Deploy, then sign in once with a real account to confirm the round trip. The automated suites use the controlled provider and never reach Google.

## GitHub sign-in setup

GitHub sign-in needs Google sign-in configured first, because both flows share `CODECOURT_SESSION_SECRET`.

1. Register an OAuth app under GitHub's Developer settings, with `https://codecourt.org` as the homepage and `https://codecourt.org/api/auth/github/callback` as the callback URL. Leave Device Flow off.
2. Generate a client secret and put it with the client id in `/opt/codecourt/.env` as `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`. The secret goes nowhere else.
3. Deploy, then sign in once with a real GitHub account to confirm the round trip. The automated suites use the controlled GitHub on port 9500 and never reach GitHub.

An OAuth app has one callback URL, so a development stack that wants real GitHub needs its own app.

[Configuration](../CONTRIBUTING.md#configuration) lists every variable and the combinations that stop the app from starting.

## Monitoring setup

Sentry receives crashes and unexpected errors from the API and the page. Umami counts visits, and Sentry only failures.

1. In the `codecourt` organisation on sentry.io, in the EU region, create two projects: `codecourt-api` for Python with FastAPI, and `codecourt-web` for React.
2. Put each project's DSN in `/opt/codecourt/.env` as `CODECOURT_API_DSN` and `CODECOURT_WEB_DSN`.
3. Create an organisation auth token that can write releases and add it as the `SENTRY_AUTH_TOKEN` repository secret. CI uploads the page's source maps with it on every deploy, and a failed upload never blocks the deploy.
4. The egress proxy allows only the organisation's ingest host, `o4512227526115328.ingest.de.sentry.io`, in `deploy/compose.production.yaml`. A new organisation needs that line changed in the same release as its DSNs.
5. Deploy, then raise one test event from each side. If none arrives, the ingest host in the allowlist doesn't match the DSNs.

Events carry the release, the route, the error and its stack trace, and the browser from the User-Agent. Cookies, other headers, request bodies, query strings, local variables, IP addresses and identities are removed before an event leaves. The page's DSN reaches the browser in a `<meta>` tag, and the browser posts its reports to `/api/monitoring`. That route forwards only envelopes for `codecourt-web`, at most 200 KB each and 30 a minute per browser. The same failure is reported at most once an hour by the API and once per page load by the browser, so a crash loop can't spend the free plan's 5,000 monthly errors. Tracing is off.

Built source maps never ship. The image build injects debug IDs into the page's scripts, keeps a copy of the maps in the `sourcemaps` build stage for CI, and deletes them from the image.

## Analytics setup

Umami runs only with the `analytics` Compose profile, so a release deploys whether or not these steps are done. Do them in this order, because Umami starts with a known default login.

1. Add these lines to `/opt/codecourt/.env`, generating each secret with `openssl rand -hex 32`:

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
5. Add a website named CodeCourt with the domain `codecourt.org`, and copy its website ID.
6. Add `CODECOURT_UMAMI_WEBSITE_ID=<website id>` to `/opt/codecourt/.env` and deploy again. Every page now loads the tracker from `/insights/s.js`.

The gateway forwards only `/insights/s.js` and `/insights/e` to Umami and answers 404 for every other `/insights/` path. The dashboard is published only on `127.0.0.1:3002`, and the tunnel route points at port 3001 alone, so the dashboard is never reachable from the internet. Umami reads the visitor's address from Cloudflare's `CF-Connecting-IP` header and has no route to the internet itself. Its data lives in the `umami` database in the same Postgres volume as CodeCourt's.

The page sends these events, and `ALLOWED` in `frontend/src/analytics.ts` is the full list of their properties.

| Event | Sent when |
| --- | --- |
| `sign-in` | A sign-in completes, with the method |
| `practice-start` | A visitor makes a first choice on a case. It has no properties, and a changed or restored choice sends nothing |
| `answer` | A call is saved |
| `journey-finished` | A journey's last case is completed, with the journey's key |
| `share` | Someone uses a share option, with what they shared and where |
| `visit-from-share` | A visit arrives through one of the product's own share links |
| `onboarding` | Someone continues or skips a step of the wizard |

A page view keeps campaign parameters only when they form a complete share link, the approved LinkedIn launch link, or a known assistant's `utm_source` alone. Other parameters, fragments and the path of an outside referrer are removed in the browser.

Umami drops visits from browsers that identify as automated, such as headless Chrome. Checks with a scripted browser need an ordinary user agent before they appear in the dashboard.

## Dashboards setup

Grafana shows how learners move through CodeCourt and what the catalogue covers. A deploy migrates the database and rebuilds the `reporting` schema. With the `dashboards` Compose profile, the `dashboards-setup` step then gives Grafana's role its password and grants and copies the release's dashboards into a volume, and Grafana starts from those files.

1. On the server, run `free -m`. Grafana may use 512 MB, so go on only with more than 2.5 GB available.
2. Pull the image named under `grafana` in `/opt/codecourt/current/compose.yaml`, so the deploy doesn't wait for the download.
3. Add `http://localhost:3003/login/google` to the authorized redirect URIs of the Google client CodeCourt uses.
4. Set these lines in `/opt/codecourt/.env`, generating the password with `openssl rand -hex 32`. The email is the one Google account that may open Grafana:

   ```sh
   COMPOSE_PROFILES=analytics,dashboards
   GRAFANA_DB_PASSWORD=<generated>
   GRAFANA_OWNER_EMAIL=<yours>
   ```

5. Leave out your own accounts and past visits, with `docker exec -it codecourt-database-1 psql -U codecourt -d codecourt`:

   ```sql
   INSERT INTO reporting.excluded_accounts SELECT id FROM accounts WHERE email IN ('<yours>') ON CONFLICT DO NOTHING;
   INSERT INTO reporting.excluded_devices VALUES ('Linux', '2560x1440') ON CONFLICT DO NOTHING;
   ```

   A device is an operating system and a screen size, as Umami records them. A real visitor with the same pair is left out too, so list only uncommon ones.

   Visits from automated browsers are left out without a row here. `app/traffic.sql` drops every 800x600 screen and every iPhone or iPad that reports 1,100 pixels or more in width. Umami's own dashboard still counts them.

6. Deploy any release.
7. From your machine, run `ssh -L 3003:127.0.0.1:3003 <server>` and open `http://localhost:3003`. Google asks for your account. The address must be exactly this one, because Google refuses `127.0.0.1` or another port.
8. Run `free -m` again an hour later. With less than 2 GB available, take `dashboards` out of `COMPOSE_PROFILES` and run `docker rm --force codecourt-grafana-1`.

To keep Umami from counting your later visits, open CodeCourt in each browser you use and run `localStorage.setItem('umami.disabled', '1')` in its console.

With the `analytics` profile, Grafana also shows Umami's visits. Umami keeps them in its own database on the same PostgreSQL server. `dashboards-setup` waits for Umami, then lets CodeCourt's database read the few columns the dashboards need through foreign tables. Without the profile those panels are empty. Umami's own dashboard stays on port 3002 for its login and website settings.

Google sign-in is the only way into Grafana. It refuses every account except `GRAFANA_OWNER_EMAIL`, and it has no password login. To hand access to another account, change that line and deploy.

The role can select from the views and the catalogue and from nothing else. No view returns an email, a name, a photo, a login or a note. Activity before 6 November 2026 is left out, because it was almost all the owner's own. The owner's guest activity can't be told apart, so guests are always counted on their own. Umami and CodeCourt share no identifier, so no dashboard follows one person from a visit to a call.

To change a dashboard, edit its file in `deploy/grafana/dashboards/` and deploy. Grafana can't save a provisioned dashboard, and it keeps nothing of its own. Each deploy starts it afresh, so you sign in again.

## System dashboards setup

Every minute a timer on the server writes each container's figures to a file and tells Sentry whether the server is within its limits. Prometheus reads that file, the host, the gateway and PostgreSQL every 30 seconds, and Grafana draws them. Grafana shows figures and sends no alert. Sentry sends every alert.

The three containers run with the `metrics` Compose profile, which needs `dashboards` too. They join only internal networks and publish no port.

1. On the server, run `free -m`. The three may use 384 MB together, so go on only with more than 2.5 GB available.
2. Copy the three files in `deploy/host/` to the server and install them. The timer starts writing figures at once, and reports to Sentry only after step 3:

   ```sh
   install -m 755 server_report.py /usr/local/bin/codecourt-server-report
   install -m 644 codecourt-server-report.service codecourt-server-report.timer /etc/systemd/system/
   systemctl daemon-reload && systemctl enable --now codecourt-server-report.timer
   ```

3. Give the report the address the app already uses. The first report creates the `codecourt-server` monitor in Sentry. Every Sentry plan includes one cron monitor, and this is the one:

   ```sh
   (umask 077 && grep '^CODECOURT_API_DSN=' /opt/codecourt/.env > /etc/codecourt-server-report.env)
   ```

4. In Sentry, create an alert connected to the `codecourt-server` monitor that emails you on a new, regressed or reappeared issue. Without it the monitor opens an issue and nobody is told.
5. Pull the images named under `prometheus`, `node-exporter` and `postgres-exporter` in `/opt/codecourt/current/compose.yaml`, so the deploy doesn't wait for the download.
6. Set these lines in `/opt/codecourt/.env`, generating the password with `openssl rand -hex 32`:

   ```sh
   COMPOSE_PROFILES=analytics,dashboards,metrics
   METRICS_DB_PASSWORD=<generated>
   ```

7. Deploy any release. The Server, Containers, Requests and Database dashboards appear under System.
8. Run `free -m` again an hour later. With less than 2 GB available, take `metrics` out of `COMPOSE_PROFILES`, delete `METRICS_DB_PASSWORD`, run `docker rm --force codecourt-prometheus-1 codecourt-node-exporter-1 codecourt-postgres-exporter-1`, and deploy.

The monitor opens an issue after five bad or missing reports in a row, and the alert emails it. A report is bad when the disk is over 85% full, less than 500 MB of memory is available, or any container is unhealthy or restarting. The alert doesn't say which, so read `journalctl -u codecourt-server-report` or the Containers dashboard. When the server is down the reports stop, and Sentry alerts from outside.

No container holds Docker's socket, because it would give that container root on the server. The report runs as root outside any container, without capabilities, and may write only to its own folder. Its file holds container, project and image names and numbers.

The Requests dashboard counts what arrives at the gateway's port 8080, which includes static files and Umami's tracker. The gateway's own health check uses port 8083 and is not counted. Route names need Sentry's tracing, which is off.

Prometheus keeps 30 days, or less once it holds 2 GB. Its figures survive a deploy in the `prometheus-data` volume.

## Curator setup

The curator reads other projects' repositories and runs their tests, so it gets its own user, its own disk and its own Docker on the server. Root runs `install` once, then `check`, and a scan starts only after `check` passes.

1. Run `df -h /` and `free -m`. Go on with 30 GB of disk free and 3 GB of memory available.
2. Copy `deploy/curator/` to the server and run both scripts as root. Each can run again safely:

   ```sh
   ./install
   ./check
   ```

`install` adds `uidmap`, `slirp4netns` and `rootlesskit`, upgrades nothing and restarts no service. It creates the `curator` user, which has no password, no SSH key and no place in the `docker` group. That user's Docker runs without root and cannot see production's containers.

| Limit | Value | When it is reached |
| --- | --- | --- |
| Memory | 2.5 GB, no swap | The kernel stops the curator's processes and nothing else |
| Processor | One core, and the lowest share when the server is busy | The curator slows down |
| Disk | 26 GB for clones, test environments, images and archives | The curator's writes fail, and the rest of the server keeps its space |

The curator writes its figures with `CURATOR_FIGURES=/var/lib/codecourt-figures/curator`, and the **Curator** dashboard under System draws them. `check` confirms that its user can change no other figures. The server report adds the curator's memory and disk to the containers' figures, so install the report again when it changes.

A scan starts in this order: the owner stores a token, root installs the curator's code, then root starts the repository's service.

1. The owner makes a fine-grained GitHub token that can read public repositories and nothing else. Root stores it in `/etc/curator/github-token`, readable by root alone. Systemd hands it to a scan while the scan runs, and no test container sees it:

   ```sh
   read -rsp "Token: " token && (umask 077 && printf %s "$token" > /etc/curator/github-token); unset token
   ```

2. Pack the code of a merged commit, copy it to the server and install it. `update` also installs `uv`, and refuses while a scan runs:

   ```sh
   git archive --format=tar.gz --output=curator.tgz HEAD curator inference
   ./update curator.tgz
   ```

3. Start the scan by its profile's name, and follow it in the journal or on the dashboard:

   ```sh
   systemctl start --no-block curator-scan@grpc-grpc-go
   journalctl --follow --unit curator-scan@grpc-grpc-go
   ```

A scan starts with the server's disk at 78% or less and 3 GB of memory available. When it has to stop, for instance because GitHub asks it to wait or the room is missing, systemd starts it again after 15 minutes and it goes on from its store. A bug in the curator stops it for good. After a reboot, start it again by hand. A finished scan starts `curator-archive@` for the same repository, which keeps the clone. Delete the clone by running `curator archive <profile> --delete-clone` once the result has been looked at.

The Go test image is built on the server by the `curator` user, because the image's identity changes with every build and `policy.yaml` names the one on the server.

If the whole server runs short of memory, the kernel picks the curator first. A full curator disk puts the server at about 81%, under the 85% that alerts.

`check` proves each of these on the server. It starts a container that asks for 3 GB and confirms that it is stopped and that no production container restarted.

To remove everything, stop the user's session with `loginctl disable-linger curator` and `systemctl stop user@$(id -u curator)`, disable `home-curator.mount`, then delete the user, the disk file, `/etc/systemd/system/home-curator.mount`, `/etc/systemd/user/curator-docker.service` and the two `curator.conf` files under `/etc/systemd/system/`.

## Index notifications

After the public health check, `python -m deploy.index_notify` reads every public page on the live site, compares its fingerprint with this release and with the manifest the last release kept, and sends IndexNow only the changed pages. The manifest is the `index-manifest` artifact of the workflow. A page the live site serves differently from this release is withheld and named in an error, and the next release tries it again. The other pages are still sent. A failed notification leaves the site up and marks the step with an error.

Cloudflare rewrites text shaped like an email address, even inside code. `app/page_document.py` wraps every public page in the `email_off` comments that turn this off.

1. Deploy once and confirm `https://codecourt.org/b952d416b26051b991b474645d74d0f7.txt` returns the key.
2. Set the repository variable `INDEXNOW_ENABLED` to `true`. Leave Cloudflare Crawler Hints off, so one sender remains.
3. Deploy again. The first run records a baseline and sends nothing, and the release after it sends its changes.

GitHub deletes the artifact after 90 days. A gap longer than that between releases starts a new baseline, and the pages changed by that release are not sent. Request their recrawl by hand in Search Console and Bing Webmaster Tools.

## Moving from LiCode

The operator prepares the new host and the providers, stops the old stack, copies its state, deploys CodeCourt, checks it on the server, and only then sends the old host's visitors over. The site is down from step 3 to step 6. Tell visitors beforehand that they must sign in again, and that guest activity, prepared answers and display settings stay in the browser under the old address.

1. **Prepare the edge and the providers.** Add `codecourt.org` to Cloudflare and copy the old zone's protection and crawler settings. Leave its tunnel route for step 6. Add the new origin and callback to the Google client beside the old ones. A GitHub OAuth app holds one callback, so change that in step 5. Run `python -m deploy.host_move export > edge.json`, load its `list` into a Cloudflare redirect list, and create its three rules disabled.
2. **Back up.** Dump both databases and the roles, and copy the environment file. Restore the dumps into a throwaway container and compare counts before going on.

   ```sh
   docker exec licode-database-1 pg_dumpall -U licode | gzip > licode-before-move.sql.gz
   ```

3. **Stop LiCode.** Pause the curator and the illustrator, disable the CI workflow, and stop the old project without `--volumes`. A plain `down` keeps the volume.

   ```sh
   cd /opt/licode/current
   RELEASE=$(basename "$(readlink /opt/licode/current)") docker compose -p licode --env-file /opt/licode/.env \
     --profile analytics -f compose.yaml -f compose.production.yaml down
   ```

4. **Copy the state.** Copy `deploy/move-state` to the server and run it. It refuses a volume in use and a target that exists, proves the copy by checksum, renames the database and its role, and compares every table's row count, Umami's included. The original volume is only read.

   ```sh
   ./move-state licode_licode-data codecourt_codecourt-data
   sudo install -d -o deploy -g deploy /opt/codecourt /opt/codecourt/releases
   sudo install -m 600 -o deploy -g deploy /opt/licode/.env /opt/codecourt/.env
   sudo sed -i -e 's/^LICODE_/CODECOURT_/' \
     -e 's#^CODECOURT_PUBLIC_ORIGIN=.*#CODECOURT_PUBLIC_ORIGIN=https://codecourt.org#' /opt/codecourt/.env
   sudo grep -nE '^POSTGRES_(DB|USER)=' /opt/codecourt/.env
   sudo install -m 755 codecourt-deploy /usr/local/bin/codecourt-deploy
   ```

   Set `POSTGRES_DB` and `POSTGRES_USER` to `codecourt` if the `grep` finds them. The passwords, the session secret and the Umami website ID stay as they are. Leave the old releases behind. A failed first deploy would otherwise restart one of them under the new project name on an empty volume. Change the forced command of the `deploy` key in `authorized_keys` to `/usr/local/bin/codecourt-deploy`.
5. **Deploy.** Rename the GitHub repository, enable the workflow, switch the GitHub OAuth app's homepage and callback, and merge. The workflow's public check fails until step 6 routes the new host, so read `codecourt-deploy: release <commit> is live` in the deploy step.
6. **Check, then open.** On the server, `curl http://127.0.0.1:3001/api/health` names the commit, and the counts of `accounts`, `case_attempts` and Umami's `website_event` match step 4. Route `codecourt.org` to `http://127.0.0.1:3001`. Sign in with an account that has saved calls, submit one call, and confirm it in a second session. Re-run the workflow's failed job.
7. **Move the visitors.** Point the old host's tunnel route at `http_status:404`, enable the three rules, and purge the old host's cache. Then run the check from your machine:

   ```sh
   python -m deploy.host_move check --host licode.agentfolio.cloud
   ```

   It requests every old address and prints each one that does not reach its new address in one step. Add `--host www.codecourt.org` once that name exists. Keep the redirects for at least a year, and never point `codecourt.org` back at the old host.
8. **Finish.** Remove the old origin and callback from the Google client. Rename the Umami website and its domain under its existing ID, and the Sentry organisation and projects. CI uploads source maps to `codecourt/codecourt-web`, and that step fails without blocking a deploy until the Sentry names match. Submit the change of address and the sitemap in Search Console and Bing.

To go back before step 6 opens the site, stop the `codecourt` project and start `licode` from `/opt/licode`, whose volume and files are unchanged. Restore the old GitHub callback at the same time. Once visitors have saved work on CodeCourt, the old volume lacks it, so repair forward. Keep `/opt/licode`, its volume and the dump until a restore of a CodeCourt backup has been tested.

The operator's own tools move by renaming their folders once, with no run in progress:

```sh
mv ~/.local/share/licode-curator ~/.local/share/codecourt-curator
mv ~/.cache/licode-illustrator ~/.cache/codecourt-illustrator
```

Then rename the checkout directory to `codecourt`, run `git worktree repair` and `git remote set-url origin git@github.com:amirimi/codecourt.git` in it, delete its `.venv` folders and create them again, and update IDE run configurations and any scheduled job that names the old path.

## Logs

Every service rotates its log at 10 MB and keeps five files, so no container holds more than 50 MB of logs. `compose.yaml` sets this once in `x-logging`, and a test fails if a service lacks it. The server's `/etc/docker/daemon.json` sets the same default for containers started outside Compose. Docker reads that file only when it starts, and a container keeps the log settings it was created with, so an older container needs recreating to pick it up.

Read a service's logs with `docker logs codecourt-app-1`, adding `--since 1h` to narrow them.

## Rollback and manual commands

A release that fails its health check is stopped and the deploy starts the live release again. The live release refuses to start when the failed release migrated the database. A release that migrates therefore deploys while someone watches, after a `pg_dump` of the production database, and a failure ships forward. To roll back a release that ran no migration, re-run an earlier successful workflow run from the Actions tab.

Rolling back past a migration means running its downgrade before starting the older release. `0012_case_attempts` renames `journey_attempts` to `case_attempts`, drops `journey_key` and moves resume paths from `/journeys/<journey>/<case>` to `/cases/<case>`. Its downgrade restores both from the journeys that release shipped. Downgrading `0008_account_identities` restores the issuer and subject columns from each Google identity and deletes accounts that only have GitHub. Guests first seen after `0002_accounts` lose their browser link while an older release is live, because that release issues a new UUID cookie in place of their opaque token. Renaming `sessions` to `owners` is a later contract step, once rolling back past this release is no longer needed.

A manual Compose command on the server must name the project and the env file, because any other project name starts an empty database:

```sh
cd /opt/codecourt/current
RELEASE=$(basename "$(readlink /opt/codecourt/current)") docker compose -p codecourt --env-file /opt/codecourt/.env \
  -f compose.yaml -f compose.production.yaml logs app
```
