# Design

Each screen picks one of two visual registers with a single class, composes its layout from Primer's own primitives, and renders any code through one shared diff component. Seven product principles decide everything those three leave open.

## Principles

1. This is a review tool. Where a choice is ambiguous, do what GitHub does, because familiarity is the feature.
2. Code is the content and everything else is chrome. Code gets width, density and full attention. Prose gets a readable measure.
3. A capability gets a page only if a user would deliberately navigate to it. Otherwise it appears at the moment it changes what happens next, then gets out of the way. Archive and patterns are destinations. Manifest paste and the "why" box are moments.
4. Deliver value before asking for input. Nothing gates the first call, so there is no required account, no tour and no modal. Home, History and Settings offer sign-in, and no task ever asks for it.
5. Labels name what the user gets, never what the action does to the system.
6. Reveal, never grade. Agreement and disagreement render identically and only the words differ. Outcomes get no colour coding, celebration, marking or animation.
7. Honesty beats polish in every empty state. Below five responses the screen says so and shows counts, never a number that was not earned.

LiCode has no leaderboards, public ranks, points, XP, streaks or badges. Every item has inspectable public provenance, so a ranked score would be easy to game. That grammar would also present LiCode as a junior practice product.

## Two visual registers

One class on the `PageLayout` root decides which register a screen is in, and nothing else in a screen makes that choice.

- **Tool** (`register-tool`) is white surfaces, GitHub density, unadapted GitHub diff colours, and sans throughout. The case page and anything showing code sit here. Section labels are 11px monospace uppercase in the muted foreground, the way a GitHub sidebar labels Reviewers and Assignees.
- **Publication** (`register-publication`) is serif display type, monospace metadata, and generous space on the `#eaeef2` canvas. Home, carry, patterns, archive and settings sit here. The case page, with its outcome in the rail, stays in the tool register.

The transition is the judgment. The user works in a familiar review tool, locks a decision, and receives the record in a publication voice.

The ground is a cool neutral and code always sits on pure white. GitHub's diff greens are calibrated against white and turn muddy on a warm paper tone. Where a publication page has to show code, the diff goes inside a white `tool-band` and the page keeps its own tint.

Primer's primary button is green by default. Every primary action here is repainted to ink, because no outcome in this product may be rendered in green or red.

`frontend/src/styles/app.css` carries the tokens from the design package, the two register classes, and the handful of figures Primer has no primitive for. `frontend/src/styles/diff.css` is separate and pins the diff palette.

## Layout

Every screen composes from Primer's own layout primitives. `PageLayout` supplies the page skeleton, `PageLayout.Header` the masthead, `PageLayout.Content` the main column, and `PageLayout.Pane` the rail. `Stack` handles every vertical and horizontal run inside those regions, `PageHeader` renders the case page's title area, and `Text`, `Label`, `Link` and `Button` carry the rest. Primer React 38 exports no `Box` and no `sx` prop, so every layout decision is a primitive with props.

| Screen | Container | Header | Content | Pane |
| --- | --- | --- | --- | --- |
| Case | `full` | repository, title, purpose | the diff at full width | review rail, `position="end"`, sticky |
| Archive | `xlarge` | masthead | change list | facets, `position="end"` |
| Home | `xlarge` | none | two columns, question beside the change | none |
| Carry, Patterns, Settings | `medium` | masthead | one column | none |

`PageLayout` accepts only `none`, `condensed` and `normal` for its own padding. Publication pages therefore pass `padding="none"` and take their outer spacing from `register-publication`. Primer's own padding rule owns padding on a `Stack`, so a class on a `Stack` never sets it. A padded surface is a plain element wrapping a `Stack`.

## One diff renderer

Every page that displays a change imports the same React `DiffView`. It passes a standard patch to `react-diff-view` for files, hunks, lines, gutters and word-level edit spans. Shiki supplies tokens through the library's token API, applying the `github-light` grammar to Go and Python. The repository has no local row renderer and no vendored highlighter. The wrapper adds file summaries, evidence-line controls, sticky headers, and Primer expand-context controls, and it keeps changed lines permanently visible.

The toolbar carries a Unified and Split control, the same choice GitHub offers on a Files changed tab. Split renders both sides of every hunk with their own gutters and a rule between the panes. The choice is remembered per browser. In either layout, diff code is 12px/20px monospace, keeps tabs at four spaces, never wraps, and scrolls horizontally.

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
- The Caller, Test, Issue thread and Change history tabs reveal other artifacts. Opening one before submitting is recorded with the judgment.
