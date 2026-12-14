# Deployment record, 2026-12-14: registration opened

* **Deploy:** `autopilot-api`, commit `d2274f3`, Render deploy `dep-dcg20vs9v7es73atc5a0`, started 16:59:44 UTC by a
  manual "Deploy a specific commit" in the dashboard. Automatic deploys stayed off.
* **Settings applied:** `CORS_ORIGINS=https://autogig.com,https://autogig-pi.vercel.app`,
  `PUBLIC_SITE_URL=https://autogig.com`, `EMAIL_VERIFICATION_REQUIRED=false`. Same code as was already running.
* **Backup: confirmed by the project owner, NOT independently verified.** No snapshot ID, time, size, status or restore
  test was seen or recorded (Atlas was not signed in; no new backup file on the release machine). The owner authorised
  proceeding and accepted responsibility. This exception covers this deploy only; the backup rule in
  `render-deploy-guard.md` is unchanged.
* **Rollback:** set `EMAIL_VERIFICATION_REQUIRED=true` and redeploy `d2274f3` (closes registration again).
