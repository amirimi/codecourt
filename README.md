# LiCode

LiCode is a code review practice tool for senior engineers. It shows you a real change from an open-source project's history, asks whether you would merge it, and then shows you what actually happened to it.

![LiCode Home for a first-time visitor, with one entry into Practice and one into Investigate](docs/assets/investigation/journey-01-home-new.png)

Engineers approve code they did not write, and more of that code now comes from AI assistants. LiCode rehearses the approval decision on changes whose fate is public record. Each one was later reverted, hotfixed, linked to a CVE, rejected before merge, or merged with no known problem. You commit to a call before the outcome appears, and every screen aims to leave you sharper at Monday's review.

## How it works

LiCode has two activities. **Practice** replays a decision whose outcome is already known. **Investigate** starts from a pending change with no outcome yet, and you run real checks against its code before you decide.

### Practice

You read a change, make a call, see the record, then take the lesson into your own repository.

1. **Read the change.** The case page shows the diff the way GitHub does, with the caller, test, issue thread and change history one tab away. Beside it sit a few machine review findings and one line naming something the tool did not flag.
2. **Make the call.** Choose Merge, Request changes or Need more context with keys 1, 2 and 3. You can then say why and set a confidence from Guessing to Certain.
3. **See the record.** Your call and the real outcome appear side by side at the same weight. If you wrote a reason, the reveal reads it back and says where it held and where it missed.
4. **Carry it home.** Each change teaches one *motif*, a reviewer habit that transfers to other code. The carry screen turns it into an `rg` search for your own repository and asks whether you found anything. LiCode records only your answer.

### Investigate

You predict what a change does, test that prediction against the running code, make a call, and keep a check anyone can rerun.

1. **Predict.** Record what you expect before any evidence exists, or skip explicitly.
2. **Run checks.** Each check executes the case's harness against the real code in a fresh, resource-limited Python process. The page tells you whether a run could settle the question.
3. **Edit and revise.** Change the reviewed function to try a variant, run again, and revise your prediction against the run that changed your mind.
4. **Call and keep.** A call covers the exact code it was made on, so an edit asks you to reaffirm it. A kept check reopens at `/checks/<id>` and exports as JSON or as a Python file that reproduces the observation.

Two authored Python cases exist today. One asks whether cancelling a request also cancels the worker it started under `asyncio.shield`. The other asks whether a profile cache keyed by user id can hand one tenant's profile to another.

![The investigation workbench after an edit was restored, with the earlier Merge call waiting for reaffirmation](docs/assets/investigation/journey-05-reaffirm-720.png)

### Finding your way around

| Header link | Holds |
| --- | --- |
| Home | Unfinished work first, then one entry into each activity and your last carry |
| Practice | The archive of historical changes, filterable by topic, motif, language, project and source fidelity |
| Investigate | The authored cases and the investigation workbench |
| History | Everything you have done in both activities, your patterns, and your kept checks |
| Team | Practice calls from a seeded cohort of nine engineers, showing where their judgment is thin |

Settings sits behind the gear icon and holds the dependency list parsed from your `go.mod` or `requirements.txt`. An anonymous browser cookie keeps your history, and LiCode has no accounts.

## What LiCode claims

- The eight practice changes are real commits from grpc-go, Django, Kubernetes, requests and client_golang. Each one links to its commit and its outcome.
- The API withholds the outcome, classification, motif and provenance until you lock your call.
- Agreement and disagreement with the record render identically. Patterns reports counts and hides every rate until it has five observations. LiCode keeps no score, rank, streak or badge.
- Neither activity is proven to improve judgment. Investigate tests whether predicting before evidence, choosing a discriminating check and revising with a stated scope improves it. Investigations record prediction, evidence, revision and call separately and in order, each bound to its code, so a study can measure the effect.

## Quick start

Requires Docker Engine 25 or newer with the Compose plugin.

```sh
git clone https://github.com/amk9978/licode-prototype.git
cd licode-prototype
docker compose up --build
```

Open <http://localhost:8000> once both containers report healthy. The first start seeds the practice corpus into PostgreSQL. The defaults need no `.env` file, and `.env.example` lists the overrides. If port 8000 is taken, start with `APP_PORT=8010 docker compose up --build` instead.

## Development

### Run the tests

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
- Set `LICODE_SHOTS` to a directory to save the investigation screenshots used in these docs.

CI runs the Python suite and `npm test` on every pull request, and the image build runs `npm run build`. The browser suite runs locally only.

### Work on the frontend

```sh
cd frontend
npm run dev
```

Vite serves the client with hot reload on port 5173 and proxies `/api` to the stack on port 8000.

### Edit the practice corpus

The practice changes, motifs and team cohort live in `app/fixtures/items.yaml`. The app container mounts that directory read-only, so reload an edit without rebuilding:

```sh
docker compose exec app python -m app.reseed
```

Reseeding deletes every local session, judgment, carry and investigation. For a fresh database volume, run `docker compose down -v` and start again. The [authoring guide](docs/authoring.md) has the fixture format and the rules startup enforces.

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

## Documentation

| Guide | Covers |
| --- | --- |
| [Product guide](docs/product.md) | Every practice screen, from Home through the reveal, carry, patterns, team and archive filters |
| [Pending-change investigation](docs/investigation.md) | The workbench, bound calls, staleness, execution limits and exported checks |
| [Design](docs/design.md) | UI principles, the two visual registers, page layouts and the shared diff renderer |
| [Architecture](docs/architecture.md) | Backend modules, what the API withholds before a call, and what the tests cover |
| [Authoring practice items](docs/authoring.md) | The `items.yaml` format and the rules startup enforces |
| [Deployment](docs/deploy.md) | CI/CD, the server layout, rollback and the request path through Cloudflare |

## Status

LiCode is a working prototype. Every push to `main` that passes its tests deploys to <https://licode.agentfolio.cloud>.

Built today:

- Both activities, with Home, History, Patterns, Team and Settings
- Eight practice changes across four motifs
- Two authored investigation cases with real execution, edits, drafts, staleness, bound calls, reproduction and export
- Links between practice motifs and the authored case that asks the same question

Planned and not built:

- A `licode inspect --base main` command that opens a diff from your own repository
- Running arbitrary repositories, repository indexing, remote providers and model suggestions
- Engineer-written claims and free-form tests
- Sharing kept checks beyond the browser that made them, and a bulk export of all activity
