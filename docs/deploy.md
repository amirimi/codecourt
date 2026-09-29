# Deployment

A push to `main` runs `.github/workflows/ci-cd.yml`. The job builds the image, runs both test suites against it under the hardened `compose.yaml`, and streams the image with the two Compose files over SSH to the host named by the `DEPLOY_HOST` secret. There `licode-deploy` loads the release, starts it as Compose project `licode`, and checks `/api/health` before marking it current. The job ends by requesting `https://licode.agentfolio.cloud/api/health` through Cloudflare. Pull requests run the build and tests only.

## Request path

A request reaches the app in four hops. Cloudflare terminates TLS and sends it through the `personal-projects` tunnel to the host's `cloudflared` service. That service forwards it to `127.0.0.1:3001`, where the `gateway` container proxies it to the app. The app joins only internal networks. It can reach Postgres and `gateway` and has no route to the internet.

Each project on the host publishes one port on 127.0.0.1 and gets one route on the tunnel.

| Loopback port | Project |
| --- | --- |
| 3000 | vocately |
| 3001 | licode |

Cloudflare's single rate limiting rule covers paths containing `/commands` or `/reproduce`, the two routes that start a check. It allows 10 requests per 10 s from one IP.

## Server layout

| Path on the server | Holds |
| --- | --- |
| `/opt/licode/.env` | `POSTGRES_PASSWORD`, written once at setup |
| `/opt/licode/releases/<commit>/` | The Compose files of the three newest releases |
| `/opt/licode/current` | A link to the live release |
| `/usr/local/bin/licode-deploy` | The only command the `deploy` key can run |

The source of `licode-deploy` is `deploy/licode-deploy` in this repository. `deploy/compose.production.yaml` adds the gateway and the internal networks on top of `compose.yaml`.

## Rollback and manual commands

A release that fails its health check is stopped and the live release starts again. To roll back, re-run an earlier successful workflow run from the Actions tab.

A manual Compose command on the server must name the project and the env file, because any other project name starts an empty database:

```sh
cd /opt/licode/current
RELEASE=$(basename "$(readlink /opt/licode/current)") docker compose -p licode --env-file /opt/licode/.env \
  -f compose.yaml -f compose.production.yaml logs app
```
