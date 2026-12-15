# Release: email integration (Resend), with the pool and signup protections

**Not deployed. Needs the owner's approval.** One code release, then one setting change after delivery is proven.

## Also in the candidate branch `design/mission-control` (based on this release; adds the website redesign)
* Website redesign: Mission Control dashboards (agency and freelancer), compact cards, flat buttons, one shared plan
  comparison, redesigned Billing/Plans/Checkout, safe-area and AutoBot spacing, one simulation banner.
* Prices: Plus $9.99, Pro $19.99 (`backend/app/seed.py`, `backend/app/routers/billing.py`; checkout sends cents rounded
  from the price). The 10-bid pack stays $9.90. **Backend and website must go out together** so the pages and the
  checkout agree. Fahim should review the two backend files.
* Project credit can be requested against a contract (`contractId`): the server accepts only the caller's own active
  contract and no more than its value; anything else is a 404/422. Older website builds simply omit it.
* Verification and credit moved from menu pages into workflows (dashboards, contracts, earnings, onboarding, money).

## Release order (after approval)
1. Fresh verified backup. 2. Merge `design/mission-control` (it contains the email branch). 3. Render: enter
   `RESEND_API_KEY` and `RESEND_FROM` together, keep `EMAIL_VERIFICATION_REQUIRED=false`, manual deploy of the merge
   commit. 4. Vercel production deploy of the same commit (website). 5. Delivery test with controlled accounts.
   6. Set `EMAIL_VERIFICATION_REQUIRED=true`, redeploy the same commit. Rollback: previous Render deploy (d2274f3) and
   the previous Vercel deployment; set the flag back to false.

## In this release
* Branded, responsive emails with a plain-text version: verification, signup code, welcome, password reset, password
  changed, email change and its notice. Every link uses `PUBLIC_SITE_URL` (`https://autogig.com`).
* While verification is optional, unverified users can verify from a prompt in the dashboard. Account, password and
  work are unchanged. No welcome email goes to an address nobody has proven.
* A contract cannot be awarded unless both sides have a verified address (the agency side is refused by the existing
  money rule, the freelancer side by the award itself).
* Unverified agencies can publish and close specs, with limits (5 open, 10 a day, 3 a minute; messages 10 a minute).
* Signup: 5 a minute per address while verification is optional.
* Fix: an account created without verification can no longer be replaced by a new signup with its address.
* Codes: hashed, 15 minutes, 5 attempts, 60 s between sends, 5 an hour. Reset links: hashed, 30 minutes, single use.

## Before the deploy (owner sign-ins needed)
1. Resend: add the domain `mail.autogig.com`, copy the DNS records it shows.
2. GoDaddy: add exactly those records. Do not change or remove the existing ones: A `@` `216.198.79.1` and
   `64.29.17.1`, CNAME `www`, TXT `@` `v=spf1 -all` (it concerns the bare domain only), `_dmarc`, `_domainconnect`.
3. Resend: verify the domain, create an API key limited to sending from it.
4. Take and verify a fresh database backup (`render-deploy-guard.md`).

## Deploy
1. Merge this branch into `main` (the website deploys itself; the prompt stays hidden until email works).
2. Render, `autopilot-api`, Environment: enter `RESEND_API_KEY` (owner types it) and
   `RESEND_FROM=AutoGig <noreply@mail.autogig.com>`. Save both together: a key without a sender stops the API.
   Keep `EMAIL_VERIFICATION_REQUIRED=false`.
3. Manual Deploy, "Deploy a specific commit", the merge commit. Automatic deploys stay off.
4. Test delivery with controlled accounts: verification, welcome, reset and password-changed arrive (not in spam),
   links open `https://autogig.com`, codes and links expire and cannot be reused. Then delete the accounts.

## Turn on mandatory verification (only after step 4 passes)
Set `EMAIL_VERIFICATION_REQUIRED=true` in Render and redeploy the same commit. Unverified users are asked for a code
when they sign in. The unverified-only pool permissions and limits then have no effect, because such accounts cannot
reach the dashboards; their specs stay listed. Update `render.yaml` to match in a later commit.

**Rollback:** setting back to `false` and redeploy. Code rollback: redeploy `d2274f3` (keeps data; reintroduces the
account replacement bug, so do not turn verification on with it).
