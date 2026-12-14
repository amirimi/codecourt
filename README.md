<div align="center">

# [LiCode](https://licode.agentfolio.cloud)

**Practice code review on real open-source changes whose outcome is already public record**

Read a change, decide whether you would merge it, then see whether it was reverted, hotfixed, tied to a CVE, rejected before merge, or merged with no known problem.

</div>

## Demo

Open [licode.agentfolio.cloud](https://licode.agentfolio.cloud) and start the journey Home offers, or choose one from Journeys. You can read cases and prepare answers as a guest. Submitting an answer needs a Google or GitHub sign-in, which also keeps your work across devices.

![LiCode Home for a first-time visitor, with the proposition, the opening lines of a real change, and the featured journey](docs/assets/home-first-visit.png)

## Quickstart

Run your own copy with Docker Engine 25 or newer and the Compose plugin:

```sh
git clone https://github.com/amirimi/licode.git
cd licode
docker compose up --build
```

Open <http://localhost:8000> once the database, app and gateway containers report healthy. The first start migrates the PostgreSQL schema. The app then loads and validates the cases in `app/fixtures/` before it serves anything. A local copy serves guests only until you set the sign-in variables in [CONTRIBUTING.md](CONTRIBUTING.md#configuration). If port 8000 is taken, start with `APP_PORT=8010 docker compose up --build` and open port 8010 instead.

## What you can do

- **Follow a journey:** Each journey is one or more short cases on one theme. Cancel cleanly asks what keeps running once something is cancelled in a simplified asyncio service. Where credentials go reviews four real psf/requests changes and asks which server receives which credentials. Where credentials go II and III each hold one more psf/requests change, on the leading slashes of a request path. Six more journeys each hold one real change from Django, Kubernetes, grpc-go, client_golang or packaging. Keys that cross tenants holds one caching change written for LiCode. A quiet line of marks shows "3/5 completed" and your day streak.
- **Make the call:** Each case opens as a workspace with its code views listed on the left, the diff in the centre and the drawing, when there is one, on the right. Press 1 to 4 to choose one of four ungraded directions, and ? to list every other shortcut.
- **See what happened:** Once you keep your call, Unwind takes the right panel and sets your call beside what the project did. Each later step is one event that quotes its source and scrolls its cited lines into view, ending on the lesson worth keeping.
- **Look back:** History lists every call you kept, newest first.

The [product guide](docs/product.md) walks every practice screen.

## What LiCode claims

- **Real changes:** Every adapted case is a public change, and each links to the files it changed and to every source its Unwind quotes.
- **Calls before outcomes:** A case page shows its outcome only after you sign in and keep your call. The page source carries it for search engines, so the gate is a habit you keep and no proof of an unaided call.
- **Counts over scores:** No call is graded, and no page shows a score.
- **Judgment you keep:** Agents draft more and more of the code engineers approve, and the habit of judging it fades with disuse. LiCode is a new kind of practice built to keep that habit in use, with a blind call on a real change before its record is shown.

## Notes

- **Status:** LiCode is a working prototype. Every push to `main` that passes its tests deploys to the live site.
- **Your data:** A Google or GitHub sign-in keeps your history. Before you sign in, a guest cookie keeps the steps you took and where you stopped. Signing in moves your steps into your account. Where you stopped moves too, unless the account already has a place to resume. GitHub is asked for no access. LiCode reads your public profile and your 100 most recently pushed public repositories, keeps their languages and tags to suggest what to practise from the repositories you pushed in the last two years, and keeps no GitHub token. For those repositories it also reads the dependency files at the root, such as `pyproject.toml`, `go.mod` and `package.json`, and keeps the names of the direct dependencies. A library that is one of GitHub's featured topics counts at half the weight of a tag. Recent repositories count more than old ones, and a topic counts more the more public repositories carry it, which LiCode asks GitHub's repository search for one topic at a time. Once counted, topics carried by fewer than 1,000 public repositories are no longer suggested, but you can type any topic yourself. Topic names and aliases come from GitHub's [explore](https://github.com/github/explore) topics, licensed CC-BY-4.0. The topics you choose are kept with your account and appear in the export. A report on a case, with its note, is kept with the call it follows. Settings downloads every saved record as JSON and deletes your activity. Visits are counted by a self-hosted, cookieless Umami on LiCode's own server, and no event carries who you are or what you answered. Crashes and unexpected errors go to Sentry in the EU through LiCode's own server, with the error and the page but never your identity, IP address, answers, reasons or code.
- **Licence:** LiCode's code is under the [MIT License](LICENSE). Code the cases copy from open-source projects keeps its own licence, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Report a vulnerability as [SECURITY.md](SECURITY.md) describes.
- **Contributing:** Tests, the frontend dev server, the fixture corpus and deployment live in [CONTRIBUTING.md](CONTRIBUTING.md).
