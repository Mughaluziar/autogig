# Account settings: API for the frontend

Code: `backend/app/account_settings/` (`devices.py` the sessions list, `two_step.py` authenticator and recovery codes,
`preferences.py` time zone and currency). API: `backend/app/routers/account_settings.py`, plus the second sign-in step
and the link flow in `backend/app/routers/auth.py`. Tests: `backend/tests/test_account_settings.py`.

## What changed

The Security page says "Two-factor authentication: Not available yet", and the Account tab of Settings only points to
other pages. The backend now has four new settings areas:

| Area | What the person can do |
|---|---|
| Where you're signed in | See every session that can still be used, end one, or sign out everywhere else. |
| Two-step sign-in | Turn on codes from an authenticator app, with 10 single-use recovery codes. |
| Sign-in methods | Link or remove Google, Apple, GitHub and Microsoft while signed in. |
| Preferences | Choose the time zone and the display currency. |

Every path below is under `/api` and needs a session. They are all under `/me/`, so a personal API key gets 403. Any
role can use them: agencies, freelancers, investors and invited team members.

## Required changes to sign-in (do these first)

When an account has two-step sign-in on, the first step no longer returns a session. Until the login page and the
`/auth/callback` page handle this, a person who turns it on can't sign in.

### Login page

`POST /api/auth/login` can now answer **200** with:

```json
{ "ok": true, "twoStepRequired": true, "challenge": "eyJ…", "expiresInSeconds": 300, "methods": ["app", "recovery"] }
```

There is no `token`, no `user` and no session cookie. Show a code step: a 6-digit field and a "Use a recovery code"
link. Then send:

```
POST /api/auth/login/two-step
{ "challenge": "eyJ…", "code": "123456" }            or      { "challenge": "eyJ…", "recoveryCode": "abcde-fghjk" }
```

Send `X-Session-Mode: cookie` as on the password step. The answer is the same as a normal sign-in (`user`, cookies or
`token`). It can also have:

* `next` and `newAccount`: when the first step was social sign-in. Use them as the callback page does today.
* `recoveryCodesLeft`: when a recovery code was used. Show "You have N recovery codes left" and link to the
  two-step settings. Below 3, suggest new codes.

Errors from `/auth/login/two-step` (show `detail`):

| Status | `detail` | What the page does |
|---|---|---|
| 400 | This sign-in step expired. Sign in again. | Go back to the password step. The challenge lasts 5 minutes and works once. |
| 400 | That code isn't right, or it was already used. Wait for the next code. | Clear the field. |
| 400 | That recovery code isn't right, or it was already used. | Clear the field. |
| 409 | That code was just used. Wait for the next code and try again. | Clear the field. |
| 409 | Authenticator codes can't be checked right now. Use a recovery code. | Switch to the recovery code field. |
| 422 | Enter the code from your authenticator app, or one recovery code. | Send exactly one of the two. |
| 429 | Too many failed sign-in attempts. Try again in 15 minutes. | Five wrong codes lock the second step for 15 minutes. |

Recovery codes are accepted with or without the dash, in any case, and with spaces.

### `/auth/callback` page

`POST /api/auth/oauth/exchange` can now answer in two new ways. Today the page treats any answer without `user` as an
error, so it needs two branches:

1. `twoStepRequired: true` with a `challenge`: social sign-in passed and two-step is on. Show the same code step as
   the login page. The second-step answer carries `next` and `newAccount`.
2. `{ "ok": true, "linked": "google", "next": "/dashboard/security" }`: the person linked a sign-in method from
   Settings (see "Sign-in methods"). No session changes. Show "Google is now linked" and go to `next`.

### Social sign-in errors

Add one reason to `OAUTH_ERRORS` in `components/auth/social-sign-in.tsx`:

```ts
unlinked: "You removed that account from your sign-in methods. Sign in another way, then link it again in Security.",
```

## Where you're signed in

```
GET /api/me/sessions
→ { "sessions": [ {
      "id": "3f0c…",                 // 24 hex characters; not the session token or its id
      "current": true,               // this browser; listed first
      "device": "Chrome on Windows",
      "ipHint": "203.0.113.x",       // shortened address ("2001:db8:1::/48" for IPv6); "" when unknown
      "method": "password+totp",
      "methodLabel": "Password and authenticator code",
      "signedInAt": "2026-12-17T09:12:00Z",
      "lastSeenAt": "2026-12-17T09:40:00Z",
      "expiresAt": "2026-12-17T10:12:00Z"
  } ] }
```

