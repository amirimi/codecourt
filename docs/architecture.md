# Architecture

Docker Compose builds the Vite bundle and the Python image and starts PostgreSQL. A one-shot `migrate` service brings the schema to this release's revision and exits, and the app then seeds the YAML corpus. FastAPI serves the bundle, the pinned Pyodide runtime and the JSON API from one process, reading and writing PostgreSQL through SQLAlchemy. Checks run in the engineer's browser, and the server executes nothing. Every request passes through a Caddy gateway that limits request bodies and framing.

The client is React and TypeScript on Primer React, and TanStack Query holds server state in the browser keyed by owner. PostgreSQL retains motifs, items, owners, accounts, credentials, judgments, carries, investigations, track attempts and aggregate response data, and Alembic versions the schema. The [design guide](design.md) covers the client's layout and diff rendering, and the [accounts guide](accounts.md) covers owners and credentials.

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
| `app/payloads.py` | Response shapes, including the outcome's reasoning diagnosis |
| `app/stats.py` | Every aggregate, from item response counts to personal patterns |
| `app/filtering.py` | The archive's facet scope |
| `app/manifest.py` | `go.mod` and `requirements.txt` parsing |
| `app/patches.py` | Git patch assembly and validation |
| `app/identity.py` | Credentials, their expiry and revocation, and the owner dependency every private route uses |
| `app/auth.py` | `/api/me`, sign-in with the OpenID provider, sign-out, export and deletion |
| `app/accounts.py` | Accounts, the sign-in transaction, guest claims and merges, export and deletion |
| `app/interactions.py`, `app/interaction_routes.py` | Interaction records, their accepted kinds and the per-owner cap |
| `app/capacity.py` | The caps on steps per investigation, steps per person and investigations per person |
| `app/activity.py` | The activity projection that Home, History, Investigate and Patterns share |
| `app/cases/` | The authored case model, one logic module per case, and the registry |
| `app/analytics.py` | The Umami tracker tag, written into every page when analytics is configured |
| `app/practice.py` | Cases and tracks: the loader and its validation, the order Practice lists them in, and the diffs built from each case's two versions |
| `app/case_progress.py` | Attempt numbering, idempotent submission, acknowledgement, completion, streak days and the first-attempt result |
| `app/case_payloads.py`, `app/case_routes.py` | Case and track response shapes, which withhold the answer key until an attempt exists, and their routes |
| `app/check_script.py` | Composing the one script a run executes and an export hands over |
| `app/runtime.py` | The pinned Pyodide runtime from its manifest, the interpreter a run reported, and the runner frame's page and policy |
| `app/execution.py` | Reading what the browser reports about a run, and refusing another script, another runtime or a malformed observation |
| `app/runtime_routes.py` | The runner frame and the runtime files, with the headers their isolation and caching rest on |
| `app/source_policy.py` | The allow-list type each case configures for edits of its reviewed function |
| `app/evidence.py` | Run identity, claim interpretation, and staleness |
| `app/investigation.py` | The investigation event log, its replay, and the rules every command must pass |
| `app/checks.py` | Turning admitted commands into events, freezing kept records, and recording reproductions |
| `app/investigation_store.py` | Loading and appending investigation events |
| `app/investigation_payloads.py` | Workbench and kept-check response shapes |
| `app/investigation_routes.py` | The investigation and kept-check routes |

## Migrations

`python -m app.migrate` brings the database to the schema this release needs and exits. Compose runs it as the `migrate` service, and the app starts only after it succeeds. The app refuses to serve a database at any other revision.

An empty database is created from the baseline and upgraded. A database created by an earlier release has LiCode's tables but no Alembic version. It first receives the column alignments those releases ran at start and is then compared with the frozen baseline in `app/migrations/baseline.py`. It is stamped at `0001_baseline` only if nothing differs. Any difference stops the run with a report and stamps nothing. A PostgreSQL advisory lock serialises concurrent migrators.

## What the API withholds before a call

The pre-judgment item payload carries the diff, context and findings. Classification, outcome, motif, difficulty, explanation and provenance exist only in the outcome response, which requires a submitted judgment. Each finding the payload sends carries a label and a detail, and the marker saying which finding names the real outcome stays on the server.

Fixture hunk bodies are wrapped as standard multi-file git patches and validated with `unidiff` before they reach the client.

A track case's payload carries the diff, context, question, answers and hint. Which answer is correct, every result line and explanation, and the provenance exist only in an attempt's response, which requires a submitted answer.

## What the tests cover

