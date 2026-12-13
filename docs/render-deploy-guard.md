# Guarded Render deploy (backend)

**Status: not to be run yet.** The backend stays on `7b2c232` until every prerequisite below is met.
Checked 2026-12-13: still waiting for Atlas access, the backup evidence file and `RENDER_API_KEY`.

## Prerequisites
1. An Atlas snapshot from the last 24 hours, recorded in a file kept outside the repository:
   ```
   snapshot_id: <id or name>
   created_utc: 2026-12-13T09:00:00Z
   size: <size>
   status: Completed
   restore_tested_by: <who restored or inspected it, and when>
   ```
2. Read-only audits pass against production: `scripts/ops/audit-crypto-pools.py`, `audit-duplicate-transfers.py`.
3. CI green on the `main` commit being deployed.
4. The client knows that **every user will be asked to accept the updated Privacy Policy** (`draft-2026-12-13`, adds
   AutoBot data processing). Check Render has no `PRIVACY_VERSION` variable pinning the old one.

## Email is separate, and blocks signup today
Production has no email sender, so signup and password reset do not work (`/api/auth/providers` reports
`"delivery": "unavailable"`). A backend deploy does not fix this. Set `RESEND_API_KEY` and `RESEND_FROM` (address on a
verified Resend domain) or the `SMTP_*` settings on Render, keep the deployed commit unchanged, and confirm that
`delivery` reads `email` and a real code arrives.

## Opening registration without email (2026-12-14)
Set `EMAIL_VERIFICATION_REQUIRED=false` on the Render service before the deploy (the old commit ignores it, so setting
it early is safe). Leave `EMAIL_VERIFICATION` as it is. Then:

* People register and sign in at once. Their address stays marked unverified.
* They can't change anything in the money modules (`app.auth.MONEY_PATHS`) or hold owner rights; an address listed in
  `OWNER_EMAILS` can't be registered. Accounts that are already verified are unaffected.
* Password reset stays unavailable until an email sender is configured.
* There is no CAPTCHA in AutoGig. Signup is protected only by the per-address rate limit, so turn verification back on
  (`EMAIL_VERIFICATION_REQUIRED=true`, no code change) as soon as email works. Unverified accounts must then verify.
* After the deploy: `BASE=https://autogig-pi.vercel.app node scripts/qa/registration-check.mjs`, then delete the
  `qa-reg-*@example.com` accounts it created.
* Rolling back to `7b2c232` closes registration again **and locks out the accounts created in the meantime** (the old
  code refuses unverified accounts). Their data is kept.

## Deploy and roll back
```
scripts/ops/render-deploy.sh <main-sha> ~/autogig-backups/evidence.txt        # dry run, prints the rollback command
scripts/ops/render-deploy.sh <main-sha> ~/autogig-backups/evidence.txt --go
node scripts/ops/staging-check.mjs ...                                        # including --expect-edge-proof
```
Roll back with the printed `--rollback` command if health, staging check or sign-in fails. Code rollback does not need a
database restore: this release only adds the `assistant_usage` collection (TTL) and terms-acceptance rows. Restore the
snapshot only if data is damaged, and only after deciding what to do with writes made since.

## What this deploy changes
* AutoBot endpoint (`/api/assistant/*`), off until `ASSISTANT_PROVIDER` and a key are set (`docs/autobot-assistant.md`).
* Automation hardening: field allow-lists, SSRF guard, per-user queue cap, stuck-job recovery.
* AutoGig wording in emails, API messages and records. Set `RESEND_FROM` / sender name to AutoGig when email is enabled.
* Privacy Policy version bump.
Not included: the browser worker (separate deployable) and any real-money capability; keep those settings unchanged.

## Website newer than the API (the current state)
| Area | With API `7b2c232` | After the API deploy |
|---|---|---|
| AutoBot chat | Endpoint returns 404; the widget says chat is not switched on | Needs key and accepted Privacy Policy |
| Privacy Policy | Page shows a notice naming the version in force (2026-11-14) | Notice disappears; users re-accept 2026-12-13 |
| Everything else | Finance, investor and browser suites were run against `7b2c232` on 2026-12-13 | Run the same suites against the new commit |

Deploying the API does not require a website change. If the API is rolled back, the website keeps working as above.
