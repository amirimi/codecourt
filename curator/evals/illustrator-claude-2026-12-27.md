# Illustrator on the Claude subscription, 27 December 2026

The illustrator drafted cases that had no drawing, through the `claude` binary, on Sonnet 5.5 at effort `medium`. Every round started from an empty reply cache, except the first, which began before any of these cases had a reply.

## Result

The final code (`601b6b8`) drew four of five cases. Each finished within its 120 seconds, and every reply could be read.

| Case | Result | Seconds |
| --- | --- | --- |
| `prometheus-fresh-label-map` | Drawn | 36 |
| `attrs-759` | Drawn | 37 |
| `pydantic-11957` | Drawn | 37 |
| `django-cache-sentinel-header` | Drawn on the third plan | 96 |
| `grpc-close-outside-pool-lock` | Dropped by the review, which asked for a timeline and other sources | 74 |

## How it got there

| Round | Drawn | What stopped the rest | Change made next |
| --- | --- | --- | --- |
| Two redraws of old cases | 0 of 2 | The nested plan came back as broken JSON, twice in each case | The plan's fields are asked for at the top level |
| 1 | 1 of 5 | Two unreadable replies, two cases with text or citations the rules refuse | A third plan, and a second request for an unreadable review |
| 2 | 1 of 5 | Three reviews left out a field that may be null | A field left out reads as null |
| 3 | 2 of 5 | One review lost a bracket, two cases ran into the retry limits | Lost brackets are put back, retries start with 50 seconds left, and texts are asked for in words |
| 4 | 4 of 5 | One refusal by the review | None |

Claude Code checks a structured reply only once it is written. OpenRouter held it to the schema while it was written, so none of these format faults had appeared before.

## Limits

- The rounds share cases, and the case mix changed between them. Four of five in one round is a small sample.
- None of these cases ran on OpenRouter, so this does not compare the two routes.
- The drawing rules, their caps and the prompts did not change. A case now costs more when it needs a third or fourth plan.
- One reply reported 5 output tokens for a whole plan. Its cause is unknown, and such a reply is counted too low.
