# Deploying `release/demo-candidate` (not yet approved)

Do not start without the owner's approval **and** confirmation of a fresh database backup.

| | Running now (roll back to this) | Releasing |
|---|---|---|
| Website (Vercel, `autogig`) | `main` eeba2c8 | merge of `release/demo-candidate` into `main` |
| Backend (Render, `autopilot-api`) | cfe44f2 | the same merge commit |

A push to `main` publishes the website by itself; the backend is deployed by hand. Render auto-deploy and Blueprint
sync stay off.

## Before

1. CI is green on the exact commit being merged.
2. Owner confirms the backup (record it as "confirmed by owner, not independently verified" if unchecked).
3. Render → Environment: set `PROTECTION_CENTER=off` and choose **Save only**. (The code also keeps it off in
   production when unset.) Leave `EMAIL_VERIFICATION_REQUIRED=false`. Do not set `PROTECTION_LIVE_APPROVED` or
   `LIQUIDITY_LIVE_TRANSFERS`; production refuses to start if either is true.

## Deploy, in one sitting

1. Merge `release/demo-candidate` into `main` with a normal merge (no force-push). This includes PR #10, so GitHub will
   close it as merged.
2. Immediately, Render → **Manual Deploy → Deploy latest commit**. Wait for "Live".
3. In the few minutes between, the new website talks to the old backend: the Messages popup stays hidden. Avoid busy
   hours.

## Check (no data entry)

* `https://autopilot-api-ybq7.onrender.com/health` → `status: ok`, `database: ok`.
* Home, `/login`, `/signup/freelancer`: load; three greyed-out sign-in buttons.
* Sign in with an existing own account: dashboard, Messages tab, popup opposite AutoBot, Billing shows $9.99 / $19.99.
* No "Protection & Benefits" entry in the navigation; `/api/protection/...` answers 404 for a non-owner.
* Render logs: no startup errors.

## Roll back

1. **Website:** Vercel → Deployments → the previous production deployment (eeba2c8) → **Instant Rollback**. Vercel then
   stops auto-promoting new builds until you undo the rollback.
2. **Backend:** Render → Events → the cfe44f2 deploy → **Rollback**.
3. **Code:** revert the merge commit on `main` with a new commit (`git revert -m 1 <merge>`); never force-push.
4. **Data:** this release has no migration of existing records; it adds new collections and indexes, which the old code
   ignores. Restore the backup only if records are actually damaged.

Roll back both sides together unless only one is broken.
