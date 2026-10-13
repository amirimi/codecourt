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

## Claiming guest work

A guest that holds saved work or drafts is asked at sign-in whether to keep it. The claim fills the account and never overwrites it.

| Record | When the account already has an owner |
| --- | --- |
| Investigations, their events and kept records | Move whole. Events are never rewritten. |
| Practice calls | Move where the account has no call on that item. An overlapping guest call is dropped and reported, so aggregates never count one person twice. |
| Carries | Move where the account has no carry for that motif |
| Manifest | Adopted only if the account has none |
| Manifest prompt flag | Either set means set |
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

Settings shows who is signed in and signs out here or on every device. It downloads every saved record as JSON, including the photo address, and it deletes the owner after the words "delete my activity" are typed. Deleting an account removes the account, its owner, every record and every credential. Its practice calls leave the shared response counts and medians. Kept checks exported earlier stay valid files on the engineer's machine.

## Execution

Guests and accounts run checks in their own browser, in the sandbox that [Browser execution](investigation.md#browser-execution) describes. The server executes nothing, so no setting turns running edited code on or off. The server still validates every saved edit against the case's source policy, and an owner's edits run only in that owner's browser.
