# Design

Each screen picks one of two visual registers with a single class, composes its layout from Primer's own primitives, and renders any code through one shared diff component. Seven product principles decide everything those three leave open.

## Principles

1. This is a review tool. Where a choice is ambiguous, do what GitHub does, because familiarity is the feature.
2. Code is the content and everything else is chrome. Code gets width, density and full attention. Prose gets a readable measure.
3. A capability gets a page only if a user would deliberately navigate to it. Otherwise it appears at the moment it changes what happens next, then gets out of the way. Archive and patterns are destinations. Manifest paste and the "why" box are moments.
4. Deliver value before asking for input. Reading a case, its context and preparing an answer need nothing, and there is no tour and no modal. Submitting an answer is the one step that asks for sign-in, and the prepared answer survives it. A first sign-in then runs a wizard of at most two steps, GitHub and topics, which the prepared answer also survives and every step of which can be skipped.
5. Labels name what the user gets, never what the action does to the system.
6. Reveal the record, never grade it. A historical outcome is no answer key, so agreement and disagreement with it render identically and only the words differ. Outcomes get no colour coding, celebration, marking or animation. Track cases are authored with one defensible answer, so their result says right or wrong in words, in one colour and one layout for both.
7. Honesty beats polish in every empty state. Below five responses the screen says so and shows counts, never a number that was not earned.

LiCode has no leaderboards, public ranks, percentiles, peer comparisons, points, XP or badges. Every item has inspectable public provenance, so a ranked score would be easy to game. That grammar would also present LiCode as a junior practice product.

Progress stays personal. Sharing sends a link and a line of text, never the sender's name, photo or answers, and a score only when the learner adds it. A track shows one mark per case, a count such as "3/5 completed" and a small day streak, and nothing else. The marks are the one figure that carries progress, and the count and streak sit beneath them in the metadata voice. During a case the rail shows only "Case 3 of 5". Completing a case fills its mark over about 400 ms, and under reduced motion it fills at once. A lapsed streak simply disappears and no copy mentions a missed day.

## Two visual registers

One class on the `PageLayout` root decides which register a screen is in, and nothing else in a screen makes that choice.

- **Tool** (`register-tool`) is white surfaces, GitHub density, unadapted GitHub diff colours, and sans throughout. The case page and anything showing code sit here. Section labels are 12px semibold sentence case in the muted foreground, the way a GitHub sidebar labels Reviewers and Assignees.
- **Publication** (`register-publication`) is serif display type, monospace metadata, and generous space on the `#eaeef2` canvas. Home, carry, patterns, archive, the track page and settings sit here. The case page and a track case, with their results in the rail, stay in the tool register.

The transition is the judgment. The user works in a familiar review tool, locks a decision, and receives the record in a publication voice.

The ground is a cool neutral and code always sits on pure white. GitHub's diff greens are calibrated against white and turn muddy on a warm paper tone. Where a publication page has to show code, the diff goes inside a white `tool-band` and the page keeps its own tint.

Primer's primary button is green by default. Every primary action here is repainted to ink, because no outcome in this product may be rendered in green or red.

`frontend/src/styles/app.css` carries the colour tokens, the two register classes, and the handful of figures Primer has no primitive for. `frontend/src/styles/diff.css` is separate and pins the diff palette in its own tokens.

Every colour has a role-named token in a `:root` block, such as `--ground` for the page background, `--panel` for cards, `--text-muted` for secondary text and `--strong` for the ink fills. No rule outside those blocks names a colour, and `frontend/src/styles/tokens.test.ts` fails the build on one that does.

## Layout

Every screen composes from Primer's own layout primitives. `PageLayout` supplies the page skeleton, `PageLayout.Header` the masthead, `PageLayout.Content` the main column, and `PageLayout.Pane` the rail on publication pages. The case page and the investigation workbench share `ReviewWorkspace`, which keeps `PageLayout` for the register and lays the code and the rail out itself. `Stack` handles every vertical and horizontal run inside those regions, `PageHeader` renders the case page's title area, and `Text`, `Label`, `Link` and `Button` carry the rest. Primer React 38 exports no `Box` and no `sx` prop, so every layout decision is a primitive with props.

