# Authoring practice items

An author picks a change that passes the [selection tests](#choosing-a-case), adds its motif if it is new, then the item, its code excerpts and one team call row, and finally reseeds. [Tracks](#tracks) live in their own folders and load when the app starts. Everything lives in `app/fixtures/items.yaml` under three top-level keys, `motifs`, `team` and `items`. Adding any of them requires no Python or React change.

## Motifs

A motif carries the carry, so it is authored once and shared by every item that teaches it.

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

`weight` is `likely` or `subtle`. The seeder assigns `sort_order` from the position in this list.

## The featured change and introductions

Exactly one item sets `featured: true`. Home opens with the first lines of its code while the visitor has not judged it, unless another item scores higher against their profile, as [accounts](accounts.md) describes. It also wins a tie at the highest score. Choose it for how approachable it is. Never choose it by outcome. Seeding refuses a fixture with no featured item or with more than one.

An item's optional `introduction` is how Home, the archive and the review page present it. It has four fields.

| Field | Content | Limit |
| --- | --- | --- |
| `question` | The decision the reader makes, as a question | 120 |
| `situation` | One or two neutral sentences, ending with what the reader decides | 400 |
| `area` | A short subject, such as `HTTP redirects` | 40 |
| `background` | What a reader should already know | 160 |

None of them may mention the outcome or the intended finding. An item without an introduction is shown with its title, purpose and first topic, and no background. The language, file count and changed lines always come from the item itself.

## Choosing a case

A case must be decidable from the code it shows. An author checks five tests before writing one.

| Test | A case fails when |
| --- | --- |
| Decidable from the code | Deciding needs project history, what the maintainers intended, or domain knowledge beyond the diff and its code views |
| Transferable | The lesson can't be written without naming the project |
| Plausible to approve | A careful reviewer would spot the flaw at once |
| Settled | No revert, follow-up fix, advisory or long quiet history settles the outcome |
| Small | The diff runs past about 40 changed lines, or the case needs more than three code views |

Sources rank by how much they teach, strongest first:

1. A change that introduced a bug and that maintainers approved, found by tracing back from its fix
2. A change reverted or fixed within weeks
3. A clean change that stayed in place for at least a year
4. A security or bug fix, whose framing as a fix hints at the answer
5. A pull request the maintainers rejected, whose outcome often rests on taste or project policy

An authored case is allowed for teaching a language rule a track builds on, and it says so in its provenance. The 2026-10-11 audit applied these tests and deleted five cases that failed them.

## Items

One item is one block under `items`. A full item carries `id`, `slug`, `sort_order`, `repository`, `version_context`, `title`, `purpose`, `language`, `topics`, `tags`, `tier`, `difficulty_tier`, `classification`, `outcome`, `explanation`, `commit_url`, `provenance_label`, `outcome_url`, `outcome_link_label`, `comparison_note`, `featured`, `context_cards` and `files`, and optionally an `introduction`. Context cards are code, described [below](#context-cards). The example below shows the fields that drive findings and the outcome's diagnosis.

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

`names_outcome` marks a finding that names the problem the record later confirmed. It stays on the server. This item sets it nowhere because the tool said nothing about ordering, and `silence` records that gap.

`diagnosis.finding` names the finding a reviewer dismissed, or is `null` when the tool was silent. When it is set, the outcome appends one sentence saying which finding raised the problem and whether the reviewer had opened it. Each of the three decisions gets its own `held` and `missed` text.

## Context cards

Each item shows one to three context cards, and every card is a verbatim excerpt from its repository at the reviewed commit. A card never summarises in prose. The excerpt lives in `app/fixtures/items/<slug>/`, and the card names it:

```yaml
    context_cards:
      - key: caller
        label: Caller
        path: django/http/multipartparser.py
        language: Python
        file: multipartparser.py
        from_line: 718
        lines_url: https://github.com/django/django/blob/9aabe7eae3eeb3e64c5a0f3687118cd806158550/django/http/multipartparser.py#L718-L754
```

Fetch the file at the commit, for example from `https://raw.githubusercontent.com/<repo>/<commit>/<path>`, and keep one contiguous range of it. Trim only at the ends. `lines_url` ends in exactly the range shown, so a reader can check the excerpt against its source. `language` is `Go` or `Python`.

## Team

The seeder writes these rows as real practice calls, which start every item's response counts.

```yaml
team:
  cohort: payments-platform
  name: Payments platform
  engineer_count: 9
  calls:
    - item: kubernetes-bounded-event-workers
      decisions: [merge, merge, need_context, merge, request_changes, merge, merge, merge, need_context]
```

Each list has one decision per engineer, and index `n` is always the same engineer. The seeder writes nine deterministic owners tagged with the cohort and one judgment per decision. Those rows also join the corpus-wide response counts, so the outcome's population figures start above the five-response threshold. Seeded rows carry no confidence and a zero duration, and no screen reports team timing.

## Diff bodies

Each `diff` is a standard unified-diff body of hunk headers plus lines prefixed with a space, `+` or `-`. Take the output of `git diff -U12 -- <path>` and remove the `diff --git`, `---` and `+++` headers, because the backend restores them before parsing and delivery. Hunk counts must match the body. Wider source context gives the reviewer useful regions to expand.

## What startup enforces

`app/seed.py` refuses the fixture unless all of these hold:

- Every motif has a unique key, a `command`, and at least one hit with a known `weight`.
- Every item's `id`, `slug` and `sort_order` are unique across the corpus.
- `classification` is `defect`, `clean`, `rejected` or `unresolved`, `tier` is `VERBATIM` or `EXCERPTED`, and `difficulty_tier` is 1, 2 or 3.
- Every item names a motif that exists and uses one or more known topics.
- Every item carries one or more unique `tags`, each a canonical tag such as `go`, never an alias such as `golang`. Suggestions match them against a person's profile, and **On LiCode** offers them. `topics` stays LiCode's own vocabulary for the archive filter and the case introduction.
- Every item shows one to three uniquely keyed code cards. Each card's excerpt file exists and is not blank, and its `lines_url` ends in exactly the lines it shows. A card with any other field, such as prose `content`, is refused.
- Every item carries between one and six findings with unique keys, and a non-empty `silence`.
- `diagnosis` has a non-empty `held` and `missed` for every decision, and its `finding` is one the item carries.
- `commit_url` and `outcome_url` use HTTPS.
- Every item lists at least one changed file, each path once, with a diff the review page can render.
- The team has more than one engineer, every item has one team call row, and each row has one known decision per engineer.
- Between 30% and 50% of items are `clean`.

An `unresolved` item also needs `argument_for` and `argument_against`, which the outcome shows. Startup leaves those two fields unchecked.

When an item's content changes after people have answered it, add a dated `correction` saying what changed. The outcome shows it under the outcome line, so earlier calls read against the version their author saw.

## Tracks

Every case lives in its own folder under `app/fixtures/cases/`, named by its key, and the key is the case's address, `/cases/<key>`. A track is a file under `app/fixtures/tracks/`, named by its key. `app/fixtures/practice.yaml` lists the tracks in the order Practice shows them, so adding a case or a track needs no code change.

A track file gives the `key`, `title`, a one-line `destination`, a two-sentence `introduction`, the `service` parts every case reuses, the `topics` it teaches, the `next_step` the completion state offers, and `cases` in the order the learner takes them. Every case belongs to exactly one track, and a track's cases share one `repository` and one `language`.

A track names at least one topic as a canonical tag, the same tags people's repositories yield, such as `python`, `asyncio` or `http-client`. Home leads with the unfinished track that shares the most tags with the learner, and a person without GitHub picks from the tags tracks use. Startup refuses a tag that is not in GitHub's topic format, a stop word, or an alias, and names the canonical form, so `golang` fails with a message naming `go`. Prefer the tag people already use on GitHub for a subject, because only matching tags connect a track to a person.

Each case folder holds `case.yaml` and plain source files. The author writes the code before and after the change, and the server builds the diff. The example shows one of the case's three answers.

```yaml
key: shield-keeps-worker
repository: example/inference-service
language: Python
title: Shield the model worker while a request waits
topic: Shielding the worker
lesson: A shielded task survives its caller's cancellation.
area: Cancellation
situation: Generation is expensive, so this change keeps the worker going if the request that started it is cancelled.
question: The client disconnects after the worker starts. What does this change do?
hint: "Ask what `asyncio.shield` protects, and from which cancellation."
files:
  - {path: service/inference.py, before: inference.before.py, after: inference.after.py}
views:
  - {key: caller, label: Caller, path: service/handler.py, file: handler.py}
answers:
  - key: keeps-running
    label: Request changes. The worker keeps running after its request is cancelled.
    correct: true
    result: Good catch. That worker would keep running.
    explanation: "`asyncio.shield` stops the request's cancellation from reaching the task."
    cites:
      - {path: service/inference.py, side: new, text: "return await asyncio.shield(task)"}
provenance:
  kind: authored
  note: Built to exercise one cancellation path, and it reconstructs no incident.
  reference_label: asyncio.shield in the Python documentation
  reference_url: https://docs.python.org/3/library/asyncio-task.html#asyncio.shield
```

Every answer's `label` opens with a review verdict, `Approve.`, `Request changes.` or `Need more context.`, so choosing an answer reads as a review. `topic` names the case on the track page before an answer. `lesson` is the habit the result offers once the learner has answered, and `area` labels the case where Practice introduces it.

Backticks in `question`, `hint`, `explanation`, `lesson`, `note` and a record's `summary` render as code. A citation names a line by its exact text on one side of the change, so line numbers never drift when the code is edited.

`provenance.kind` is `adapted` or `authored`. An adaptation gives `source_label`, `source_url` and a `note` saying what the original did and what the case simplified. `source_url` is the GitHub pull request, and the result links to its changed files. Link a change you have read, and never claim an incident, an outcome or an author the source does not show. An authored case gives `reference_label` and `reference_url` for the documentation it rests on.

An adapted case also carries a `record` of what became of the real change, and an authored case carries none. The result shows its outcome, summary and evidence links under **What happened in** the case's repository, after the answer's own explanation. The record never decides which answer is correct.

```yaml
record:
  outcome: merged_then_fixed
  summary: "Merged on 2018-09-14 and released in Requests 2.20.0. Issue 4850 reported the regression, and 2.20.1 fixed it."
  base: dd754d13de250a6af8a68a6a83a8b4419fd429c6
  reviewed: 857e9b7ac20c3accf4cc328f594aecb8b6a644a6
  checked_through: 2026-09-21
  evidence:
    - {label: psf/requests pull request 4718, url: "https://github.com/psf/requests/pull/4718"}
  review_notes:
    - {date: 2018-06-29, summary: "A reviewer asks to keep the same-host upgrade.", url: "https://github.com/psf/requests/pull/4718#discussion_r199226444"}
  later:
    - {date: 2018-10-29, summary: "The follow-up fix lands.", url: "https://github.com/psf/requests/commit/ea9436a5d6a5934a906e91202349aabf9af75d15"}
```

`outcome` is `merged`, `merged_then_fixed`, `merged_then_reverted`, `closed_by_maintainer`, `superseded` or `abandoned`. `base` is the commit the change applied to and `reviewed` is the revision the case shows, each as 40 hex characters, so anyone can rebuild the excerpt. `checked_through` is the date the history was last read. `review_notes` and `later` are for authors and stay out of the page. Every evidence link needs a label and an HTTPS URL.

When a case's explanation claims a behaviour, add `evidence/check.py` to its folder. Its `run(case)` executes the case's own before and after files and asserts what the explanation says. `tests/test_track_evidence.py` runs every script and fails if a listed case lacks one.

The app loads every case and track when it starts and refuses to start unless each case has exactly three answers with unique keys and exactly one correct, every answer opens with a review verdict and cites at least one line, every citation's text appears exactly once on its side and inside the diff, every changed file differs between its two versions, and every link uses HTTPS. It also refuses a case folder that no track or two tracks list, a track file `practice.yaml` leaves out, and a track whose cases name two repositories or two languages.

After adding a track or adding or reordering cases, update the `members` list in `track_summary` and the `positions` list in `dropoff_by_position` in `docs/track-stats.sql`. A test fails until they list every track and case in order.

## Link preview cards

Every case, track and authored investigation has a link preview card, and so does the site. `app/link_preview.py` builds each card from what the page shows before an answer, and names its image after a digest of the card. Changing a question, a title, a destination, the opening lines of a change or the featured item therefore changes an image name, and `tests/test_link_preview.py` fails until the images are rendered again:

```sh
docker compose exec -T app python -m app.link_preview > /tmp/cards.json
cd frontend
node scripts/render-og.mjs /tmp/cards.json
```

The script draws every card from `frontend/og/card.html` into `frontend/public/og/`, removes images no card names, and redraws the icons from `frontend/public/favicon.svg`. A change to the template's look needs `TEMPLATE_VERSION` in `app/link_preview.py` raised, so every image gets a new name and crawlers fetch it again.

## Reload after editing

The fixture directory is mounted read-only into the running app container. Tracks are read once at start, so `docker compose restart app` loads an edited track. After saving `app/fixtures/items.yaml`, reload the fixture without rebuilding:

```sh
docker compose exec app python -m app.reseed
docker compose exec app python -m app.reseed --discard-activity
```

The first form refuses while any guest or account has saved activity, because removing an item would remove calls on it. The second also deletes every owner, account and credential, and production refuses it. For a completely fresh PostgreSQL volume, run `docker compose down -v` followed by `docker compose up --build`.
