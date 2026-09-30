# Architecture

Docker Compose builds the Vite bundle and the Python image and starts PostgreSQL. A one-shot `migrate` service brings the schema to this release's revision and exits, and the app then seeds the YAML corpus. FastAPI serves the bundle and the JSON API from one process, reading and writing PostgreSQL through SQLAlchemy.

The client is React and TypeScript on Primer React, and TanStack Query holds server state in the browser keyed by owner. PostgreSQL retains motifs, items, owners, accounts, credentials, judgments, carries, investigations and aggregate response data, and Alembic versions the schema. The [design guide](design.md) covers the client's layout and diff rendering, and the [accounts guide](accounts.md) covers owners and credentials.

## Backend modules

The backend splits by responsibility.

| Module | Holds |
| --- | --- |
| `app/main.py` | The FastAPI app, the identity and CSRF middleware, and the historical-practice routes |
| `app/config.py` | The only reader of the environment, with production's fail-closed checks |
| `app/db.py` | The SQLAlchemy models |
| `app/migrate.py`, `app/migrations/` | The migration runner, the frozen baseline, and the Alembic revisions |
| `app/seed.py` | Fixture loading, validation, and seeding of motifs, items, and the team cohort |
| `app/reseed.py` | Clearing local review data and reloading the fixture |
| `app/review.py` | The shared vocabulary of decisions, confidence levels, and carry outcomes |
| `app/payloads.py` | Response shapes, including the reveal's reasoning diagnosis |
| `app/stats.py` | Every aggregate, from item response counts to personal patterns |
| `app/filtering.py` | The archive's facet scope |
| `app/manifest.py` | `go.mod` and `requirements.txt` parsing |
| `app/patches.py` | Git patch assembly and validation |
| `app/identity.py` | Credentials, their expiry and revocation, and the owner dependency every private route uses |
| `app/auth.py` | `/api/me`, sign-in with the OpenID provider, sign-out, export and deletion |
| `app/accounts.py` | Accounts, the sign-in transaction, guest claims and merges, export and deletion |
| `app/activity.py` | The activity projection that Home, History, Investigate and Patterns share |
| `app/cases/` | The authored case model, one logic module per case, and the registry |
| `app/probe_runner.py` | Composing a check script and running it in a limited subprocess |
| `app/source_policy.py` | The allow-list type each case configures for edits of its reviewed function |
| `app/evidence.py` | Run identity, claim interpretation, and staleness |
| `app/investigation.py` | The investigation event log, its replay, and the rules every command must pass |
| `app/checks.py` | Executing admitted commands, freezing kept records, and reproducing them |
| `app/investigation_store.py` | Loading and appending investigation events |
| `app/investigation_payloads.py` | Workbench and kept-check response shapes |
| `app/investigation_routes.py` | The investigation and kept-check routes |

## Migrations

`python -m app.migrate` brings the database to the schema this release needs and exits. Compose runs it as the `migrate` service, and the app starts only after it succeeds. The app refuses to serve a database at any other revision.

An empty database is created from the baseline and upgraded. A database created by an earlier release has LiCode's tables but no Alembic version. It first receives the column alignments those releases ran at start and is then compared with the frozen baseline in `app/migrations/baseline.py`. It is stamped at `0001_baseline` only if nothing differs. Any difference stops the run with a report and stamps nothing. A PostgreSQL advisory lock serialises concurrent migrators.

## What the API withholds before a call

The pre-judgment item payload carries the diff, context and findings. Classification, outcome, motif, difficulty, explanation and provenance exist only in the reveal response, which requires a locked judgment. Each finding the payload sends carries a label and a detail, and the marker saying which finding names the real outcome stays on the server.

Fixture hunk bodies are wrapped as standard multi-file git patches and validated with `unidiff` before they reach the client.

## What the tests cover

`tests/` holds the Python suite, `frontend/src/**/*.test.ts(x)` the Vitest suites, and `frontend/e2e/` the Playwright journeys. [Run the tests](../CONTRIBUTING.md#run-the-tests) lists the commands.

- **Accounts.** A guest claim into a new and an existing account, declining and returning to the guest, a second device, sign-out and sign-out everywhere, idle and absolute expiry, cancelled callbacks, ID tokens with the wrong audience, issuer, nonce, signature or expiry, replayed and planted callbacks, competing and repeated claims, legacy and cohort cookies, export and deletion. These tests use the controlled OpenID provider.
- **Ownership.** One owner cannot read, change, export or reproduce another's investigations, commands, kept checks, records, scripts and reflections, and sees none of them in Home, History, Patterns, Settings, Investigate, Archive or the export.
- **Migrations.** Upgrading an empty database, a populated database from the previous release, a drifted one and a mismatched one, two migrators at once, and a downgrade followed by another upgrade.
- **Investigation.** Real execution of both cases, harness failures of every kind, each case's edit allow-list, claim interpretation, staleness, call binding and reaffirmation, legacy call inference, the event rules, kept records, and standalone reproduction of exports.
- **HTTP.** The reproduced approval sequence, both cases through shared routes, Home, History, Patterns and Settings for an investigation-only session, Start over, and legacy data.
- **Practice and data.** Patch parsing, every fixture entry, combined facet behaviour and counts, prompt timing and dismissal, the manifest lifecycle, stack-scoped runs, route locking, concurrent aggregates, the carry lifecycle, the reasoning diagnosis, and the Home specimen, which is a valid opening of every fixture change and never carries its outcome or motif.
- **Frontend.** Multi-file, hunk and gutter rendering, word and citation behaviour, exact diff colours, a complete Home to case to reveal to carry run across all eight items, blind judgment, carry persistence across a reload, inline manifest results, URL-preserving archive filters, and the two registers holding their own backgrounds without overflowing on mobile. With controlled response order, they also cover response admission across address normalization, navigation and returns, and draft revisions across a pending save.
- **Browser journeys.** A first visit to Home states the proposition and shows the next real change within the first screen at 1280x720 and 375px, one call turns Home toward unfinished work, and Team is announced as releasing soon. A new user goes from practice into a related investigation and back to History. Other journeys resume unfinished work from Home after a reload with a draft, bind and reaffirm a call at 1280x720, cover an investigation-only user, keep earlier work reachable after Start over, export and reproduce, and run with the keyboard and at 375px. Route interception holds responses to prove that typing during a save survives it and that a late page load never takes a recorded skip off the page. Two more journeys keep a refused draft for deliberate resubmission and show a run that lands after its investigation is reopened.
- **Account journeys.** Practice, a kept check and a draft survive sign-up and resume on another device. Other journeys merge a guest and its drafts into an existing account, survive a cancelled sign-in, settle drafts at sign-out, drop every in-flight response when another tab switches account, sign out everywhere, export and delete.
