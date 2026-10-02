# Pending-change investigation

The engineer opens an authored case, predicts or skips, runs checks as often as they like, may edit and revise, makes a call bound to the code it covers, and keeps one run as a check. The kept check reopens at `/checks/<id>`, links back to its investigation and run, reproduces on demand, and exports as JSON and as a runnable Python file.

![The workbench at 1280x720 after an edit was restored, with the earlier Merge call waiting for reaffirmation](assets/investigation/journey-05-reaffirm-720.png)

## The workbench

The engineer opens a case from Investigate or Home, reads the change and its context, and records a prediction or skips it. Each run executes the case's harness in a fresh Python interpreter in the engineer's browser and appends an observation. The engineer may revise their expectation, edit the reviewed function to try a variant, and run again before making a call.

The left column holds what is being examined, which is the question, the code, the checks and the observation. The right column holds the engineer's reasoning, which is a next-step line, the expectation, the call, and earlier or kept work. Below 768px the prediction moves up under the question, and a sticky bar jumps between Code, Evidence and Call without unmounting anything.

- **Code views.** Change and each case view stay mounted. `[` and `]` cycle views, and arrow keys move within the tab list.
- **Prediction.** The engineer picks one of the case's answers, one of which is always "Can't tell yet", with an optional confidence label and note. It is accepted once, before the first run, and names the snapshot it was made on. Running without one offers "Skip and run", which records an explicit skip. Once recorded, the prediction collapses to a one-line summary that expands, and revisions collapse to a count with the latest answer. Each revision names the run it followed and its snapshot. A prediction made on earlier code keeps a visible warning, and an observation of different code names that difference and leaves the prediction uncompared.
- **Evidence.** The checks sit directly above the observation they produce. Each observation shows the case's rows for both versions, the claim's status with its scope, and the code that run executed beside the result, so the relevant code stays in view at 720px. The runtime, command, limits, duration and per-version trace sit under **Details**. A warning that a run describes earlier code or another runtime stays visible above the result.
- **Observed, intended, decided.** Three separate lines hold the latest settling observation on the current code, the case's requirement, and the engineer's call. The engineer chooses a call and an optional reason, then presses **Submit call**. A guest sees **Sign in to submit**, and the prepared call is kept in this browser through sign-in. The requirement link and the question's **View caller** link select that view and bring it into sight.
- **Next step.** One line names the next useful action. When that action is a single step, such as keeping a run or reaffirming a call, the line carries the button for it.

## Calls cover the code they were made on

A call is recorded with the snapshot, comparison, harness and interpreter it was made against, and with the runs current at that moment. It counts as the current call only while all four still match. After an edit, a harness change or an interpreter change, the call stays in history and the call panel offers **Reaffirm** or **Choose again**. Until one of them is used, nothing treats the call as approval of the new code. Restoring the exact source a call was made on makes that call current again, the same rule runs follow. Runs that arrive after a current call on the same code are named, and the call stays current.

A kept record carries only the call that covers the kept run's code, plus every other call listed as history with the code it covered. Calls recorded before this binding existed get their snapshot from the edit log, which is exact, and their harness and interpreter from a run on that snapshot before the call. Where no such run exists, they are labelled unknown and need reaffirming. Kept records frozen before the change are never rewritten. Their page reads the event log and reports one of five findings.

| Finding | Meaning |
| --- | --- |
| Covers | Made on this code, with a known and matching harness and interpreter |
| Other code | Made on a different snapshot |
| Other context | Made on this code, but the recorded harness, comparison or interpreter differs |
| Same code, unknown context | Made on this code, and its harness and interpreter were never recorded |
| Unknown | The call cannot be found in the log |

## A command must match what the engineer saw

Every investigation payload carries a view, which is the last event position plus the snapshot, comparison, harness and interpreter shown. The page sends that view with each command, and `admit` compares it under the investigation lock before anything runs or is recorded.

| Command | Must be unchanged |
| --- | --- |
| Predict, skip, revise, call, keep | The identity and the event position, because these record what was seen |
| Edit, run | The identity, because these act on the code shown |
| Reproduce | Nothing, because it addresses a frozen record |

A harness or runtime change fails the comparison even though it appends no event. A run is compared twice, when the page asks for its script and again when it records the result, so a stale page runs nothing. A mismatch returns 409 with the reasons and the current state. The page then shows a banner naming what changed and keeps the note, choices and draft the engineer entered. The page changes only when the engineer chooses "Show the current state", and it never resends a command for them.

![A page made stale by another tab](assets/investigation/journey-08-conflict.png)

## Responses belong to the page that sent them

The workbench numbers each visit to an investigation, including a return to one seen before or a change of owner. It also gives every request a ticket in the order it was issued. Loads are TanStack queries keyed by owner, visit and refresh, and they never refetch in the background. Commands are mutations that never retry.

Page loads, command results and "Show the current state" all reach the page through one admission check in `useInvestigation`. A response is shown only while its visit is current and the workbench is open. It must also describe the requested investigation, and its event sequence must be at least the one on screen. A load's error is shown only while no later-issued response has been admitted, and only the latest load of a visit can settle its data, error or loading state.

