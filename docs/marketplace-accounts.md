# Marketplace accounts and verification: API for the frontend

Code: `backend/app/accounts/` (`platforms.py` the platform list, `email_proof.py` and `profile_proof.py` the two
checks, `service.py` the rules, `store.py` storage). API: `backend/app/routers/accounts.py`.
Tests: `backend/tests/test_marketplace_accounts.py`.

## What changed

The Accounts & Gigs page kept marketplace profiles in the browser (`state.accounts`, `connectAccount` in
`lib/demo-engine.ts`). A profile was only a typed handle with the status "Connected". Outside demo mode the page
could not add a profile at all: each card showed a disabled "OAuth connection unavailable" button.

Profiles are now server records. Each one has a **level** that says how far AutoGig trusts it:

| Level | Meaning | How a profile gets it |
|---|---|---|
| `self_declared` | The user typed the username. Nothing is proven. | Add the profile. |
| `verified` | The user proved they control the profile. | A code in the public profile, or a recent email the platform signed (see "Verification"). |
| `connected` | The platform's API is connected for this profile. | An Orders account with an API connection for the same platform and username. Today this is only Freelancer.com for the owner account. |

AutoGig never signs in to a marketplace, never asks for a marketplace password, and never submits anything on a
marketplace because a profile is verified.

Every path below is under `/api`, needs a session, and is for agency (`admin`) and freelancer accounts. Investors
get 403. **Demo mode** keeps the browser's sample profiles, unchanged.

## The account object

```json
{
  "id": "…",
  "platform": "upwork",
  "platformName": "Upwork",
  "handle": "alice-dev",
  "profileUrl": "https://www.upwork.com/freelancers/alice-dev",
  "level": "verified",
  "verification": {
    "method": "platform_email",
    "verifiedAt": "2026-12-17T11:00:00Z",
    "evidence": {
      "signingDomain": "upwork.com",
      "sentAt": "2026-12-15T08:00:00Z",
      "recipient": "a***@example.com",
      "recipientIsYourEmail": true,
      "handleSeen": true
    }
  },
  "code": null,
  "connection": null,
  "methods": {"profileCode": false, "platformEmail": true},
  "createdAt": "…",
  "updatedAt": "…"
}
```

- `verification` is `null` until the profile is verified. For `method: "profile_code"`, `evidence` is
  `{source: "freelancer_api" | "profile_page", url}`.
- `code` is `{value, issuedAt, expiresAt, where}` while a profile code is waiting, and `null` otherwise.
- `connection` is `{kind: "api", ordersAccountId, label, health}` when an Orders account with an API connection
  matches the profile. `health` is described under "Connection health". A connection whose health is `needs_reauth`
  does not make the profile `connected`: the level falls back to `verified` or `self_declared` until the user
  reconnects it, and the page should show **Reconnect** (`POST /orders/accounts/{ordersAccountId}/reconnect`).
- `methods` says which checks this platform offers. Show only those.

## Platforms

`GET /marketplace-accounts` returns the platforms next to the accounts. `GET /marketplace-accounts/platforms` returns
only the platforms. Each platform:

```json
{"id": "contra", "name": "Contra", "domains": ["contra.com"], "emailDomains": ["contra.com"],
 "profileUrlExample": "https://contra.com/your-name",
 "methods": {"profileCode": true, "platformEmail": true}, "codeWhere": "the start of your Contra bio"}
```

The list has the same 15 platforms as `PLATFORMS_CONNECTABLE`, in the same order. The `id` values are the same.

| Platform | Profile code | Platform email |
|---|---|---|
| Freelancer.com | yes, read through Freelancer.com's official public API | yes |
| Contra | yes, read from the public profile page | yes |
| Dribbble | yes, read from the public profile page | yes |
| Upwork, Fiverr, LinkedIn, Reddit, Facebook Marketplace, X / Twitter, Shopify, Toptal, PeoplePerHour, Guru, We Work Remotely, Behance | no | yes |

The profile code is not offered for the other platforms for two reasons. Upwork, Fiverr, Behance, Guru and Toptal
block server requests. LinkedIn, X and Facebook forbid automated access.

## Endpoints

