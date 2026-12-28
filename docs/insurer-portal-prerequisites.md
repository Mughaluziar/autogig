# Insurer portal: what must exist before it opens

Status on 2026-12-28: **closed**. Production runs with `PROTECTION_CENTER=off`, insurer signup answers 422 "not open yet", and every insurer route answers 404. Nothing here should be switched on until the items below are done and checked. This file lists them; it changes nothing.

## What is already in place

- A deny-by-default route guard (PR #25, merge `2f0e7d0`): an `insurer` account can call only 26 named routes (`INSURER_ROUTES` in `backend/app/auth.py`, tested by `backend/tests/test_insurer_route_guard.py`). Everything else answers 403 "Insurance partner accounts can only use the partner portal."
- The portal pages (`/insurer`, `/insurer/products`, `/insurer/applications`, `/insurer/analytics`), a sign-out button (logout does not use the role guard, so it works), terms acceptance and account deletion/export.
- The data store skips `/api/state` and `/api/user-monetization` for insurers (PR #25), so the portal does not hit 403s on load.

## Required before the portal opens

### 1. An insurer option on the login form
`app/(auth)/login/page.tsx` lists only Agency / Admin, Freelancer and Existing investor (`quickRoles`). There is no `?role=` parameter. The server already refuses a wrong role: an insurer who picks another role gets 403 "This account is registered as 'insurer' — select that role above to sign in." So today an insurer cannot sign in from the web form at all.
Needed: an Insurance partner option (or a `?role=insurer` link used by the partner page), tested for the wrong-role message, and for landing on `/insurer` after sign-in.

### 2. Password change
`POST /api/auth/change-password` is not in the 26-route allowlist, and the settings page that calls it is not reachable for insurers. Decision recorded: do **not** add it to the allowlist by itself. Needed: a password screen inside the partner portal (or a deliberate, tested allowlist addition) so a partner can change a password and so a changed password revokes the other sessions.

### 3. Two-step sign-in
`/api/me/two-step/*` and `/api/auth/login/two-step` are not in the allowlist either. An insurer account that cannot turn on two-step sign-in holds partner product data and applicant messages with a password alone. Needed: partner-portal setup screen and the matching allowlist entries, with tests.

### 4. Session list and sign-out of other devices
`/api/me/sessions*` is not in the allowlist. Needed: a sessions screen (device, last seen, sign out others) for partners, with the matching allowlist entries.

Items 2–4 are the same kind of change: a few more routes in the allowlist, a portal screen each, and the route-guard tests updated so the allowlist count and the sweep stay in step.

### 5. Things to decide, not build yet
- Whether insurers need email verification (production has `EMAIL_VERIFICATION_REQUIRED=false`; no sending domain exists).
- A staff review path for new partners (the backend exists; it must stay closed until a person is assigned to run it).
- Keep insurer signup closed until 1–4 are finished and checked in a browser on a preview, then reopen deliberately.

## How to check it when it is built
Run the route-guard tests, sign in as an insurer through the real login form, open each portal page, change the password, turn two-step on and sign in with it, list and end a session, and confirm a freelancer, an agency and an owner account behave exactly as before.