A command result from an earlier visit leaves the page alone. If it concerns the investigation requested now, including one still loading, the page reloads it. A command counts as applied while its visit is current, and run selection, address changes, focus and status text run only then.

A run belongs to the visit that started it. Leaving the investigation or changing owner while its script executes stops the run, and nothing is recorded. Once the page has sent the result, aborting that request leaves the server recording it, so reopening the investigation shows the run. A result is labelled fresh only when this visit just executed it, keyed by the run's unique id.

## The two authored cases

Each case lives in `app/fixtures/<case>/` with its sources, views, requirement and harness, and in `app/cases/<case>.py` with its edit policy, interpretation, observation rows, trace lines and regression tests. Shared code names none of these. A diff selected from a local repository would enter through `AuthoredCase.tree` and `snapshot_identity` in `app/cases/model.py`.

| | Cancellation | Tenant profile cache |
| --- | --- | --- |
| Change | `run_request` awaits `asyncio.shield(task)` | `get_profile` caches by user id |
| Comparison | awaits the task directly | reads the store every time |
| Question | Is the worker cancelled when the request is? | Does each tenant receive its own profile? |
| Requirement | C1, owned work is cancelled first | T1, a profile goes only to its tenant |
| Check that cannot settle it | Normal completion | One tenant asks twice |
| Check that can | Cancel after the worker starts | Two tenants, same user id |

A run settles the claim only when the case's settling check observed the proposed version. Harness failures, versions that did not finish, and code that raised before the question was exercised leave it unresolved and say why. Both comparisons are sound implementations, and both non-settling checks report that they do not separate the versions.

## Evidence identity and staleness

Every run records the reviewed tree identity, the comparison identity, the harness digest, and the interpreter and runtime that reported the observation. The reviewed tree is the reviewed file plus the case's caller. A run is current only while all four match. Earlier evidence stays readable, is marked, and cannot be kept. Every run is labelled with where it was observed, such as "Observed in your browser · Pyodide 314.0.7 (CPython 3.14.2)". A run this visit just recorded adds "fresh" and its duration, and a run loaded from the database adds "recorded" and its time. No model output appears anywhere in an investigation.

Runs, kept records and calls from before browser execution read "Observed on the LiCode server" with the CPython version that ran them. They count as evidence from another runtime, because the fidelity suite covers 36 scripts and owners' logs hold saved edits it never ran. They read as earlier evidence and cannot be kept, and calls made against them ask for Reaffirm or Choose again. History says such a call "was made in another runtime".

## Drafts, reload and leaving

An unsaved edit is a draft. It is stored in this browser's local storage for its owner and investigation, labelled "Draft · not saved · not run" in the editor, and shown as an "Unsaved draft" banner above the saved code after a reload or a return. A draft never runs and never appears in a run's code.

Escape closes the editor and keeps the draft. Discard deletes it. Reloading or closing the tab with the editor open and changed triggers the browser's leave warning. Navigating inside the app keeps the draft for the banner.

The editor stays editable while a snapshot saves. Every change is a new revision, and a save remembers the investigation, revision and text it submitted. When the save succeeds with nothing typed since, the editor closes and the draft is removed. Text typed during the save stays open in the editor and stored in this browser as a draft against the new snapshot. A success that arrives after navigating elsewhere removes that investigation's stored draft only if it is exactly the saved text. A failed or refused save leaves the editor and the draft as they were.

Drafts stay in the browser and are absent from the export. They survive a cancelled or failed sign-in. When a guest's work merges into an existing account, its drafts move with the investigations they belong to. Signing out with drafts asks whether to keep them in this browser for the next sign-in or delete them. A draft written before drafts had owners moves to the first owner that opens its investigation.

## Persistence and export

An investigation is an append-only log in `investigation_events`, one row per prediction, skip, revision, edit, run, call, keep or reproduction. Every command passes through `admit` in `app/investigation.py` before anything runs or is stored.

Keeping a run freezes the claim, requirement, prediction and revisions, snapshot source and digests, test, the runtime and its limits, environment, observation, interpretation, the covering call and other calls, and limitations.

The exported `.py` file is the script the browser executed, with the recorded observation added. `python3 licode_check_<id>.py` prints a fresh observation and exits 0 only when it matches the record. `pytest licode_check_<id>.py` runs the case's regression test, which fails on each proposed change as authored.

## Browser execution

An Investigate page downloads the pinned runtime from LiCode's origin, checks each file's SHA-256 against `frontend/runtime/pyodide.json`, and hands the bytes to a sandboxed frame. The frame prepares a Worker with a fresh interpreter. A run asks the server for the script composed from the saved snapshot, executes it in that Worker, and submits what it printed through `apply`. The frame then replaces the Worker, and the next interpreter starts while the engineer reads the result.

