# Product guide

An engineer arrives at Home and resumes unfinished work, continues the practice track, or starts an activity. In Practice they open a change, prepare an answer, sign in if they have not, submit it, and read the record in the case page's rail beside the code. They then open the next change or take the motif into their own repository on the carry screen. History and Patterns then read that work back. The second activity, Investigate, has its own [guide](investigation.md).

## Terms

A **case** is a real change with a known outcome. The outcome is one of reverted, hotfixed, CVE-linked, correctly rejected before merge, or merged with no known problem. A **motif** is the reusable reviewer thought that case teaches, and each case has exactly one. A **topic** is the domain the change operates in, and each case has one or more. A **carry** is the user looking for a motif in their own repository and saying whether they found one.

Cases are the substrate, motifs are the product, and carries are the only measurement that means anything outside this site.

Every screen must leave the engineer more capable at Monday's work within the session. Calibration therefore sits in a footnote, and the carry screen exists because a named motif is the only thing here that transfers to Monday.

## Navigation

The header names five places, and each nested route marks exactly one of them.

| Section | Routes | What it holds |
| --- | --- | --- |
| Home | `/` | For a first visit, what LiCode is and the opening of the next real change. Once there is saved work, unfinished work first with a resume link, then one entry into each activity and the last carry |
| Practice | `/archive`, `/items/:slug`, `/items/:slug/carry`, `/tracks/:track`, `/cases/:case` | Historical changes with recorded outcomes, and the practice tracks. A track's cases each have their own address. `/items/:slug/reveal` from older links opens the case page |
| Investigate | `/investigate`, `/investigate/:case?investigation=<id>&run=<n>` | Authored cases, each with your latest investigation, and the workbench |
| History | `/history`, `/patterns`, `/checks/:id` | Activity from both paths, patterns, and kept checks |
| Team | none yet | The header's Team button, and the old `/team` address, say that team comparisons are releasing soon |

Settings opens from the account menu, or from the gear icon for a guest. It has five sections at their own addresses: Account at `/settings`, then `/settings/connections`, `/settings/topics`, `/settings/data` and `/settings/stack`. Account also holds Appearance, where System follows the browser's light or dark setting and Light or Midnight overrides it in this browser. Each section shows one row per setting, and detail such as what LiCode kept from GitHub opens from that row. `/checks` sends a bookmark to History, `/weekly` to Home and `/personal` to Patterns. Any unknown address shows a 404 page with links back into the app.

`app/activity.py` projects practice judgments, carries, investigations and kept checks into one set of entries. Home, History, Investigate and Patterns all read it, so every page describes the same work in the same words. The projection adds no table.

Home never redirects. A practice item left open is still remembered in the owner's `resume_path`, and Home shows it as a resume card. An investigation opened without an id resolves to your latest one for that case and replaces the address with its id. Reloads, bookmarks, back and forward then all land on the same investigation and run. Start over creates a new investigation, pushes its address, and lists the earlier one on the workbench, on Investigate and in History.

Practice and investigation results stay apart. Patterns reads practice against recorded outcomes and reads investigation as counts of predictions, skips, revisions, calls and kept checks. It counts how often a certain prediction matched the first settling run on the same code. Neither section produces a score, and an authored case never counts as a problem found in someone's own code.

## Onboarding

After a first sign-in, a short wizard asks what to practise, then returns the person where they were. A bar above each step shows **Signed in** as done, then the steps this account sees. An account that signed up with Google is offered GitHub first, with what LiCode reads listed beside the button. The topics step offers at most 20 topics, grouped as **In your repositories**, **Close to them** and **More topics**, with the strongest matches already chosen. Its primary button names the destination, **Back to the case** or **Go to Home**, and is disabled until a topic is chosen. **Skip** leaves every step. Every page of the wizard keeps one headline and one line of text.

## Home