| Method and path | Body | Answer |
|---|---|---|
| `GET /marketplace-accounts` | none | `{accounts, platforms}`, newest first |
| `POST /marketplace-accounts` | `{platform, handle, profileUrl?}` | 201 the account (`self_declared`) |
| `PATCH /marketplace-accounts/{id}` | `{handle?, profileUrl?}` | the account. A new username resets the level to `self_declared`. |
| `DELETE /marketplace-accounts/{id}` | none | `{ok: true}` |
| `POST /marketplace-accounts/{id}/code` | none | the account, with `code`. Asking again returns the same code until it is within a day of expiring. |
| `POST /marketplace-accounts/{id}/verify/profile` | none | the account, `verified` |
| `POST /marketplace-accounts/{id}/verify/email` | `{eml: "<base64 of the .eml file>"}` | the account, `verified` |
| `POST /marketplace-accounts/import` | `{accounts: [{platform, handle, profileUrl?}]}` | 201 (or 200 when nothing was new) `{imported, skipped, accounts}` |

`platform` is the id (`upwork`) or the name the browser stored (`Upwork`, `Freelancer.com`). `handle` may start
with `@`; the server removes it. `profileUrl` is optional, must be `https://` and must be on the platform's own
domain.

## Verification

### Profile code (Freelancer.com, Contra, Dribbble)

1. Call `POST …/{id}/code`. Show `code.value` and tell the user to add it to `code.where`.
2. When the user has saved their profile, call `POST …/{id}/verify/profile`.
3. On success, tell the user they can remove the code from their profile.

The code is valid for 7 days. The server builds the profile address from the username, on the platform's own site.
It never reads an address the user typed.

### Platform email (every platform)

The user uploads one email the platform sent them in the last 30 days, as the original message file:

- **Gmail:** open the email, then **More** (three dots), then **Download message**. Another way is **Show
  original**, then **Download original**.
- **Outlook (web):** open the email, then **More actions**, then **Save as**.
- **Apple Mail:** select the email, then **File**, then **Save As**, with the format **Raw Message Source**.

A forwarded copy does not work. Forwarding changes the message, so the platform's signature no longer matches. Say
this on the page.

To send the file, read it as bytes and base64-encode it (for example `FileReader.readAsDataURL`, then remove the
`data:…;base64,` prefix). Send `{eml}`. The file must be under 1 MB.

What the server checks:

- The email has exactly one sender, on one of the platform's `emailDomains`.
- The email has a DKIM signature from that platform domain. The signature must check out against the platform's
  key in DNS, sign the sender, and cover the whole message.
- The email was sent in the last 30 days. The server reads the signed Date header, or else the signature's own time.
- The email has not verified another account. The address it was sent to has not verified a different profile on
  the same platform.

What the evidence shows: `recipient` is the address the platform wrote to, masked. `recipientIsYourEmail` is true
when it is the user's AutoGig sign-in address. `handleSeen` is true when the username appears in the signed message.
An email proves that the user receives that platform's email. It does not by itself prove which profile the user
has. Show the evidence next to the badge, for example: "Verified with an Upwork email sent to a\*\*\*@example.com on
15 Dec".

The server does not keep the email. It keeps only the evidence above and keyed fingerprints that stop reuse.

## Refusals

Show `detail` to the user as it is.

| Status | `detail` | When |
|---|---|---|
| 422 | `AutoGig doesn't support that platform yet.` | Unknown platform. |
| 422 | `Enter your username as it appears on the platform: …` | A username with spaces or symbols. |
| 422 | `The profile link must be an https:// link.` / `The profile link must be on {domain}.` | A bad profile link. |
| 409 | `You already added the {platform} profile {handle}.` | The same username twice. |
| 409 | `You can add up to 30 accounts.` | More than 30 profiles. |
| 422 | `{platform} profiles can't be checked for a code. Verify with an email {platform} sent you instead.` | A code for a platform without profile codes. |
| 409 | `Get a verification code first, and add it to your profile.` | A profile check without a valid code. |
| 422 | `The code {code} isn't on the profile yet. Add it to {where}, save, and check again. …` | The code is not on the profile. |
| 422 | `{platform} has no public profile named {handle}.` | No such public profile. |
| 502 | `{platform} couldn't be reached. Try again in a few minutes.` | The platform did not answer. |
| 409 | `This {platform} profile is already verified on another AutoGig account.` | Someone else verified it first. |
| 422 | `This email has no DKIM signature. …` | An unsigned or forwarded email. |
| 422 | `This email isn't from {platform}. It was sent from {domain}; …` | The email is from another sender. |
| 422 | `{platform}'s signature on this email doesn't check out. …` | A changed, forwarded or forged email. |
| 422 | `Use an email {platform} sent in the last 30 days. This one is dated {date}.` | The email is too old. |
| 422 | `This email has more than one sender, so it can't be checked.` | Two From headers. |
| 422 | `This file isn't an email message. Upload the .eml file you downloaded.` | Not an email file. |
| 422 | `Send the .eml file's contents as base64.` | The `eml` value is not base64. |
| 413 | `This file is too large. Upload a single email under 1 MB.` | The file is too large. |
| 409 | `This email was already used to verify another account. Use a different email.` | A reused email. |
| 409 | `Emails to this address already verified a different {platform} profile. …` | One mailbox, two profiles. |
| 429 | `Too many checks. Wait a minute and try again.` | More than 6 checks a minute. |