`tests/` holds the Python suite, `frontend/src/**/*.test.ts(x)` the Vitest suites, and `frontend/e2e/` the Playwright journeys. [Run the tests](../CONTRIBUTING.md#run-the-tests) lists the commands.

- **Accounts.** A guest claim into a new and an existing account, declining and returning to the guest, a second device, sign-out and sign-out everywhere, idle and absolute expiry, cancelled callbacks, ID tokens with the wrong audience, issuer, nonce, signature or expiry, replayed and planted callbacks, competing and repeated claims, legacy and cohort cookies, a claim refused at the storage caps, export and deletion. One Tap credentials with each of those flaws, a wrong or reused nonce, and a browser already signed in are refused. Guests are refused judgments and calls with `sign_in_required`. Interaction records are checked for accepted kinds, the cap, the move at a claim, export and deletion. These tests use the controlled OpenID provider.
- **Ownership.** One owner cannot read, change, export or reproduce another's investigations, commands, kept checks, records and scripts, and sees none of them in Home, History, Patterns, Settings, Investigate, Archive or the export.
- **Migrations.** Upgrading an empty database, a populated database from the previous release, a drifted one and a mismatched one, two migrators at once, and a downgrade followed by another upgrade.
- **Investigation.** Native CPython execution of both harnesses and their exports, what the browser reports and every way it is refused (another script, another runtime, oversized output, a malformed observation, a reproduction that contradicts its exit status), how a report reads as an outcome, legacy server runs and calls against the browser runtime, the fidelity fixture against native CPython, harness failures of every kind, each case's edit allow-list, claim interpretation, staleness, call binding and reaffirmation, legacy call inference, the event rules, kept records, and standalone reproduction of exports.
- **HTTP.** The reproduced approval sequence, both cases through shared routes, Home, History, Patterns and Settings for an investigation-only session, Start over, and legacy data.
- **Practice and data.** Patch parsing, every fixture entry, combined facet behaviour and counts, prompt timing and dismissal, the manifest lifecycle, stack-scoped runs, route locking, concurrent aggregates, the carry lifecycle, the reasoning diagnosis, and the Home specimen, which is a valid opening of every fixture change and never carries its outcome or motif.
- **Tracks.** The loader refuses two correct answers, an answer that opens with no review verdict, a citation of text the diff does not show and an unknown provenance kind. It also refuses a case that no track or two tracks list, and a track whose cases mix repositories or languages. Guests read but cannot submit, the case payload withholds the answer key, a repeated submission and a repeated acknowledgement count once, an id reused for another case is refused, retries keep attempt 1 and leave completion alone, another account cannot acknowledge an attempt, local dates follow the learner's timezone, a missed day resets only the streak, the attempt cap shows results without storing them, and export and deletion include attempts. Every query in `docs/track-stats.sql` runs and returns the figures a known set of learners produced.
- **Gateway and caps.** Through Caddy, oversized bodies with and without a length are refused and app pages refuse framing while the runner frame keeps its own policy. Commands, run preparations and Start over stop at each storage cap and record nothing. A deeply nested report reads as output without an observation on Python 3.12.
- **Runtime.** The message protocol at each hop, the frame's one interpreter per run, Stop, the wall clock, late messages from a replaced Worker, the page's download progress, digest checks, backstop and retry, output capture, and the run flow in `useInvestigation` across Stop, stale views and an owner change.
- **Frontend.** Multi-file, hunk and gutter rendering, word and citation behaviour, exact diff colours, a complete run across every item through the outcome, the carry and Next change, number keys that only choose, cited lines that return to the change and flash, blind judgment, carry persistence across a reload, inline manifest results, URL-preserving archive filters, and the two registers holding their own backgrounds without overflowing on mobile. With controlled response order, they also cover response admission across address normalization, navigation and returns, and draft revisions across a pending save.
- **Browser journeys.** A first visit to Home states the proposition and shows the next real change within the first screen at 1280x720 and 375px, one call turns Home toward unfinished work, and Team is announced as releasing soon. A new user goes from practice into a related investigation and back to History. Other journeys resume unfinished work from Home after a reload with a draft, bind and reaffirm a call at 1280x720, cover an investigation-only user, keep earlier work reachable after Start over, export and reproduce, and run with the keyboard and at 375px. Route interception holds responses to prove that typing during a save survives it and that a late page load never takes a recorded skip off the page. Two more journeys keep a refused draft for deliberate resubmission and show a run that lands after its investigation is reopened. Runtime journeys show that Home loads no runtime, check the frame's sandbox and policy and that it makes no request, and cover Stop, the 10 s timeout, a failed load with Retry, a tampered runtime file, a browser without JavaScript Promise Integration, leaving during a run, and reproduction. The fidelity journey runs all 36 entries of `frontend/e2e/fidelity.json` through the product in Pyodide and requires each recorded outcome to equal native CPython's.
- **Track journeys.** A guest starts the track from Home, opens context and the hint, signs in at Submit with the answer kept, answers wrong, retries, double-clicks Submit on the next case and records one attempt, reloads, leaves for Home and continues from there, and finishes with "4 out of 5 correct first time". The track page links every case, and at 375px with reduced motion nothing scrolls sideways and the result does not animate.
- **Account journeys.** A guest signs in to submit from a dialog that shows the prepared answer and returns to Submit with no notice. That guest keeps the prepared answer, a kept check and a draft, then resumes on another device. A prepared investigation call survives sign-in. One Tap signs a guest in on the page and keeps the prepared answer, and a dismissal does not return in that session. Other journeys merge a guest and its drafts into an existing account, survive a cancelled sign-in, settle drafts at sign-out, drop every in-flight response when another tab switches account, stop a run still executing when another tab switches account so it is recorded for nobody, sign out everywhere, export and delete.
