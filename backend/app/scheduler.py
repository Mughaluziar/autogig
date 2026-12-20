"""In-process periodic jobs (JOBS_RUNNER), safe with several API instances. See docs/background-jobs.md.

    scheduler.register("radar_scan", 900, jobs.radar_scan, timeout_seconds=600)

Each registered job has one `job_runs` record (id = the job name) that is both its lease and its status:

  lease        an instance takes a job with a compare-and-set on the record's version, only when the job is due
               (`next_run_at` has passed) and nobody holds an unexpired lease. The lease lasts the job's timeout plus a
               margin, so a crashed instance's lease simply expires and another instance takes over.
  schedule     `next_run_at` = start + interval, set when the lease is taken, so every instance agrees on the next run.
  status       last start/finish, duration, outcome, error (type and a short message), a small result summary, and run
               and failure counts. GET /api/system/jobs (platform owners) reads it.

Every instance runs one loop per job that wakes at most every POLL_SECONDS (with jitter) and tries to take the lease.
A job that raises or times out is recorded as an error; it never stops the loop or the other jobs. Without MongoDB the
same records live in memory (one instance).
"""
import asyncio
import logging
import random
import socket
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Awaitable, Callable
from uuid import uuid4

from . import records
from .config import get_settings

log = logging.getLogger("autopilot.scheduler")

POLL_SECONDS = 60
LEASE_MARGIN_SECONDS = 60
ERROR_CHARS = 300
RESULT_CHARS = 2000

INSTANCE = f"{socket.gethostname()[:40]}:{uuid4().hex[:8]}"

runs = records.collection("job_runs")


@dataclass(frozen=True)
class Job:
    name: str
    interval_seconds: int
    fn: Callable[[], Awaitable]
    timeout_seconds: int
    jitter_seconds: int
    description: str = ""


_JOBS: dict[str, Job] = {}


