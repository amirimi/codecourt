# Product guide

An engineer arrives at Home and resumes unfinished work or starts an activity. In Practice they open a change, make a call on the case page, read the record on the reveal, and take the motif into their own repository on the carry screen. History and Patterns then read that work back. The second activity, Investigate, has its own [guide](investigation.md).

## Terms

A **case** is a real change with a known outcome. The outcome is one of reverted, hotfixed, CVE-linked, correctly rejected before merge, or merged with no known problem. A **motif** is the reusable reviewer thought that case teaches, and each case has exactly one. A **topic** is the domain the change operates in, and each case has one or more. A **carry** is the user looking for a motif in their own repository and saying whether they found one.

Cases are the substrate, motifs are the product, and carries are the only measurement that means anything outside this site.

Every screen must leave the engineer more capable at Monday's work within the session. Calibration therefore sits in a footnote, and the carry screen exists because a named motif is the only thing here that transfers to Monday.

## Navigation

The header names five places, and each nested route marks exactly one of them.

| Section | Routes | What it holds |
| --- | --- | --- |
| Home | `/` | For a first visit, what LiCode is and the opening of the next real change. Once there is saved work, unfinished work first with a resume link, then one entry into each activity and the last carry |
| Practice | `/archive`, `/items/:slug`, `/items/:slug/why`, `/items/:slug/reveal`, `/items/:slug/carry` | Historical changes with recorded outcomes |
| Investigate | `/investigate`, `/investigate/:case?investigation=<id>&run=<n>` | Authored cases, each with your latest investigation, and the workbench |
| History | `/history`, `/patterns`, `/checks/:id` | Activity from both paths, reflection, and kept checks |
| Team | none yet | The header's Team button, and the old `/team` address, say that team comparisons are releasing soon |

Settings sits behind the gear icon. `/checks` sends a bookmark to History, `/weekly` to Home and `/personal` to Patterns. Any unknown address shows a 404 page with links back into the app.

`app/activity.py` projects practice judgments, carries, investigations and kept checks into one set of entries. Home, History, Investigate and Patterns all read it, so every page describes the same work in the same words. The projection adds no table.

Home never redirects. A practice item left open is still remembered in the owner's `resume_path`, and Home shows it as a resume card. An investigation opened without an id resolves to your latest one for that case and replaces the address with its id. Reloads, bookmarks, back and forward then all land on the same investigation and run. Start over creates a new investigation, pushes its address, and lists the earlier one on the workbench, on Investigate and in History.

Practice and investigation results stay apart. Patterns reads practice against recorded outcomes and reads investigation as counts of predictions, skips, revisions, calls and kept checks. It counts how often a certain prediction matched the first settling run on the same code. Neither section produces a score, and an authored case never counts as a problem found in someone's own code.

## Home

Home answers what LiCode is before it asks for anything. A visitor with no saved work sees the audience, the proposition "Make the call before you know how it ended.", one sentence on how a round runs, and a "Review a real change" button. Beside them sits the opening of the next real change, its first twelve diff lines in a white tool band, with its repository and path and a line saying its outcome stays hidden until the call. Below come the four things one round gives you, then the two entries. A line computed from the fixture names the repositories and how many changes shipped clean, and a guest reads that work stays in this browser until they sign in.

Opening an item is not work yet. Once an owner has a practice call or a recorded investigation step, Home leads with a compact masthead and unfinished work instead. Each row names the activity, its provenance and outcome type, its stage, and a resume link to the exact investigation or practice step. Below it, one card enters Practice with the next historical change, and one enters Investigate with each authored case and your state in it. The last carry follows.

The practice card promises a call before the recorded outcome. The investigate card promises bounded checks whose results hold only for the path they exercise. Neither promises a duration, and nothing Home displays reveals an unjudged change's outcome, classification or motif.

## The case page

The case page is a main column and a persistent right rail. The main column holds the change and its context as tabs, in the same structure the investigation workbench uses. Change shows the diff, and Caller, Test, Issue thread and Change history show the authored context. `[` and `]` cycle the tabs, and every tab stays mounted.

The rail holds, in order:

1. The source tier and the elapsed timer.
2. **Reviewer findings**, a small set of authored machine findings plus one explicit silence line naming something the tool did not flag.
3. **Your call**, three equally weighted buttons answering to keys 1, 2 and 3.
4. Cited lines, once there are any.

Each finding shows its label always and its detail on click. The judgment records whether the reviewer opened any of them as `findings_read`, and the reveal uses it to say whether a dismissed finding was read or never opened. Opening a finding or a context tab before the call is recorded and never penalised. After the call, context stays readable and opening it is no longer recorded. The reveal's hindsight disclosure opens the same tabs.

## Making the call

The judgment controls are available on arrival. Opening a finding, opening a context tab and citing diff lines are all optional, and all three are stored with the locked judgment.

Locking a call keeps the diff on screen. The rail's call panel becomes the reason and confidence controls, and **See the outcome**, **Skip both** or Escape reaches the reveal in one action.

Confidence has five levels, stored as 1 through 5 and labelled Guessing, Leaning, Fairly sure, Confident and Certain. Keys 1 through 5 set it. LiCode shows no percentages anywhere, because that granularity is not worth a tap and invites a precision the sample cannot support. Confidence and the written reason are both optional, and neither blocks the reveal.

## The reveal

The reveal puts the collision first at equal weight. "You said: Merge." and "It was reverted six days later." are set in the same serif at the same size. Nothing about the two lines says which one you should feel bad about.

When the reviewer wrote a reason, the reveal then reads it back and diagnoses it. The section quotes what you wrote, then says where that reasoning held and where it did not. It names the finding you dismissed when the item authored one. The fixture authors this text per item and per decision.

Population percentages appear only at five responses. Smaller samples show counts and a low-sample message. The diff stays reachable behind one disclosure inside a white tool band.

A scoped run advances directly to the next unjudged item matching its URL filters. When the set is exhausted, the carry screen says so and offers to widen it. Keys 1, 2 and 3 lock the decision, Escape skips the optional reflection, and Enter moves forward.

## The carry

The carry screen follows the reveal and is the most important screen in the product. It restates the motif as a search of the user's own repository:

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

Difficulty may not appear before judgment, so the archive's `tier` is source fidelity, either `VERBATIM` or `EXCERPTED`. The numeric difficulty tier appears only on the reveal.

```text
/archive?topic=concurrency&topic=security&language=Go&tier=EXCERPTED
```

Every case, judgment, reveal, carry, next-item and archive link preserves this query string.

## Your stack

After the second completed item, the reveal offers an optional, dismissible `go.mod` or `requirements.txt` input. Submission returns the matched package names and a **Start a run from your stack →** action in place. It never interrupts or gates a judgment.

LiCode discards the raw manifest. It keeps only normalized direct-dependency names and their matching fixture package names with their owner. Settings shows that parsed list and can replace or clear it. Clearing it or choosing **Never ask again** keeps the reveal prompt dismissed for that owner.
