# Authoring cases

An author picks a change that passes the [selection tests](#choosing-a-case), writes its case folder, lists it in a [journey](#journeys), renders the [link preview cards](#link-preview-cards) again and restarts the app. A change that belongs to no larger story goes in a journey of its own. Adding a case or a journey requires no Python or React change.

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

An authored case is allowed for teaching a language rule a journey builds on, and it says so in its provenance. The 2026-10-11 audit applied these tests and deleted five cases that failed them.

## Journeys

Every case lives in its own folder under `app/fixtures/cases/`, named by its key, and the key is the case's address, `/cases/<key>`. A journey is a file under `app/fixtures/journeys/`, named by its key. `app/fixtures/journeys.yaml` lists the journeys in the order Journeys shows them, so adding a case or a journey needs no code change.

A journey file gives the `key`, `title`, a one-line `destination`, an `introduction` of about two sentences, the `service` parts every case reuses, the `topics` its cases show, and `cases` in the order the learner takes them. The title, destination and introduction describe the listed cases as a visitor meets them before a call, so they name no other change and no outcome. Every case belongs to exactly one journey. A journey's cases share one `language`. They share one `repository` too when the journey names `service` parts, and may come from several when `service` is empty, which leaves the service figure off its page.

A journey's key is its address and is never reused. To merge or rename a journey, delete its file, take its key off the list, and add the key to `moved` in `journeys.yaml` with the journey that holds its cases now. Its old address then answers a permanent redirect. Startup refuses a move from a journey still listed or to one that is not.

A journey names at least one topic as a canonical tag, the same tags people's repositories yield, such as `python`, `asyncio` or `http-client`. Home leads with the unfinished journey that shares the most tags with the learner, and a person without GitHub picks from the tags journeys use. Startup refuses a tag that is not in GitHub's topic format, a stop word, or an alias, and names the canonical form, so `golang` fails with a message naming `go`. Prefer the tag people already use on GitHub for a subject, because only matching tags connect a journey to a person. Tags also decide which journey follows a finished one, and a tag few journeys carry counts most, so name the specific subject as well as the broad one.

Each case folder holds `case.yaml`, plain source files and a `sources/` folder. The author writes the code before and after the change, and the server builds the diff. The learner reads the change, chooses one of two to four directions and keeps the call, and the case then unwinds. The example shows one direction and one event.

```yaml
key: shield-keeps-worker
repository: example/inference-service
language: Python
title: Shield the model worker while a request waits
topic: Shielding the worker
lesson: A shielded task survives its caller's cancellation.
area: Cancellation
situation: Generation is expensive, so this change keeps the worker going if the request that started it is cancelled.
files:
  - {path: service/inference.py, before: inference.before.py, after: inference.after.py}
views:
  - {key: caller, label: Caller, path: service/handler.py, file: handler.py}
directions:
  - key: carry
    label: Carry the shield
    detail: Keep the worker going after its request is cancelled.
    echo: The worker then runs on with nobody waiting for it, which breaks C1.
unwind:
  - title: The worker outlives its request.
    text: "`asyncio.shield` stops the request's cancellation from reaching the task."
    cites:
      - {path: service/inference.py, side: new, text: "return await asyncio.shield(task)"}
    sources:
      - label: asyncio.shield in the Python documentation
        url: https://docs.python.org/3/library/asyncio-task.html#asyncio.shield
        file: asyncio-shield.txt
        quote: From the point of view of something(), the cancellation did not happen.
provenance:
  kind: authored
  note: Built to exercise one cancellation path, and it reconstructs no incident.
  reference_label: asyncio.shield in the Python documentation
  reference_url: https://docs.python.org/3/library/asyncio-task.html#asyncio.shield
```

### Prose

A journey case asks no question in words, because its title, code, drawing and directions carry the decision. Every piece of prose beside the code holds at most two sentences, and startup refuses a third. That covers the `situation` in at most 120 characters, the `lesson` in at most 200, each `echo`, an event's `text` and `aside`, and a step's `text`. A sentence ends at a full stop, question mark or exclamation mark followed by a space and a capital letter or a backtick, outside inline code.

These limits and the sentence rule live in `app/case_contract.py`, the case contract, at case format 1. The loader and the curator both read them from there. A change to the contract that an existing case would fail must raise `CASE_FORMAT`, and the curator refuses a format it does not support.

An optional `context` of at most three sentences and 400 characters says what the code is for and how callers reach it. It shows under the situation, before the call, for a reader new to the project. The curator writes one for every case it makes, and a hand-written case may leave it out.

### Directions

A case offers two to four directions, and none is graded. `carry` and `keep` are always among them, for carrying the change as proposed and keeping the original behaviour. `narrow`, a narrower version of it, and `hold`, holding for something else, are optional. A curated case uses `hold` for a participant's concrete request, or for asking for a change before the merge. Each key names the direction's pictograph, so startup refuses any other. A `label` names the direction in at most 40 characters and a `detail` adds one line in at most 90. Neither may name the failure, because the page shows failing paths only after the call. The `echo`, at most 200 characters, compares the direction with what happened, or with what the code does for a case written for CodeCourt. Only a kept call sees it. Number keys choose in the order the directions are listed.

`taken` names the direction the comparison sets beside the reader's call. For an adapted case it is where the project ended up by the record, so a change merged and later reverted takes `keep` or `narrow`, and Unwind tells how it got there. For a case written for CodeCourt it is the direction that meets the requirement, and where two do, the one closest to the proposed change. Startup refuses a case without it or with a key none of its directions has. The curator writes `carry` for a change it shows as merged, and `hold` for one it shows as a reviewer saw it before asking for a change.

### Unwind

`unwind` lists the events the case unwinds through after the call. An adapted case lists one or more events from its history, each with a `date`, in date order. Each dated event names what happened in `kind`, one of `reviewed`, `merged`, `released`, `broke`, `disclosed` or `reverted`, and its tab shows that kind's pictograph. A change that never merged unwinds through its `reviewed` events. A case written for CodeCourt lists exactly one undated event that says what its code does. When there is more than one event, each needs a `tab` of at most 32 characters for the row of dated tabs. A `title` holds at most 60 characters, a `text` at most 320 and an optional `aside` at most 240. The last event is followed on the page by the chosen direction's echo and the lesson.

`cites` names the lines an event rests on. A diff citation names a `path` and `side`, and its text must appear exactly once on that side and inside the diff. A view citation names a `view` key instead, and its text must appear exactly once in that view. A prose view, such as a requirements note, renders without line numbers, so a citation names only a code view. Citations name a line by its exact text, so line numbers never drift when the code is edited.

### Sources

Every event quotes one or more sources. A source gives a `label` of at most 60 characters, such as "Issue 6726" or "Release notes", an HTTPS `url`, the `file` it was saved to, and a `quote` of at most two sentences and 320 characters. The page shows the quote right after its link, so a reader who never clicks still reads the source's words. A context view's pictograph comes from what it holds: prose, tests, an interpreter session whose first line starts with `>>> `, code from a library outside the change's top-level package, or the project's own code. The link's pictograph comes from its URL, as an issue, a pull request, release notes, an advisory or documentation, so a label never starts with "Read", and startup refuses one that does.

The app cannot reach GitHub or any other site when it starts, so save the source's text under the case's `sources/` folder when you write the quote. Keep a contiguous excerpt of the issue body, comment, release notes or documentation page, exactly as published, and name the file after its source, such as `issue-6726.md` or `HISTORY.md`. Startup reduces markdown links to their words, reads reStructuredText's double backticks as single ones, collapses whitespace on both sides, and refuses a quote its file does not contain. A quote may span the source's line breaks. Copy curly quotes and apostrophes as the source prints them.

### Illustration

A case may carry an illustration the curator draws for it, and a case without one reads complete. The rules of thumb for what a drawing shows are in [Illustrating a case](illustrating.md). The [illustrator](../illustrator/README.md) drafts drawings with the model under those rules and opens a pull request for review. The curator draws one SVG, names its parts, then writes the scenes that step through it. The page shows the before-call scenes beside the code, and each after-call scene inside the one Unwind event that names it as its `scene`.

```yaml
illustration:
  file: illustration.svg
  label: How a verify=True request reaches its TLS context, from the Requests adapter through urllib3 to the server
  scenes:
    - key: after
      label: After the change
      when: before_call
      hide: [ctx-own]
      steps:
        - title: Every `verify=True` request is handed that context.
          text: The adapter puts the same context into each request's `pool_kwargs`.
          cite: {path: src/requests/adapters.py, side: new, text: "pool_kwargs[\"ssl_context\"] = _preloaded_ssl_context"}
          lit: [r1, r2, w-r1, w-r2, adapter]
```

Draw only shapes, text, groups and arrow markers, and give each part the page lights an `id`. Allowed elements are `svg`, `g`, `rect`, `line`, `path`, `polyline`, `polygon`, `circle`, `ellipse`, `text`, `tspan`, `title`, `desc`, `defs` and `marker`. Allowed attributes are geometry, ids, `class`, `transform`, `viewBox`, `text-anchor`, `dominant-baseline`, `marker-end`, `role` and `aria-*`. A drawing names no colour and no font. A part's class is `node`, `label`, `detail`, `wire` or `wire-head`, and the page colours each in both themes. Startup refuses anything else, including `style`, `fill`, links, scripts and a DOCTYPE, and refuses a drawing past 24 KB.

Class a part `after-call` when it would hint at the failure, such as a label naming a client certificate. The page shows the drawing without those parts before the call, and after it each one stays out of sight until a step lights it or marks it failing. A before-call scene may not light or hide them, and no before-call step may mark a part failing.

`when` is `before_call` or `after_call`, and a case needs at least one before-call scene. A scene's `label` is at most 32 characters, its `hide` lists the parts it leaves out, and it holds one to six steps. A step's `title` is at most 60 characters and its `text` at most 160. Its `lit` and `warn` list the parts it lights and marks failing, and say its whole state, because steps are not cumulative. Every step cites one line, as an event does. Each after-call scene belongs to exactly one event.

`topic` names the case on the journey page before an answer. `lesson` is the habit the last event offers once the learner has kept a call, and `area` labels the case where it is introduced.

Backticks in the `situation`, the `context`, a direction's `label`, `detail` and `echo`, an event's `text` and `aside`, a quote, `lesson` and `note` render as code.

`provenance.kind` is `adapted` or `authored`. An adaptation gives `source_label`, `source_url` and a `note` saying what the original did and what the case simplified. `source_url` is the GitHub pull request, and **About this case** links to its changed files. Link a change you have read, and never claim an incident, an outcome or an author the source does not show. An authored case gives `reference_label` and `reference_url` for the documentation it rests on.

An adapted case also carries a `record` of what became of the real change, and an authored case carries none. Unwind names its outcome as its heading and shows the date the history was last checked.

```yaml
record:
  outcome: merged_then_fixed
  base: dd754d13de250a6af8a68a6a83a8b4419fd429c6
  reviewed: 857e9b7ac20c3accf4cc328f594aecb8b6a644a6
  checked_through: 2026-09-21
  review_notes:
    - {date: 2018-06-29, summary: "A reviewer asks to keep the same-host upgrade.", url: "https://github.com/psf/requests/pull/4718#discussion_r199226444"}
  later:
    - {date: 2018-10-29, summary: "The follow-up fix lands.", url: "https://github.com/psf/requests/commit/ea9436a5d6a5934a906e91202349aabf9af75d15"}
```

`outcome` is `merged`, `merged_then_fixed`, `merged_then_reverted`, `revised_before_merge`, `closed_by_maintainer`, `superseded` or `abandoned`. `revised_before_merge` marks a change shown as a reviewer saw it, whose author changed it before it merged. `base` is the commit the change applied to and `reviewed` is the revision the case shows, each as 40 hex characters, so anyone can rebuild the excerpt. `checked_through` is the date the history was last read. `review_notes` and `later` are for authors and stay out of the page, and they are where an author gathers the history before writing its events.

When a case's Unwind claims a behaviour of its code, add `evidence/check.py` to its folder. Its `run(case)` executes the case's own before and after files and asserts what Unwind says. `tests/test_journey_evidence.py` runs every script and fails if a listed case lacks one.

The app loads every case and journey when it starts and refuses to start unless each case offers two to four directions with unique keys, `carry` and `keep` among them, each within its limits and with an echo. Every event must have a source, every quote must appear in its saved source, and every citation's text must appear exactly once where it points. An adapted case's events must be dated and in date order, an authored case must have exactly one undated event, and every link must use HTTPS. Startup also refuses a field it does not know, such as a leftover `hint` or `answers`, a changed file that is the same in both versions, a case folder that no journey or two journeys list, a journey file `journeys.yaml` leaves out, a journey whose cases name two languages, or two repositories when it has a service, a `moved` entry that breaks the rules above, and an illustration that breaks a rule under [Illustration](#illustration).

After adding a journey or adding or reordering cases, update the `members` list in `journey_summary` and the `positions` list in `dropoff_by_position` in `docs/journey-stats.sql`. A test fails until they list every journey and case in order.

## Search copy

Every case and journey needs an entry in `app/search_copy.yaml`, and the app refuses to start without one. A title has at most 60 characters and never names an outcome, because the browser tab shows it before a call. A description has at most 155 characters and may. A case whose repository is made up never names its source in the title. Every CVE, pull request number and version must appear in the case's `case.yaml` or saved sources.

The curator does not write this copy. Add it in the same change as a delivered case.

## Language pages

`app/language_pages.yaml` holds the guide and the themes of `/python-code-review` and `/go-code-review`. A journey appears on its language's page under the first theme that names one of its `topics`, and otherwise in the closing group, so a new journey needs no edit there. A new language needs an entry in that file, its key in `app/language_pages.py`, `app/search_copy.yaml` and `frontend/src/screens/LanguageScreen.tsx`, and a route in `frontend/src/App.tsx`.

## Link preview cards

Every case and journey has a link preview card, and so does the site. `app/link_preview.py` builds each card from what the page shows before an answer, and names its image after a digest of the card. Changing a title, a destination, or the opening lines of a change therefore changes an image name. The site card takes its dates from the Unwind of `shared-ssl-context`, so changing an event's date there changes it too. `tests/test_link_preview.py` fails until the images are rendered again:

```sh
docker compose exec -T app python -m app.link_preview > /tmp/cards.json
cd frontend
node scripts/render-og.mjs /tmp/cards.json
```

The script draws every card from `frontend/og/card.html` into `frontend/public/og/`, removes images no card names, redraws the icons and `docs/assets/logo/symbol-512.png` from `frontend/public/favicon.svg`, and draws the site card at GitHub's size into `docs/assets/repository-preview.png`. A change to the template's look needs `TEMPLATE_VERSION` in `app/link_preview.py` raised, so every image gets a new name and crawlers fetch it again.

## Reload after editing

The fixture directory is mounted read-only into the running app container. Cases and journeys are read once at start, so `docker compose restart app` loads an edit. For a completely fresh PostgreSQL volume, run `docker compose down -v` followed by `docker compose up --build`.
