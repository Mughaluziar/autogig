"""Arq worker for the recurring jobs in app/jobs.py. The API runs the same jobs in-process (app/scheduler.py,
JOBS_RUNNER), so this worker is optional; deploy it only with JOBS_RUNNER=false. See docs/background-jobs.md."""
import logging

from arq import cron
from arq.connections import RedisSettings

from .config import get_settings

log = logging.getLogger("autopilot.queue")


async def startup(ctx: dict) -> None:
    log.info("queue worker started")


async def shutdown(ctx: dict) -> None:
    log.info("queue worker stopped")


async def _run(name: str) -> dict:
    """Run a job from app/jobs.py under the same per-job lease the in-process runner (app/scheduler.py) uses, so the
    two never run one job at the same time. Each cron tick runs the job (due_only=False): arq owns the timing here."""
    from . import scheduler

    record = await scheduler.run_job(name, due_only=False)
    if record is None:
        log.info("job %s skipped: another runner holds it", name)
        return {"status": "skipped"}
    return {"status": record.get("last_status"), "error": record.get("last_error"), "result": record.get("last_result")}


async def scheduled_job_scan(ctx: dict) -> dict:
    """Refresh public feeds and notify users about new strong matches."""
    return await _run("radar_scan")


async def scheduled_email_sync(ctx: dict) -> dict:
    """Poll approved per-user Outlook connections; the importer is read-only."""
    return await _run("email_sync")


async def scheduled_order_sync(ctx: dict) -> dict:
    """Poll API-connected marketplace accounts, retry pending verifications,
    and clear platform data past its retention limit."""
    return await _run("order_sync")


async def scheduled_capital_jobs(ctx: dict) -> dict:
    """Age early payments, open protection claims on platform-reported
    losses, expire quotes and cover, and finish interrupted ledger steps."""
    return await _run("capital_jobs")


async def scheduled_token_sync(ctx: dict) -> dict:
    """Mirror confirmed pool-token and USDC events into the capital ledger,
    draft Safe proposals, and reconcile. A no-op while the program is off."""
    return await _run("token_sync")


def _redis_settings() -> RedisSettings:
    url = get_settings().redis_url
    if not url:
        raise RuntimeError("REDIS_URL is required to run the background queue")
    return RedisSettings.from_dsn(url)


class WorkerSettings:
    redis_settings = _redis_settings()
    functions = [scheduled_job_scan, scheduled_email_sync, scheduled_order_sync, scheduled_capital_jobs,
                 scheduled_token_sync]
    cron_jobs = [
        cron(scheduled_job_scan, minute={0, 15, 30, 45}, run_at_startup=False),
        cron(scheduled_email_sync, minute={5, 20, 35, 50}, run_at_startup=False),
        # After the email sync, so orders it detected are verified in the same cycle.
        cron(scheduled_order_sync, minute={10, 25, 40, 55}, run_at_startup=False, timeout=600),
        # After order sync, so cancellations it found can open claims.
        cron(scheduled_capital_jobs, minute={12, 27, 42, 57}, run_at_startup=False, timeout=600),
        cron(scheduled_token_sync, minute={2, 7, 17, 22, 32, 37, 47, 52}, run_at_startup=False, timeout=300),
    ]
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 10
    job_timeout = 120
    keep_result = 300
