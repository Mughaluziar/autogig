# Guarded Render deploy (backend)

**Status: not to be run yet.** The backend stays on `7b2c232` until every prerequisite below is met.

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
