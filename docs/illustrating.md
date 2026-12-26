# Illustrating a case

Rulebook version: 3

These are the rules of thumb for drawing a case's illustration. The owner follows them when drawing by hand, and the illustrator gives them to the model and enforces them, as [`illustrator/README.md`](../illustrator/README.md) describes. A drawing shows what the code does, so a learner can follow the change before making a call. It never shows how the call should go.

Each rule below has one sentence, what it means in practice, why it exists, a good and a bad example, and the one thing that enforces it. `check` means code refuses a plan that breaks it. `review` means a second model request grades it and cites its evidence. `undrawn` means the model declines to draw. A rule enters this file only with all five parts, and the version above goes up whenever a rule changes.

The examples come from the `shared-ssl-context` drawing and from the design preview that drew it wrongly first.

## R1. Draw what the code does, never a verdict.

No part, scene or step says right, wrong, safe, broken, bug or fix, even where a source uses the word. The directions are ungraded, so the drawing describes behaviour and leaves the judgement to the learner.

- **Why:** a drawing that grades the change answers the question the learner is about to decide.
- **Good:** "urllib3 loads it into the context it was given."
- **Bad:** "The leak happens here."
- **Enforced by:** review

## R2. Use real names.

Every code label is a name or expression the case shows, copied exactly. Only actors outside the code, such as the HTTPS server, the event loop or the caller, get prose labels.

- **Why:** pseudocode moved `load_cert_chain` into Requests and hid the hop to urllib3 that the challenge depends on.
- **Good:** a box labelled `ssl_wrap_socket` under `urllib3`.
- **Bad:** a box labelled `requests.load_cert_chain()`.
- **Enforced by:** check

## R3. Keep every hop the story crosses.

When a value passes from one layer or library into another, both are parts, and the wire between them is drawn.

- **Why:** collapsing two layers into one is the commonest way a drawing distorts the code.
- **Good:** the request goes through `requests/adapters.py`, then `urllib3`, then the context.
- **Bad:** the request goes straight from Requests to the server.
- **Enforced by:** review

## R4. Show scope as the code has it.

Draw only the callers, tasks or requests the code actually affects, and no more.

- **Why:** overstating who is affected is a distortion, and it changes the call a learner makes.
- **Good:** two `verify=True` requests share `_preloaded_ssl_context`.
- **Bad:** every request, including those with `verify=False`, shares one context.
- **Enforced by:** review

## R5. Before the call, show the change as its author meant it.

Draw exactly two before-call scenes, the code before the change and the code after it, keyed `before` and `after`. Use the same parts in both, and put two parts that take turns in one slot. The scene that hides a part hides its wires too.

- **Why:** the learner compares the two versions before deciding, so the two scenes must line up.
- **Good:** a context per connection before, and one shared context after, in the same slot.
- **Bad:** an after scene with new boxes that the before scene never drew.
- **Enforced by:** check

## R6. Nothing fails before the call.

No before-call step marks a part failing, and no before-call text names what the failure needs, such as a client certificate. Words like that go in a part's after-call detail, which the page hides until the call.

- **Why:** the failure belongs to Unwind, and showing it early tells the learner the answer.
- **Good:** `cert=client.pem` as an after-call detail on the first request.
- **Bad:** a before-call box labelled "request with a client certificate".
- **Enforced by:** check, review

## R7. One step makes one claim about one cited line.

Each step cites one line the case shows and says only what that line does. Each step names its whole state, the parts it lights and the parts it marks failing, because steps do not add up.

- **Why:** a step the learner cannot check against a line is a story, not an illustration.
- **Good:** "Importing Requests builds one context.", citing `_preloaded_ssl_context = create_urllib3_context()`.
- **Bad:** a step that explains three lines at once and cites none of them.
- **Enforced by:** check

## R8. The after-call scene follows its Unwind event.

Draw at most one after-call scene, for the Unwind event that tells the failure. It follows the event's order and marks failing only the parts the event's sources support. It names the input that fails only as the sources name it. An example in a code view shows what a value holds, and it shows a failure only when a source says that input fails. The scene never replays a direction as if it worked. When the case's provenance note says the case keeps the mechanism its sources describe in another codebase, the sources support that mechanism and the effect they report in the case's code, and the scene names only what the note says the case kept.

- **Why:** the preview replayed the scoped direction as a success that never shipped. An adapted case moves a library's bug into a service, and without the note the review refused every scene of it.
- **Good:** the certificate scene for the 29 May 2024 event, ending when the server sees a certificate it was never given.
- **Bad:** a scene showing the maintainer's draft patch fixing the leak.
- **Enforced by:** review

## R9. Use no number the sources don't give.

A count, a duration or a size appears only when a quoted source gives it.

- **Why:** a label like "trust-store setup" read as a measurement when nothing was measured.
- **Good:** no number at all, or 0.68 s of 30 concurrent requests, which the pull request's profile gives.
- **Bad:** "10x faster".
- **Enforced by:** review

## R10. Use the fewest parts that tell the story.

Aim for four to eight boxes and three to six steps per scene. The guardians in the illustrator are the hard ceiling, 15 boxes and 6 steps a scene, and this rule asks for less.

- **Why:** every box and step costs the reader, and an overdetailed drawing hides the one hop that matters.
- **Good:** seven boxes for the shared SSL context.
- **Bad:** a box for every function in the file.
- **Enforced by:** review

## R11. Pick the layout by the story's shape.

A value travelling through layers is a `flow`. An order of events between tasks is a `timeline`.

- **Why:** the layout should match the shape the reader already holds in mind.
- **Good:** a flow for a request reaching its TLS context, and a timeline for shutdown cancelling requests before closing the pool.
- **Bad:** a flow for an ordering bug, where the order is the whole story.
- **Enforced by:** review

## R12. Draw nothing rather than a distorted picture.

When the other rules cannot all hold within the limits, leave the case undrawn and name the rule that stops it.

- **Why:** a case without a drawing reads complete, and a wrong one teaches the wrong thing.
- **Good:** "Undrawn under R11, because the story is a recursion neither layout shows."
- **Bad:** a timeline squeezed into a flow.
- **Enforced by:** undrawn
