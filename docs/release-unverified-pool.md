# Proposed release: freelancer pool for unverified accounts, and the signup limit

**Not deployed. Needs the owner's approval.** Backend only; no settings, data migration or `render.yaml` change.

## What changes (only while `EMAIL_VERIFICATION_REQUIRED=false`, except the last item)
* An unverified agency can publish and close freelancer pool specs. Awarding, milestone approval or rejection,
  marking paid, and every other money route stay refused. Proposals and messaging already worked.
* Limits for unverified accounts: 5 open specs, 10 specs a day, 3 posts a minute, 10 messages a minute.
* Signup: 5 attempts a minute per address.
* An account created without verification can no longer be replaced by a new signup after it asks for a
  verification code (it could have been, once verification was switched back on).

Verified accounts behave as before. Nothing marks an account verified.

## Known limits
* A verified agency can already award an unverified freelancer's proposal; this release does not change that.
* Unverified agencies' specs are not labelled as such. No CAPTCHA and no moderation queue: one address can still
  register up to 5 accounts a minute, each with its own allowance.
* Restoring verification needs a working email sender first. Unverified users are then asked for a code at sign-in;
  their specs stay listed, and they cannot reply until they verify.

## Deploy, when approved
1. Take and verify a fresh backup (`render-deploy-guard.md`).
2. Merge this branch into `main`; CI must be green. Automatic backend deploys are off.
3. Render: Manual Deploy, "Deploy a specific commit", the merge commit.
4. Run `scripts/qa/registration-check.mjs` with `BASE=https://autogig.com`, then delete the test accounts.

**Rollback:** redeploy `d2274f3`. Accounts and specs are kept.