| Screen | Container | Header | Content | Pane |
| --- | --- | --- | --- | --- |
| Case, Investigation, Track case | `ReviewWorkspace` | the case introduction | code at its layout's width | review rail, sticky beside the code |
| Archive | `xlarge` | masthead | change list | facets, `position="end"` |
| Home | `xlarge` | none | two columns, the proposition beside the featured change's code, then the track band and the entries below on the same column lines | none |
| Track | `large` | masthead | the destination, the progress or completion state, the service figure and the ordered cases | none |
| Welcome | `medium` | none | the step bar, one headline and one line, the step's content, and a row of actions that sticks to the bottom | none |

`ReviewWorkspace` sizes its two columns from the diff layout.

| Layout | Code column | Rail |
| --- | --- | --- |
| Unified | at most 54rem, about 100 columns of 12px code with both gutters. The 95th percentile line of every case fits, and longer lines scroll inside the code area. Space beyond the code and the rail stays as margin. | 24rem, before and after the outcome, so the code never reflows |
| Split | everything the rail leaves | the same |
| Below 1012px | full width | follows the code |

Below 768px only unified is offered.
| Carry, Patterns, Settings | `medium` | masthead | one column | none |

`PageLayout` accepts only `none`, `condensed` and `normal` for its own padding. Publication pages therefore pass `padding="none"` and take their outer spacing from `register-publication`. Primer's own padding rule owns padding on a `Stack`, so a class on a `Stack` never sets it. A padded surface is a plain element wrapping a `Stack`.

## Link preview cards

A pasted LiCode link unfurls into a card in the publication register, laid out at 1200×630 and rendered at 2400×1260 so its text stays sharp after a platform recompresses it. It has the canvas, the `li/code` wordmark, the headline in the serif, and the opening lines of the change on a white band. A case card asks the case's question and a track card shows its title with empty step marks. Every other page shows the site card, "Your agent writes fast. Your judgment decides what ships." No card carries an outcome, an answer, a result or anything about the person who shared it. The site icon is `li/` in white on an ink tile, readable at 16px on light and dark tabs.

## One diff renderer

Every page that displays a change imports the same React `DiffView`. It passes a standard patch to `react-diff-view` for files, hunks, lines, gutters and word-level edit spans. Shiki supplies tokens through the library's token API, applying the `github-light` grammar to Go and Python. The repository has no local row renderer and no vendored highlighter. The wrapper adds file summaries, evidence-line controls, sticky headers, and Primer expand-context controls, and it keeps changed lines permanently visible.

The toolbar carries a Unified and Split control, the same choice GitHub offers on a Files changed tab. Split renders both sides of every hunk with their own gutters and a rule between the panes. The choice is remembered per browser by `useDiffLayout`, which the workspace also reads. Diff code is 12px/20px monospace and keeps tabs at four spaces. Unified never wraps and scrolls horizontally. Split fills its column with two equal halves and wraps a long line inside its half with a hanging indent, as GitHub does, so both sides stay in view. Home's opening code takes the width its longest line needs. From 768px up, a line the row cannot fit wraps the same way, so the opening never scrolls sideways. A phone scrolls it inside the code area.

Code is always on pure white. The unadapted GitHub values are:

| Element | Colour |
| --- | --- |
| Addition row | `#e6ffec` |
| Addition gutter | `#ccffd8` |
| Deletion row | `#ffebe9` |
| Deletion gutter | `#ffd7d5` |
| Word addition | `#abf2bc` |
| Word deletion | `#ffc1c0` |
| Hunk background | `#f6f8fa` |
| Hunk text and gutter text | `#656d76` |
| Border | `#d1d9e0` |

Two disclosure controls reveal different things:

- An arrow or unchanged-line count between hunks reveals more lines from that same file.
- The context tabs show other code from the reviewed commit. Opening one before submitting is recorded with the judgment.