Home answers what LiCode is before it asks for anything. A visitor with no saved work sees the audience, or their chosen topics in its place with an edit control, the proposition "Make the call before you know how it ended.", one sentence on how a round runs, and **Review this change**, the page's only primary action. Links to the full list and to Investigate sit under it. Beside them sits the opening of the featured change, its first twelve diff lines in a white tool band, captioned by its question and a line naming the project, language and changed lines. A first visit ends with the track band.

Opening an item is not work yet. Once an owner has a practice call or a recorded investigation step, Home leads with a compact masthead and unfinished work instead. Each row names the activity, its provenance and outcome type, its stage, and a resume link to the exact investigation or practice step. Below it, one card enters Practice with the next historical change, introduced as every listing introduces it, and one enters Investigate with each authored case and your state in it. The last carry follows.

After the opening or the unfinished work, a band introduces the track with its destination, a mark for each case, a count such as "1/4 completed", the streak once there is one, and the next case. It leads with **Start the track** as a secondary action for a first visit, **Continue with case n** as the primary action once a case is done, and the first-attempt result once the track is finished.

The practice card promises a call before the recorded outcome. The investigate card promises bounded checks whose results hold only for the path they exercise. Neither promises a duration, and nothing Home displays reveals an unjudged change's outcome, classification or motif. The caption makes no difficulty, time or personal-match claim.

## Sharing

A learner can share at two moments. After answering a practice or track case, the share icon beside the flag offers that case as a challenge. The post quotes the case's question, never an answer or outcome, and links to the case, where a visitor starts fresh. After finishing a track, **Share** posts that the learner finished it. The first-try score is added only when the learner checks **Include my first-try score**.

A learner who disagrees with a case reports it from the flag in the result's top-right corner. The flag adds no words to the result. Its dialog offers four reasons (the record is wrong, more than one answer holds, it needs too much context, or something else) and a note, which something else requires. Each answer holds one report, sending again replaces it, and the flag turns blue once a report is kept. An attempt past the per-case cap is stored nowhere, so it has no flag. Reports are read with `docs/case-reports.sql`.

A returning visitor can also share LiCode itself, with **Share LiCode** under Home's masthead or in the account menu. That post links to the homepage with the site's pitch, and a first visit shows no such button. The account menu opens the options in a dialog, because a menu can't open a second menu.

A phone opens the system share sheet. Other browsers get **Post on LinkedIn**, **Post on X**, **Copy link** and **Copy post**. Nothing contacts another site until the learner picks one, and no third-party script loads. Every shared link carries `utm_source`, `utm_medium=share` and `utm_campaign` for analytics. LiCode stores nothing about shares, and the shared page shows nothing about the sender.

## Tracks

Home shows the track the learner last answered in, or else the unfinished one sharing the most of their topics, and links to the others. Practice lists every track. A learner opens a track, reads its destination and the four lines of code its cases reuse, and starts the recommended case. Each case asks its question under its title, shows a short diff with its caller, requirement or other context one tab away, and offers three answers in the rail. A guest signs in to submit, and the chosen answer, the hint and the opened tabs survive sign-in. The rail then shows the result and its explanation, and once that feedback has rendered the case counts as completed and the day counts toward the streak. The learner takes the next case, or tries again from the icon beside the flag. After the last case the track page shows the completion state, the first-attempt result and one next step.

**Cancel cleanly** follows one simplified asyncio service, `example/inference-service`, which the shield investigation also uses. `handler` calls `run_request`, `run_request` starts a `worker`, and the `audit` log records each request. Each case adds one topic to that picture, from `asyncio.shield` through fire-and-forget tasks, swallowed cancellation and `TaskGroup`, to shutdown order. Case 4 is a sound change.

**Where credentials go** follows how psf/requests decides which server receives a request's credentials. Its four cases adapt real pull requests, in order: the `.netrc` lookup by hostname, the redirect rules behind CVE-2018-18074, their default-port follow-up, and a shared SSL context that leaked client certificates. Case 3 is a sound change.

