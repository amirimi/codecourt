# Design

Each screen picks one of two visual registers with a single class, composes its layout from Primer's own primitives, and renders any code through one shared diff component. Colour comes from one of two themes, a light theme and Midnight, picked by the browser. Seven product principles decide everything those four leave open.

## Principles

1. This is a review tool. Where a choice about reading or reviewing code is ambiguous, do what GitHub does, because familiarity is the feature. The diff, its colours and its controls follow GitHub. The pages around them carry CodeCourt's own palette and type.
2. Code is the content and everything else is chrome. Code gets width, density and full attention. Prose gets a readable measure.
3. A capability gets a page only if a user would deliberately navigate to it. Otherwise it appears at the moment it changes what happens next, then gets out of the way. Archive and History are destinations. The onboarding wizard is a moment.
4. Deliver value before asking for input. Reading a case, its context and preparing an answer need nothing, and there is no tour and no modal. Submitting an answer is the one step that asks for sign-in, and the prepared answer survives it. A first sign-in then runs a wizard of at most two steps, GitHub and topics, which the prepared answer also survives and every step of which can be skipped.
5. Labels name what the user gets, never what the action does to the system.
6. Reveal the record, never grade it. A historical outcome is no answer key, so agreement and disagreement with it render identically and only the words differ. Outcomes get no colour coding, celebration, marking or animation. Journey cases are authored with one defensible answer, so their result says right or wrong in words, in one colour and one layout for both.
7. Honesty beats polish in every empty state. Below five responses the screen says so and shows counts, never a number that was not earned.

CodeCourt has no leaderboards, public ranks, percentiles, peer comparisons, points, XP or badges. Every adapted case has inspectable public provenance, so a ranked score would be easy to game. That grammar would also present CodeCourt as a junior practice product.

Progress stays personal. Sharing sends a link and a line of text, never the sender's name, photo or answers, and a score only when the learner adds it. A journey shows one mark per case, a count such as "3/5 completed" and a small day streak, and nothing else. The marks are the one figure that carries progress, and the count and streak sit beneath them in the metadata voice. During a case the rail shows only "Case 3 of 5". Completing a case fills its mark over about 400 ms, and under reduced motion it fills at once. A lapsed streak simply disappears and no copy mentions a missed day.

## Two visual registers

One class on the `PageLayout` root decides which register a screen is in, and nothing else in a screen makes that choice.

- **Tool** (`register-tool`) is GitHub density, unadapted GitHub diff colours, and sans throughout, with the code and the rail on panels. The case page and anything showing code sit here. Section labels are 12px semibold sentence case in the muted foreground, the way a GitHub sidebar labels Reviewers and Assignees.
- **Publication** (`register-publication`) is serif display type, monospace metadata, and generous space. Home, History, archive, the journey page, settings and the onboarding wizard sit here.

Both registers share the theme's ground, so moving between them changes type and density without a flash of a different background.

The transition is the judgment. The user works in a familiar review tool, locks a decision, and receives the record in a publication voice.

## Themes

The browser picks the theme before the first frame. An inline script at the top of `frontend/index.html` reads the stored choice and sets `data-theme` on `<html>`. The stylesheets pick their tokens by that attribute, and `AppTheme` passes the same mode to Primer. A person can override the system in Settings → Account → Appearance with System, Light or Midnight, and the choice stays in their browser.

| Role | Light, Rose quartz | Midnight |
| --- | --- | --- |
| Ground, every page and the header | `#f7f2f4` | `#0e1120` |
| Panel, cards, rail and rows | `#fffdfe` | `#151a2d` |
| Text | `#2a1f24` | `#e7e9f3` |
| Accent, links, focus and the current step | `#4f46e5` | `#8b93ff` |
| Accent fill, primary buttons, chosen topics and progress marks | `#4f46e5` | `#5b5fe3` |

Code sits on its own diff panel with GitHub's light palette in the light theme and GitHub's dark palette in Midnight. Shiki writes both GitHub colours on every token, so a theme switch recolours code without highlighting it again. A light diff never sits on the Midnight ground.

Primer's primary button is green by default. Every primary action here is repainted to the accent fill, because no outcome in this product may be rendered in green or red. A picked answer is a choice, so it keeps the neutral strong fill, and the accent marks only the action that comes next.

`frontend/src/styles/app.css` carries the colour tokens, the two register classes, and the handful of figures Primer has no primitive for. `frontend/src/styles/diff.css` is separate and pins the diff palette in its own tokens.

Every colour has a role-named token, defined once in `:root` for the light theme and once in `:root[data-theme='dark']` for Midnight. Examples are `--ground` for the page background, `--panel` for cards, `--text-muted` for secondary text, `--strong` for neutral emphasis and `--inverse` for command blocks. No rule outside those blocks names a colour. `frontend/src/styles/tokens.test.ts` fails the build on one that does, on a Midnight block missing a light colour, and on any text pair below 4.5:1 or focus and accent fill below 3:1 in either theme.

## Layout

