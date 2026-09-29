# Architecture

Docker Compose builds the Vite bundle and the Python image, starts PostgreSQL, and seeds the YAML corpus at startup. FastAPI then serves the bundle and the JSON API from one process, reading and writing PostgreSQL through SQLAlchemy.

The client is React and TypeScript on Primer React. PostgreSQL retains motifs, items, anonymous browser sessions, judgments, carries, investigations and aggregate response data. The [design guide](design.md) covers the client's layout and diff rendering.

## Backend modules

The backend splits by responsibility.

| Module | Holds |
| --- | --- |
| `app/main.py` | The FastAPI app, the anonymous-session middleware, and the historical-practice routes |
| `app/db.py` | The SQLAlchemy models and the schema alignment run at startup |
| `app/seed.py` | Fixture loading, validation, and seeding of motifs, items, and the team cohort |
| `app/reseed.py` | Clearing local review data and reloading the fixture |
| `app/review.py` | The shared vocabulary of decisions, confidence levels, and carry outcomes |
| `app/payloads.py` | Response shapes, including the reveal's reasoning diagnosis |
| `app/stats.py` | Every aggregate, from item response counts to the team coverage split |
| `app/filtering.py` | The archive's facet scope |
| `app/manifest.py` | `go.mod` and `requirements.txt` parsing |
| `app/patches.py` | Git patch assembly and validation |
| `app/identity.py` | The anonymous-session dependency every router shares |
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

## What the API withholds before a call

The pre-judgment item payload carries the diff, context and findings. Classification, outcome, motif, difficulty, explanation and provenance exist only in the reveal response, which requires a locked judgment. Each finding the payload sends carries a label and a detail, and the marker saying which finding names the real outcome stays on the server.

Fixture hunk bodies are wrapped as standard multi-file git patches and validated with `unidiff` before they reach the client.

## What the tests cover

`tests/` holds the Python suite, `frontend/src/**/*.test.ts(x)` the Vitest suites, and `frontend/e2e/` the Playwright journeys. [Run the tests](../README.md#run-the-tests) lists the commands.

- **Investigation.** Real execution of both cases, harness failures of every kind, each case's edit allow-list, claim interpretation, staleness, call binding and reaffirmation, legacy call inference, the event rules, kept records, and standalone reproduction of exports.
- **HTTP.** The reproduced approval sequence, both cases through shared routes, Home, History, Patterns and Settings for an investigation-only session, Start over, and legacy data.
- **Practice and data.** Patch parsing, every fixture entry, combined facet behaviour and counts, prompt timing and dismissal, the manifest lifecycle, stack-scoped runs, route locking, concurrent aggregates, the carry lifecycle, the reasoning diagnosis, and the reconciliation of every team figure against the seeded rows.
- **Frontend.** Multi-file, hunk and gutter rendering, word and citation behaviour, exact diff colours, a complete Home to case to reveal to carry run across all eight items, blind judgment, carry persistence across a reload, inline manifest results, URL-preserving archive filters, and the two registers holding their own backgrounds without overflowing on mobile.
- **Browser journeys.** A new user goes from practice into a related investigation and back to History. Other journeys resume unfinished work from Home after a reload with a draft, bind and reaffirm a call at 1280x720, cover an investigation-only user, keep earlier work reachable after Start over, export and reproduce, and run with the keyboard and at 375px.