The result line reads like a reviewer's reply, such as "Good catch. That worker would keep running." or "Not quite. The shield absorbs that cancellation." Two sentences follow that cite the lines they rest on, and a wrong answer also names the sound call. Each answer is authored as right or wrong for the code shown, so no historical outcome decides it. **Worth keeping** then names the case's lesson. An adapted case follows with **What happened in** its repository, giving the real outcome, a short history and links to the evidence. **About this case** says whether the case adapts a public change, with a link to the files it changed and what was simplified, or was written for LiCode, with the documentation it rests on.

Progress follows these rules, all in `app/case_progress.py`.

- Submitting creates a numbered attempt. The page names each submission, so a repeated request returns the stored attempt and a double click records one.
- A case completes on its first attempt whose feedback the page reports as shown, right or wrong. Refreshing before that report shows the stored feedback and reports it then.
- Track progress counts distinct completed cases, so retries add attempts and never completions. Attempt 1 is kept as the first attempt and the track result reads only first attempts.
- A streak day is any local date with a completed attempt. The browser sends its IANA timezone with every request, each attempt keeps the date it was completed on, and the streak counts consecutive days ending today or yesterday. A missed day resets only the streak.
- Each person keeps at most 20 attempts per case. Past that the result still shows and nothing more is stored.

`docs/track-stats.sql` reads starts, submissions, completions, answer distributions, first-attempt correctness, retries, hint use, opened context, time to first attempt, the stage reached before leaving, and drop-off by position straight from the database. LiCode has no admin screen.

## How a case is introduced

The archive and the review page introduce a case with one shared component, `CaseIntro`, and Home's code caption takes its question and facts from the same data. `CaseIntro` shows, in order:

1. The project and version, such as "psf/requests · Requests 2.20.0".
2. The decision, as a question, or the original title when no copy is written.
3. A neutral situation, or the purpose.
4. The facts line, with language, area, files and changed lines, such as "Python · HTTP redirects · One file · 25 changed lines".
5. The useful background, when it is written.
6. The original title, when a question replaced it.

