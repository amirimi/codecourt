# Architecture

Docker Compose builds the Vite bundle and the Python image and starts PostgreSQL. A one-shot `migrate` service brings the schema to this release's revision and exits, and the app then loads the cases and journeys from YAML. FastAPI serves the bundle, the pinned Pyodide runtime and the JSON API from one process, reading and writing PostgreSQL through SQLAlchemy. Checks run in the engineer's browser, and the server executes nothing. Every request passes through a Caddy gateway that limits request bodies and framing.

The client is React and TypeScript on Primer React, and TanStack Query holds server state in the browser keyed by owner. PostgreSQL retains owners, accounts, credentials, investigations, case calls and their reports, and Alembic versions the schema. The [design guide](design.md) covers the client's layout and diff rendering, and the [accounts guide](accounts.md) covers owners and credentials.

## Backend modules

The backend splits by responsibility.

| Module | Holds |
| --- | --- |
| `app/main.py` | The FastAPI app, the identity and CSRF middleware, and the Home, Journeys, About, site page, Patterns and Settings routes |
| `app/config.py` | The only reader of the environment, with production's fail-closed checks |
| `app/db.py` | The SQLAlchemy models |
| `app/migrate.py`, `app/migrations/` | The migration runner, the frozen baseline, and the Alembic revisions |
| `app/review.py` | The shared vocabulary of investigation decisions and confidence levels |
| `app/suggestions.py` | How well a challenge matches a person's chosen and GitHub-found tags |
| `app/patches.py` | Git patch assembly and validation |
| `app/identity.py` | Credentials, their expiry and revocation, and the owner dependency every private route uses |
| `app/auth.py` | `/api/me`, sign-in with the OpenID provider, sign-out, export and deletion |
| `app/accounts.py` | Accounts, the sign-in transaction, guest claims and merges, export and deletion |
| `app/interactions.py`, `app/interaction_routes.py` | Interaction records, their accepted kinds and the per-owner cap |
| `app/capacity.py` | The caps on steps per investigation, steps per person and investigations per person |
| `app/activity.py` | The investigation projection that Home, History and Patterns share |
| `app/challenges.py` | Which investigation each challenge opens after its call, checked when the app starts |
| `app/cases/` | The authored case model, one logic module per case, and the registry |
| `app/addresses.py` | What each address outside the API answers: an indexable page, a private page, a permanent move or a 404 |
| `app/search_copy.py`, `app/search_copy.yaml` | The title and description of every indexable page, and the rules they must pass |
| `app/search_pages.py`, `app/templates/` | The text of every indexable page, with a case's outcome in its gated section |
| `app/site_pages.py`, `app/site_pages.yaml` | The text of Contact, Privacy and Terms, which the server templates and the screens share |
| `app/structured_data.py` | The JSON-LD of every indexable page, which declares the gate |
| `app/crawl_files.py` | `robots.txt`, `sitemap.xml` and `llms.txt` |
| `app/page_document.py` | The HTML document for an address, from the built page shell, its head tags and its text |
| `app/analytics.py` | The Umami tracker tag, written into every page when analytics is configured |
| `app/practice.py` | Cases and journeys: the loader and its validation, the order Journeys lists them in, and the diffs built from each case's two versions |
| `app/case_sources.py` | The check that every quote Unwind shows appears in the source text the author saved |
| `app/illustration.py` | The allowlist a curator's SVG must pass, and its copy without after-call parts for before the call |
| `app/check_fixtures.py` | Loads every case and journey as startup does, with no database, for the illustrator, the curator and anyone editing fixtures |
| `app/case_progress.py` | One call per case, idempotent submission, acknowledgement, completion and streak days |
| `app/case_payloads.py`, `app/case_routes.py` | Case and journey response shapes, which withhold echoes and Unwind until a call is kept, and their routes |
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

## What a page withholds before a call

A case's diff is built from its before and after files as one hunk per file that spans both versions whole, wrapped as a standard multi-file git patch and validated with `unidiff` before it reaches the client. The client folds the unchanged stretches, so the patch carries every enclosing signature.

A case's payload carries the diff, context, its two to four directions and, when drawn, the illustration without its after-call parts and with only its before-call scenes. Each direction's echo, the case's Unwind with its quotes and after-call scenes, the whole drawing, the lesson and the provenance exist in the API only in an attempt's response, which requires a kept call.

Every case's HTML also carries its outcome, events, quotes, lesson and provenance in `<section class="gated">` beside `#root`. The stylesheet hides it, so a person reads it on the page only through Unwind. Every client is served the same bytes, and the case's JSON-LD marks `.gated` with `isAccessibleForFree: false`, which is how Google tells a content gate from hidden text. Echoes and after-call drawings stay out of it. A change to what a call shows must keep the two in step, and `tests/test_search_pages.py` compares them.

## What the tests cover

