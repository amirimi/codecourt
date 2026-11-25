# Product guide

An engineer arrives at Home and resumes a journey or unfinished work. Entering a journey opens its first case they have not called. They read the change, sign in if they have not, keep one of four ungraded calls, and read what happened in Unwind beside the code. History then lists every call and investigation in time order. A case written with checks to run offers them once its call is kept, and the workbench that runs them has its own [guide](investigation.md).

## Terms

A **case** is one change with four ungraded directions and an Unwind. An adapted case comes from a public repository and unwinds through its dated history. A case written for LiCode unwinds through what its code does. A **journey** is an ordered set of cases, and a journey that holds one case presents a single change. A **topic** is a domain a journey operates in, and each journey has one or more.

Every screen must leave the engineer more capable at Monday's work within the session. Each case therefore ends on the lesson worth keeping, and nothing scores a call.

## Navigation

The header holds the `li/code` wordmark, which is the only link Home, then Journeys. Every journey and case route marks Journeys. The account menu holds who is signed in, History, Settings, Share LiCode and Sign out, so no destination appears twice.

| Section | Routes | What it holds |
| --- | --- | --- |
| Home, through the wordmark | `/` | For a first visit, what LiCode is and the opening of the next case. Once there is saved work, unfinished work first with a resume link, then the journey band |
| About | `/about` | What LiCode is, who made it, and every case by title |
| Contact, Privacy, Terms | `/contact`, `/privacy`, `/terms` | How to write to the owner, what LiCode keeps about a person, and the rules of use. The footer links them and About from every page except cases, the workbench, kept checks and the onboarding wizard |
| Journeys | `/journeys`, `/journeys/:journey`, `/cases/:case` | Every journey, each journey, and each case at its own address. `/archive` opens Journeys, `/tracks/:key` the journey of the same key, and `/items/:slug` with its `/reveal` and `/carry` pages the case of the same key |

History, at `/history`, opens from the account menu, or from the history icon beside the gear for a guest. It holds Patterns at `/patterns`, and kept checks open at `/checks/:id`. The workbench at `/investigate/:case?investigation=<id>&run=<n>` opens only from its case, and `/investigate` from older links opens Journeys.

Settings opens from the account menu, or from the gear icon for a guest. It is one column with three tabs at their own addresses: Account at `/settings`, Topics at `/settings/topics`, and Data and privacy at `/settings/data`. Account holds Profile, with **Sign out** and a menu for **Sign out everywhere…**, then Sign-in with the Google and GitHub rows, then Appearance. In Appearance, System follows the browser's light or dark setting, and Light or Midnight overrides it in this browser. Each group shows one row per setting, and detail such as what LiCode kept from GitHub opens from that row. `/settings/connections` and `/settings/stack` from older links open Account. `/checks` sends a bookmark to History, `/weekly` to Home and `/personal` to Patterns. The server moves every retired address permanently. Any unknown address answers 404 and shows a page with links back into the app.

`app/activity.py` projects investigations and kept checks into one set of entries. Home, History and Patterns all read it, so every page describes the same work in the same words. The projection adds no table.

Home never redirects. An investigation opened without an id resolves to your latest one for that case and replaces the address with its id. Reloads, bookmarks, back and forward then all land on the same investigation and run. Start over creates a new investigation, pushes its address, and lists the earlier one on the workbench and in History.

Patterns reads investigation as counts of predictions, skips, revisions, calls and kept checks. It counts how often a certain prediction matched the first settling run on the same code. It produces no score, and an authored case never counts as a problem found in someone's own code.

## Onboarding

After a first sign-in, a short wizard asks what to practise, then returns the person where they were. A bar above each step shows **Signed in** as done, then the steps this account sees. An account that signed up with Google is offered GitHub first, with what LiCode reads listed beside the button. The topics step offers at most 30 topics. The tags of the person's repositories pushed in the last two years come first, most frequent first, under **In your repositories**. The tags LiCode's journeys use follow under **On LiCode**. The five most frequent start chosen. Its primary button names the destination, **Back to the case** or **Go to Home**, and is disabled until a topic is chosen. **Skip** leaves every step. Every page of the wizard keeps one headline and one line of text.