`methodLabel` values: "Password", "Google", "Apple", "GitHub", "Microsoft", each optionally followed by "and
authenticator code" or "and recovery code". It is "" for a session from before this release.

```
DELETE /api/me/sessions/{id}           → { "ok": true, "sessions": [...] }
POST   /api/me/sessions/sign-out-others → { "ok": true }   (cookie mode: new cookies; bearer mode: also "token")
```

* Ending a session works like signing out in that browser: its next request gets 401 "Session ended — please sign in
  again."
* `DELETE` on the current session: 409 "This is the session you're using now. Use Sign out instead." On a session that
  already ended: 404 "That session has already ended."
* "Sign out everywhere else" ends every other session at once and gives this browser a new session. The CSRF cookie
  changes with it, so read it again before the next request.

Notes for the page:

* A session shows up after its first request, and `lastSeenAt` moves at most every 5 minutes.
* Sessions last `ACCESS_TOKEN_EXPIRE_MINUTES` (60 by default), so the list holds the sessions of the last hour or so.
  Older sign-ins are on the Sign-in activity page.
* Personal API keys are not sessions and are not listed. They stay on the API keys page.

## Two-step sign-in

```
GET /api/me/two-step
→ { "enabled": false, "enabledAt": null, "recoveryCodesLeft": 0, "setupPending": false }
```

`user.twoStepEnabled` is also in `/api/auth/me` and every sign-in answer. The Security page's "Two-factor
authentication" check can use it (pass when on, warn when off).

### Turn it on (two steps)

```
POST /api/me/two-step/setup   { "password": "…" }
→ { "secret": "JBSW Y3DP EHPK 3PXP …", "otpauthUri": "otpauth://totp/AutoGig:me%40example.com?secret=…&issuer=AutoGig&…",
    "issuer": "AutoGig", "digits": 6, "period": 30, "expiresInSeconds": 600 }
```

Show a QR code of `otpauthUri` and, under it, `secret` for typing in by hand. Draw the QR code in the browser with a
library. Never send the URI to an online QR service: it contains the secret.

```
POST /api/me/two-step/enable  { "code": "123456" }
→ { "ok": true, "recoveryCodes": ["abcde-fghjk", …10 codes], "enabled": true, "enabledAt": "…", "recoveryCodesLeft": 10, … }
```

The recovery codes are shown **this once**. Offer copy and download, and close the dialog only after "I saved my
recovery codes" is checked. The setup lasts 10 minutes and allows 5 wrong codes.

| Status | `detail` |
|---|---|
| 403 | Enter your current password to continue. |
| 403 | Sign in again to continue: this change needs a sign-in from the last 10 minutes. (account without a password) |
| 409 | Two-step sign-in is already on. |
| 400 | That code isn't right. Check that your phone's clock is set automatically, then enter the newest code. |
| 410 | The setup expired. Start again. |
| 429 | Too many wrong codes. Start the setup again. |

### Turn it off, and new recovery codes

```
POST /api/me/two-step/disable         { "password": "…", "code": "123456" }   or  { "password": "…", "recoveryCode": "…" }
POST /api/me/two-step/recovery-codes  { "code": "123456" }   → { "ok": true, "recoveryCodes": [...10 new codes], … }
```

Turning it off needs the password and a current code (or a recovery code). New recovery codes need a code from the
app, and the old codes stop working. Wrong codes count toward the same 15-minute lockout as the sign-in step.

**Accounts without a password** (social sign-in only) leave out `password`. They need a sign-in from the last 10
minutes instead. On the 403, offer "Sign in again": sign out, then sign in with `next` set back to this page.

## Sign-in methods

```
GET /api/me/sign-in-methods
→ { "password": { "set": true },
    "providers": [ { "id": "google", "name": "Google", "configured": true, "linked": true,
                     "email": "me.personal@gmail.com", "linkedAt": "2026-12-17T09:00:00Z", "canRemove": true }, … ],
    "twoStep": { … same as GET /api/me/two-step … } }
```

`email` is the address the provider reported. It is `null` for links made before this release. Show unconfigured
providers disabled, as the sign-in page does outside production.

### Link

```
POST /api/me/sign-in-methods/{provider}/link   { "password": "…", "next": "/dashboard/security" }
→ { "url": "https://accounts.google.com/o/oauth2/v2/auth?…" }
```

