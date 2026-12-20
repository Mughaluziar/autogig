# Background jobs

Code: `backend/app/scheduler.py` (the runner), `backend/app/jobs.py` (the jobs), `backend/app/queue.py` (the optional
arq worker). Tests: `backend/tests/test_background_jobs.py`.

## Why

The recurring jobs used to run only in the arq worker. That worker (and the Redis it needs) is commented out in
`render.yaml`, so in production no Radar alerts were sent, Outlook mailboxes and marketplace orders were never polled,
and capital and token jobs never ran on their own. The jobs now run inside the API process.

## What runs

| Job | Every | Timeout | What it does |
|---|---|---|---|
| `radar_scan` | 15 min | 10 min | Refreshes the public job feeds and notifies users about new strong matches (score 80+) for their skills and alert-enabled saved searches. At most 10 alerts per user per scan; a listing is alerted once, and dismissed listings (`/radar/prefs`) are skipped. Only for agency, freelancer and owner accounts that are not scheduled for deletion, have accepted the current terms and are verified where verification is required (the Agent Fleet rule, `fleet.service.eligible_account`). Investors get no alerts. |
| `email_sync` | 15 min | 10 min | Read-only sync of approved Outlook connections. Skips quietly until Outlook is approved and configured. |
| `order_sync` | 15 min | 10 min | Polls API-connected marketplace accounts that are due (each account has its own `next_sync_at` and backoff), retries pending order verifications, and clears platform data past its retention limit. |
| `capital_jobs` | 15 min | 10 min | Ages early payments, opens loss claims, expires quotes and cover, finishes interrupted ledger steps (`capital.service.run_jobs`). |
| `token_sync` | 5 min | 5 min | Mirrors confirmed token and USDC events into the ledger. A no-op while the token program is off. |
| `stripe_event_replay` | 15 min | 5 min | Lists recent Stripe events and applies any whose webhook never arrived, through the same de-duplicated handler (`payments/replay.py`). A no-op without `STRIPE_SECRET_KEY`. |
| `circle_transfer_poll` | 2 min | 110 s | Asks Circle about sandbox transfers that aren't final yet, as a fallback when webhooks don't arrive (`circle/store.py`). A no-op without Circle keys. |
| `payment_reminders` | 1 h | 10 min | In-app reminder to a pay link's owner 3 days before a milestone is due and when it is overdue; one notice each (`payments_reminders.py`). Clients are not emailed: pay links hold no client consent. |
| `verification_retention` | 1 day | 15 min | Deletes verification and credit documents once `VERIFICATION_RETENTION_YEARS` have passed after the decision; audit records stay (`verification/retention.py`). |

Three older loops keep their own runners and are not registered here, so nothing runs twice:

| Loop | Setting | Every |
|---|---|---|
| Agent Fleet scheduler | `FLEET_RUNNER` | 1 min |
| Credit prototype jobs (`credit.service.run_jobs`) | `CREDIT_JOBS_RUNNER` | 1 h |
| Account deletions and retention | `DELETION_RUNNER` | 1 h |

## How it works

- Each job has one record in the `job_runs` collection (id = job name). It is both the lease and the status.
- Every API instance runs one loop per job. The loop wakes about once a minute (less for shorter intervals), with
  random jitter, and tries to take the job's lease with a compare-and-set on the record's version. It succeeds only
  when the job is due (`next_run_at` has passed) and no unexpired lease is held. So with several instances, each job
  runs once per interval on one of them.
- Taking the lease sets `next_run_at` to start + interval and `lease_until` to start + timeout + 60 s. If an instance
  dies mid-run, its lease expires and another instance takes the job over.
- A job that raises or overruns its timeout is recorded as an error (exception type and a short message only). It
  does not stop its own loop or any other job. The next run happens at the next interval.
- Without MongoDB the records are kept in memory (a single instance).

To add a job from another module:

```python
from app import scheduler
scheduler.register("my_job", 3600, my_coroutine_function, timeout_seconds=600, description="…")
```

Register at import time of a module the app already imports (before startup). `my_coroutine_function()` takes no
arguments and should be safe to run at any time; the dict it returns is kept as the last result (numbers and short
strings; lists are stored as their length).

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `JOBS_RUNNER` | `true` | Run the jobs in the API process. Tests never start it (`ENVIRONMENT=test`). |
| `JOBS_DISABLED` | empty | Comma-separated job names to skip, for example `token_sync`. |

Nothing else is needed: no Redis, no worker service. `GET /api/orders/capabilities` reports `scheduler: true` while
`order_sync` runs in-process or an arq worker is configured.

### The arq worker

`app/queue.py` still works (`arq app.queue.WorkerSettings`, needs `REDIS_URL`). Its cron functions run the same jobs
through the same lease, so the worker and the API never run one job at the same time. arq keeps its own timing, so
if you deploy the worker, set `JOBS_RUNNER=false` on the API to avoid running each job twice per interval.

## Status: `GET /api/system/jobs`

Platform owners only (others get 403). Answer:

```json
{
  "runner": true,
  "instance": "srv-abc:1a2b3c4d",
  "jobs": [
    {
      "name": "radar_scan",
      "description": "Job Radar: refresh public feeds and alert users to strong new matches.",
      "intervalSeconds": 900,
      "timeoutSeconds": 600,
      "enabled": true,
      "running": false,
      "holder": null,
      "lastStartedAt": "2026-12-19T10:00:04Z",
      "lastFinishedAt": "2026-12-19T10:00:31Z",
      "lastStatus": "ok",
      "lastError": null,
      "lastDurationMs": 27012,
      "lastResult": {"total": 240, "users": 31, "skipped": 4, "notified": 12, "fetchedAt": "…"},
      "nextRunAt": "2026-12-19T10:15:04Z",
      "runs": 96,
      "failures": 1,
      "consecutiveFailures": 0
    }
  ]
}
```

- `runner` is whether this instance started the in-process runner.
- `lastStatus` is `ok`, `error`, `running` (a run is in progress or its instance died before recording an outcome)
  or `never`.
- `running` and `holder` describe an unexpired lease (the instance running the job now).
- `consecutiveFailures` resets to 0 after a successful run. Alert on a value of 3 or more.

`job_runs` holds no personal data (`docs/data-lifecycle.md`).