[Authoring](authoring.md#the-featured-change-and-introductions) describes the fields. The archive rows carry nothing else, so the source tier and response counts appear only as a filter and in the outcome.

## The case page

The case page opens with the same introduction the listing showed, then a code column and a persistent right rail sized by `ReviewWorkspace`, as [Design](design.md#layout) describes. The main column holds the change and its context as tabs, in the same structure the investigation workbench uses. Change shows the diff. Each context tab shows code from the reviewed commit, headed by a link to exactly those lines. `[` and `]` cycle the tabs, and every tab stays mounted. A context tab opened before submitting carries a dot.

The rail holds, in order:

1. The source tier and the elapsed timer.
2. **Reviewer findings**, a small set of authored machine findings plus one explicit silence line naming something the tool did not flag.
3. **Your answer**, three equally weighted choices on keys 1, 2 and 3, an optional reason, an optional confidence, and Submit.
4. Cited lines, once there are any. Each one is a button that returns to that line in the Change tab and flashes it for 1.5 seconds.

Each finding shows its label always and its detail on click. The judgment records whether the reviewer opened any of them as `findings_read`, and the outcome uses it to say whether a dismissed finding was read or never opened. Opening a finding or a context tab before submitting is recorded and never penalised. After submitting, context stays readable and opening it is no longer recorded.

## Preparing and submitting

A reviewer chooses an answer, optionally writes a reason of up to 600 characters and picks a confidence, then submits all three in one request. Keys 1, 2 and 3 only choose. Submit, or Ctrl or Cmd with Enter, records the judgment. `?` opens the list of keys, and no key hint shows on the page. Opening a finding, opening a context tab and citing diff lines are optional, and all three are stored with the judgment. The judgment cannot change once submitted, and it stays the record of what the reviewer thought before seeing the outcome.

Submitting needs a Google account. A guest sees **Sign in to submit**. The page saves the prepared answer, cited lines, opened tabs and elapsed time in this browser under the case, then signs in through One Tap or the sign-in dialog. That dialog is titled **Sign in to submit** and shows the prepared answer. Back on the case, the prepared answer is restored with focus on Submit, and `time_to_judgment_ms` continues from where it stopped.

Confidence has five levels, stored as 1 through 5 and labelled Guessing, Leaning, Fairly sure, Confident and Certain. LiCode shows no percentages anywhere, because that granularity is not worth a tap and invites a precision the sample cannot support.

## The outcome

After submission the case page keeps the diff, the open tab, the cited lines and the scroll position. The rail keeps its width and shows, in order, the submitted answer, what happened, why, and two actions. The reviewed commit, the follow-up and Share are icons beside the flag, each named by its tooltip. Below 768px the rail follows the code and the outcome follows the submitted answer. Nothing animates and nothing opens over the page.

The submitted answer is one line above the outcome. "What happened" sits on white in the publication serif, as the record, and the reviewer findings stay in a quiet grey box below. The outcome carries no colour, so nothing says which answer you should feel bad about. When the reviewer wrote a reason, "Why" reads back where that reasoning held and where it did not. It names the finding you dismissed when the item authored one. The fixture authors this text per item and per decision.

**Next change** opens the next unjudged item in the reviewer's set, keeping the archive filters, or the archive once the set is exhausted. **Try this in your own code** opens the carry screen, which keeps its own next link. The room's statistics, the motif history and an unresolved case's arguments sit under "More about this change". Population percentages appear only at five responses, and smaller samples show counts and a low-sample message.

## The carry

The carry screen opens from the outcome and is the most important screen in the product. It restates the motif as a search of the user's own repository:

- **The move**, the reviewer thought in one or two sentences plus the words to look for.
- **Somewhere to start**, a ripgrep command with a copy button.
- **What you are looking for**, a short table of what a hit looks like, each marked `likely` or `subtle`.
- **Did you find one?**, three buttons for found something, looked and nothing there, and not now.

LiCode records only the outcome. What was found and where stays with the user, and the screen says so in fixed wording: "Nothing leaves your machine. This is a grep, not an upload."

Carry commands and hit patterns are authored per motif, so several items sharing a motif share one carry. A `carries` row is unique on owner and motif. Answering again on a second item with the same motif updates that row, and the screen shows the standing answer when there is one.

## Patterns

`/patterns` sits under History. Its investigation section comes first and reports counts only. Its practice section leads with what you carried and what it found, because that is the only number here that means anything off-site. Clean-diff precision follows, then confidence against the record as a footnote, then the motifs you have met and missed. Every figure is gated. Below five observations a figure shows counts and says the sample is too small, and a motif seen once reads "1 seen · too few to read".

Team comparisons are not released. The header keeps a Team button that says so, and `/team` redirects Home with the same notice. The seeded cohort stays, because its calls start every item's response counts above the five-response threshold. Seeded owners never receive a credential, so nobody can act as one.

## Archive filters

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

The archive combines `topic`, `motif`, `language`, `project` and `tier` query parameters. Once a dependency manifest has been parsed, `stack=1` adds the **Your stack** facet to the same combination. Repeating one parameter is OR, and different facets combine with AND. Facet counts respect every active facet except their own.

Difficulty may not appear before judgment, so the archive's `tier` is source fidelity, either `VERBATIM` or `EXCERPTED`. The numeric difficulty tier appears only in the outcome.

```text
/archive?topic=concurrency&topic=security&language=Go&tier=EXCERPTED
```

Every case, judgment, outcome, carry, next-item and archive link preserves this query string.

## Your stack

After the second completed item, the outcome offers an optional, dismissible `go.mod` or `requirements.txt` input. Submission returns the matched package names and a **Start a run from your stack →** action in place. It never interrupts or gates a judgment.

LiCode discards the raw manifest. It keeps only normalized direct-dependency names and their matching fixture package names with their owner. Settings' Stack section shows that parsed list behind **View parsed manifest** and can replace or clear it. Clearing it or choosing **Never ask again** keeps the prompt dismissed for that owner.
