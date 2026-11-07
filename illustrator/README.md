# Illustrator

The illustrator drafts the drawing for a LiCode case that has none. The model plans each drawing, held to the rulebook in [`docs/illustrating.md`](../docs/illustrating.md), and the illustrator checks the plan, has a second request review it, draws the SVG and opens a pull request. The owner reviews each drawing and merges it, edits it or closes the pull request.

A case goes through these steps, all inside 120 seconds:

1. **Brief.** The illustrator reads the case folder: the code before and after the change, the context views, the directions, the Unwind events and their saved sources. It adds the rulebook.
2. **Plan.** `claude-sonnet-5-5` returns a structured plan of boxes, wires, scenes and steps, each step citing one line. It may instead leave the case undrawn and name the rule that stops it.
3. **Guard and check.** Code refuses a plan past any guardian, then any plan that breaks a rule code can check. A refused plan goes back once with its reasons.
4. **Review.** A second request, which never sees the plan request's prompt, grades the rules that need judgement and cites its evidence. Code checks every citation. A `no` sends the plan back once, and an `unsure` goes to the top of the pull request.
5. **Draw and write.** Code lays the plan out as a flow or a timeline and writes `illustration.svg` and the `illustration` block into the case folder, leaving every other line of `case.yaml` alone.

The illustrator never imports LiCode. It reads and writes the case files, and LiCode's own fixture check decides whether a draft is acceptable.

## Set up

You need [uv](https://docs.astral.sh/uv/), a LiCode checkout with its local stack running, the GitHub CLI signed in as you, and an Anthropic API key in your shell.

```sh
cd licode
docker compose up --build --wait
export ANTHROPIC_API_KEY=...
uv run --project illustrator python -m illustrator pick
```

The key stays in your shell. It never enters the repository, the server or CI.

## Commands

Run every command from inside the checkout.

| Command | Does |
| --- | --- |
| `pick` | Lists the cases with no drawing and no open illustrator pull request, in Practice order |
| `draft <case>...` | Drafts each named case into the working tree on a branch `illustrator/<date>` |
| `draft --all` | Drafts every case `pick` lists |
| `draft --all --batch` | Sends every plan and review through the Batches API at half the price. Each run collects the batches that have ended and sends each case's next stage. Run it again until every case is drawn, undrawn or dropped |
| `deliver` | Runs LiCode's fixture check in the app container, commits each drawn case on its own and opens one pull request with at most three cases |
| `status` | Lists every run with its tokens and seconds per stage, and says whether each drawing from a closed pull request was kept, edited or dropped |

A typical run draws three cases, delivers them, and later reads the verdicts:

```sh
uv run --project illustrator python -m illustrator draft netrc-hostname-lookup redirect-auth-root-uri redirect-auth-default-ports
uv run --project illustrator python -m illustrator deliver
uv run --project illustrator python -m illustrator status
```

Draw the Requests cases first, because the flow layout is proven against `shared-ssl-context`. Then draw one cancellation case to try the timeline, and the other four only once that drawing is kept.

## Guardians

Code enforces these on every plan, whatever the rules of thumb say:

| Guardian | Cap |
| --- | --- |
| Boxes, wires | 15 and 18 |
| Scenes | 3, at most one after the call |
| Steps | 6 in a scene and 15 in the drawing |
| Boxes one step lights or marks failing | 8 |
| Label, detail | 28 and 36 characters, and no more than the slot holds at the fixed type size |
| Step title, step text | 60 and 160 characters |
| Drawing | 24 KB |
| Time | 120 seconds a case. The plan gets at most 45 seconds and 8,000 output tokens, and the review 25 seconds and 3,000. A stream silent for 15 seconds is cancelled, and a retry starts only when 70 seconds remain |

A batched case keeps every cap except the 120 seconds, because the Batches API decides when its requests run.

## Cost

Both requests run on `claude-sonnet-5-5` at effort `medium`, with the rulebook and instructions in a cached prompt prefix. A case's brief carries its code and its saved sources, which are cut at 4,000 characters each. The estimate below is about $0.17 a case, before caching or batching:

| Request | Input tokens | Output tokens |
| --- | --- | --- |
| Plan | 15,000 to 30,000 | about 4,000 |
| Review | about 25,000 | about 2,000 |

Replies are cached under `~/.cache/licode-illustrator`, so rerunning an unchanged case costs nothing. The first real run measures each stage's time and tokens, and `status` reports them. Record the measured median and slowest times here after the first run.

## Reviewing a drawing

Before you merge an illustrator pull request:

1. Open each case on the local stack and step through every scene in both the light and Midnight themes.
2. Follow every step's citation and check that the line does what the step says.
3. Read every answer the review was unsure about first, at the top of the pull request.
4. Check that nothing before the call hints at the failure.

When your edits keep landing on the same rule, reword that rule in `docs/illustrating.md` and raise its version, before trying a larger model.