Every screen composes from Primer's own layout primitives. `PageLayout` supplies the page skeleton, `PageLayout.Header` the masthead, `PageLayout.Content` the main column, and `PageLayout.Pane` the rail on publication pages. The case page is a workspace of its own, laid out in CSS grid without `PageLayout`. `Stack` handles every vertical and horizontal run inside those regions, and `Text`, `Label`, `Link` and `Button` carry the rest. Primer React 38 exports no `Box` and no `sx` prop, so every layout decision is a primitive with props.

| Screen | Container | Header | Content | Pane |
| --- | --- | --- | --- | --- |
| Archive | `xlarge` | masthead | journey list | none |
| Home | `xlarge` | none | two columns, the proposition beside the featured change's code, then the journey band and the entries below on the same column lines | none |
| Journey | `large` | masthead | the destination, the progress or completion state, the service figure and the ordered cases | none |
| Welcome | `medium` | none | the step bar, one headline and one line, the step's content, and a row of actions that sticks to the bottom | none |
| History | `large` | masthead | the kept calls, newest first | none |
| Settings | one column of at most 44rem | the serif headline and a row of monospace tabs | groups of rows divided by hairline rules, with no boxed panels | none |

The case workspace follows CodeRabbit's and Graphite's review layouts, quieter than either. A bar holds the journey and the case's place in it, the title on one line, and **Make your call** at the right end. The situation, the project and its language sit under the bar. From 1024px the window holds three columns that scroll on their own.

| Column | Width | Before the call | After the call |
| --- | --- | --- | --- |
| Rail | 220px, 184px below 1280px | **Code**: the change and each context view as a vertical tab list. **Files** when the change has several | **Unwind** joins it: the kept call, then each event, numbered |
| Centre | what the rail and the panel leave | the selected view | the same, and the drawing as a **Drawing** view |
| Panel | up to 400px, 320px below 1280px | the drawing, when the case has one. A case without one has no panel | Unwind, one step at a time, with **Earlier**, the step count and **What happened next** at its foot |

`[` hides the rail, `]` the panel and Z both. J and K move through the views before the call and through Unwind's steps after it, and U switches unified and split. Selecting a step marks the lines it cites and brings them into view. Below 1024px the views, the drawing and Unwind become one row of tabs, and **Make your call** floats at the bottom right of the screen.

Below 768px only unified is offered.

`PublicationLayout` closes a page with `SiteFooter`, one muted row of links under a hairline rule that sits at the bottom of the window on a short page and stacks below 768px. Cases show code and have no footer. The onboarding wizard keeps its actions at the bottom, so it uses `PublicationShell`, which is the same page without one.

`PageLayout` accepts only `none`, `condensed` and `normal` for its own padding. Publication pages therefore pass `padding="none"` and take their outer spacing from `register-publication`. Primer's own padding rule owns padding on a `Stack`, so a class on a `Stack` never sets it. A padded surface is a plain element wrapping a `Stack`.

## Link preview cards

A pasted CodeCourt link unfurls into a card in the publication register, laid out at 1200×630 and rendered at 2400×1260 so its text stays sharp after a platform recompresses it. It is drawn in Midnight, with the CodeCourt logo, words in Schibsted Grotesk and code in IBM Plex Mono. The template embeds both fonts, so every machine draws the same card. A case card shows the case's title beside the opening lines of the change, on a dark code band in GitHub's dark diff colours. A journey card shows its title with empty step marks. Every other page shows the site card, "AI writes the code. You still answer for it." Beside its headline, a vertical path runs from the change, its caller, a library and the docs to **Your call**, then to the dates of what happened next. The dates come from one case's Unwind, and the card names neither the case nor its events. No card carries an outcome, an answer, a result or anything about the person who shared it.

## Logo

The symbol is two offset tiles. The front one is the change, and the accent one behind it is the engineer who stands behind it. The site icon shows both tiles in white on `#4f46e5`, readable at 16px on light and dark tabs.

`docs/assets/logo/` holds the symbol, the wordmark and the two combined, each for light grounds, for dark grounds and in one colour. Their text is outlined, so no file needs a font. The wordmark is Schibsted Grotesk Bold.

The header shows the combined logo 20px high from `frontend/public/logo.svg`. Its tiles and wordmark take `--text` and `--accent`, so it follows the theme. The app and the server's HTML each draw the header, and both use that one file.

| Ground | Front tile and wordmark | Back tile |
| --- | --- | --- |
| Light | `#2a1f24` | `#4f46e5` |
| Dark | `#e7e9f3` | `#8b93ff` |

## One diff renderer

Every page that displays a change imports the same React `DiffView`. It passes a standard patch to `react-diff-view` for files, hunks, lines, gutters and word-level edit spans. Shiki supplies tokens through the library's token API, applying the `github-light` grammar to Go and Python. The repository has no local row renderer and no vendored highlighter. The wrapper adds file summaries, evidence-line controls, sticky headers, and Primer expand-context controls, and it keeps changed lines permanently visible. Each changed line opens with three lines either side, and every header that encloses it stays in view, from its first line to the end of its signature, however far above the change it sits. The rule reads only indentation and brackets, so it holds for Python and Go alike.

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
- The context tabs show other code from the reviewed commit. Opening one before the call is recorded with the call.
