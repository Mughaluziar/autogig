"""The recurring background jobs, as plain coroutines with no runner attached.

app/scheduler.py runs them in-process (JOBS_RUNNER); app/queue.py wraps the same functions for the arq worker. Each one
is safe to run at any time and on any instance: it reads what is due and does it, so a missed or repeated run only
delays or repeats idempotent work. See docs/background-jobs.md.
"""
import asyncio
import logging

log = logging.getLogger("autopilot.jobs")

MAX_ALERTS_PER_SCAN = 10
NOTIFIED_MEMORY = 500


async def radar_scan() -> dict:
    """Refresh public feeds and notify eligible users about new strong matches for their skills and saved searches.

    Each user's own Settings decide what counts: the match threshold, the minimum client budget, and whether they
    want these alerts at all (app/agency_settings.py)."""
    from . import agency_settings, db, repo, seed
    from .fleet.service import eligible_account
    from .routers.radar import radar_jobs

    # Scheduled scans aggregate public sources without an end-user profile.
    result = await radar_jobs(q="", limit=100, kind="all", user={"id": "scheduler"})
    notified = users = skipped = 0
    for doc in await db.list_users():
        # Same rule as the Agent Fleet scheduler: no alerts for investors, accounts pending deletion, accounts that
        # still have to accept the Terms, or unverified accounts where verification is enforced.
        account = eligible_account(doc)
        if account is None:
            skipped += 1
            continue
        user_id = account["id"]
        saved = await repo.get_settings_doc(user_id, {})
        if not agency_settings.wants(saved, "newJob"):
            continue
        profile = {**seed.SETTINGS, **saved}
        threshold = agency_settings.match_threshold(saved)
        floor = agency_settings.budget_floor(saved, account["role"])
        queries = []
        skills = profile.get("skillProfile") or []
        if skills:
            queries.append(", ".join(skills))
        queries.extend(
            str(search.get("query", "")).strip()
            for search in profile.get("radarSavedSearches", [])
            if search.get("alertEnabled", True) and str(search.get("query", "")).strip()
        )
        queries = list(dict.fromkeys(queries))
        if not queries:
            continue
        users += 1
        prior = set(profile.get("radarNotifiedJobIds", []))
        dismissed = set(profile.get("radarDismissed", []))
        matches = {}
        for query in queries:
            personalized = await radar_jobs(q=query, limit=100, kind="all", user=account)
            for job in personalized["jobs"]:
                if (job.get("matchScore", 0) >= threshold and job.get("id") not in prior
                        and job.get("id") not in dismissed and not agency_settings.below_floor(job, floor)):
                    matches[job["id"]] = job
        to_notify = list(matches.values())[:MAX_ALERTS_PER_SCAN]
        for job in to_notify:
            await repo.notify(user_id, f"Strong job match: {job['title']}",
                              f"{job.get('source', 'Job Radar')} · {job.get('matchScore')}% match · {job.get('url', '')}",
                              kind="job_match")
            notified += 1
        if to_notify:
            seen = (profile.get("radarNotifiedJobIds", []) + [j["id"] for j in to_notify])[-NOTIFIED_MEMORY:]
            await repo.update_settings_doc(user_id, {"radarNotifiedJobIds": seen}, seed.SETTINGS)
    log.info("scheduled job scan completed: %s results", result["total"])
    return {"total": result["total"], "users": users, "skipped": skipped, "notified": notified,
            "fetchedAt": result["fetchedAt"]}


async def email_sync() -> dict:
    """Poll approved per-user Outlook connections; the importer is read-only."""
    from . import db
    from .routers.inbox import inbox_sync_status, sync_outlook_inbox

    eligible = []
    for account in await db.list_users():
        if not account.get("id"):
            continue
        try:
            status = await inbox_sync_status(user=account)
            if status.get("ready"):
                eligible.append(account)
        except Exception:
            log.exception("Outlook sync eligibility check failed for user %s", account.get("id"))

    if not eligible:
        log.info("scheduled email sync skipped: no approved Outlook connections are ready")
        return {"status": "not_configured", "users": 0, "added": 0, "failed": 0}

    semaphore = asyncio.Semaphore(5)

    async def sync_one(account: dict) -> dict:
        async with semaphore:
            try:
                result = await sync_outlook_inbox(user=account)
                return {"added": result.get("added", 0), "failed": 0}
            except Exception:
                # Do not log provider responses, message content, or credentials.
                log.exception("scheduled Outlook sync failed for user %s", account["id"])
                return {"added": 0, "failed": 1}

    outcomes = await asyncio.gather(*(sync_one(account) for account in eligible))
    added = sum(item["added"] for item in outcomes)
    failed = sum(item["failed"] for item in outcomes)
    log.info("scheduled Outlook sync completed: users=%s added=%s failed=%s", len(eligible), added, failed)
    return {"status": "ok", "users": len(eligible), "added": added, "failed": failed}


async def order_sync() -> dict:
    """Poll API-connected marketplace accounts, retry pending verifications, and clear platform data past its
    retention limit."""
    from .orders import service

    syncs = await service.run_due_syncs()
    verifications = await service.run_due_verifications()
    retention = await service.enforce_retention()
    log.info("scheduled order sync completed: accounts=%s failed=%s verified=%s cleared=%s",
             syncs["accounts"], syncs["failed"], verifications["checked"], retention["cleared"])
    return {"syncs": syncs, "verifications": verifications, "retention": retention}


async def capital_jobs() -> dict:
    """Age early payments, open protection claims on platform-reported losses, expire quotes and cover, and finish
    interrupted ledger steps. (The credit prototype's own pass runs separately: CREDIT_JOBS_RUNNER.)"""
    from .capital import service

    result = await service.run_jobs()
    log.info("scheduled capital jobs completed: %s", result)
    return result


async def token_sync() -> dict:
    """Mirror confirmed pool-token and USDC events into the capital ledger, draft Safe proposals, and reconcile.
    A no-op while the program is off."""
    from .token import indexer

    result = await indexer.sync()
    log.info("scheduled token sync completed: %s", result)
    return result
