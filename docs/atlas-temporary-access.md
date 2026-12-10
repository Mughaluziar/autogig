# Temporary Atlas access for the final verification (for Fahim)

Why: the remaining production checks (backup evidence, financial-integrity audit, pre-verified demo accounts) need to read/write the
production database from the operator's machine. Atlas currently rejects it (TLS handshake error = IP not allow-listed).

## 1. Network Access (Atlas -> Security -> Network Access -> Add IP Address)
- **IP:** `103.255.67.140/32` (IPv4, operator machine; re-check with `curl -4 https://api.ipify.org` if it moved)
- **Comment:** `autogig final verification`
- **Temporary:** tick *Delete after* and choose **6 hours** (24 h at most). Remove it manually afterwards if unsure.
- Never use `0.0.0.0/0`.

## 2. Database user (Security -> Database Access)
Preferred: a new temporary user `autogig-verify`, auto-generated strong password, **Temporary User: 6 hours**, built-in role
**readWrite on `autopilot` only** (read is enough for the audits; write is for creating the 5 demo accounts, which only inserts into `users`).
Share the connection string privately (not chat history, not Git), or have it put in the operator's shell only.

## 3. Backup evidence needed from the Atlas UI
Cluster -> Backup -> Snapshots: the snapshot **name/ID, creation time (UTC), size, status = Completed**, and whether it is a Cloud Backup
(M10+) snapshot or a manual `mongodump`. Paste those four values into `docs/deployment-record-2026-12-10.md`.
Optional restore drill: restore the snapshot to a scratch cluster and run `scripts/backup/verify_restore.py`.

## 4. What will run (nothing destructive)
`scripts/ops/audit-crypto-pools.py`, `scripts/ops/audit-duplicate-transfers.py` (read-only); `scripts/ops/seed-demo-accounts.py --yes`
(inserts 5 verified demo users only, passwords written to a private 600 file). Remove the IP entry and the user afterwards.