## Moving the browser's profiles

Do this once for each account, when the page loads with a server:

1. If `state.accounts` in the workspace has rows, call `POST /marketplace-accounts/import` with
   `{accounts: state.accounts}`. The server reads `platform`, `handle` and `profileUrl`, and ignores other fields.
2. Remove `accounts` from the workspace with the normal workspace save.

Every imported profile is `self_declared`, because the browser never checked them.

## Connection health

Every Orders account (`GET /orders/accounts`) and every linked profile's `connection` carries:

```json
{"status": "healthy", "lastSyncAt": "2026-12-19T10:00:00Z", "lastError": null, "consecutiveFailures": 0}
```

| `status` | Meaning | What to show |
|---|---|---|
| `healthy` | The last poll worked. | Nothing, or "Synced {lastSyncAt}". |
| `failing` | The last poll failed, or polls keep failing (`consecutiveFailures`). Polling continues with backoff. | `lastError`, and **Sync now**. |
| `needs_reauth` | The platform refused the credentials (revoked access, an expired token, a failed Nango refresh, or the Nango connection was removed). Polling has stopped. | **Reconnect**. |
| `email_only` | Orders arrive by forwarded email; there is no connection to poll. | Nothing. |
| `disconnected` | The user removed the account. | Not listed. |

`lastError` is set only for `failing` and `needs_reauth`.

## Connection endpoints

| Method and path | Body | Answer |
|---|---|---|
| `POST /orders/accounts/{id}/reconnect` | none, or `{connectionId}` (a Nango connection the Connect flow just returned) | the Orders account (same shape as `GET /orders/accounts`), `status: "active"`, health `healthy`; a sync starts in the background |
| `DELETE /integrations/nango/{integrationKey}` | none | `{ok, integrationId, remote, accountsNeedingReconnect}` |

Reconnect asks the platform who the account is again (for Nango connections, after checking with Nango that the
connection belongs to this user). Refusals: 404 unknown account; 422 email-only account or an unknown body field;
409 the connection is a **different** platform account ("Add it as a new account instead") or is used by another of
the user's accounts; 502 the platform still refuses (the account stays `needs_reauth`, `lastError` is updated); 503 the
platform's API is not enabled in this environment.

Deleting a Nango integration deletes the connection at Nango when Nango is configured, and always forgets it in the
user's settings. `remote` is `deleted`, `already_gone` (Nango had no such connection), `failed` (removed here anyway;
it can be deleted in the Nango dashboard) or `skipped` (Nango is not configured here). Orders accounts that polled
through the same connection move to `needs_reauth`. 404 when the user has no connection for that key.

Nango's own `auth` webhooks (`POST /orders/webhooks/nango`, signed) with `success: false` (a failed creation, override
or token refresh) move every account on that connection to `needs_reauth`, stop polling it, record a
`connection_expired` order event, and notify the user once ("Reconnect {label}"). Nango's error text is not stored.

## Page changes

- Replace the disabled "OAuth connection unavailable" button with **Add profile** (`POST /marketplace-accounts`).
- Show the level as a badge: **Not verified**, **Verified**, or **Connected**. Do not show "Connected" for a
  self-declared profile.
- Add a **Verify** action that offers only the methods in `methods`.
- In `lib/demo-engine.ts`, the "connected" notification says "Agents can now bid and message through {handle}".
  That is not true for any level. Change it, for example to "{platform} profile added".

## Agent Fleet

The Account Keeper agent now reads these accounts. It reports the profiles that are not verified yet, for example:
"2 accounts not verified yet: Fiverr, Upwork. Verify them in Accounts & Gigs." It also reports each API connection
whose health is `needs_reauth` or `failing`, and counts each as an issue (`docs/agent-fleet-server.md`).
