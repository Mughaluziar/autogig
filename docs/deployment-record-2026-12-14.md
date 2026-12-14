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

## Production results on https://autogig.com
* Render: deploy succeeded in 1m56s. Logs for the following hour: no traceback, no 5xx; only the "No SENTRY_DSN" warning.
* Smoke check 10/10; API health ok; direct API call without the website's proof 401.
* Freelancer, agency and investor: register, immediate sign-in, unverified, no owner rights, cookies (HttpOnly/Secure/
  Lax), CSRF, payments reported off, owner data refused, export, dashboards at three widths, logout, sign-in again.
  One agency run stopped on a browser "Failed to fetch" at data export; the full agency rerun passed (18/18).
* Sign-in on the Vercel fallback works.
* **Limit:** an unverified agency cannot post a spec to the freelancer pool (`/pool/admin` counts as a money path), so
  accounts created now cannot complete the pool workflow with each other until email verification is available.

## Test accounts
`qa-prod-freelancer-mxnisp7q`, `qa-prod-investor-mxnisp7q`, `qa-prod-admin-mxnisp7q`, `qa-prod-admin-mxnj64ol`
(all `@example.com`): deletion scheduled, removed automatically on 2026-12-28. Credentials are in a private file on the
release machine, not in the repository.