def register(name: str, interval_seconds: int, coro_fn: Callable[[], Awaitable], *, timeout_seconds: int | None = None,
             jitter_seconds: int | None = None, description: str = "") -> Job:
    """Add (or replace) a periodic job. `coro_fn()` takes no arguments; what it returns is kept as the last result."""
    if not name or len(name) > 60 or interval_seconds < 1:
        raise ValueError("A job needs a short name and a positive interval.")
    timeout = timeout_seconds or min(interval_seconds, 600)
    jitter = jitter_seconds if jitter_seconds is not None else min(30, max(1, interval_seconds // 10))
    job = Job(name, int(interval_seconds), coro_fn, int(timeout), int(jitter), description)
    _JOBS[name] = job
    return job


def unregister(name: str) -> None:
    _JOBS.pop(name, None)


def registered() -> dict[str, Job]:
    return dict(_JOBS)


# These never ran in production before (the arq worker is off): the first pass would write off, expire and notify on
# every old record at once. Check what is due on a database copy, then switch them on with JOBS_DISABLED.
HELD_IN_PRODUCTION = "capital_jobs,order_sync,radar_scan"


def disabled_jobs() -> set[str]:
    settings = get_settings()
    value = settings.jobs_disabled
    if value is None:
        value = HELD_IN_PRODUCTION if settings.environment == "production" else ""
    return {n.strip() for n in value.split(",") if n.strip()}


# --------------------------------------------------------------------------- #
# Lease
# --------------------------------------------------------------------------- #
async def _acquire(job: Job, now: datetime, *, due_only: bool) -> dict | None:
    """Take the job's lease for this instance: the record, or None when it isn't due or another instance holds it."""
    lease = {"holder": INSTANCE, "lease_until": now + timedelta(seconds=job.timeout_seconds + LEASE_MARGIN_SECONDS),
             "last_started_at": now, "next_run_at": now + timedelta(seconds=job.interval_seconds)}
    doc = await runs.get(job.name)
    if doc is None:
        try:
            return await runs.insert({"name": job.name, **lease, "runs": 0, "failures": 0, "consecutive_failures": 0,
                                      "last_status": "running", "last_finished_at": None, "last_error": None,
                                      "last_duration_ms": None, "last_result": None}, record_id=job.name)
        except records.Conflict:
            return None
    held = records.aware(doc.get("lease_until"))
    if held is not None and held > now:
        return None
    due = records.aware(doc.get("next_run_at"))
    if due_only and due is not None and due > now:
        return None
    return await runs.update(job.name, {**lease, "last_status": "running"}, expect_version=doc["version"])


async def _release(job: Job, fields: dict) -> None:
    """Record the outcome and drop the lease, unless another instance took the job over after this lease expired."""
    for _ in range(4):
        doc = await runs.get(job.name)
        if doc is None or doc.get("holder") != INSTANCE:
            log.warning("job %s finished after its lease passed to another instance", job.name)
            return
        failed = fields["last_status"] != "ok"
        changes = {**fields, "lease_until": None, "runs": int(doc.get("runs") or 0) + 1,
                   "failures": int(doc.get("failures") or 0) + (1 if failed else 0),
                   "consecutive_failures": int(doc.get("consecutive_failures") or 0) + 1 if failed else 0}
        if await runs.update(job.name, changes, expect_version=doc["version"]) is not None:
            return


def _summary(result) -> dict | None:
    """A small, storable copy of what a job returned (numbers, short strings, small dicts)."""
    if not isinstance(result, dict):
        return None

    def clean(value, depth=0):
        if isinstance(value, (bool, int, float)) or value is None:
            return value
        if isinstance(value, str):
            return value[:200]
        if isinstance(value, dict) and depth < 2:
            return {str(k)[:60]: clean(v, depth + 1) for k, v in list(value.items())[:30]}
        if isinstance(value, (list, tuple)):
            return len(value)
        return str(value)[:200]

    out = clean(result)
    return out if len(repr(out)) <= RESULT_CHARS else {"truncated": True}


async def run_job(name: str, *, due_only: bool = True, now: datetime | None = None) -> dict | None:
    """Run one job under its lease and record the outcome. Returns the stored status record, or None when the job
    wasn't due or another instance holds it. Never raises for the job's own errors."""
    job = _JOBS.get(name)
    if job is None:
        raise KeyError(name)
    started = now or records.now()
    if await _acquire(job, started, due_only=due_only) is None:
        return None
    clock = time.monotonic()
    fields: dict = {"last_error": None, "last_result": None}
    try:
        result = await asyncio.wait_for(job.fn(), timeout=job.timeout_seconds)
        fields.update(last_status="ok", last_result=_summary(result))
    except asyncio.TimeoutError:
        fields.update(last_status="error", last_error=f"Timed out after {job.timeout_seconds} s")
        log.error("job %s timed out after %s s", name, job.timeout_seconds)
    except asyncio.CancelledError:
        fields.update(last_status="error", last_error="Stopped (the instance shut down)")
        await _release(job, {**fields, "last_finished_at": records.now(),
                             "last_duration_ms": round((time.monotonic() - clock) * 1000)})
        raise
    except Exception as exc:
        # Type and a short message only: provider responses and personal data stay out of the record.
        fields.update(last_status="error", last_error=f"{type(exc).__name__}: {str(exc)[:ERROR_CHARS]}")
        log.exception("job %s failed", name)
    fields.update(last_finished_at=records.now(), last_duration_ms=round((time.monotonic() - clock) * 1000))
    await _release(job, fields)
    return await runs.get(name)


# --------------------------------------------------------------------------- #
# Loops
# --------------------------------------------------------------------------- #
async def _job_loop(job: Job) -> None:
    # Spread instances (and jobs) out so they don't all wake on the same second after a deploy.
    await asyncio.sleep(random.uniform(0, job.jitter_seconds))
    while True:
        try:
            await run_job(job.name)
        except asyncio.CancelledError:
            raise
        except Exception:     # the lease store itself failed (database down): try again next time
            log.exception("job %s could not be scheduled", job.name)
        await asyncio.sleep(min(POLL_SECONDS, job.interval_seconds) + random.uniform(0, job.jitter_seconds))


async def run_forever() -> None:
    """One loop per registered, enabled job. Cancel to stop them all."""
    disabled = disabled_jobs()
    jobs = [job for name, job in _JOBS.items() if name not in disabled]
    log.info("background jobs started on %s: %s", INSTANCE, ", ".join(j.name for j in jobs) or "none")
    tasks = [asyncio.create_task(_job_loop(job), name=f"job:{job.name}") for job in jobs]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


# --------------------------------------------------------------------------- #
# Status
# --------------------------------------------------------------------------- #
def _iso(value) -> str | None:
    value = records.aware(value)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if isinstance(value, datetime) else None


async def status(now: datetime | None = None) -> dict:
    now = now or records.now()
    disabled = disabled_jobs()
    settings = get_settings()
    rows = []
    for name, job in sorted(_JOBS.items()):
        doc = await runs.get(name) or {}
        lease = records.aware(doc.get("lease_until"))
        rows.append({
            "name": name, "description": job.description, "intervalSeconds": job.interval_seconds,
            "timeoutSeconds": job.timeout_seconds, "enabled": name not in disabled,
            "running": bool(lease and lease > now), "holder": doc.get("holder") if lease and lease > now else None,
            "lastStartedAt": _iso(doc.get("last_started_at")), "lastFinishedAt": _iso(doc.get("last_finished_at")),
            "lastStatus": doc.get("last_status") if doc else "never", "lastError": doc.get("last_error"),
            "lastDurationMs": doc.get("last_duration_ms"), "lastResult": doc.get("last_result"),
            "nextRunAt": _iso(doc.get("next_run_at")), "runs": int(doc.get("runs") or 0),
            "failures": int(doc.get("failures") or 0), "consecutiveFailures": int(doc.get("consecutive_failures") or 0),
        })
    return {"runner": bool(settings.jobs_runner and settings.environment != "test"), "instance": INSTANCE,
            "jobs": rows}


# --------------------------------------------------------------------------- #
# The built-in jobs (the ones app/queue.py also offers to arq)
# --------------------------------------------------------------------------- #
def register_defaults() -> None:
    from . import jobs
    register("radar_scan", 900, jobs.radar_scan, timeout_seconds=600,
             description="Job Radar: refresh public feeds and alert users to strong new matches.")
    register("email_sync", 900, jobs.email_sync, timeout_seconds=600,
             description="Read-only sync of approved Outlook mailbox connections.")
    register("order_sync", 900, jobs.order_sync, timeout_seconds=600,
             description="Poll API-connected marketplace accounts, retry order verifications, enforce retention.")
    register("capital_jobs", 900, jobs.capital_jobs, timeout_seconds=600,
             description="Age early payments, open loss claims, expire quotes and cover, finish ledger steps.")
    register("token_sync", 300, jobs.token_sync, timeout_seconds=300,
             description="Mirror confirmed token and USDC events into the ledger (no-op while the program is off).")
    register("stripe_event_replay", 900, _lazy("app.payments.replay", "run_stripe_event_replay"), timeout_seconds=300,
             description="Fetch recent Stripe events and apply any whose webhook never arrived (no-op without Stripe keys).")
    register("circle_transfer_poll", 120, _lazy("app.circle.store", "run_circle_transfer_poll"), timeout_seconds=110,
             description="Ask Circle about sandbox transfers that aren't final yet (no-op without Circle keys).")
    register("payment_reminders", 3600, _lazy("app.payments_reminders", "run_payment_reminders"), timeout_seconds=600,
             description="Remind pay-link owners of milestones due in 3 days and overdue ones (once each).")
    register("verification_retention", 86400, _lazy("app.verification.retention", "run_verification_retention"),
             timeout_seconds=900, description="Delete verification and credit documents past the retention period; audit records stay.")


def _lazy(module: str, attr: str) -> Callable[[], Awaitable]:
    """Import a job's module when it first runs, so registering jobs never creates an import cycle at startup."""
    async def call():
        import importlib
        return await getattr(importlib.import_module(module), attr)()
    call.__name__ = attr
    return call


register_defaults()