**Runtime.** Pyodide 314.0.7 runs CPython 3.14.2 compiled to WebAssembly, with the core runtime only. The build copies its five files from the npm package, refuses any whose digest differs from the manifest, and writes gzip copies. The server serves them under `/runtime/pyodide/314.0.7/` with a one-year immutable cache, so a revisit downloads nothing. A cold visit downloads 6.4 MB compressed. Loading starts after an Investigate page renders, and Home and practice never load it. Run stays disabled while the checks panel shows "Preparing Python…" with the bytes received, then the file check, then the interpreter start. A fresh interpreter takes about 1.25 s to start, and a check then runs in about 40 ms.

**Browsers.** `asyncio.run` needs JavaScript Promise Integration, which Chrome and Edge 137, Firefox 153 and Safari 27 ship. Other browsers are told that checks cannot run there, and kept records stay readable and downloadable.

**Asyncio as CPython runs it.** Pyodide replaces `asyncio.run` with a version that reuses one event loop and never cancels the tasks a call leaves behind. With it, an edit that refuses cancellation twice finished in 2 s in the browser where native CPython hit the 10 s timeout. The Worker restores CPython's `asyncio.runners.run` on a fresh WebLoop, so each version of a check gets its own loop and its leftovers are cancelled at exit. `frontend/e2e/fidelity.json` holds 36 native observations from the authored snapshots, the test edits and edits that stress asyncio, and `python -m tests.fidelity` regenerates it. Pytest keeps it current, and the fidelity journey requires the product to record each one exactly in Pyodide. Run both before changing the Pyodide version.

**Isolation.** The frame is `<iframe sandbox="allow-scripts">`, and its response repeats `sandbox allow-scripts` in its Content-Security-Policy, so it has an opaque origin even when opened directly. It cannot read LiCode's cookies, CSRF token, local storage or identity BroadcastChannel. Its policy allows only its own inline script by hash, blob Workers and WebAssembly, with `connect-src blob:`. The Worker therefore reaches no network at all, including LiCode's API, the runtime path and other hosts. Module Workers do not start in an opaque frame, so the Worker is a classic one. An opaque frame also gets a throwaway HTTP cache, which is why the page fetches the runtime and transfers the bytes. The page and the frame exchange typed messages over one MessagePort, and each side refuses any message outside the protocol or its size limits.

**Recording.** The server composes the script, so the browser runs exactly what the server would have run. A submission names the script's SHA-256, the runtime, the duration and the raw result. The server refuses another script or another runtime with 409, and an observation outside the case's schema with 422, before anything is recorded. It then reads the result with the rules the server runner used. An observation with exit 0 completes the run. A non-zero exit, a missing observation, a timeout or a crashed runtime is a harness failure.

| Limit | In the browser |
| --- | --- |
| Wall clock | 10 s from the start of the script, then the Worker is terminated and the run records a timeout |
| Output | 16 KiB of stdout and 16 KiB of stderr. Real observations are about 1 KB |
| CPU time | Bounded only by the wall clock |
| Memory | Bounded by the browser's WebAssembly heap. A Worker that runs out is recorded as a crashed runtime |
| Concurrency | One run per page. Stop ends it and records nothing |

The page keeps a 15 s backstop. When the frame never answers, the run records a crashed runtime and the page replaces the whole frame.

**What LiCode can vouch for.** The server checks the script digest, the runtime and the observation's shape, but it cannot prove the browser ran the script. Every browser run is labelled "Observed in your browser", and the kept record says the observation was reported by the browser. A fabricated observation can mislead only its owner, because History, Patterns and every summary read only the owner's own investigations, and no shared aggregate reads them.

An edit must define exactly the case's function within 40 lines and 2,000 characters, using only the node types and attributes its policy lists. The server validates every saved edit. Imports, loops and comprehensions are rejected. The harness executes the edit with empty builtins. The allow-list bounds one function in one fixture, and the sandbox keeps whatever an edit does inside the engineer's own browser.

## Storage caps

Every investigation page replays its whole event log, and Home, History, Investigate, Patterns and Settings replay every investigation the owner has. `app/capacity.py` bounds that work. Real use stays far below each cap.

| Cap | Value | Typical use |
| --- | --- | --- |
| Recorded steps in one investigation | 250 | 10 to 40 |
| Recorded steps across one person's investigations | 750 | Under 100 |
| Investigations per person | 30 | 2 to 6 |

A command or a run preparation that would pass a cap is refused with 409 `limit_reached` before anything is recorded or executed, and Start over at 30 investigations is refused the same way. Caps refuse new writes only, so stored work stays readable. With the 16 KiB output cap, the largest page load replays about 18 MB of stored events.

## Screens

| Home for a new browser | Home with unfinished work |
| --- | --- |
| ![Home, new](assets/investigation/journey-01-home-new.png) | ![Home, continue](assets/investigation/journey-04-home-continue.png) |

| Carry links practice to an investigation | History across both activities |
| --- | --- |
| ![Carry](assets/investigation/journey-02-carry-related.png) | ![History](assets/investigation/journey-03-history.png) |

| A kept check with no covering call | Narrow width |
| --- | --- |
| ![Kept check](assets/investigation/journey-06-record-no-call.png) | ![Narrow](assets/investigation/journey-07-narrow.png) |
