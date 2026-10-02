# Accounts and ownership

A browser first asks `/api/me` who it is and receives a guest credential if it has none. Private routes then resolve the owner from that credential alone. Signing in runs Google's authorization-code flow through Authlib and maps the issuer and subject to an account. In one transaction it attaches or merges the guest, revokes the guest credential and issues a new account credential. Another device that signs in to the same account sees the same owner. Signing out revokes that credential and returns the browser to a guest.

## Tables

| Table | Holds |
| --- | --- |
| `sessions` | One row per owner, a guest browser or an account. It keeps its original name so earlier releases still run. |
| `accounts` | The internal user id, unique on issuer and subject. Email and name are profile only. |
| `auth_sessions` | The SHA-256 of each opaque credential, its owner, whether it is a guest or account credential, expiry and revocation |

## Credentials

The `licode_session` cookie is HttpOnly and SameSite=Lax, and it is Secure when the public origin is HTTPS. Guest credentials slide for 365 days. Account credentials end after 14 idle days or 30 days in total.

Every unsafe API request must carry the `X-CSRF-Token` that `/api/me` returns. When the browser sends an `Origin`, it must match the configured public origin. Every private response names its owner in `X-LiCode-Owner`, a one-way reference, and the page drops any response served for another owner. A sign-out, expiry or account switch in one tab reaches the others through a `BroadcastChannel`, cancels private queries and remounts every screen.

## Claiming guest work

A guest that holds saved work or drafts is asked at sign-in whether to keep it. The claim fills the account and never overwrites it.

| Record | When the account already has an owner |
| --- | --- |
| Investigations, their events and kept records | Move whole. Events are never rewritten. |
| Practice calls | Move where the account has no call on that item. An overlapping guest call is dropped and reported, so aggregates never count one person twice. |
| Carries | Move where the account has no carry for that motif |
| Manifest | Adopted only if the account has none |
| Prompt and shortcut flags | Either set means set |
| Resume path | The guest's, when the account's is still Home |

A first sign-in turns the guest owner itself into the account owner. The account row, its owner and the guest owner are locked in that order, so repeated callbacks and competing tabs attach one guest to at most one account. A claim needs the guest credential that started the sign-in. Declining parks the guest credential in an HttpOnly `licode_guest` cookie scoped to `/api/auth`, and signing out returns to it. A claim into an existing account is refused when the combined work would pass the per-person caps that [Storage caps](investigation.md#storage-caps) lists. The guest is then parked the same way, with its work intact, and the sign-in notice says why.

Guest cookies from before accounts keep working. The accounts migration stores the SHA-256 of every existing non-cohort owner id as that owner's guest credential, which is exactly the value its browser already holds. An unknown UUID, a seeded cohort id, or the id of a guest already claimed opens nothing.

## Export and deletion

Settings shows who is signed in and signs out here or on every device. It downloads every saved record as JSON, and it deletes the owner after the words "delete my activity" are typed. Deleting an account removes the account, its owner, every record and every credential. Its practice calls leave the shared response counts and medians. Kept checks exported earlier stay valid files on the engineer's machine.

## Execution

Guests and accounts run checks in their own browser, in the sandbox that [Browser execution](investigation.md#browser-execution) describes. The server executes nothing, so no setting turns running edited code on or off. The server still validates every saved edit against the case's source policy, and an owner's edits run only in that owner's browser.
