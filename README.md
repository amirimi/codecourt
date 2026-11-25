<div align="center">

# [LiCode](https://licode.agentfolio.cloud)

**Practice code review on real open-source changes whose outcome is already public record**

Read a change, decide whether you would merge it, then see whether it was reverted, hotfixed, tied to a CVE, rejected before merge, or merged with no known problem.

</div>

## Demo

Open [licode.agentfolio.cloud](https://licode.agentfolio.cloud) and start the journey Home offers, or choose one from Journeys. You can read cases and prepare answers as a guest. Submitting an answer needs a Google or GitHub sign-in, which also keeps your work across devices.

![LiCode Home for a first-time visitor, with the proposition, the opening lines of a real change, and a way into each activity](docs/assets/investigation/journey-01-home-new.png)

## Quickstart

Run your own copy with Docker Engine 25 or newer and the Compose plugin:

```sh
git clone https://github.com/amirimi/licode-prototype.git
cd licode-prototype
docker compose up --build
```

Open <http://localhost:8000> once both containers report healthy. The first start migrates the schema and seeds the practice changes into PostgreSQL. A local copy serves guests only until you set the sign-in variables in [CONTRIBUTING.md](CONTRIBUTING.md#configuration). If port 8000 is taken, start with `APP_PORT=8010 docker compose up --build` and open port 8010 instead.

## What you can do

- **Follow a journey:** Each journey is one or more short cases on one theme. Cancel cleanly asks what keeps running once something is cancelled in a simplified asyncio service. Where credentials go reviews four real psf/requests changes and asks which server receives which credentials. Five more journeys each hold one real change from Django, Kubernetes, grpc-go or client_golang. A quiet line of marks shows "3/5 completed" and your day streak.
- **Make the call:** Read a change as GitHub shows it, with the code around it from the same commit one tab away. Press 1 to 4 to choose one of four ungraded directions, then add a note if you want.
- **See what happened:** Unwind takes the place of the code and walks through what followed the change, each event quoting its source and citing the lines it rests on. It ends on how your direction compares and the lesson worth keeping.
- **Run its checks:** Two cases written for LiCode offer checks once your call is kept. Predict what the change does, run checks against its real code in a fresh Python interpreter sandboxed in your browser, and edit the reviewed function to test a variant. Your call binds to the exact code you saw, so an edit asks you to reaffirm it.
- **Keep a check:** A kept check reopens at its own address and exports as JSON or as a Python file that reproduces the observation.
- **Read your patterns:** History lists your investigations and kept checks, and Patterns counts what they recorded.

The [product guide](docs/product.md) walks every practice screen, and the [investigation guide](docs/investigation.md) covers the workbench.

![The investigation workbench after an edit was restored, with the earlier Merge call waiting for reaffirmation](docs/assets/investigation/journey-05-reaffirm-720.png)

## What LiCode claims

- **Real changes:** Every adapted case is a public change, and each links to the files it changed and to every source its Unwind quotes.
- **Calls before outcomes:** A case page shows its outcome only after you sign in and keep your call. The page source carries it for search engines, so the gate is a habit you keep and no proof of an unaided call.
- **Counts over scores:** No call is graded. Patterns holds every measure LiCode keeps about you, and it reports counts only.
- **Judgment you keep:** Agents draft more and more of the code engineers approve, and the habit of judging it fades with disuse. LiCode is a new kind of practice built to keep that habit in use, with a blind call on a real change before its record is shown. Investigations record prediction, evidence, revision and call separately and in order, so the effect can be measured as people use it.

## Notes

- **Status:** LiCode is a working prototype. Every push to `main` that passes its tests deploys to the live site.
- **Cases with checks:** Two authored Python cases offer checks today. One asks whether cancelling a request also cancels a worker started under `asyncio.shield`. The other asks whether a cache keyed by user id can hand one tenant's profile to another.
- **Checks run in your browser:** Pyodide runs CPython 3.14 in a sandboxed Web Worker that cannot reach LiCode's cookies, storage or API, and the server executes nothing. It needs a browser with JavaScript Promise Integration, such as Chrome or Edge 137, Firefox 153 or Safari 27. LiCode records what your browser reports and labels it that way.
- **Your data:** A guest cookie or a Google or GitHub sign-in keeps your history, and signing in offers to move your guest work into the account. GitHub is asked for no access. LiCode reads your public profile and your 100 most recently pushed public repositories, keeps their languages and tags to suggest what to practise from the repositories you pushed in the last two years, and keeps no GitHub token. For those repositories it also reads the dependency files at the root, such as `pyproject.toml`, `go.mod` and `package.json`, and keeps the names of the direct dependencies. A library that is one of GitHub's featured topics counts at half the weight of a tag. Recent repositories count more than old ones, and a topic counts more the more public repositories carry it, which LiCode asks GitHub's repository search for one topic at a time. Once counted, topics carried by fewer than 1,000 public repositories are no longer suggested, but you can type any topic yourself. Topic names and aliases come from GitHub's [explore](https://github.com/github/explore) topics, licensed CC-BY-4.0. The topics you choose are kept with your account and appear in the export. A report on a case, with its note, is kept with the call it follows. Settings downloads every saved record as JSON and deletes your activity. Visits are counted by a self-hosted, cookieless Umami on LiCode's own server, and no event carries who you are or what you answered. Crashes and unexpected errors go to Sentry in the EU through LiCode's own server, with the error and the page but never your identity, IP address, answers, reasons or code.
- **Contributing:** Tests, the frontend dev server, the fixture corpus and deployment live in [CONTRIBUTING.md](CONTRIBUTING.md).