`tests/` holds the Python suite, `frontend/src/**/*.test.ts(x)` the Vitest suites, and `frontend/e2e/` the Playwright journeys. [Run the tests](../CONTRIBUTING.md#run-the-tests) lists the commands.

- **Accounts.** A guest claim into a new and an existing account, declining and returning to the guest, a second device, sign-out and sign-out everywhere, idle and absolute expiry, cancelled callbacks, ID tokens with the wrong audience, issuer, nonce, signature or expiry, replayed and planted callbacks, competing and repeated claims, legacy and unknown cookies, a claim refused at the storage caps, export and deletion. One Tap credentials with each of those flaws, a wrong or reused nonce, and a browser already signed in are refused. Guests are refused case calls and investigation calls with `sign_in_required`. Interaction records are checked for accepted kinds, the cap, the move at a claim, export and deletion. These tests use the controlled OpenID provider.
- **Ownership.** One owner cannot read, change, export or reproduce another's investigations, commands, kept checks, records and scripts, and sees none of them in Home, History, Patterns, Settings, Journeys, a journey, a case or the export.
- **Migrations.** Upgrading an empty database, a populated database from the previous release, a drifted one and a mismatched one, two migrators at once, a downgrade followed by another upgrade, and the removal of practice items with their judgments, carries, reports and seeded cohort.
- **Investigation.** Native CPython execution of both harnesses and their exports, what the browser reports and every way it is refused (another script, another runtime, oversized output, a malformed observation, a reproduction that contradicts its exit status), how a report reads as an outcome, legacy server runs and calls against the browser runtime, the fidelity fixture against native CPython, harness failures of every kind, each case's edit allow-list, claim interpretation, staleness, call binding and reaffirmation, legacy call inference, the event rules, kept records, and standalone reproduction of exports.
- **HTTP.** The reproduced approval sequence, both cases through shared routes, Home, History, Patterns and Settings for an investigation-only session, Start over, and legacy data.
- **Cases and data.** Patch parsing, every case file, and the Home specimen, which is a valid opening of every case and never carries an echo, Unwind or lesson.
- **Journeys.** The loader refuses a case without two to four directions, or without `carry` and `keep`, a retired field such as a hint or answers, an event out of date order or without a source, a quote its saved source does not hold, a citation of text the case does not show and an unknown provenance kind. It also refuses a case that no journey or two journeys list, and a journey whose cases mix repositories or languages. Guests read but cannot keep a call, the case payload withholds every echo, event and quote, a repeated submission and a repeated acknowledgement count once, a second call on a case is refused, an id reused for another case is refused, another account cannot acknowledge an attempt, local dates follow the learner's timezone, a missed day resets only the streak, and export and deletion include calls with their notes. Every query in `docs/journey-stats.sql` runs and returns the figures a known set of learners produced.
- **Gateway and caps.** Through Caddy, oversized bodies with and without a length are refused and app pages refuse framing while the runner frame keeps its own policy. Commands, run preparations and Start over stop at each storage cap and record nothing. A deeply nested report reads as output without an observation on Python 3.12.
- **Runtime.** The message protocol at each hop, the frame's one interpreter per run, Stop, the wall clock, late messages from a replaced Worker, the page's download progress, digest checks, backstop and retry, output capture, and the run flow in `useInvestigation` across Stop, stale views and an owner change.
- **Frontend.** Multi-file, hunk and gutter rendering, word and citation behaviour, exact diff colours, number keys that only choose, a prepared call surviving sign-in, and every page sharing one ground in each theme without overflowing on mobile. With controlled response order, they also cover response admission across address normalization, navigation and returns, and draft revisions across a pending save.
- **Browser journeys.** A first visit to Home states the proposition and shows the next real change within the first screen at 1280x720 and 375px, one call turns Home toward unfinished work, and the header and account menu never repeat a destination. A new user investigates, keeps a check and finds it in History through the account menu. Other journeys resume unfinished work from Home after a reload with a draft, bind and reaffirm a call at 1280x720, cover an investigation-only user, keep earlier work reachable after Start over, export and reproduce, and run with the keyboard and at 375px. Route interception holds responses to prove that typing during a save survives it and that a late page load never takes a recorded skip off the page. Two more journeys keep a refused draft for deliberate resubmission and show a run that lands after its investigation is reopened. Runtime journeys show that Home loads no runtime, check the frame's sandbox and policy and that it makes no request, and cover Stop, the 10 s timeout, a failed load with Retry, a tampered runtime file, a browser without JavaScript Promise Integration, leaving during a run, and reproduction. The fidelity journey runs all 36 entries of `frontend/e2e/fidelity.json` through the product in Pyodide and requires each recorded outcome to equal native CPython's.
- **Journeys.** A guest starts the journey from Home, opens context, opens Make your call, chooses a direction and writes a note, signs in at Submit with both kept, submits, reads the comparison and Unwind, follows a citation into the code, is refused a second call, double-clicks Submit on the next case and records one call, reloads into the same order with nothing moving, leaves for Home and continues from there, and finishes with no score. Submitting plays one submission of at most 600 ms and moves focus to the comparison, and with reduced motion nothing plays. The journey page names only the cases reached, and at 375px nothing scrolls sideways.
- **Account journeys.** A guest signs in to submit from a dialog that shows the prepared answer and returns to Submit with no notice. That guest keeps the prepared answer, a kept check and a draft, then resumes on another device. A prepared investigation call survives sign-in. One Tap signs a guest in on the page and keeps the prepared answer, and a dismissal does not return in that session. Other journeys merge a guest and its drafts into an existing account, survive a cancelled sign-in, settle drafts at sign-out, drop every in-flight response when another tab switches account, stop a run still executing when another tab switches account so it is recorded for nobody, sign out everywhere, export and delete.
