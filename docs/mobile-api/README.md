# AutoGig mobile API handoff (agency and freelancer apps)

For the native mobile app. Documentation only: nothing here changes the backend or the web app.

| | |
|---|---|
| Production API | `https://autopilot-api-ybq7.onrender.com` (paths start with `/api`) |
| Describes | the routes as checked against production backend commit `2f0e7d0` (PR #25, 2026-12-28); production now runs `96e464f`. `main` has later commits that are **not** covered here (the backend release `96e464f`, deployed 2026-12-29, added `GET /api/freelancer/bid/capability` and `GET /api/billing/checkout-status`; see `docs/release-2026-12-29-96e464f.md`). |
| Machine-readable | [`openapi.json`](openapi.json): OpenAPI 3.1, 112 operations (111 live, plus `POST /api/auth/refresh`, **not live yet**), filtered to what the agency and freelancer apps need |
| Roles | In the API the account role **`admin` means an Agency account**. The other mobile role is `freelancer`. |

**How to read this pack.** Facts marked *Tested* were checked against production with synthetic QA accounts on 2026-12-28. Facts marked *From code* were read from the backend source and not exercised against production. Things I could not establish are listed under [Known gaps](#known-gaps) instead of being guessed. Example bodies use fake data and were captured from a local test instance of the same code.

## 1. Authentication for a native app

A native app uses a **bearer token**, not browser cookies.

1. **Sign up**: `POST /api/auth/signup` with `{"name","email","password","role","acceptedTerms"}`. `role` is `admin` (agency, the default) or `freelancer`. `password` is at least 8 characters. `acceptedTerms` must be the object from `GET /api/legal/versions` (`{"terms","privacy","required"}`); without it: 422 "Accept the Terms of Service and Privacy Policy to create an account." Duplicate email: 409. *Tested* locally; *Tested* on production for signup with this body.
2. **Log in**: `POST /api/auth/login` with `{"email","password","role"}`. Send the role the account was created with: a mismatch is 403 "This account is registered as 'admin' — select that role above to sign in." (*Tested*). Do **not** send the header `X-Session-Mode: cookie`. Without it the response contains the token in the body (*Tested*, no `Set-Cookie`):
   ```json
   { "ok": true, "token": "<JWT>", "user": { "id": "u-…", "role": "freelancer", "needsTermsAcceptance": false, "twoStepEnabled": false, "…": "…" } }
   ```
3. **Send the token** on every request: `Authorization: Bearer <token>`. Bearer requests need no CSRF token and no `Origin` header (*Tested*: none sent).
4. **Two-step sign-in** (only for accounts that turned it on, `user.twoStepEnabled`): login returns `{"ok":true,"twoStepRequired":true,"challenge":"…","expiresInSeconds":N}` and no token. Then `POST /api/auth/login/two-step` with `{"challenge","code"}` (authenticator code) or `{"challenge","recoveryCode"}`; the response has the token like a normal login. The challenge works once; wrong codes count toward a 15-minute lockout. *From code.* Setup endpoints are `/api/me/two-step/*`.
5. **Expiry**: the token lasts **3600 seconds** (*Tested*: `exp − iat`). **Today there is no refresh endpoint**: when it ends, any call returns 401 (`"Session expired — please sign in again."`) and the app must sign in again. Refresh tokens are built but **not live yet**; see section 1a.
6. **Logout**: `POST /api/auth/logout` (bearer) revokes that token on the server; the same token then gets 401 `"Session ended — please sign in again."` (*Tested*). Changing or resetting the password revokes every older token (*From code*).
7. **Terms**: after login check `user.needsTermsAcceptance`. While it is true, almost everything is 403 `"Accept the current Terms of Service and Privacy Policy to continue."` except `/api/auth/me`, `/api/auth/logout`, `/api/me/terms*`, `/api/me/export` and `/api/me/deletion*`. Show the terms, then `POST /api/me/terms/accept` with the versions from `GET /api/me/terms` (`current.terms`, `current.privacy`). *From code*; `GET /api/me/terms` *Tested*.
8. **Other account states** (all 403 with a message in `detail`): scheduled deletion (`"This account is scheduled for deletion. Cancel the deletion in Settings to continue."`, cancel with `DELETE /api/me/deletion`), unverified email when verification is required (`"Verify your email address to continue."`). In production verification is **not required** today (`user.verificationRequired` is `false`), so ordinary routes work for unverified accounts; money features stay read-only and are not part of this pack. *From code.*
9. **Forgot password**: `POST /api/auth/forgot-password` `{"email"}` then `POST /api/auth/reset-password` `{"token","password"}`. The token arrives by email, and email sending is not set up in production yet (see gaps). *From code.*

### 1a. Refresh tokens (**not live yet**)

> **Not live yet.** This is built and tested on the branch `feat/mobile-refresh-tokens` and is **not deployed**. Until the backend release is announced, `X-Session-Mode: native` is ignored, there is no `refreshToken` in any response and `POST /api/auth/refresh` answers 404. Build against it, but keep the sign-in-again path working.

- **Opt in**: send `X-Session-Mode: native` on `POST /api/auth/signup`, `POST /api/auth/login` and `POST /api/auth/login/two-step`. A native signup is treated like a login: it returns a refresh token too (web signup is unchanged). Optionally send `X-Device-Name: <ASCII, up to 60 characters>` so the sign-in has a readable name in the sessions list. Without the header (and with `cookie`) nothing changes.
- **What you get**: the normal session response plus `refreshToken` (opaque, starts `rt1_`), `refreshExpiresIn` (2592000 seconds) and `refreshAbsoluteExpiresAt`. The access token is still 3600 seconds.
- **Two-step**: login with two-step returns only a challenge, with no tokens. The refresh token arrives with the response of `login/two-step`.
- **Refresh**: `POST /api/auth/refresh` `{"refreshToken"}`, no `Authorization` header. The answer is a full session response (same shape as login) with a **new** `refreshToken`. The old one is dead: **save the new one before using the new access token**, in the secure keystore (Keychain / Keystore), never in logs or analytics.
- **Lifetime**: a token expires 30 days after it was issued, so 30 days unused; the sign-in itself ends 90 days after login, however often it is used. After that the person signs in again.
- **One refresh at a time, always keep the newest token.** Call refresh when the access token is a few minutes from expiry, or once after a 401 on a normal call. Run **one refresh at a time** on the device: queue every other call behind it, and never send two refreshes in parallel (the server cannot tell your second request from a thief and may end the sign-in). Write the new refresh token to the keystore **before** using the new access token, replace the old one, and never send an older token while a newer one exists.
- **Failures**: every refusal is the same 401 `Session expired — please sign in again.` (unknown, expired, used, revoked, account changed). On 401: delete the stored token and show sign-in. On 429, 5xx, timeout or no network: keep the token and retry the **same** token later (cold start: allow up to 60 seconds).
- **Lost answer**: if the response never arrived, send the **same** token again, as many times as needed, but only within **2 minutes of the first time that token was used** (retries do not extend that time). Each retry returns a fresh pair and takes the previous unused replacement out of use, so exactly one token is ever usable. A replacement that a retry took out of use can never be redeemed: presenting it (for example a late reply you did receive after you had already retried) is treated as theft. Any other reuse of a used token (after the newer token was really used, or after 2 minutes) also ends the whole sign-in, and the app then asks the person to sign in again. So: always keep the newest token you received, replace it as soon as an answer arrives, and run one refresh at a time.
- **Ended by the server**: logout (send `{"refreshToken"}` in the logout body if the access token has expired), password change or reset, turning two-step on or off or creating new recovery codes, changing the email address, "sign out other sessions" (this device is kept), ending that device in the sessions list, a scheduled account deletion, and an account the server marks suspended. Changing the password signs out every device, this one included, after the fresh access token returned by `change-password` expires.
- **Role and status are re-checked on every refresh**, so a changed role shows in the new access token and a deleted, retired or suspended account cannot renew.
- **Sessions list**: `GET /api/me/sessions` shows each native device once with `"kind": "mobile"`; `DELETE /api/me/sessions/{id}` signs it out. Web rows have no `kind`.
- **Limits**: at most 10 live native sign-ins per account (the least recently used one ends when an 11th starts). Refresh has its own rate limit, apart from login: 10 a minute per device sign-in and 60 a minute per network address (429 with `Retry-After`).

## 2. Errors and what the app should do

Errors are JSON with a `detail` field. For almost all errors `detail` is **a string you can show to the user**. For **422 from request-body validation** `detail` is an **array** of `{type, loc, msg, input, ctx}` objects (*Tested* locally); show `msg` next to the field named by `loc[-1]`. Some 422s are a plain string (for example `"Password must be at least 8 characters."`). Handle both shapes.

| Status | Meaning in this API | App behaviour |
|---|---|---|
| 401 | No token, bad token, expired or revoked session. `detail` is one of `Not signed in.`, `Invalid session token.`, `Session expired — please sign in again.`, `Session ended — please sign in again.`. Wrong password on login is also 401 `Invalid email or password.` | On any route except login: drop the token and go to sign-in. Do not retry. Do not rely on a `WWW-Authenticate` header: the code sets it, but production did not return it (*Tested*). |
| 403 | The account's role, terms, verification or deletion state does not allow it (`Your account doesn't have access to this area.` for the wrong role, *Tested*). | Never retry. Show `detail`. For terms, open the terms screen. A 403 is **not** a logout. |
| 404 | Not found, or not yours (for example `Conversation not found.`). | Show "no longer available"; refresh the list. |
| 409 | Conflict: duplicate email on signup, stale version on `PUT /api/fleet/workflow` (`The workflow changed elsewhere. Reload and try again.`), conversation closed because the other person deleted their account. | Reload the item, tell the user, let them redo the change. Never overwrite silently. |
| 413 | Body over the limit: `That request is too large (limit 32 KB). Remove some items and try again.` (limit 2 KB on workflow restore and template). Live since PR #25 (*Tested* on production). | Keep the user's edits, show `detail`, do not retry the same body. |
| 422 | Validation. String or array `detail`, see above. | Show per field; fix and resend. |
| 429 | Rate limited. Header `Retry-After` (seconds). | Wait `Retry-After`, then retry once; show a notice if it repeats. |
| 5xx / network error / timeout | Server error, or the free instance is waking up (section 4). | Retry safe requests with backoff (section 4); for unsafe ones ask the user. |

## 3. Conventions

- **Dates and times**: ISO 8601 in UTC with a trailing `Z` (for example `2026-12-28T17:09:08Z`; some fields carry milliseconds). Due dates and deadlines are plain dates `YYYY-MM-DD` (the spec `deadline` must match `^\d{4}-\d{2}-\d{2}$`). Notification items use `created_at` (snake_case) while the rest of the API uses camelCase (`createdAt`).
- **Money**: JSON numbers in the **major unit** (for example `"rate": 55.0`, `"total": 1980.0`, `"budget": 24000.0`) with a currency code where one exists (`"currency": "USD"`, `user.preferences.currency`). Plan prices appear both as `price` (major unit) and `priceCents`. There are no integer-cents amounts elsewhere in this pack.
- **IDs**: opaque strings (`u-…`, 32-character hex). Do not parse them.
- **Pagination**: only messages and a few lists have it. `GET /api/pool/threads/{id}/messages` uses sequence cursors: no parameters = latest page; `before=<seq>` = older page; `after=<seq>` = newer messages for polling; `limit` 1–100 (default 50); the response has `hasMore`. `GET /api/radar/jobs` takes `q`, `kind`, `limit` and returns `total`. `GET /api/bids` takes `kind`, `stage`, `limit`. All other lists (specs, bids, notifications, threads, earnings) return **everything** in one array, unbounded. *From code.*
- **File uploads**: none of the routes in this pack accepts files (no `multipart/form-data`). Uploads exist only in the insurer routes, which are excluded.
- **Rate limits** (*From code*, per client IP address): 900 requests per minute in general; 20 per minute on sign-in, sign-up, password and verification routes together; 5 sign-ups per minute per IP while email verification is not required (as in production today); 30 chat messages per minute per user (10 while the email is unverified). Mobile networks share IP addresses, so expect occasional 429 on login. The values come from defaults in the code; production settings may differ.
- **Idempotency key**: `clientId` (8–64 characters, letters, digits, `_` and `-` only; your own unique value per message) on `POST /api/pool/threads` and `POST /api/pool/threads/{id}/messages`. Sending the same `clientId` again returns the existing message instead of a duplicate (*Tested* locally).

### Real time: polling, no push
There are **no websockets, server-sent events or push notifications** in the backend (searched the code). Poll:
1. `GET /api/pool/threads/unread` (cheap: `{"unread":0,"threads":0}`) for the badge.
2. `GET /api/pool/threads/{id}/messages?after=<last seq>` while a chat is open.
3. `GET /api/notifications` and `GET /api/messages/summary` for the rest.
A suggested interval of 15–30 s in the foreground and none in the background is **my suggestion, not from the code**; keep well inside the rate limits. Push notifications would need new backend work (device-token endpoint, sender).

## 4. Cold start, timeouts and retries

The production API runs on a free Render instance that sleeps when idle. *Tested* on 2026-12-28: the first request after idle took **55.9 s**, the next ones about 1 s. Normal calls then took 0.7–3 s (one `GET /api/me/sessions` 6.7 s, `GET /api/radar/jobs` up to 4 s).

- Use a **100–120 s timeout for the first request of a session** (or after the app was in the background a while) and show a "waking up the server" state; use **30 s** for later requests. A hanging first request is normal, not an error.
- A good wake-up request is `GET /health` (no sign-in; returns `{"status":"ok",…}`).
- **Safe to retry automatically** (with backoff, for example 1, 2, 4, 8 s up to about 70 s in total): all `GET` requests; `POST /api/pool/threads` and `POST /api/pool/threads/{id}/messages` **only with the same `clientId`**; `PUT /api/fleet/workflow` (it carries `expectVersion`, so a repeat after success returns 409 instead of double-saving).
- **Do not retry automatically** (ask the user, or re-read state first): `POST /api/auth/signup` and `POST /api/auth/login` (they spend the 20-per-minute budget; after a timeout, check with a fresh login once), `POST /api/pool/admin/specs` (no idempotency key; a retry can create a duplicate), `POST …/award`, `…/approve`, `…/reject`, `…/mark-paid`, `POST /api/me/deletion`, `POST /api/me/export`, and any `PATCH`/`DELETE` whose first attempt may have worked.
- 401, 403, 404, 413 and 422 are never retried. Retry 429 only after `Retry-After`.
- A failed load must never be shown as empty data (the web app had exactly that bug; see the store retry work in progress). Keep the last good data and show an error with a Retry button.

## 5. Endpoints by screen

All routes need `Authorization: Bearer <token>` unless marked "no sign-in". "Who" is the role that can call the route; the other role gets 403 (*determined by calling each route as both roles on a local test instance, plus the `agency_only` / `freelancer_only` guards in `routers/pool.py`*). Full parameters and bodies are in [`openapi.json`](openapi.json). **The server declares no response schemas**, so response shapes below come from observed examples.

### 1 Sign in and sign up

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/auth/forgot-password` | Both (no sign-in) | Forgot Password |
| POST | `/api/auth/login` | Both (no sign-in) | Login |
| POST | `/api/auth/login/two-step` | Both (no sign-in) | Login Two Step |
| POST | `/api/auth/logout` | Both (no sign-in) | Logout |
| POST | `/api/auth/reset-password` | Both (no sign-in) | Reset Password |
| POST | `/api/auth/signup` | Both (no sign-in) | Signup |

### 2 Account state, terms and email check

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/auth/change-password` | Both | Change Password |
| GET | `/api/auth/me` | Both | Me |
| POST | `/api/auth/resend-verification` | Both | Resend Verification |
| POST | `/api/auth/verify-email` | Both | Verify Email |
| GET | `/api/legal/versions` | Both (no sign-in) | Legal Versions |
| GET | `/api/me/terms` | Both | My Terms |
| POST | `/api/me/terms/accept` | Both | Accept Terms |

### 3 Profile and preferences

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/me/email/change` | Both | Request Email Change |
| POST | `/api/me/email/confirm` | Both | Confirm Email Change |
| GET | `/api/me/preferences` | Both | Get Preferences |
| PATCH | `/api/me/preferences` | Both | Update Preferences |
| PATCH | `/api/me/profile` | Both | Update Profile |

### 4 Security: sessions and two-step

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/me/sessions` | Both | List Sessions |
| POST | `/api/me/sessions/sign-out-others` | Both | End Other Sessions |
| DELETE | `/api/me/sessions/{session_id}` | Both | End Session |
| GET | `/api/me/two-step` | Both | Two Step Status |
| POST | `/api/me/two-step/disable` | Both | Two Step Disable |
| POST | `/api/me/two-step/enable` | Both | Two Step Enable |
| POST | `/api/me/two-step/recovery-codes` | Both | Two Step New Recovery Codes |
| POST | `/api/me/two-step/setup` | Both | Two Step Setup |

### 5 Your data: export and deletion

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/me/deletion` | Both | Deletion Status |
| POST | `/api/me/deletion` | Both | Request Deletion |
| DELETE | `/api/me/deletion` | Both | Cancel Deletion |
| GET | `/api/me/deletion/preview` | Both | Deletion Preview |
| POST | `/api/me/export` | Both | Export My Data |

### 6 Marketplace: agency

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/pool/admin/contracts` | Agency | Agency Contracts |
| POST | `/api/pool/admin/contracts/{contract_id}/milestones/{milestone_id}/approve` | Agency | Approve Milestone |
| POST | `/api/pool/admin/contracts/{contract_id}/milestones/{milestone_id}/reject` | Agency | Reject Milestone |
| GET | `/api/pool/admin/earnings` | Agency | Agency Earnings |
| POST | `/api/pool/admin/earnings/{earning_id}/mark-paid` | Agency | Mark Paid |
| GET | `/api/pool/admin/specs` | Agency | Agency Specs |
| POST | `/api/pool/admin/specs` | Agency | Create Spec |
| POST | `/api/pool/admin/specs/{spec_id}/award` | Agency | Award |
| POST | `/api/pool/admin/specs/{spec_id}/close` | Agency | Close Spec |

### 7 Marketplace: freelancer

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/pool/bid-credits` | Freelancer | Bid Credits |
| POST | `/api/pool/contracts/{contract_id}/milestones/{milestone_id}/deliver` | Freelancer | Deliver Milestone |
| GET | `/api/pool/earnings` | Freelancer | My Earnings |
| GET | `/api/pool/my-bids` | Freelancer | My Bids |
| GET | `/api/pool/my-contracts` | Freelancer | My Contracts |
| GET | `/api/pool/specs` | Freelancer | Open Specs |
| POST | `/api/pool/specs/{spec_id}/bid` | Freelancer | Place Bid |
| DELETE | `/api/pool/specs/{spec_id}/bid` | Freelancer | Withdraw Bid |

### 8 Messages

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/conversations` | Both | Conversations |
| GET | `/api/messages/summary` | Both | Summary |
| GET | `/api/pool/threads` | Both | List Threads |
| POST | `/api/pool/threads` | Both | Open Thread |
| GET | `/api/pool/threads/options` | Both | Thread Options |
| GET | `/api/pool/threads/unread` | Both | Unread Total |
| GET | `/api/pool/threads/{thread_id}/messages` | Both | Get Messages |
| POST | `/api/pool/threads/{thread_id}/messages` | Both | Send Message |
| POST | `/api/pool/threads/{thread_id}/read` | Both | Mark Read |

### 9 Notifications

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/notifications` | Both | List Notifications |
| POST | `/api/notifications/read-all` | Both | Read All Notifications |
| POST | `/api/notifications/{notif_id}/read` | Both | Read Notification |

### 10 Job Radar

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/radar/boards` | Both | Get Watched Boards |
| PUT | `/api/radar/boards` | Both | Put Watched Boards |
| GET | `/api/radar/jobs` | Both | Radar Jobs |
| GET | `/api/radar/jobs/{job_id}` | Both | Radar Job |
| GET | `/api/radar/prefs` | Both | Get Radar Prefs |
| PUT | `/api/radar/prefs` | Both | Put Radar Prefs |
| GET | `/api/radar/profile` | Both | Get Skill Profile |
| PUT | `/api/radar/profile` | Both | Put Skill Profile |
| POST | `/api/radar/proposal` | Both | Radar Proposal |
| GET | `/api/radar/proposals` | Both | List Proposal Drafts |
| PUT | `/api/radar/proposals/{proposal_id}` | Both | Update Proposal Draft |
| GET | `/api/radar/saved` | Both | Get Saved Radar Items |
| PUT | `/api/radar/saved-jobs/{job_id}` | Both | Save Radar Job |
| DELETE | `/api/radar/saved-jobs/{job_id}` | Both | Unsave Radar Job |
| POST | `/api/radar/saved-searches` | Both | Save Radar Search |
| PATCH | `/api/radar/saved-searches/{search_id}` | Both | Update Radar Search |
| DELETE | `/api/radar/saved-searches/{search_id}` | Both | Remove Radar Search |
| GET | `/api/radar/sources` | Both | Radar Sources |

### 11 Bid tracker

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/bids` | Both | List Bids |
| POST | `/api/bids` | Both | Track |
| POST | `/api/bids/import` | Both | Import Bids |
| GET | `/api/bids/{bid_id}` | Both | Get Bid |
| PATCH | `/api/bids/{bid_id}` | Both | Update Bid |
| DELETE | `/api/bids/{bid_id}` | Both | Delete Bid |

### 12 Agent Fleet

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/fleet` | Both | Get Fleet |
| PATCH | `/api/fleet` | Both | Patch Fleet |
| POST | `/api/fleet/agents` | Both | Add Agent |
| POST | `/api/fleet/agents/state` | Both | Set Agent State |
| PATCH | `/api/fleet/agents/{agent_id}` | Both | Patch Agent |
| DELETE | `/api/fleet/agents/{agent_id}` | Both | Remove Agent |
| POST | `/api/fleet/agents/{agent_id}/duplicate` | Both | Duplicate Agent |
| POST | `/api/fleet/agents/{agent_id}/run` | Both | Run Agent |
| GET | `/api/fleet/approvals` | Both | List Approvals |
| POST | `/api/fleet/approvals/{approval_id}` | Both | Resolve Approval |
| POST | `/api/fleet/chat` | Both | Add Chat |
| POST | `/api/fleet/copilot` | Both | Copilot |
| POST | `/api/fleet/draft` | Both | Draft |
| PATCH | `/api/fleet/guardrails` | Both | Patch Guardrails |
| GET | `/api/fleet/runs` | Both | List Runs |
| DELETE | `/api/fleet/runs` | Both | Clear Runs |
| GET | `/api/fleet/runs/{run_id}` | Both | Get Run |
| POST | `/api/fleet/visit` | Both | Visit |
| GET | `/api/fleet/workflow` | Both | Get Workflow |
| PUT | `/api/fleet/workflow` | Both | Put Workflow |
| POST | `/api/fleet/workflow/restore` | Both | Restore Workflow |
| POST | `/api/fleet/workflow/template` | Both | Template Workflow |

### 13 Settings, plan and billing (read)

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/billing-history` | Both | Billing History |
| GET | `/api/plans` | Both | List Plans |
| GET | `/api/settings` | Both | Get Settings |
| PATCH | `/api/settings` | Both | Update Settings |
| GET | `/api/user-monetization` | Both | Get Monetization |

### Examples (fake data)

**Open specs (freelancer)** `GET /api/pool/specs`
```json
[{ "id": "ce411e67ad124315a8e8c3c251e347c5", "title": "Landing page redesign", "summary": "Redesign one marketing page.",
   "stack": ["React", "Tailwind"], "estHours": 40, "deadline": "2027-02-01", "maxRate": 60.0,
   "status": "open", "bidsIn": 0, "createdAt": "2026-12-28T17:09:08Z" }]
```

**Place a bid (freelancer)** `POST /api/pool/specs/{spec_id}/bid` with `{"hours": 36, "rate": 55, "note": "I can start Monday."}` (hours 1–5000, rate ≤ 2000, note ≤ 1000 characters)
```json
{ "id": "075feba044bf456bac023d01ee0585e4", "specId": "ce411e67…", "spec": "Landing page redesign", "hours": 36, "rate": 55.0,
  "total": 1980.0, "note": "I can start Monday.", "status": "submitted", "submitted": "2026-12-28T17:09:08Z", "updated": false }
```
The first bid on a spec uses one bid credit; editing it or withdrawing it is free (`GET /api/pool/bid-credits` returns `{"left":10,"unlimited":false,"rules":"…"}`). Without credits, expect a 4xx with a message in `detail` (not exercised).

**Create a spec (agency)** `POST /api/pool/admin/specs` with `{"title","summary","stack":[],"estHours","deadline":"YYYY-MM-DD","maxRate"}`. Required: `title` (3–160 characters), `estHours` (1–5000), `deadline`. Returns the spec as above. Awarding, approving milestones and marking earnings paid need a verified account and answer 403 `"Verify your email address to use money features. Verification isn't available yet, so these stay read-only for now."` today (*Tested* locally with production settings; the agency-side read screens work).

**Open a chat and send a message** `POST /api/pool/threads` with `{"specId","message","clientId":"client-0001"}` (freelancers start the chat; agencies can open one with `freelancerId`; `GET /api/pool/threads/options` lists who an agency can message), then `POST /api/pool/threads/{id}/messages` with `{"body":"…","clientId":"client-0002"}`:
```json
{ "id": "8f82fa8aeea040c0ac798d12869fddd6", "threadId": "bd899c0d…", "seq": 2, "body": "Yes, the brief is final.",
  "removed": false, "fromMe": true, "senderRole": "agency", "senderName": "Demo Agency",
  "createdAt": "2026-12-28T17:09:18Z", "clientId": "client-0002" }
```
`GET /api/pool/threads/{id}/messages` returns `{"thread": {… "unread", "lastSeq", "myReadSeq", "theirReadSeq", "canSend", "cannotSendReason", "context": {"specStatus","bidStatus","contractId","contractStatus"}}, "messages": […], "hasMore": false}`. Reading does not mark messages read: call `POST /api/pool/threads/{id}/read` for what the user actually saw.

**Notifications** `GET /api/notifications` then `POST /api/notifications/{id}/read` or `/read-all`:
```json
[{ "id": "f9c20c57…", "title": "New message", "body": "Demo Agency sent you a message about \"Landing page redesign\".", "type": "info", "read": false, "created_at": "2026-12-28T17:09:18Z" }]
```

**Plans and credits (read only)** `GET /api/plans` → `[{"id":"free","name":"Basic","price":0.0,"priceCents":0,"features":[…]}, {"id":"plus","price":9.99,"priceCents":999,…}, {"id":"pro","price":19.99,…}]`; `GET /api/user-monetization` → `{"plan":"free","bidCredits":10,"profileCredits":2,"purchases":[]}`.

**Settings** `GET /api/settings` → `{"matchThreshold":80,"budgetFloor":500,"appsPerDay":10,"autoBid":true,"autoPayout":false,"selfHeal":true,"clientFacingModel":"claude","internalModel":"ollama"}`; `PATCH /api/settings` with any of those keys.

**Account state** `GET /api/auth/me` → `{"user": {"id","name","email","role","company","emailVerified","profile","preferences":{"timeZone":"UTC","currency":"USD"},"twoStepEnabled","needsTermsAcceptance","verificationRequired","deletionScheduledFor","modules":{"simulated":true,"protection":false},"permissions":[],…}}`. Use it on app start to check the token is still valid.

**Sessions** `GET /api/me/sessions` → `{"sessions":[{"id","current":true,"device","method","signedInAt","lastSeenAt","expiresAt"}]}`; `DELETE /api/me/sessions/{id}` and `POST /api/me/sessions/sign-out-others` end sessions.

## 6. Not in this pack, and why

| Area | Why left out |
|---|---|
| Owner and staff routes (`/api/audit-log`, `/api/compliance/*`, platform-owner checks, `/api/admin/*`, `/api/diag`, `/api/system`) | Not for agency or freelancer apps. |
| Insurer portal (`/api/insurer/*`, `/api/protection/partners/*`) and the Protection and Benefits Center | Switched off in production (`PROTECTION_CENTER=off`): the routes answer 404 (*Tested*). Insurer accounts are also restricted to their own 26 routes. |
| Investor, capital, credit, banking, marketplace investing, crypto pools, Circle, token, treasury, verification (KYC), orders, payments, payouts, pay links | Simulated money modules (`SIMULATED_MODULES=all`) or closed features (investor signup is closed). Plain accounts can call some of them and get simulated data, so the mobile app **must not present them as real**. Left out on purpose. |
| AutoBot assistant (`/api/assistant/*`) | Disabled in production. |
| Webhooks and inbound email (`/api/inbox/inbound`, provider and Circle webhooks) | Server-to-server, signed. |
| Browser sign-in with Google and other providers (`/api/auth/oauth/*`, `/api/auth/providers`, `/api/me/sign-in-methods*`) | Browser redirect flows; no native flow is documented (see gaps). |
| Stripe checkout and billing changes (`/api/billing/*`, `/api/payments/*`) | Need a web checkout page. |
| `/api/state`, `/api/gigs`, `/api/accounts`, `/api/chat-messages` | A web-only workspace blob; the screens above have their own routes. |
| Team, API keys, connected platform accounts (`/api/team/*`, `/api/api-keys`, `/api/marketplace-accounts/*`, `/api/integrations/*`, `/api/upwork/*`) | Agency web features; not requested for the first mobile release. Say if you need them. |
| `/api/fleet/reset`, `/api/fleet/import` | Destructive web utilities. |

## 7. Known gaps

These are things that will not "just work" for a native app. None was guessed or invented.

1. **No response schemas.** The server declares none (0 of 111 routes). Treat the examples as observed values; fields can be added. Ask for typed models if the app needs code generation.
2. **No refresh token in production today.** The session ends after 60 minutes of life (not idle time) and the only way on is signing in again. Refresh tokens are built and **not live yet** (section 1a): use them once the release is announced, and do not store the password in the meantime.
3. **Social sign-in only works in a browser.** `GET /api/auth/oauth/{provider}/start` and the callback are redirect flows tied to the web app's origins. `POST /api/auth/oauth/exchange` exists but depends on that browser flow. Use email and password natively until the backend defines a native flow.
4. **Email cannot be verified or sent in production.** There is no verified sending domain, so verification and password-reset emails are not reliably delivered. `forgot-password` can be called, but do not promise the user an email.
5. **No push notifications, websockets or server-sent events.** Polling only (section 3).
6. **Role naming.** `role` is `admin` for agencies in `login`, `signup` and `/auth/me`, while chat `counterpart.role` says `agency`.
7. **Inconsistent field style** (`created_at` in notifications, camelCase elsewhere; timestamps with and without milliseconds).
8. **Unbounded lists**: specs, bids, contracts, notifications, threads and earnings are returned whole.
9. **Production does not return `WWW-Authenticate`** on 401 (*Tested*), although the code sets it.
10. **Rate limits are per IP**, so users behind the same carrier address share the budget.
11. **Export and deletion** (`POST /api/me/export`, `POST /api/me/deletion`) are in the pack because app stores expect in-app account deletion, but their response bodies were **not exercised** here (they act on the account), so no example is given.
12. **Terms and privacy texts are drafts** (`draft-2026-11-14`, `draft-2026-12-20`). When the versions change, every account gets `needsTermsAcceptance: true` again; the app must handle it at any time.
13. **AI routes** (`/api/radar/proposal`, `/api/fleet/draft`, `/api/fleet/copilot`) call an external AI provider and can be slow or fail; they were not exercised.
14. **Cold start** of about 56 s (section 4).

## 8. Changes coming in PR #22 that affect mobile (**not live yet**)

PR #22 (web dashboard redesign by another contributor) is **open, has changes requested, and is not merged or deployed**. From its diff at `c24d480`; anything here can change before it ships. None of the routes below changes its path.

- `PATCH /api/me/profile` will accept `headline` (up to 120 characters) and `portfolio` (up to 12 items `{title, url, description}`; links must be public `http`/`https` URLs, no credentials), and return plain-string 422 messages such as `Keep your headline under 120 characters.` and `Show at most 12 portfolio items.`
- `PATCH /api/settings` will validate its body (422 with a message) and the server will start **acting on** the settings: match threshold, budget floor and the alert switches decide which Job Radar alerts and message notifications a user gets. A review comment asks for no budget minimum for accounts that never saved Settings, so the default may change.
- Marketplace objects gain fields: bids get `updatedAt` and `decidedAt`; contracts get `createdAt`, `completedAt`, `deadline`, `summary` and `stack`. A review comment asks for one date format for milestones and bids, so the format of these may change.
- Two-step sign-in has **no API change**: its setup page is new on the web, but the endpoints (`/api/me/two-step/*`, `/api/auth/login/two-step`) already exist and are live.

## 9. What was tested and what comes only from code

**Tested against production on 2026-12-28** with two existing synthetic QA accounts (one agency, one freelancer; no real data), through `https://autopilot-api-ybq7.onrender.com`, with no cookies and no `Origin` header (no Cloudflare challenge occurred):

| Check | Result |
|---|---|
| Login without `X-Session-Mode` | 200, token in body, no `Set-Cookie`; token lifetime 3600 s (both roles) |
| Login with `X-Session-Mode: cookie` | 200, token **withheld** from body, `Set-Cookie` sent (web mode; not for native) |
| Wrong password / wrong role | 401 `Invalid email or password.` / 403 role message |
| `GET /auth/me` without token / bad token | 401 `Not signed in.` / 401 `Invalid session token.` |
| Logout, then the same token | logout 200; `/auth/me` then 401 `Session ended — please sign in again.` |
| Refresh tokens (`X-Session-Mode: native`, `POST /api/auth/refresh`, sessions list `kind`) | **Not live yet.** Backend tests only (rotation, reuse, lost response, expiry, every revocation, web login unchanged); never run against production |
| Main reads as agency (22 routes) | all 200: `/auth/me`, `/me/terms`, `/me/sessions`, `/me/two-step`, `/notifications`, `/messages/summary`, `/conversations`, `/settings`, `/plans`, `/user-monetization`, `/billing-history`, `/fleet`, `/fleet/workflow`, `/fleet/approvals`, `/radar/jobs`, `/bids`, `/pool/admin/specs`, `/pool/admin/contracts`, `/pool/admin/earnings`, `/pool/threads`, `/pool/threads/unread`, `/pool/threads/options` |
| Main reads as freelancer (23 routes) | all 200: the shared ones above plus `/pool/specs`, `/pool/my-bids`, `/pool/my-contracts`, `/pool/bid-credits`, `/pool/earnings`, `/pool/threads`, `/pool/threads/unread` |
| Other role's route | 403 `Your account doesn't have access to this area.` (both directions) |
| Oversized body on `PUT /fleet/workflow` (earlier verification of PR #25) | 413, version unchanged |
| First request after idle | 55.9 s, then about 1 s |

**From code only** (not exercised on production): signup validation messages, two-step flow, terms acceptance, expiry message, rate-limit numbers and 429 shape, message cursors and `clientId` de-duplication, every write route, roles for routes not listed above (determined by calling them as both roles on a local test instance with production settings), and all response examples (captured from that local instance with fake data).

## 10. Regenerating `openapi.json`

`openapi.json` was produced from `app.openapi()` of the backend at commit `2f0e7d0` and filtered by the allowlist in section 5 (path and method). Each operation carries `x-roles` and a screen tag. To refresh it after a backend release, regenerate the full spec, apply the same allowlist, and re-run the role check. No tokens, passwords, personal data or secrets are in these files; example values are fake.
