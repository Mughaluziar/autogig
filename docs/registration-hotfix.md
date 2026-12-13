# Registration hotfix (prepared 2026-12-14, not deployed)

> **Do not run this as things stand.** The GitHub deployment record shows Render deployed the full release `d2274f3`
> at 2026-12-13 19:31 UTC (00:31 on 14 December, local). The hotfix applies only if production is first rolled back to
> `7b2c232`. `d2274f3` already contains the flag: to open registration on it, set `EMAIL_VERIFICATION_REQUIRED` = `false`
> in Render, save and redeploy the same commit, then run the verification in step 5.

**Commit `c99aeb9`** (branch `hotfix/optional-email-verification`) = the live backend `7b2c232` plus optional email
verification, nothing else.

## What it contains
`backend/app/auth.py`, `config.py`, `routers/auth.py`, two test files and two example-config lines.
No new dependency, collection or index; no change to money logic, stored records or the Privacy Policy version (existing
users are not asked to accept anything). The only new data is user documents with `email_verified: false`.

## Not included, and why that is acceptable for now
The automation guard against server-side request forgery stays out: in `7b2c232` user URLs reach the browser worker only
for platform owners, and unverified accounts cannot hold owner rights. Field limits and the per-user queue cap also stay
out, so one account can create many automation jobs (bounded only by the general rate limit).

## Deploy
1. **Backup** from the last 24 hours, by someone with Atlas access, either:
   * an Atlas cloud snapshot (M10 or larger), or
   * `MONGODB_URI=... MONGODB_DB=... BACKUP_DIR=~/autogig-backups scripts/backup/mongo-backup.sh`, then
     `scripts/backup/restore-drill.sh` into a scratch database.
2. Record it in `~/autogig-backups/evidence.txt` (never commit it):
   ```
   snapshot_id: <snapshot id or archive file name>
   created_utc: <e.g. 2026-12-14T06:00:00Z>
   size: <size>
   status: Completed
   restore_tested_by: <who restored or inspected it, and when>
   ```
3. **Render → `autopilot-api` → Environment:** add `EMAIL_VERIFICATION_REQUIRED` = `false`. Choose **Save only**.
   Change nothing else: keep `EMAIL_VERIFICATION` as it is, keep the payment, Circle and token settings off.
4. In the repository, with `RENDER_API_KEY` set:
   ```
   scripts/ops/render-deploy.sh c99aeb9 ~/autogig-backups/evidence.txt        # check "Live now" says 7b2c232
   scripts/ops/render-deploy.sh c99aeb9 ~/autogig-backups/evidence.txt --go
   ```
   Stop if "Live now" is not `7b2c232`: the hotfix was built on that commit.
5. **Verify:**
   ```
   node scripts/ops/staging-check.mjs --web https://autogig-pi.vercel.app
   BASE=https://autogig-pi.vercel.app node scripts/qa/registration-check.mjs     # 19 checks
   ```
   Sign in with an existing account too. Delete the `qa-reg-*@example.com` accounts afterwards.

## Rollback
```
scripts/ops/render-deploy.sh --rollback 7b2c232 --go
```
Do this if health, the smoke check or an existing user's sign-in fails. **No database restore**: nothing in the schema
changed, and restoring would delete everyone who registered since the backup.

**People who registered while the hotfix was live:** `7b2c232` refuses unverified accounts, so they are locked out until
the hotfix (or a later release with the flag `false`) is live again, or they can verify by email. Their records stay.
Do not mark them verified and do not delete them. To count them (read-only):
```
db.users.countDocuments({ email_verified: false, verify: { $exists: false } })
db.users.find({ email_verified: false, verify: { $exists: false } }, { email: 1, role: 1, created_at: 1 })
```
Tell them sign-up is paused, or roll forward again once the problem is fixed.

**Abuse (bot signups):** there is no CAPTCHA. Setting `EMAIL_VERIFICATION_REQUIRED=true` closes registration and, while
there is no email sender, also blocks the unverified accounts.

## Limits while the flag is off
Unverified accounts cannot change anything under the money features or hold owner rights; addresses in `OWNER_EMAILS`
cannot be registered. Password reset stays unavailable. Before configuring an email sender, turn verification back on:
otherwise unverified accounts could use team invites to send mail to other people.
