# Accounts and ownership

A browser first asks `/api/me` who it is and receives a guest credential if it has none. Private routes then resolve the owner from that credential alone. Signing in runs Google's or GitHub's authorization-code flow through Authlib and maps the provider's issuer and subject to an account through its identity. In one transaction it attaches or merges the guest, revokes the guest credential and issues a new account credential. Another device that signs in to the same account sees the same owner. Signing out revokes that credential and returns the browser to a guest.

Guests can read every case, prepare answers and work through investigations. Submitting a practice judgment or an investigation call needs an account credential, and a guest receives 401 with code `sign_in_required` while nothing is stored. Predictions, runs, edits and kept checks stay open to guests.

## Tables

| Table | Holds |
| --- | --- |
| `sessions` | One row per owner, a guest browser or an account. It keeps its original name so earlier releases still run. |
| `accounts` | The internal user id. Email, name and the photo address are profile only, taken from the latest sign-in. |
| `account_identities` | One row per provider for an account, Google or GitHub, unique on issuer and subject. A GitHub row also keeps the login. |
| `github_snapshots` | One row per GitHub identity with its public repository count and up to 100 owned repositories. Each read replaces it. |
| `account_tags` | One row per topic an account chose, as a canonical tag in GitHub's topic format. `accounts.onboarded_at` records when the account finished the onboarding wizard. `account_topics`, which held the keys of the retired topic list, stays for one release so a rollback still reads it. |
| `topic_counts` | One row per topic with the number of public GitHub repositories carrying it and when it was counted. Every account shares it, it describes no person, and no export includes it. |
| `auth_sessions` | The SHA-256 of each opaque credential, its owner, whether it is a guest or account credential, expiry and revocation |
| `interaction_records` | Steps an owner took, for finding where people stop. See [Interaction records](#interaction-records). |

## Credentials

The `licode_session` cookie is HttpOnly and SameSite=Lax, and it is Secure when the public origin is HTTPS. Guest credentials slide for 365 days. Account credentials end after 14 idle days or 30 days in total.

Every unsafe API request must carry the `X-CSRF-Token` that `/api/me` returns. When the browser sends an `Origin`, it must match the configured public origin. Every private response names its owner in `X-LiCode-Owner`, a one-way reference, and the page drops any response served for another owner. A sign-out, expiry or account switch in one tab reaches the others through a `BroadcastChannel`, cancels private queries and remounts every screen.

## GitHub

A guest chooses **Continue with GitHub** in the sign-in dialog, or a signed-in account chooses **Connect GitHub** in Settings. `POST /api/auth/github/login` or `POST /api/auth/github/connect` records the flow and returns GitHub's authorize URL, which asks for no scopes and uses PKCE. GitHub returns the browser to `GET /api/auth/github/callback`. There the server exchanges the code, reads `/user` and one page of `/user/repos?type=owner&sort=pushed&per_page=100` with the token, and drops the token. A sign-in then runs the same transaction as Google's. A connection attaches the identity to the account that asked, and only while the browser is still signed in to it.

The identity's issuer is `https://github.com` and its subject is GitHub's numeric user id, which survives a renamed login. LiCode never joins accounts by email. A connection is refused when the GitHub identity already belongs to another account, or when the account already has a different GitHub identity. Disconnecting deletes the identity and its snapshot, and an account whose only identity is GitHub can't disconnect it.

The snapshot leaves out forks and archived repositories, and keeps each repository's name, primary language, topics, stars and last push. A person with more than 100 owned repositories is represented by the 100 pushed most recently, and the snapshot keeps `public_repos` so the gap shows. A failed `/user` read fails the sign-in. A failed repository read still signs the person in and keeps the previous snapshot. Settings shows the login, the read date and the five most common languages, and the export includes every identity and snapshot. No other person ever sees them.

## Google One Tap

A guest page loads Google Identity Services when sign-in is configured, using the client id `/api/me` reports as `one_tap_client_id`. The page asks `GET /api/auth/one-tap` for a single-use nonce, which the server keeps in the `licode_oauth` session cookie, and passes it to Google. The prompt is offered at most once per browser session, and a dismissal ends it for that session. Google's own FedCM cooling-off period may suppress it longer.

When the person accepts, the page posts the credential to `POST /api/auth/one-tap` with its CSRF header. The server pops the nonce and verifies the ID token's signature, issuer, audience, expiry and nonce with Authlib against the provider's published keys. It then runs the same sign-in transaction as the redirect flow and keeps the guest's work. The page replaces its identity without navigating, so the open case and any prepared answer stay on screen. The **Sign in** button stays available everywhere.

Google shows the prompt only on origins listed under the OAuth client's Authorized JavaScript origins.

## Onboarding

A first sign-in runs a short wizard, and the wizard returns the person to the page they signed in from. The person signs in through the dialog or One Tap. An account that signed up with Google is then offered GitHub at `/welcome/github`, and connecting returns to the next step. At `/welcome/topics` the person picks topics from the ones LiCode offers or types their own, then goes back to the case with the prepared answer intact, or to Home.

The wizard opens only right after a sign-in, and only while `accounts.onboarded_at` is empty. A session that was already open is never interrupted. A person who leaves part way sees the wizard again at the next sign-in. Saving or skipping the topics step sets `onboarded_at`.

A topic is a tag in GitHub's topic format, lowercase letters, digits and hyphens, at most 50 characters. `GET /api/account/topics` builds the list from the GitHub snapshot in `app/topics.py`, in this order.

1. It keeps the repositories pushed within the last 730 days. One without a readable last push counts for nothing.
2. Each kept repository yields its tags and its primary language as one more tag. Every tag is lowercased, folded through the alias table and dropped when it is a stop word, so `golang` counts as `go` and `hacktoberfest` never appears.
3. Each tag gets one point from every kept repository that carries it. A direct dependency gives half a point when it names one of GitHub's featured topics, trying shorter prefixes at each hyphen, so `spring-boot-starter-web` counts as `spring-boot`. A repository gives a topic at most one point, so a tag and the same dependency never add up to more.
4. Every point is multiplied by its repository's recency, `1 − 0.25 × days since the last push / 730`. A push today counts in full and one two years old counts three quarters.
5. A tag's points are multiplied by its weight, `clamp(0.5 + (log10(repositories) − 3) / 4, 0.5, 1.0)`, from `topic_counts`. A tag at 1,000 repositories weighs 0.5 and one at 100,000 or more weighs 1.0. A tag counted below 1,000 is never suggested. A tag not counted yet weighs 0.5 and can show until a run counts it.
6. The 30 strongest tags form **In your repositories**, by weighted points, then by the most recent push, then by name. The tags tracks and practice items use, and the person's repositories lack, fill it to 30 under **On LiCode**. They are all a person without GitHub or without a recent tagged repository sees.
7. Every other repository tag waits under a collapsed **More from your repositories** in the same order.

After every GitHub sign-in, connect or Refresh, a background task in the app's own process reads those dependencies. It lists the root of each repository pushed in the last two years, ten at a time, and fetches the files `app/dependency_files.py` recognises, such as `pyproject.toml`, `requirements.txt`, `go.mod`, `package.json`, `Cargo.toml`, `pom.xml`, `build.gradle`, `Gemfile`, `composer.json` and `*.csproj`. Lockfiles and files over 1 MB are skipped. The task holds the GitHub token in memory only, stops after 60 seconds or at a lasting rate limit, and writes the names into the snapshot with `dependencies_read_at`. A restart loses it, and the next Refresh reads again.

Before it writes those names, the same task counts the person's tags in `app/topic_counts.py`. It takes the tags that were never counted or were counted more than 30 days ago, strongest points first, and asks GitHub's repository search for `topic:<tag>` with one result per page, one request at a time. GitHub allows 30 searches a minute for one token, so a run counts at most 30 tags and leaves the rest for a later run. A tag whose answer holds no count stays uncounted and the run moves on. A rate-limit refusal or the 60-second deadline ends the counting, and what it counted is kept. While the task may still be running, `GET /api/account/topics` reports `dependencies_pending`, and the topics pages ask again every two seconds for up to 60 seconds. Until the person changes a choice, the page follows the selection the server sends, so topics counted late can still start selected. Every GitHub request goes through `github_get` in `app/github_requests.py`, the only code that retries one. The task allows three retries after cool-downs of 1, 2 and 4 seconds, or the wait GitHub's `Retry-After` asks for, and the sign-in callback's own reads allow none. No queue or schedule refreshes anyone's topics.

The alias table is GitHub's, from the featured topics of `github/explore` in `app/fixtures/topic_aliases.json`, with LiCode's own aliases, language names and stop words in `app/fixtures/topic_aliases_extra.yaml` laid over it. `python -m app.topic_aliases` regenerates the JSON from a local clone, and the server never fetches it. A chip shows GitHub's display name when there is one, and the tag otherwise.

The five strongest tags of the main list start selected before onboarding finishes. Afterwards the saved tags start selected. The picker shows selected topics in a **Your topics** row and takes them out of their groups. Pressing a chip in a group moves it to the end of the row, and pressing it in the row returns it to its rank. A saved or typed topic that no group offers returns under **Added by you** when removed. `PUT /api/account/topics` replaces the set under a lock on the account row, so the same body twice leaves the same state. It refuses a tag that is not canonical, such as `golang` or `Not A Tag`, and more than 100 tags with 422, and a guest with 409. An account therefore holds at most 100 tags. The topics payload carries that limit as `save_cap`, and at the limit the picker holds back unchosen chips and the **+** chip. Settings → Topics saves each change as it happens, one request at a time, and the latest set waits while a request is in flight. A failure shows a message with **Try again**. Opening that page saves the preselection of an account that has not finished onboarding once `dependencies_pending` is false, which finishes its onboarding. The wizard saves only when it ends.

A dashed **+** chip ends the **Your topics** row and opens a field for typing a topic. `POST /api/account/topics/resolve` folds the text through the same alias table and answers with its tag and label, without asking GitHub and without saving anything. It refuses text outside the tag format or a stop word with 422. LiCode knows GitHub's featured topics, the targets of the alias table and every tag in `topic_counts`. Any other tag comes back with the known tag fewest edits away, at most two, as a suggestion, so `kubernetez` suggests `kubernetes`. The field then asks "Did you mean Kubernetes?". Pressing the suggestion adds it, and sending the same text again adds the text as typed. A typed topic lands in the row selected, and the floor never applies to it.

Suggestions read a profile in `app/suggestions.py`. A tag the account saved counts 1.5, whether or not its GitHub snapshot also holds it, and a tag only that snapshot holds counts 1. A challenge's score adds up the strengths of the tags it carries. One chosen tag therefore outweighs one found tag, and two found tags outweigh one chosen tag. A found tag counts 1 whatever its points, recency or popularity, and the 1,000-repository floor does not apply to it. Nothing records a removed topic, so it falls back to 1 while the snapshot holds it, and disconnecting GitHub removes every found tag. Matching reorders and hides nothing.

Home leads with the unjudged item scoring highest, and after a call the next change follows the same score within the current filter. Ties go to the featured item, then the lowest `difficulty_tier`, then catalog order. With no shared tag, Home keeps the featured item and then catalog order, and the next change keeps the next one in catalog order. Home features the track of the latest attempt, else the unfinished track scoring highest, else the first unfinished one. The other tracks follow in the same order. The chosen topics replace Home's audience line, and Settings edits them at `/settings/topics`.

## Claiming guest work

A guest that holds saved work or drafts is asked at sign-in whether to keep it. The claim fills the account and never overwrites it.

| Record | When the account already has an owner |
| --- | --- |
| Investigations, their events and kept records | Move whole. Events are never rewritten. |
| Practice calls | Move where the account has no call on that item. An overlapping guest call is dropped and reported, so aggregates never count one person twice. |
| Carries | Move where the account has no carry for that motif |
| Resume path | The guest's, when the account's is still Home |

A first sign-in turns the guest owner itself into the account owner. The account row, its owner and the guest owner are locked in that order, so repeated callbacks and competing tabs attach one guest to at most one account. A claim needs the guest credential that started the sign-in. Declining parks the guest credential in an HttpOnly `licode_guest` cookie scoped to `/api/auth`, and signing out returns to it. A claim into an existing account is refused when the combined work would pass the per-person caps that [Storage caps](investigation.md#storage-caps) lists. The guest is then parked the same way, with its work intact, and the sign-in notice says why.

The sign-in notice appears under the header when a sign-in moved, dropped or refused the guest's work. A plain sign-in shows no notice, because the account button already names who is signed in. A confirmation or a cancellation closes after 8 seconds, and the timer pauses while the pointer or keyboard focus is on it. A warning or a failure stays until it is dismissed.

Guest cookies from before accounts keep working. The accounts migration stores the SHA-256 of every existing non-cohort owner id as that owner's guest credential, which is exactly the value its browser already holds. An unknown UUID, a seeded cohort id, or the id of a guest already claimed opens nothing.

## Interaction records

Each row holds a time, an owner, a kind, an optional subject that is an item slug or a case key, and a JSON detail of at most eight short values. Rows hold no IP address and no user agent.

| Kind | Written by |
| --- | --- |
| `visit`, once per browser session | The page |
| `case_opened`, `context_opened`, `outcome_viewed`, `next_case`, `carry_opened` | The page, with the item slug |
| `sign_in_prompted`, `one_tap_shown`, `one_tap_dismissed` | The page |
| `sign_in_completed`, with the method and the claim mode | The server, inside the sign-in transaction |

The page posts its steps to `POST /api/interactions`, which accepts only the page's kinds. Judgments and investigation events are already stored, so they are never copied here. Each owner keeps at most 2,000 records and recording stops silently beyond that. A guest claim moves the guest's records to the account. Export includes them, and deleting an owner deletes them.

This query reads the practice funnel by day:

```sql
SELECT date_trunc('day', created_at) AS day,
       count(DISTINCT session_id) FILTER (WHERE kind = 'visit') AS visitors,
       count(DISTINCT session_id) FILTER (WHERE kind = 'case_opened') AS opened_a_case,
       count(DISTINCT session_id) FILTER (WHERE kind = 'sign_in_prompted') AS asked_to_sign_in,
       count(DISTINCT session_id) FILTER (WHERE kind = 'sign_in_completed') AS signed_in,
       count(DISTINCT session_id) FILTER (WHERE kind = 'outcome_viewed') AS read_an_outcome,
       count(DISTINCT session_id) FILTER (WHERE kind = 'next_case') AS continued
FROM interaction_records
GROUP BY 1
ORDER BY 1;
```

Submissions per day come from `judgments.created_at`, and investigation progress comes from `investigation_events`.

## Profile photo

Each sign-in, by redirect or One Tap, reads Google's `picture` claim and stores it as `accounts.picture_url`, replacing the previous value. `picture_url` in `app/accounts.py` keeps only an absolute `https` address of at most 2,048 characters without userinfo, and stores nothing otherwise. `/api/me` returns it, and the header's account button shows it as a 20px avatar with an empty `alt` and `referrerpolicy="no-referrer"`. LiCode never copies the image. The browser loads it from Google, which therefore sees each page load that shows it but not which page. The button shows the person icon when the address is empty or the image fails to load.

## Export and deletion

Settings shows who is signed in and signs out here or on every device. It downloads every saved record as JSON, including the photo address, the chosen topics and `onboarded_at`, and it deletes the owner after the words "delete my activity" are typed. Deleting an account removes the account, its owner, every record and every credential. Its practice calls leave the shared response counts and medians. Kept checks exported earlier stay valid files on the engineer's machine.

## Execution

Guests and accounts run checks in their own browser, in the sandbox that [Browser execution](investigation.md#browser-execution) describes. The server executes nothing, so no setting turns running edited code on or off. The server still validates every saved edit against the case's source policy, and an owner's edits run only in that owner's browser.
