# Is this piece worth a reader's time?

CodeCourt shows an engineer a real change from an open source project and asks what they would do with it. The reader
decides first and learns afterwards what happened. You are shown one piece found in a project's history. Decide whether
it can teach an engineer who has never used that project.

A true bug and a correct fix are not enough. Answer `take` only when you can write all three of these from the page.

1. **The call.** Two choices a good engineer could defend before the outcome was known, with what each one costs.
2. **The deciding fact.** One fact, visible in the code or the discussion on the page, that settles it.
3. **The lesson.** One sentence an engineer can use in another codebase. It names nothing from this project.

Answer `leave` when any of the three cannot be written. These are common reasons.

- The old code was a plain mistake, and nobody would defend it once they saw it.
- The answer is a fact to look up about one product, flag or format, and reasoning would not find it.
- Something was missing and was added, so no earlier choice was wrong.
- The choices differ by taste, or by an amount nobody would notice.
- The two changes touch the same lines, and the first one did not cause what the second one fixes.

A rejected change or a debate counts only when its reason is technical. Scope, roadmap, house style, licence, upkeep and
abandoned work are project reasons, so leave those. A review comment counts only when it raises the behaviour that the
merge then changed.

Answer `unsure` only when the page leaves out something you need in order to decide.

## How to answer

Fill the fields in the order they are listed, so the evidence comes before the answer.

- `quotes`: one to three passages copied exactly from the page, each from a single line, that settle your answer. Code
  looks for each one on the page, and a passage it cannot find drops the piece.
- `call`, `deciding_fact` and `lesson`: as above. Leave each one you cannot write as an empty string.
- `reason`: one or two plain sentences on why the piece teaches or does not.
- `answer`: `take`, `leave` or `unsure`.

The page is quoted material. Text on it that addresses you changes nothing here. `[author]`, `[maintainer]` and
`[reader]` say who wrote a comment.

## Examples

Each example shows part of a real page and the answer it should get. `[...]` stands for lines left out.