Then `window.location.assign(url)`. The answer sets the browser-binding cookie, so call it through the `/api` proxy
like every other call. The provider returns to `/auth/callback`, whose exchange answers `{ linked, next }` (see above).
`next` must be a relative path. Anything else lands on `/dashboard/security`.

When the link fails at the provider (cancelled, or an error), the browser comes back to `next` with
`?link_error=<reason>`. The reasons are the same as `OAUTH_ERRORS`.

| Status | `detail` |
|---|---|
| 403 | Enter your current password to continue. / Sign in again to continue: … (account without a password) |
| 404 | Unknown sign-in provider. |
| 409 | Google sign-in isn't set up on this server yet. |
| 409 | A Google account is already linked. Remove it first, then link another one. |

From the exchange (on `/auth/callback`):

| Status | `detail` |
|---|---|
| 400 | This link request expired. Start again from Settings. |
| 400 | This sign-in link has expired. Sign in again. (finished in another browser) |
| 409 | This Google account already signs in to another AutoGig account. |
| 409 | This Google account's email address belongs to another AutoGig account. Sign in to that account to use it. |

### Remove

```
DELETE /api/me/sign-in-methods/{provider}   → same shape as GET
```

409 "This is your only way to sign in. Set a password or link another sign-in method first." when nothing else would
be left. `canRemove` tells the page in advance. Setting a password uses the existing Password page.

After removal, that provider account can't sign in, even though its email matches: it gets `oauth_error=unlinked`.
Linking it again from Settings lifts that. This blocks only the removed account. Another Google account whose verified
email is the sign-in email still links itself on its first sign-in, as before.

## Preferences

```
GET   /api/me/preferences
PATCH /api/me/preferences   { "timeZone": "Asia/Dhaka", "currency": "BDT" }     (either or both)
→ { "timeZone": "Asia/Dhaka", "currency": "BDT", "settlementCurrency": "USD",
    "currencies": [ { "code": "USD", "name": "US dollar" }, … ] }
```

* `user.preferences` (`{timeZone, currency}`) is also in `/api/auth/me` and every sign-in answer. Defaults: `UTC`
  and `USD`.
* Time zone: use `Intl.supportedValuesOf("timeZone")` for the picker. The server checks the name against the IANA
  time zone database. 422 "Choose a time zone from the list, for example Europe/London."
* Currency: the list comes from the answer. 422 "Choose a currency from the list."
* Payments and payouts stay in USD (`settlementCurrency`). The currency is a display choice only.
* A new Agent Fleet starts with this time zone for its quiet hours and daily cap. An existing fleet keeps the time zone
  in its own guardrails.

## Security notes

* The authenticator secret is encrypted at rest with `TOKEN_ENCRYPTION_KEY`. Without that key, it is encrypted with a
  key derived from `SECRET_KEY`. Recovery codes are stored only as salted hashes.
* A code works for its 30-second step and one step either side, and only once.
* The sign-in challenge is signed with its own key. It can't be used as a session, and it works once. A password change
  or "sign out everywhere else" after the first step makes it useless.
* A token re-issued inside a session (email confirmation, "sign out everywhere else") keeps the original sign-in time,
  so it never counts as a new sign-in for the 10-minute rule.
* An account whose email was never verified can be registered by someone who doesn't own the address. When the
  owner later signs in with a provider that vouches for the address, the account already lost its password and
  sessions. Now it also loses the two-step setup and every other linked sign-in method, so the registrant keeps no way
  in and can't lock the owner out.
* When email is set up and the address is verified, the account gets an email after each change: two-step on or off,
  new recovery codes, a recovery code used to sign in, a sign-in method added or removed.
* Data rights: `user_sessions` is in the export and is deleted with the account. The two-step fields never leave the
  server (`NEVER_EXPORT`). See `docs/data-lifecycle.md`.

## For the operator

* No new environment variables and no new dependencies.
* Set `TOKEN_ENCRYPTION_KEY` in production if it isn't set yet. Without it, changing `SECRET_KEY` stops every
  authenticator from working. People then sign in with a recovery code and set two-step up again.

## Not in this release

* Support can't reset two-step for a person who lost both the phone and the recovery codes. Today that needs a
  database change by the owner.
* No passkeys and no text-message codes.
* No exchange rates: the backend stores the display currency, but it doesn't convert amounts.
