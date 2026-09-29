# Pending-change investigation

The engineer opens an authored case, predicts or skips, runs checks as often as they like, may edit and revise, makes a call bound to the code it covers, and keeps one run as a check. The kept check reopens at `/checks/<id>`, links back to its investigation and run, reproduces on demand, and exports as JSON and as a runnable Python file.

![The workbench at 1280x720 after an edit was restored, with the earlier Merge call waiting for reaffirmation](assets/investigation/journey-05-reaffirm-720.png)

## The workbench

The engineer opens a case from Investigate or Home, reads the change and its context, and records a prediction or skips it. Each run executes the case's harness in a fresh interpreter and appends an observation. The engineer may revise their expectation, edit the reviewed function to try a variant, and run again before making a call.

The left column holds what is being examined, which is the question, the code, the checks and the observation. The right column holds the engineer's reasoning, which is a next-step line, the expectation, the call, and earlier or kept work. Below 768px the prediction moves up under the question, and a sticky bar jumps between Code, Evidence and Call without unmounting anything.

- **Code views.** Change and each case view stay mounted. `[` and `]` cycle views, and arrow keys move within the tab list.
- **Prediction.** The engineer picks one of the case's answers, one of which is always "Can't tell yet", with an optional confidence label and note. It is accepted once, before the first run, and names the snapshot it was made on. Running without one offers "Skip and run", which records an explicit skip. Revisions appear beneath the original, each naming the run it followed and its snapshot. An observation of different code names that difference and leaves the prediction uncompared.
- **Evidence.** The checks sit directly above the observation they produce. Each observation shows the case's rows for both versions, the claim's status with its scope, and the code that run executed beside the result, so the relevant code stays in view at 720px. The command, limits, environment and per-version trace sit behind one disclosure.
- **Observed, intended, decided.** Three separate lines hold the latest settling observation on the current code, the case's requirement, and the engineer's call.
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

A harness or interpreter change fails the comparison even though it appends no event. A mismatch returns 409 with the reasons and the current state. The page then shows a banner naming what changed and keeps the note, choices and draft the engineer entered. The page changes only when the engineer chooses "Show the current state", and it never resends a command for them.

![A page made stale by another tab](assets/investigation/journey-08-conflict.png)

## Responses belong to the page that sent them

The workbench numbers each visit to an investigation, including a return to one seen before or a change of owner. It also gives every request a ticket in the order it was issued. Loads are TanStack queries keyed by owner, visit and refresh, and they never refetch in the background. Commands are mutations that never retry.

Page loads, command results and "Show the current state" all reach the page through one admission check in `useInvestigation`. A response is shown only while its visit is current and the workbench is open. It must also describe the requested investigation, and its event sequence must be at least the one on screen. A load's error is shown only while no later-issued response has been admitted, and only the latest load of a visit can settle its data, error or loading state.

A command result from an earlier visit leaves the page alone. If it concerns the investigation requested now, including one still loading, the page reloads it. A command counts as applied while its visit is current, and run selection, address changes, focus and status text run only then.

Aborting a request leaves the server running it, so reopening an investigation shows whatever it recorded. A result is labelled fresh only when this visit just executed it, keyed by the run's unique id.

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

Every run records the reviewed tree identity, the comparison identity, the harness digest, and the interpreter that reported the observation. The reviewed tree is the reviewed file plus the case's caller. A run is current only while all four match. Runs on earlier code stay readable, are marked, and cannot be kept. Observations just returned by the runner are labelled "Fresh execution", and anything loaded from the database is labelled "Recorded execution". No model output appears anywhere in an investigation.

## Drafts, reload and leaving

An unsaved edit is a draft. It is stored in this browser's local storage for its owner and investigation, labelled "Draft · not saved · not run" in the editor, and shown as an "Unsaved draft" banner above the saved code after a reload or a return. A draft never runs and never appears in a run's code.

Escape closes the editor and keeps the draft. Discard deletes it. Reloading or closing the tab with the editor open and changed triggers the browser's leave warning. Navigating inside the app keeps the draft for the banner.

The editor stays editable while a snapshot saves. Every change is a new revision, and a save remembers the investigation, revision and text it submitted. When the save succeeds with nothing typed since, the editor closes and the draft is removed. Text typed during the save stays open in the editor and stored in this browser as a draft against the new snapshot. A success that arrives after navigating elsewhere removes that investigation's stored draft only if it is exactly the saved text. A failed or refused save leaves the editor and the draft as they were.

Drafts stay in the browser and are absent from the export. They survive a cancelled or failed sign-in. When a guest's work merges into an existing account, its drafts move with the investigations they belong to. Signing out with drafts asks whether to keep them in this browser for the next sign-in or delete them. A draft written before drafts had owners moves to the first owner that opens its investigation.

## Persistence and export

An investigation is an append-only log in `investigation_events`, one row per prediction, skip, revision, edit, run, call, keep or reproduction. Every command passes through `admit` in `app/investigation.py` before anything runs or is stored.

Keeping a run freezes the claim, requirement, prediction and revisions, snapshot source and digests, test, command and limits, environment, observation, interpretation, the covering call and other calls, and limitations.

The exported `.py` file is the script the runner executed, with the recorded observation added. `python3 licode_check_<id>.py` prints a fresh observation and exits 0 only when it matches the record. `pytest licode_check_<id>.py` runs the case's regression test, which fails on each proposed change as authored.

## Execution limits

Each run is a subprocess of the server's interpreter with `-I`, an empty environment and a temporary directory. The runner sets 5 CPU seconds, 512 MiB of address space and 64 KiB of file output, and stops the process after 10 seconds of wall clock. Runs hold the investigation row lock, so one investigation's events never interleave.

Two runs may execute at once. A third waits up to 15 seconds and then receives 503 without recording anything.

An edit must define exactly the case's function within 40 lines and 2,000 characters, using only the node types and attributes its policy lists. Imports, loops and comprehensions are rejected. The harness executes the edit with empty builtins. The allow-list and limits bound one function in one fixture. Running arbitrary code would need OS-level isolation, such as a container per run.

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