## Home

Home answers what LiCode is before it asks for anything. A visitor with no saved work sees the audience, or their chosen topics in its place with an edit control, the proposition "Make the call before you know how it ended.", one sentence on how a round runs, and **Review this change**, the page's only primary action. A link to every journey sits under it. Beside them sits the opening of the next case in the featured journey. It shows twelve diff lines from just before its first edit in a white tool band, captioned by the case's title and a line naming the project, language and changed lines. A first visit ends with the journey band.

Once an owner has kept a call or recorded an investigation step, Home leads with a compact masthead and one Continue list instead. It holds every journey in progress apart from the featured one, with its count and a link to its next case, then every unfinished investigation with its stage and a resume link. The journey band follows.

The journey band introduces the featured journey with its destination, a mark for each case, a count such as "1/4 completed", the streak once there is one, and the next case. It leads with **Start the journey** as a secondary action for a first visit, **Continue with case n** as the primary action once a case is done, and the completed state once the journey is finished. A finished journey leads Home only until another remains unfinished.

The investigate card promises bounded checks whose results hold only for the path they exercise. It promises no duration, and nothing Home displays reveals a case's echo, Unwind or lesson. The caption makes no difficulty, time or personal-match claim.

## Sharing

A learner can share at two moments. After keeping a call on a case, the share icon beside the flag offers that case as a challenge. The post quotes the case's title, never a call or outcome, and links to the case, where a visitor starts fresh. After finishing a journey, **Share** posts that the learner finished it and how many cases it holds, with no score.

A learner who disagrees with a case reports it from the flag in the result's top-right corner. The flag adds no words to the result. Its dialog offers three reasons and a note. The reasons are that the record is wrong, that the case needs too much context, or something else, which requires the note. Each call holds one report, sending again replaces it, and the flag turns blue once a report is kept. An attempt past the per-case cap is stored nowhere, so it has no flag. Reports are read with `docs/case-reports.sql`.

A returning visitor can also share LiCode itself, with **Share LiCode** under Home's masthead or in the account menu. That post links to the homepage with the site's pitch, and a first visit shows no such button. The account menu opens the options in a dialog, because a menu can't open a second menu.

A phone opens the system share sheet. Other browsers get **Post on LinkedIn**, **Post on X**, **Copy link** and **Copy post**. Nothing contacts another site until the learner picks one, and no third-party script loads. Every shared link carries `utm_source`, `utm_medium=share` and `utm_campaign` for analytics. LiCode stores nothing about shares, and the shared page shows nothing about the sender.

## Journeys

Home shows the unfinished journey the learner last answered in, or else the unfinished one closest to their topics and GitHub tags, and links to the others. Journeys lists every journey with its destination and how many cases it holds. Entering one opens its first case the learner has not called. A journey's page, its band and every payload name only the cases the learner has completed and the one waiting, and count the rest, and About is the one page that lists every case. Each case opens with its title and a situation of at most two sentences on the left, the project and its facts in one quiet row on the right, and a short diff below, with its caller, requirement or other context one tab away. It asks no question in words. The code and the drawing sit as two panels on a deeper ground. The drawing shows the current step's words above its boxes, and the step's cited line carries a teal mark in the diff's gutter, or a teal dot on the tab that holds it. A case the curator has drawn shows its illustration beside the code from 1280px and under it below that. It steps through the code before and after the change one numbered step at a time, each step citing the line it depicts, and moves only when the learner steps or presses **Replay**. Under the code sits **Make your call**, which docks at the bottom of the screen until the reader reaches the end of the code. It opens a popover anchored to it, never a centred dialog, with the four ungraded directions on keys 1 to 4, each after a pictograph of its kind of move, an optional note and **Submit**. A number key opens it and chooses, Ctrl or Cmd with Enter submits, and Escape closes it and keeps the choice. A guest signs in at **Sign in to submit**, and the direction, the note and the opened tabs survive sign-in. Pictographs carry counts, kinds and states across the page: the facts under the title, the context tabs, the drawing's step dots, citations, source links, Unwind's outcome and event tabs, the lesson, and the progress count and streak. Each one has its words in a tooltip and for screen readers. Reference text, such as where a case came from, background reading or a tool's help, waits behind a quiet one-word button such as **Source** or **Background**, and opens in place when asked for. Colour names a role in both themes. Indigo asks for an action, teal points at code, such as a drawing's lit parts and every citation, and amber marks history, such as the journey breadcrumb, Unwind's dates and tabs, and the rule beside a quoted source. Submitting plays one brief submission of about 600 ms on the button. Then the call appears beside **What the project did**, or **What the requirement asks** for a case written for LiCode, at the same weight and with no verdict, followed by the echo of the call. Unwind follows, then the code. Focus moves to the comparison and the page keeps its place. With reduced motion nothing plays, and reopening a finished case shows the same order with nothing moving. Once Unwind has rendered, the case counts as completed and the day counts toward the streak. A case takes one call. After the last case the journey page shows the completion state and one next step.

