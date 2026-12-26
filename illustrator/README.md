# Illustrator

The illustrator drafts the drawing for a CodeCourt case that has none. The model plans each drawing, held to the rulebook in [`docs/illustrating.md`](../docs/illustrating.md), and the illustrator checks the plan, has a second request review it, draws the SVG and opens a pull request. The owner reviews each drawing and merges it, edits it or closes the pull request.

A case goes through these steps, all inside 120 seconds:

1. **Brief.** The illustrator reads the case folder: the change's diff, the context views, the directions, the provenance note on how the case adapts its sources, the Unwind events and their saved sources. It adds the rulebook.
2. **Plan.** Claude Sonnet 5.5, on your Claude subscription, returns a structured plan of boxes, wires, scenes and steps, each step citing one line. It may instead leave the case undrawn and name the rule that stops it.
3. **Guard and check.** Code refuses a plan past any guardian, then any plan that breaks a rule code can check. A refused plan goes back with its reasons, up to three times.
4. **Review.** A second request, which never sees the plan request's prompt, grades the rules that need judgement and cites its evidence. Code checks every citation. A `no` sends the plan back in the same way, and an `unsure` goes to the top of the pull request.
5. **Draw and write.** Code lays the plan out as a flow or a timeline and writes `illustration.svg` and the `illustration` block into the case folder, leaving every other line of `case.yaml` alone.

The illustrator never imports CodeCourt. It reads and writes the case files, and CodeCourt's own fixture check decides whether a draft is acceptable.

## Set up

You need [uv](https://docs.astral.sh/uv/), a CodeCourt checkout with its local stack running, the GitHub CLI signed in as you, the `claude` binary on `PATH`, and a token from `claude setup-token` in your shell.

```sh
cd codecourt
docker compose up --build --wait
export CLAUDE_CODE_OAUTH_TOKEN=...
uv run --project illustrator python -m illustrator pick
```

The token stays in your shell. It never enters the repository, the server or CI. Each request runs the `claude` binary once, in an empty home of its own, and the binary sees the token and none of your other keys, as [`curator/README.md`](../curator/README.md) describes.

Drafting counts against your plan's usage limits. A draft that meets one keeps the cases already drawn, prints when the limit resets and exits with code 75. Run the same command after the reset for the rest. If you have turned on extra usage in your Claude account, Claude bills it after the limit. Turn it off to be sure a draft never costs money.

## Commands

Run every command from inside the checkout.

| Command | Does |
| --- | --- |
| `pick` | Lists the cases with no drawing and no open illustrator pull request, in Practice order |
| `draft <case>...` | Drafts each named case into the working tree |
| `draft --all` | Drafts every case `pick` lists |
| `deliver` | Runs CodeCourt's fixture check in the app container, then commits up to three drawn cases, one commit each, on a branch `illustrator/<date>-<first case>` from the latest main, opens one pull request, and returns to your branch. Run it again for the next three |
| `status` | Lists every run with its tokens and seconds per stage, why earlier attempts went back, and says whether each drawing from a closed pull request was kept, edited or dropped |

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
| Step title, step text | 60 and 160 characters, and the text in two sentences at most |
| Drawing | 24 KB |
| Time | 120 seconds a case. The plan gets at most 45 seconds and 8,000 output tokens, and the review 25 seconds and 3,000. A stage also ends 5 seconds before the case does, because stopping a request takes that long. A plan gets up to three retries, and each starts only when 50 seconds remain. A review whose reply cannot be read is asked for once more |

## Cost

Both requests run on Claude Sonnet 5.5 at effort `medium`, as `illustrator/policy.yaml` states, with the rulebook and instructions as the system prompt. `status` counts every input token, those read from the prompt cache included. Runs on OpenRouter, which the illustrator used before, counted only the tokens outside the cached prefix. A case's brief carries its diff, its views and its saved sources, which are cut at 4,000 characters each.

The first real runs, on OpenRouter on 7 November 2026, drafted all eight cases. Seven were drawn, and one was dropped by the review:

| Measure | Value |
| --- | --- |
| Seconds a drawn case | 26 to 84, median 55 |
| Tokens a case, outside the cached prefix | 4,600 to 26,200 input and 3,700 to 9,500 output |
| OpenRouter spend | $1.90 for 17 case runs, every retry included, about $0.11 a run |

Replies are cached under `~/.cache/codecourt-illustrator`, so rerunning an unchanged case costs nothing and returns the same draft.

## Reviewing a drawing

Before you merge an illustrator pull request:

1. Open each case on the local stack and step through every scene in both the light and Midnight themes.
2. Follow every step's citation and check that the line does what the step says.
3. Read every answer the review was unsure about first, at the top of the pull request.
4. Check that nothing before the call hints at the failure.

When your edits keep landing on the same rule, reword that rule in `docs/illustrating.md` and raise its version, before trying a larger model.
