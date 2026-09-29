# LiCode

LiCode shows a practising senior engineer one real code change taken from public repository history, asks for a Merge, Request changes, or Need more context call, and only then reveals what actually happened. The audience is engineers accountable for code they approve, including code an AI wrote. It is not a course, tutorial, puzzle, or game.

A practice session runs case to reveal to carry to the next change. The case page holds the diff and its context, a small set of authored machine findings, and the call. The reveal puts your call and the record at equal weight, then reads your written reason back to you and says where it held and where it did not. The carry screen restates the motif as a search of your own repository and records one of three answers.

The test every screen has to pass is whether the person closes the tab more capable at Monday's work, inside this session. That is why calibration is a footnote rather than a headline, and why the carry screen exists at all. A named motif is the only thing here that transfers to Monday.

The claim is deliberately narrow. The changes are real, their provenance is inspectable, and the call happens before hindsight. LiCode does not claim to train or improve review skill. A guest cookie or a Google sign-in retains a personal history, and PostgreSQL shares aggregate response data across concurrent users.

LiCode has two activities. **Practice** rehearses a call against an outcome that already happened. **Investigate** starts from an authored pending change with no recorded outcome. The engineer predicts, runs bounded checks against real code, makes a call bound to the code it covers, and keeps a reproducible check. Home leads with unfinished work of either kind, and History lists both without merging what they establish. Two authored Python cases implement investigation today. [Activities and navigation](#activities-and-navigation) describes the whole site, and [Pending-change investigation](#pending-change-investigation) separates what is built from what is only proposed.

## Activities and navigation

An engineer arrives at Home, resumes unfinished work or starts either activity, and later finds everything in History. The header names five places, and each nested route marks exactly one of them.

| Section | Routes | What it holds |
| --- | --- | --- |
| Home | `/` | Unfinished work first, with its real state and a resume link, then one entry into each activity and the last carry |
| Practice | `/archive`, `/items/:slug`, `/reveal`, `/carry` | Historical changes with recorded outcomes |
| Investigate | `/investigate`, `/investigate/:case?investigation=<id>&run=<n>` | Authored cases, each with your latest investigation, and the workbench |
| History | `/history`, `/patterns`, `/checks/:id` | Activity from both paths, reflection, and kept checks |
| Team | `/team` | A seeded cohort's practice calls, with its scope stated on the page |

Settings sits behind the gear icon. `/checks` sends a bookmark to History, and any unknown address shows a 404 with the same four ways back.

`app/activity.py` projects practice judgments, carries, investigations and kept checks into one set of entries. Home, History, Investigate and Patterns read it, so every page describes the same work in the same words. It adds no table.

Home never redirects. A practice item left open is still remembered in the owner's `resume_path`, and Home shows it as a resume card instead of sending the browser there. An investigation opened without an id resolves to your latest one for that case and replaces the address with its id, so reloads, bookmarks, back and forward all land on the same investigation and run. Start over creates a new investigation, pushes its address, and lists the earlier one on the workbench, on Investigate and in History.

Practice and investigation results stay apart. Patterns reads practice against recorded outcomes and investigation as counts of predictions, skips, revisions, calls and kept checks. It reports whether a certain prediction matched the first settling run on the same code as a count. Neither section produces a score, and an authored case never counts as a problem found in someone's own code. Team covers practice calls from its seeded cohort only.

## Accounts and ownership

A browser first asks `/api/me` who it is and receives a guest credential if it has none. Private routes then resolve the owner from that credential alone. Signing in runs Google's authorization-code flow through Authlib, maps the issuer and subject to an account, and in one transaction attaches or merges the guest, revokes the guest credential and issues a new account credential. Another device that signs in to the same account sees the same owner. Signing out revokes that credential and returns the browser to a guest.

| Table | Holds |
| --- | --- |
| `sessions` | One row per owner, a guest browser or an account. It keeps its original name so earlier releases still run. |
| `accounts` | The internal user id, unique on issuer and subject. Email and name are profile only. |
| `auth_sessions` | The SHA-256 of each opaque credential, its owner, whether it is a guest or account credential, expiry and revocation |

The `licode_session` cookie is HttpOnly, SameSite=Lax, and Secure when the public origin is HTTPS. Guest credentials slide for 365 days. Account credentials end after 14 idle days or 30 days in total. Every unsafe API request must carry the `X-CSRF-Token` that `/api/me` returns and, when the browser sends an `Origin`, the configured public origin. Every private response names its owner in `X-LiCode-Owner`, a one-way reference, and the page drops any response served for another owner. A sign-out, expiry or account switch in one tab reaches the others through a `BroadcastChannel`, cancels private queries and remounts every screen.

A guest that holds saved work or drafts is asked, at sign-in, whether to keep it. The claim fills the account and never overwrites it.

| Record | When the account already has an owner |
| --- | --- |
| Investigations, their events and kept records | Move whole. Events are never rewritten. |
| Practice calls | Move where the account has no call on that item. An overlapping guest call is dropped and reported, so aggregates never count one person twice. |
| Carries | Move where the account has no carry for that motif |
| Manifest | Adopted only if the account has none |
| Prompt and shortcut flags | Either set means set |
| Resume path | The guest's, when the account's is still Home |

A first sign-in turns the guest owner itself into the account owner. The account row, its owner and the guest owner are locked in that order, so repeated callbacks and competing tabs attach one guest to at most one account. A claim needs the guest credential that started the sign-in. Declining parks the guest credential in an HttpOnly `licode_guest` cookie scoped to `/api/auth`, and signing out returns to it.

Guest cookies from before accounts keep working. The accounts migration stores SHA-256 of every existing non-cohort owner id as that owner's guest credential, which is exactly the value its browser already holds. An unknown UUID, a seeded cohort id, or the id of a guest already claimed opens nothing.

Settings shows who is signed in, signs out here or on every device, downloads every saved record as JSON, and deletes the owner after the words "delete my activity" are typed. Deleting an account removes the account, its owner, every record and every credential. Its practice calls leave the shared response counts and medians. Kept checks exported earlier stay valid files on the engineer's machine.

Authentication does not isolate execution. Guests and accounts run checks in the same limited subprocess described under Execution limits. `LICODE_EDITED_CODE_EXECUTION=disabled` refuses every run on edited code and every reproduction of a kept record whose code was edited, while the authored snapshots still run.

## Object model

A **case** is a real change with a known outcome, one of reverted, hotfixed, CVE-linked, correctly rejected before merge, or merged with no known problem. A **motif** is the reusable reviewer thought that case teaches. A **carry** is the user going to look for that motif in their own repository and saying whether they found one.

Cases are the substrate, motifs are the product, and carries are the only measurement that means anything outside this site. Several cases share one motif, so they share one carry.

## Architecture

FastAPI exposes JSON endpoints and serves the production Vite bundle. The client is React and TypeScript, with Primer React and Primer primitives for the application UI. One diff component delegates patch rendering to `react-diff-view`, and Shiki applies the `github-light` grammar to Go and Python content. TanStack Query holds server state in the browser, keyed by owner. SQLAlchemy and PostgreSQL retain motifs, items, owners, accounts, credentials, judgments, carries, investigations and aggregate response data, and Alembic versions the schema. Docker Compose builds both stages, runs migrations in a one-shot `migrate` service, and the app seeds the hand-authorable YAML corpus at startup.

The backend splits by responsibility rather than by layer.

| Module | Holds |
| --- | --- |
| `app/main.py` | The FastAPI app, the identity and CSRF middleware, and the historical-practice routes |
| `app/config.py` | The only reader of the environment, with production's fail-closed checks |
| `app/db.py` | The SQLAlchemy models |
| `app/migrate.py`, `app/migrations/` | The migration runner, the frozen baseline, and the Alembic revisions |
| `app/seed.py` | Fixture loading, validation, and seeding of motifs, items, and the team cohort |
| `app/review.py` | The shared vocabulary of decisions, confidence levels, and carry outcomes |
| `app/payloads.py` | Response shapes, including the reveal's reasoning diagnosis |
| `app/stats.py` | Every aggregate, from item response counts to the team coverage split |
| `app/filtering.py` | The archive's facet scope |
| `app/manifest.py` | `go.mod` and `requirements.txt` parsing |
| `app/patches.py` | Git patch assembly and validation |
| `app/identity.py` | Credentials, their expiry and revocation, and the owner dependency every private route uses |
| `app/auth.py` | `/api/me`, sign-in with the OpenID provider, sign-out, export and deletion |
| `app/accounts.py` | Accounts, the sign-in transaction, guest claims and merges, export and deletion |
| `app/cases/` | The authored case model, one logic module per case, and the registry |
| `app/activity.py` | The activity projection that Home, History, Investigate and Patterns share |
| `app/probe_runner.py` | Composing a check script and running it in a limited subprocess |
| `app/source_policy.py` | The allow-list type each case configures for edits of its reviewed function |
| `app/evidence.py` | Run identity, claim interpretation, and staleness |
| `app/investigation.py` | The investigation event log, its replay, and the rules every command must pass |
| `app/checks.py` | Executing admitted commands, freezing kept records, and reproducing them |
| `app/investigation_store.py` | Loading and appending investigation events |
| `app/investigation_payloads.py` | Workbench and kept-check response shapes |
| `app/investigation_routes.py` | The investigation and kept-check routes |

The API does not send classification, outcome, motif, difficulty, explanation, or provenance with the pre-judgment item payload. Those fields exist only in the locked reveal response. The findings it does send carry a label and a detail and never the marker saying which one names the real outcome. Fixture hunk bodies are wrapped as standard multi-file git patches and validated with `unidiff` before they reach the client.

## Two visual registers

One class on the `PageLayout` root decides which register a screen is in. Nothing else in a screen makes that choice.

- **Tool** (`register-tool`) is white surfaces, GitHub density, unadapted GitHub diff colours, and sans throughout. The case page and anything showing code sits here. Section labels are 11px monospace uppercase in the muted foreground, the way a GitHub sidebar labels Reviewers and Assignees.
- **Publication** (`register-publication`) is serif display type, monospace metadata, and generous space on the `#eaeef2` canvas. Home, reveal, carry, patterns, team, archive and settings sit here.

The transition is the judgment. The user works in a familiar review tool, locks a decision, and receives the record in a publication voice.

There is no warm paper anywhere. GitHub's diff greens are calibrated against white and desaturate into mud on beige, so the ground is a cool neutral and code always sits on pure white. Where a publication page has to show code, the diff goes inside a white `tool-band` rather than tinting the page.

Primer's primary button is green by default. Every primary action here is repainted to ink, because no outcome in this product may be rendered in green or red.

`frontend/src/styles/app.css` carries the tokens from the design package, the two register classes, and the handful of figures Primer has no primitive for. `frontend/src/styles/diff.css` is separate and pins the diff palette.

## Layout system

Every screen composes from Primer's own layout primitives. `PageLayout` supplies the page skeleton, `PageLayout.Header` the masthead, `PageLayout.Content` the main column, and `PageLayout.Pane` the rail. `Stack` handles every vertical and horizontal run inside those regions, `PageHeader` renders the case page's title area, and `Text`, `Label`, `Link` and `Button` carry the rest. Primer React 38 exports no `Box` and no `sx` prop, so a layout decision is a primitive with props rather than a bespoke grid.

The three page shapes are:

| Screen | Container | Header | Content | Pane |
| --- | --- | --- | --- | --- |
| Case | `full` | repository, title, purpose | the diff at full width | review rail, `position="end"`, sticky |
| Archive | `xlarge` | masthead | change list | facets, `position="end"` |
| Home | `xlarge` | none | two columns, question beside the change | none |
| Reveal, Carry, Patterns, Team, Settings | `medium` | masthead | one column | none |

`PageLayout` accepts only `none`, `condensed` and `normal` for its own padding, so publication pages pass `padding="none"` and take their outer spacing from `register-publication`. Padding is never set through a class on a `Stack`, because Primer's own padding rule owns that property. A padded surface is a plain element wrapping a `Stack`.

## The case page

The case page is a main column and a persistent right rail. The main column holds the change and its context as tabs, in the same structure the investigation workbench uses. Change shows the diff, and Caller, Test, Issue thread and Change history show the authored context. `[` and `]` cycle the tabs, and every tab stays mounted, so scroll position and citations survive switching.

The rail holds, in order:

1. The source tier and the elapsed timer.
2. **Reviewer findings**, a small set of authored machine findings plus one explicit silence line naming something the tool did not flag.
3. **Your call**, three equally weighted buttons answering to keys 1, 2 and 3.
4. Cited lines, once there are any.

Each finding shows its label always and its detail on click. Whether the reviewer opened any of them is recorded with the judgment as `findings_read`, and the reveal uses it to say whether a dismissed finding was read or never opened. Opening a finding or a context tab before the call is recorded and is never penalised. After the call, context stays readable and opening it is no longer recorded. The reveal's hindsight disclosure opens the same tabs.

## Confidence

Confidence is captured on every call, one tap, five levels, stored as 1 through 5 and labelled Guessing, Leaning, Fairly sure, Confident, Certain. There are no percentages anywhere in the product, because that granularity is not worth a tap and invites a precision the sample cannot support.

It is asked after the call is locked, alongside the optional written reason, and neither one blocks the reveal. Keys 1 through 5 set it, and Escape skips both.

## UI philosophy

1. This is a review tool, not a learning product. Where ambiguous, do what GitHub does. Familiarity is the feature.
2. Code is the content and everything else is chrome. Code gets width, density and full attention. Prose gets a readable measure.
3. A capability gets a page only if a user would deliberately navigate to it. Otherwise it appears at the moment it changes what happens next, then gets out of the way. Archive, patterns and team are destinations. Manifest paste and the "why" box are moments.
4. Never ask for input before delivering value. Nothing gates the first call, so there is no required account, no tour, and no modal. Signing in is offered on Home, History and Settings, never inside a task.
5. Nothing is named for what it does to the system. Labels name what the user gets.
6. Reveal, never grade. Agreement and disagreement render identically and only the words differ. No colour coding by outcome, no celebration, no marking wrong, no animation.
7. Honesty over polish in every empty state. Below five responses the screen says so and shows counts, never a number that was not earned.

There are no leaderboards, public ranks, points, XP, streaks, or badges. Every item has inspectable public provenance, so a ranked score would be easy to game, and that grammar would misrepresent this as a junior practice product.

## The home page

Home leads with unfinished work when there is any. Each row names the activity, its provenance and outcome type, its stage, and a resume link to the exact investigation or practice step. Below it, one card enters Practice with the next historical change, and one enters Investigate with each authored case and your state in it. The last carry follows.

The practice card promises a call before the recorded outcome. The investigate card promises bounded checks whose results hold only for the path they exercise. Neither promises a duration.

## Review flow

The judgment controls are available on arrival at a case. Opening a finding, opening a context card, and citing diff lines are all optional, and all three are stored with the locked judgment. Locking a call does not leave the page. The rail's call panel becomes the reason and confidence controls with the diff still on screen, and **See the outcome**, **Skip both**, or Escape reaches the reveal in one action.

The reveal puts the collision first at equal weight. "You said: Merge." and "It was reverted six days later." are set in the same serif at the same size. Nothing about the two lines says which one you should feel bad about.

When the reviewer wrote a reason, the reveal then reads it back and diagnoses it. The section says what you wrote, then where that reasoning held and where it did not, and it names the finding you dismissed when the item authored one. This text is authored per item and per decision in the fixture, so it addresses the actual call rather than restating the outcome. It is the section that makes writing the reason worth doing.

Population percentages appear only at five responses. Smaller samples show counts and the low-sample message. The diff stays reachable on the reveal behind one disclosure, inside a white tool band, so the code is never lost at the moment hindsight arrives.

A scoped run advances directly to the next unjudged item matching its URL filters. When the set is exhausted the carry screen says so and offers to widen. Keys 1/2/3 lock the decision, Escape skips the optional reflection, and Enter moves forward.

## The carry model

The carry screen follows the reveal and is the most important screen in the product. It restates the motif as a search of the user's own repository:

- **The move**, the reviewer thought in one or two sentences plus the words to look for.
- **Somewhere to start**, a ripgrep command with a copy button.
- **What you are looking for**, a short table of what a hit looks like, each marked `likely` or `subtle`.
- **Did you find one?**, three buttons: yes found something, looked nothing there, not now.

Only the outcome is recorded, never what was found or where. The screen says this in place, and the wording is fixed: "Nothing leaves your machine. This is a grep, not an upload."

Carry commands and hit patterns are authored per motif rather than per item, so several items sharing a motif share one carry. A `carries` row is unique on owner and motif, and answering again on a second item with the same motif updates that one row. The screen shows the standing answer when there is one.

## Patterns and team

`/patterns` sits under History. Its investigation section comes first and reports counts only. Its practice section leads with what you carried and what it found, because that is the only number here that means anything off-site. Then clean-diff precision, then confidence against the record as a footnote, then the motifs you have met and missed. Every figure is gated: below five observations it shows counts and says the sample is too small, and a motif seen once reads "1 seen · too few to read" rather than a rate.

`/team` reports where a team's judgment is thin. It splits calls on changes that carried a real problem four ways, by whether the tool named it and whether the human blocked it, and the row that matters is the one missed by both. It also lists the motifs the team does not surface and the team's own clean-diff block rate. No individual is named, ranked, or comparable, and engineers see their own patterns page only. The page states its population, its activity, and what it excludes, which is every investigation, prediction and kept check.

The team figures are not authored numbers. The fixture records one decision per engineer per item under a cohort, the seeder writes those as real owners and judgments, and every figure on the page is a query over those rows. Seeded owners never receive a credential, so nobody can act as one. `tests/test_team_view.py` recomputes each one from the database and fails if the page and the rows disagree.

## One diff renderer

Every page that displays a change imports the same React `DiffView`. It passes a standard patch to `react-diff-view` for files, hunks, lines, gutters, and word-level edit spans. There is no local row renderer or vendored highlighter. Shiki tokens are supplied through the library's token API. The wrapper adds file summaries, evidence-line controls, sticky headers, and Primer expand-context controls while leaving changed lines permanently visible.

The toolbar carries a Unified and Split control, the same choice GitHub offers on a Files changed tab. Split renders both sides of every hunk with their own gutters and a rule between the panes. The choice is remembered per browser. Diff code is 12px/20px monospace, keeps tabs at four spaces, never wraps, and scrolls horizontally, in either layout. Code is always pure white. The unadapted GitHub values are addition row `#e6ffec`, addition gutter `#ccffd8`, deletion row `#ffebe9`, deletion gutter `#ffd7d5`, word addition `#abf2bc`, word deletion `#ffc1c0`, hunk background `#f6f8fa`, hunk text/gutter text `#656d76`, and border `#d1d9e0`.

The two disclosure controls are intentionally separate:

- An arrow or unchanged-line count between hunks reveals more lines from that same file.
- Caller, Test, Issue thread, and Change history tabs reveal other artifacts. Opening one before the call is recorded with the judgment.

The shared component supports multiple files, standard hunk rows, old and new line-number gutters, citations, syntax highlighting on every line kind, and expansion between hunks. Prose and headings retain a narrower readable measure.

## Pending-change investigation

![The workbench at 1280x720 after an edit was restored, with the earlier Merge call waiting for reaffirmation](docs/assets/investigation/journey-05-reaffirm-720.png)

### The session

The engineer opens an authored case from Investigate or Home, reads the change and its context, and records a prediction or skips it. They run any of the case's checks, as often as they like. Each run executes the case's harness in a fresh interpreter and appends an observation. They may revise their expectation, edit the reviewed function to try a variant, and run again. They make a call, which covers the code it was made on, then keep one run as a check. The kept check reopens at `/checks/<id>`, links back to its investigation and run, reproduces on demand, and exports as JSON and as a runnable Python file.

The left column holds what is being examined, which is the question, the code, the checks and the observation. The right column holds the engineer's reasoning, which is a next-step line, the expectation, the call, and earlier or kept work. Below 768px the prediction moves up under the question, and a sticky bar jumps between Code, Evidence and Call without unmounting anything.

- **Code views.** Change and each case view stay mounted. `[` and `]` cycle views, and arrow keys move within the tab list.
- **Prediction.** The engineer picks one of the case's answers, one of which is always "Can't tell yet", with an optional confidence label and note. It is accepted once, before the first run, and names the snapshot it was made on. Running without one offers "Skip and run", which records an explicit skip. Revisions appear beneath the original, each naming the run it followed and its snapshot. An observation of different code says so instead of setting itself against the prediction.
- **Evidence.** The checks sit directly above the observation they produce. Each observation shows the case's rows for both versions, the claim's status with its scope, and the code that run executed beside the result, so the relevant code stays in view at 720px. The command, limits, environment and per-version trace sit behind one disclosure.
- **Observed, intended, decided.** Three separate lines hold the latest settling observation on the current code, the case's requirement, and the engineer's call.
- **Next step.** One line names the next useful action. When that action is a single step, such as keeping a run or reaffirming a call, the line carries the button for it.

### Calls cover the code they were made on

A call is recorded with the snapshot, comparison, harness and interpreter it was made against, and with the runs current at that moment. It counts as the current call only while all four still match. After an edit, a harness change or an interpreter change, the call stays in history and the call panel offers **Reaffirm** or **Choose again**. Nothing treats it as approval of the new code until one of them is used. Restoring the exact source a call was made on makes that call current again, the same rule runs follow. Runs that arrive after a current call on the same code are named, and the call stays current.

A kept record carries only the call that covers the kept run's code, plus every other call listed as history with the code it covered. Calls recorded before this binding existed get their snapshot from the edit log, which is exact, and their harness and interpreter from a run on that snapshot before the call. Where no such run exists, they are labelled unknown and need reaffirming. Kept records frozen before the change are never rewritten. Their page reads the event log and reports one of five findings.

| Finding | Meaning |
| --- | --- |
| Covers | Made on this code, with a known and matching harness and interpreter |
| Other code | Made on a different snapshot |
| Other context | Made on this code, but the recorded harness, comparison or interpreter differs |
| Same code, unknown context | Made on this code, and its harness and interpreter were never recorded |
| Unknown | The call cannot be found in the log |

### A command must match what the engineer saw

Every investigation payload carries a view, which is the last event position plus the snapshot, comparison, harness and interpreter shown. The page sends that view with each command, and `admit` compares it under the investigation lock before anything runs or is recorded.

| Command | Must be unchanged |
| --- | --- |
| Predict, skip, revise, call, keep | The identity and the event position, because these record what was seen |
| Edit, run | The identity, because these act on the code shown |
| Reproduce | Nothing, because it addresses a frozen record |

A harness or interpreter change fails the comparison even though it appends no event. A mismatch returns 409 with the reasons and the current state. The page then shows a banner naming what changed and keeps the note, choices and draft the engineer entered. It changes the page only when they choose "Show the current state", and it never resends a command for them.

![A page made stale by another tab](docs/assets/investigation/journey-08-conflict.png)

### Responses belong to the page that sent them

The workbench numbers each visit to an investigation, including a return to one seen before or a change of owner, and gives every request a ticket in the order it was issued. Loads are TanStack queries keyed by owner, visit and refresh, never refetched in the background, and commands are mutations that never retry. Page loads, command results and "Show the current state" all reach the page through one admission check in `useInvestigation`. A response is shown only while its visit is current and the workbench is open, only if it describes the requested investigation, and only if its event sequence is not lower than the one on screen. A load's error is shown only while no response issued after that load has been admitted, and only the latest load of a visit can settle its data, error or loading state. A command result from an earlier visit never changes the page. If it concerns the investigation requested now, including one still loading, the page reloads it. A command counts as applied while its visit is current, and run selection, address changes, focus and status text run only then. Aborting a request does not stop the server, so reopening an investigation shows whatever it recorded. A result is labelled fresh only when this visit just executed it, keyed by the run's unique id.

### The two authored cases

Each case lives in `app/fixtures/<case>/` with its sources, views, requirement and harness, and in `app/cases/<case>.py` with its edit policy, interpretation, observation rows, trace lines and regression tests. Shared code names none of these.

| | Cancellation | Tenant profile cache |
| --- | --- | --- |
| Change | `run_request` awaits `asyncio.shield(task)` | `get_profile` caches by user id |
| Comparison | awaits the task directly | reads the store every time |
| Question | Is the worker cancelled when the request is? | Does each tenant receive its own profile? |
| Requirement | C1, owned work is cancelled first | T1, a profile goes only to its tenant |
| Check that cannot settle it | Normal completion | One tenant asks twice |
| Check that can | Cancel after the worker starts | Two tenants, same user id |

A run settles the claim only when the case's settling check observed the proposed version. Harness failures, versions that did not finish, and code that raised before the question was exercised leave it unresolved and say why. Both comparisons are sound implementations, and both non-settling checks report that they do not separate the versions.

### Evidence identity and staleness

Every run records the reviewed tree identity, the comparison identity, the harness digest, and the interpreter that reported the observation. The reviewed tree is the reviewed file plus the case's caller. A run is current only while all four match. Runs on earlier code stay readable, are marked, and cannot be kept. Observations just returned by the runner are labelled "Fresh execution", and anything loaded from the database is labelled "Recorded execution". This increment has no model output.

### Drafts, reload and leaving

An unsaved edit is a draft. It is stored in this browser's local storage for its owner and investigation, labelled "Draft · not saved · not run" in the editor, and shown as an "Unsaved draft" banner above the saved code after a reload or a return. It never runs and never appears in a run's code. Escape closes the editor and keeps the draft. Discard deletes it. Reloading or closing the tab with the editor open and changed triggers the browser's leave warning. Navigating inside the app keeps the draft for the banner.

The editor stays editable while a snapshot saves. Every change is a new revision, and a save remembers the investigation, revision and text it submitted. When the save succeeds with nothing typed since, the editor closes and the draft is removed. Text typed during the save stays open in the editor and stored in this browser as a draft against the new snapshot. A success that arrives after navigating elsewhere removes that investigation's stored draft only if it is exactly the saved text. A failed or refused save leaves the editor and the draft as they were.

Drafts never reach the server and are not in the export. They survive a cancelled or failed sign-in. When a guest's work merges into an existing account, its drafts move with the investigations they belong to. Signing out with drafts asks whether to keep them in this browser for the next sign-in or delete them. A draft written before drafts had owners moves to the first owner that opens its investigation.

### Persistence and export

An investigation is an append-only log in `investigation_events`, one row per prediction, skip, revision, edit, run, call, keep or reproduction. Every command passes through `admit` in `app/investigation.py` before anything runs or is stored. Keeping a run freezes the claim, requirement, prediction and revisions, snapshot source and digests, test, command and limits, environment, observation, interpretation, the covering call and other calls, and limitations.

The exported `.py` file is the script the runner executed, with the recorded observation added. `python3 licode_check_<id>.py` prints a fresh observation and exits 0 only when it matches the record. `pytest licode_check_<id>.py` runs the case's regression test, which fails on each proposed change as authored.

### Execution limits

Each run is a subprocess of the server's interpreter with `-I`, an empty environment, and a temporary directory. The runner sets 5 CPU seconds, 512 MiB of address space and 64 KiB of file output, and stops the process after 10 seconds of wall clock. Two runs may execute at once. A third waits up to 15 seconds and then receives 503 without recording anything. Runs hold the investigation row lock, so one investigation's events never interleave.

An edit must define exactly the case's function within 40 lines and 2,000 characters, using the node types and attributes its policy lists and no imports, loops or comprehensions. The harness executes it with empty builtins. The allow-list and limits bound one function in one fixture. Running arbitrary code would need OS-level isolation, such as a container per run.

### Built, proposed, and unproven

Built:

- The navigation, Home, Investigate, History, Patterns, Team and Settings behaviour described above
- Two authored cases with real execution, edits, drafts, staleness, bound calls, reproduction and export
- Links between practice motifs and the authored case that asks the same question

Proposed and not built:

- A `licode inspect --base main` command that opens a selected diff from a local repository. `AuthoredCase.tree` and `snapshot_identity` are where a selected diff would enter.
- Execution of arbitrary repositories, repository indexing, remote providers, and model suggestions
- Engineer-written claims and free-form tests
- Sharing kept checks with anyone other than their owner
- Organisations, invitations, billing, and sign-in providers other than Google

The product hypothesis is that predicting before evidence, choosing a discriminating check, and revising with a stated scope improves independent engineering judgment. That remains unproven. The event log records prediction, evidence, revision and call separately and in order, each bound to its code, so a study can measure the hypothesis.

### Screens

| Home for a new browser | Home with unfinished work |
| --- | --- |
| ![Home, new](docs/assets/investigation/journey-01-home-new.png) | ![Home, continue](docs/assets/investigation/journey-04-home-continue.png) |

| Carry links practice to an investigation | History across both activities |
| --- | --- |
| ![Carry](docs/assets/investigation/journey-02-carry-related.png) | ![History](docs/assets/investigation/journey-03-history.png) |

| A kept check with no covering call | Narrow width |
| --- | --- |
| ![Kept check](docs/assets/investigation/journey-06-record-no-call.png) | ![Narrow](docs/assets/investigation/journey-07-narrow.png) |

## Topics and scoped filters

A **motif** is the reviewer thought carried out of a case. Each item has exactly one. A **topic** is the domain in which the change operates, and each item has one or more.

The starting topic taxonomy is:

- `concurrency` covers interleaving, synchronization, races, and ordering
- `resource lifecycle` covers acquisition, ownership, cleanup, and shutdown
- `error handling` covers propagation, recovery, retries, and failure behavior
- `API contracts and compatibility` covers observable interfaces and compatibility promises
- `data and transactions` covers state consistency, caching, persistence, and atomicity
- `security` covers trust boundaries, credentials, authorization, and exposure
- `performance` covers latency, throughput, allocation, and bounded work
- `testing` covers test design, coverage, determinism, and test infrastructure
- `observability` covers metrics, logs, traces, and operational signals

The archive combines `topic`, `motif`, `language`, `project`, and `tier` query parameters. Once a dependency manifest has been parsed, `stack=1` adds the **Your stack** facet to the same combination. Repeating one parameter is OR, and different facets combine with AND. Facet counts respect every active facet except their own. Because difficulty may not appear before judgment, archive `tier` is source fidelity (`VERBATIM` or `EXCERPTED`). The numeric difficulty tier appears only on the reveal.

For example:

```text
/archive?topic=concurrency&topic=security&language=Go&tier=EXCERPTED
```

Every case, judgment, reveal, carry, next-item, and archive link preserves this query string, so the filtered view and its run are shareable.

## Your stack

After the second completed item, the reveal offers an optional, dismissible `go.mod` or `requirements.txt` input. Submission returns matched package names and a direct **Start a run from your stack →** action in place. It never interrupts or gates an item judgment.

The raw manifest is not stored. LiCode retains only normalized direct-dependency names and their matching fixture package names with their owner. Settings provides the durable place to view that parsed list, replace it, or clear it. Clearing or choosing **Never ask again** keeps the reveal prompt dismissed for that owner.

## Fixture format

`app/fixtures/items.yaml` holds three top-level keys: `motifs`, `team`, and `items`. Adding a motif, an item, or a team call requires no Python or React change.

### Motifs

A motif is the product. It carries the carry, so it is authored once and shared by every item that teaches it.

```yaml
motifs:
  - key: cleanup-across-ownership
    name: Follow cleanup across the ownership boundary
    move: Find the places where one component schedules cleanup for something another component owns. For each one, ask what happens if the owner is replaced between the moment cleanup is scheduled and the moment it runs.
    move_note: Defer, AfterFunc, finalize and atexit are the words to look for. The bug is the gap between deciding to clean up and cleaning up.
    command: rg -n -e 'defer .*\.(Close|Release|Delete|Remove)\(' -e 'time\.AfterFunc' -e 'atexit\.register' -e 'weakref\.finalize' -g '!*_test*'
    hits:
      - pattern: Cleanup scheduled on one task and run after the owner may have been replaced
        weight: likely
      - pattern: A cache entry deleted with no generation or epoch anywhere in the delete path
        weight: subtle
```

`weight` is `likely` or `subtle`. `sort_order` is the position in this list and is assigned at seed time.

### Items

One item is one block under `items`. The fields below are the ones this design added. A full item also carries `id`, `slug`, `sort_order`, `repository`, `package_names`, `version_context`, `title`, `purpose`, `language`, `topics`, `tier`, `difficulty_tier`, `classification`, `outcome`, `explanation`, `commit_url`, `provenance_label`, `outcome_url`, `outcome_link_label`, `comparison_note`, `featured`, `context_cards`, and `files`.

```yaml
items:
  - id: 3
    slug: kubernetes-bounded-event-workers
    repository: kubernetes/kubernetes
    classification: defect
    outcome: It was reverted six days later.
    motif_key: concurrency-observable-contract
    findings:
      - key: bounded-goroutines
        label: Unbounded goroutines fixed
        detail: One goroutine per event is replaced by a queue and eight workers.
        names_outcome: false
      - key: drop-on-full
        label: Events are dropped when the queue is full
        detail: The default branch logs and discards rather than blocking the caller.
        names_outcome: false
      - key: worker-count
        label: Worker count is a package constant
        detail: recordWorkers is hardcoded at eight with no field on the struct.
        names_outcome: false
    silence: Nothing flagged about ordering.
    diagnosis:
      finding: null
      merge:
        held: Bounding the goroutines was the point of the change, and it does that.
        missed: What you did not name is that the cache still aggregates in call order while eight workers deliver in any order, so the create and the later series update can reach the sink reversed.
      request_changes:
        held: Blocking matches the revert six days later.
        missed: The record turned on ordering rather than on the drop path or the hardcoded worker count. If you blocked on either of those, you reached the right call from a reason the maintainers did not use.
      need_context:
        held: The visible hunk does not show the sink, so asking for it was fair.
        missed: The ordering hazard is in the hunk itself. The cache decides under a lock, and delivery no longer happens on the same call.
    files:
      - path: staging/src/k8s.io/client-go/tools/events/event_broadcaster.go
        diff: |
          @@ -50,5 +50,6 @@ const (
               finishTime      = 6 * time.Minute
               refreshTime     = 30 * time.Minute
               maxQueuedEvents = 1000
          +    recordWorkers   = 8
           )
```

`names_outcome` marks a finding that names the problem the record later confirmed. It never reaches the client, and it is what the team page's "caught by the tool" column counts. This item sets it nowhere, because the tool said nothing about ordering, which is exactly what `silence` records and what makes the item land in "missed by both".

`diagnosis.finding` names the finding a reviewer dismissed, or `null` when the tool was silent. When it is set, the reveal appends one sentence saying which finding said it and whether the reviewer had opened it.

`diagnosis` needs a `held` and a `missed` for all three decisions. Startup refuses an item that is missing one, or that diagnoses a finding it does not carry.

### Team

The team page derives from these rows rather than from authored figures.

```yaml
team:
  cohort: payments-platform
  name: Payments platform
  engineer_count: 9
  calls:
    - item: kubernetes-bounded-event-workers
      decisions: [merge, merge, need_context, merge, request_changes, merge, merge, merge, need_context]
```

Each list has one decision per engineer, and index `n` is always the same engineer. The seeder writes nine deterministic owners tagged with the cohort and one judgment per decision. Those rows also join the corpus-wide response counts, so the reveal's population figures start above the five-response threshold. Seeded rows carry no confidence and a zero duration, and nothing on any screen reports team timing.

### Diff bodies

Each `diff` is a standard unified-diff body: hunk headers plus lines prefixed with a space, `+`, or `-`. Remove the `diff --git`, `---`, and `+++` headers from `git diff -U12 -- <path>`, because the backend restores those headers before parsing and delivery. Hunk counts must match the body. Wider source context gives the reviewer useful regions to expand.

### What startup enforces

`classification` accepts `defect`, `clean`, `rejected`, or `unresolved`, and unresolved items also provide `argument_for` and `argument_against`. Every source `tier` must be `VERBATIM` or `EXCERPTED`. Every item must name a motif that exists, carry at least one finding with unique keys, carry a non-empty `silence`, and use known topics. Commit and outcome links must be HTTPS. Every fixture item needs one team call row, and each row needs one decision per engineer. Startup also enforces a roughly 40% clean corpus.

## Run locally

From a clean checkout:

```sh
docker compose up --build
```

Open [http://localhost:8000](http://localhost:8000). The checked-in defaults work without an `.env` and serve guests only, because production is the default environment and no sign-in variables are set. `.env.example` lists the overrides. When port 8000 is taken, `APP_PORT=8010 docker compose up --build` serves the app on 8010.

To sign in locally without Google, add the test overlay. It runs a controlled OpenID provider at [http://127.0.0.1:9400](http://127.0.0.1:9400) and points the app at it in the test environment, the only one that accepts a provider other than Google. Open the app at `http://127.0.0.1:8000`, not `localhost`, because the callback and cookies are bound to that origin.

```sh
docker compose -f compose.yaml -f compose.test.yaml up --build
```

## Configuration

`app/config.py` reads these once at start. Secrets belong in the server's `/opt/licode/.env` or a local `.env`, never in git or the image.

| Variable | Meaning |
| --- | --- |
| `LICODE_ENVIRONMENT` | `production` (default), `development` or `test` |
| `LICODE_PUBLIC_ORIGIN` | The exact origin browsers use, such as `https://licode.agentfolio.cloud`. The callback is built from it and forwarded headers are never trusted. HTTPS is required in production. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | The Google OAuth web client |
| `LICODE_SESSION_SECRET` | At least 32 random characters. It signs the ten-minute `licode_oauth` cookie that holds Authlib's state, nonce and PKCE verifier. |
| `LICODE_EDITED_CODE_EXECUTION` | `enabled` (default) or `disabled` |
| `LICODE_OIDC_METADATA_URL` | Test environment only. Points sign-in at the controlled provider. |
| `LICODE_OUTBOUND_PROXY` | `http://host:port` of a forward proxy for sign-in only. The production override sets it to the `egress` container. |

With none of the three sign-in variables, the server serves guests only and `POST /api/auth/login` answers 503. With some but not all, an HTTP origin in production, a short secret, or a metadata override outside the test environment, the app and the migrator refuse to start.

Google setup takes five steps. Create an OAuth client of type Web application in Google Cloud. Add `https://licode.agentfolio.cloud/api/auth/callback` as an authorized redirect URI, plus `http://localhost:8000/api/auth/callback` for a development client if one is wanted. Set the consent screen to request only the `openid`, `email` and `profile` scopes. Put the client id and secret, a new `LICODE_SESSION_SECRET` (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) and `LICODE_PUBLIC_ORIGIN` in `/opt/licode/.env`. Deploy, then sign in once with a real account to confirm the round trip, since the automated suites use the controlled provider.

## Migrations

`python -m app.migrate` brings the database to the schema this release needs and exits. Compose runs it as the `migrate` service, and the app starts only after it succeeds. The app refuses to serve a database at any other revision.

An empty database is created from the baseline and upgraded. A database created by an earlier release, with LiCode's tables but no Alembic version, first receives the column alignments those releases ran at start, is then compared with the frozen baseline in `app/migrations/baseline.py`, and is stamped at `0001_baseline` only if nothing differs. Any difference stops the run with a report and nothing is stamped. A PostgreSQL advisory lock serialises concurrent migrators.

Write a new revision against a migrated database, then review the generated operations and write any data step by hand:

```sh
docker compose run --rm --no-deps --user "$(id -u)" -v "$PWD/app/migrations:/workspace/app/migrations" \
  migrate alembic revision --autogenerate -m "describe the change"
docker compose up --build
```

`0002_accounts` only adds tables, a column and rows, so the previous release still runs against it if a deploy rolls back. Guests who were first seen after the upgrade lose their browser link while a rolled-back release is live, because it issues a new UUID cookie in place of their opaque token. Renaming `sessions` to `owners` is a later contract step, once rolling back past this release is no longer needed.

## Reseed after editing YAML

The fixture directory is mounted read-only into the running application container. After saving `app/fixtures/items.yaml`, reload the fixture without rebuilding:

```sh
docker compose exec app python -m app.reseed
docker compose exec app python -m app.reseed --discard-activity
```

The first form refuses while any guest or account has saved activity, because removing an item would remove calls on it. The second also deletes every owner, account and credential, and is refused in production. For a completely fresh PostgreSQL volume instead, use `docker compose down -v` followed by `docker compose up --build`.

## Verify

With the stack and the test overlay running:

```sh
docker compose -f compose.yaml -f compose.test.yaml up --build --wait
docker compose -f compose.yaml -f compose.test.yaml exec app pytest -q
cd frontend
npm ci
npm test
npm run build
npm run test:e2e
```

Run the browser suite while the Compose stack with the test overlay is available at port 8000, and set `PLAYWRIGHT_BASE_URL` when using another port. Set `LICODE_SHOTS` to a directory to save the investigation screenshots. It uses installed Chrome when available, or a Playwright-managed Chromium.

The account tests use the controlled provider and cover a guest claim into a new and an existing account, declining and returning to the guest, a second device, sign-out and sign-out everywhere, idle and absolute expiry, cancelled callbacks and ID tokens with the wrong audience, issuer, nonce, signature or expiry, replayed and planted callbacks, competing and repeated claims, legacy and cohort cookies, export and deletion. The ownership tests show that one owner cannot read, change, export or reproduce another's investigations, commands, kept checks, records, scripts and reflections, and sees none of it in Home, History, Patterns, Settings, Investigate, Archive or the export. The migration tests upgrade an empty database, a populated database from the previous release, a drifted one and a mismatched one, run two migrators at once, and downgrade and upgrade again. The account journeys in the browser keep practice, a kept check and a draft through sign-up and resume them on another device, merge a guest and its drafts into an existing account, survive a cancelled sign-in, settle drafts at sign-out, drop every response still on its way when another tab switches account, and sign out everywhere, export and delete.

The investigation tests cover real execution of both cases, harness failures of every kind, each case's edit allow-list, claim interpretation, staleness, call binding and reaffirmation, legacy call inference, the event rules, kept records, and standalone reproduction of exports. The HTTP tests cover the reproduced approval sequence, both cases through shared routes, Home, History, Patterns and Settings for an investigation-only session, Start over, and legacy data. The browser journeys cross pages. They take a new user from practice into a related investigation and back to History, resume unfinished work from Home after reload with a draft, bind and reaffirm a call at 1280x720, cover an investigation-only user, keep earlier work reachable after Start over, export and reproduce, and run with the keyboard and at 375px. Route interception holds responses to prove, in both cases, that typing during a save survives it and that a page load answered late never takes a recorded skip off the page. Two more journeys keep a refused draft for deliberate resubmission and show a run that lands after its investigation is reopened. The Python suite also covers patch parsing, every fixture entry, combined facet behaviour and counts, prompt timing and dismissal, manifest lifecycle, stack-scoped runs, route locking, concurrent aggregates, the carry lifecycle, the reasoning diagnosis, and the reconciliation of every team figure against the seeded rows. The frontend suites cover multi-file, hunk and gutter rendering, word and citation behaviour, exact diff colours, a complete home to case to reveal to carry run across all eight items, blind judgment, carry persistence across a reload, inline manifest results, URL-preserving archive filters, the two registers holding their own backgrounds without overflowing on mobile, and, with controlled response order, response admission across address normalization, navigation and returns, and draft revisions across a pending save.

## Deploy

A push to `main` runs `.github/workflows/ci-cd.yml`. The job builds the image, runs both test suites against it under the hardened `compose.yaml`, and streams the image with the two Compose files over SSH to 76.13.145.211. There `licode-deploy` loads the release, starts it as Compose project `licode`, and checks `/api/health` before marking it current. The job ends by requesting `https://licode.agentfolio.cloud/api/health` through Cloudflare. Pull requests run the build and tests only.

A request reaches the app in four hops. Cloudflare terminates TLS and sends it through the `personal-projects` tunnel to the host's `cloudflared` service. That service forwards it to `127.0.0.1:3001`, where the `gateway` container proxies it to the app. The app joins only internal networks, so it can reach Postgres and `gateway` and has no route to the internet. Sign-in is the one exception, and it goes through the `egress` container, a Squid proxy pinned by digest that allows HTTPS CONNECT only to `accounts.google.com`, `oauth2.googleapis.com` and `www.googleapis.com`. Only the sign-in client is configured to use it, through `LICODE_OUTBOUND_PROXY`, so the check runner has no proxy setting and still no direct route out.

| Path on the server | Holds |
| --- | --- |
| `/opt/licode/.env` | `POSTGRES_PASSWORD`, written once at setup, and the sign-in variables under Configuration |
| `/opt/licode/releases/<commit>/` | The Compose files of the three newest releases |
| `/opt/licode/current` | A link to the live release |
| `/usr/local/bin/licode-deploy` | The only command the `deploy` key can run |

A release that fails its health check is stopped and the live release starts again. To roll back, re-run an earlier successful workflow run from the Actions tab. A manual Compose command on the server must name the project and the env file, because any other project name starts an empty database:

```sh
cd /opt/licode/current
RELEASE=$(basename "$(readlink /opt/licode/current)") docker compose -p licode --env-file /opt/licode/.env \
  -f compose.yaml -f compose.production.yaml logs app
```

Each project on the host publishes one port on 127.0.0.1 and gets one route on the tunnel.

| Loopback port | Project |
| --- | --- |
| 3000 | vocately |
| 3001 | licode |

Cloudflare's single rate limiting rule covers paths containing `/commands` or `/reproduce`, the two routes that start a check. It allows 10 requests per 10 s from one IP. Extending it to `/api/auth/` would bound sign-in attempts the same way.

Each deploy runs in this order. Compose starts the database, the `migrate` service upgrades the schema and exits, and only then does the app start and seed. Set the sign-in variables in `/opt/licode/.env` before merging a release that should offer sign-in. A release without them serves guests only. A release with an incomplete set fails its health check and the previous release starts again on the already migrated schema.