**Cancel cleanly** follows one simplified asyncio service, `example/inference-service`, which the shield investigation also uses. `handler` calls `run_request`, `run_request` starts a `worker`, and the `audit` log records each request. Each case adds one topic to that picture, from `asyncio.shield` through fire-and-forget tasks, swallowed cancellation and `TaskGroup`, to shutdown order. Case 4 is a sound change.

**Where credentials go** follows how psf/requests decides which server receives a request's credentials. Its four cases adapt real pull requests, in order: the `.netrc` lookup by hostname, the redirect rules behind CVE-2018-18074, their default-port follow-up, and a shared SSL context that leaked client certificates. Case 3 is a sound change.

Five journeys hold one case each. They adapt changes from django/django, kubernetes/kubernetes, grpc/grpc-go and prometheus/client_golang, two of them in Go. Each unwinds through what followed the change, such as a benchmark that caught a regression, a revert, a regression test that arrived years later, or a refusal in review. A sixth journey of one, **Keys that cross tenants**, holds a caching change written for LiCode, whose checks open once the call is kept. A refused change unwinds through its reviews, so a dated event can be a review as well as a merge, release, break, disclosure or revert.

Unwind shows one event at a time. An adapted case unwinds through dated events from its history under the record's outcome, such as "Merged, then reverted", and a case written for LiCode through one undated event under "What this code does". Each event cites the lines it rests on, and a citation opens its tab and flashes the line. An event can draw an after-call scene, such as the path a client certificate takes, which is the only place a drawing marks a part as failing. Each source link is followed by the words it is quoted for, so a reader who never clicks still reads them. The last event names the case's lesson under **Worth keeping** and offers the next case. **About this case** says whether the case adapts a public change, with a link to the files it changed and what was simplified, or was written for LiCode, with the documentation it rests on.

Progress follows these rules, all in `app/case_progress.py`.

- Keeping a call stores it once per case. The page names each submission, so a repeated request returns the stored call and a double click records one. A second call on the same case is refused.
- A case completes once the page reports that its Unwind was shown. Refreshing before that report shows Unwind and reports it then.
- Journey progress counts completed cases, and no figure scores a call.
- A streak day is any local date with a completed attempt. The browser sends its IANA timezone with every request, each attempt keeps the date it was completed on, and the streak counts consecutive days ending today or yesterday. A missed day resets only the streak.

`docs/journey-stats.sql` reads starts, calls, completions, the directions chosen, opened context, time to the call, the stage reached before leaving, and drop-off by position straight from the database. A learner may take as long as they like over a call, and a time past two hours is stored as 7,200,001 ms, which reads as over two hours and sorts after every shorter time. LiCode has no admin screen.

## Patterns

`/patterns` sits under History and reports investigation counts only. It shows no percentages, ranks or targets.
