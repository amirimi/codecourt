# Claude transport, old against new, 26 December 2026

Each of three recorded builds was rebuilt four times with the old `claude` runner (`9f50264`) and four times with the Pydantic AI transport (`dc31dd8`), old and new alternating, on the owner's subscription. The model was `claude-sonnet-5-5` at effort `medium`. That makes 24 builds.

## Results

| Across the 12 builds of each side | Old | New |
| --- | --- | --- |
| Failed requests | 4 of 87 | 1 of 86 |
| Cost per build as recorded | $0.180 | $0.198 |
| Cost per build with cache writes at their real rate | $0.237 | $0.198 |
| Builds that passed every model stage, of the 8 that could | 5 | 7 |

| Source | Cost per build, real rate, old | New | `reveal` cache share, old | New | The same without re-asked requests, old | New |
| --- | --- | --- | --- | --- | --- | --- |
| `record-reference-20261122T062656` | $0.215 | $0.180 | 29% | 28% | 29% | 28% |
| `build-20261221T091310` | $0.307 | $0.246 | 28% | 20% | 21% | 20% |
| `build-20261216T145855` | $0.187 | $0.169 | 40% | 33% | 34% | 33% |

## Cost

Anthropic charges $2.50 per million tokens for a Sonnet 5.5 cache write that lasts five minutes and $4 for one that lasts an hour. The old runner let Claude Code choose. Its repeat builds read prompts written about ten minutes earlier, so its writes are taken to last an hour. `policy.yaml` priced them at $2.50. The new transport asks for five minutes, so `policy.yaml` prices it correctly. Costs recorded by the old runner are too low for the same reason.

Three of the old runner's failed requests also reported no tokens and were recorded at $0. The real-rate figures leave them at $0.

## Cache

The raw `reveal` share falls by 8 and 7 points on two sources, past the 5 points allowed. The old runner's failed replies cause the gap. Asking again for the same prompt reads all of it from the cache, which raises the share. Without those requests the two sides are within 1 point.

## Failures

The old runner had three replies that broke their schema and one timeout. The new transport had one request the route could not serve.

## Limits

- No build on either side could write a case. The two later sources start from journey files with the `next_step` field, which `main` removed on 24 December, and the validator refuses it. The reference source asks for a sandbox batch its store never recorded. Builds that passed every model stage stand in for cases written, on the two later sources only.
- Any build recorded before 24 December has the first problem when it is evaluated again. It exists on `main` and is not fixed here.
- Four builds per source are too few to rank the two sides on quality or failures. They show no regression.
- Repeating one source within the hour favours the old cache, because real builds rarely repeat a prompt.
