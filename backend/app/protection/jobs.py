"""The Protection & Benefits Center's scheduled pass. Every step is idempotent and one failing step never stops the rest."""
import logging

from . import assistance, insurance, liquidity, savings, score, sponsored, store

log = logging.getLogger("autopilot.protection.jobs")


async def _insurance() -> dict:
    """Resend applications an outage left unsent, and poll the insurer for applications still pending."""
    counts = {"resent": 0, "polled": 0}
    for enr in await store.enrollments.find({"status": "submitted"}, limit=1000):
        await insurance.submit(enr)
        counts["resent"] += 1
    for enr in await store.enrollments.find({"status": {"$in": ["pending_provider", "active", "cancel_requested"]}}, limit=2000):
        await insurance.refresh(enr)
        counts["polled"] += 1
    return counts


async def _alerts() -> dict:
    sent = 0
    for row in await store.profiles.find({}, limit=5000):
        if await score.interruption_check(row["user_id"]):
            sent += 1
    return {"incomeGapAlerts": sent}


async def _notices() -> dict:
    return {**await insurance.renewal_notices(), **await insurance.premium_reminders()}


async def run() -> dict:
    out: dict = {}
    for name, step in (("insurance", _insurance), ("assistance", assistance.run_jobs), ("savings", savings.run_jobs),
                       ("sponsored", sponsored.pay_premiums), ("liquidity", liquidity.run_jobs), ("alerts", _alerts),
                       ("notices", _notices)):
        try:
            out[name] = await step()
        except Exception as exc:  # pragma: no cover - logged, retried next pass
            log.error("protection job %s failed (%s)", name, type(exc).__name__)
            out[name] = {"error": type(exc).__name__}
    return out


async def scheduled_pass() -> dict | None:
    try:
        return await run()
    except Exception:  # pragma: no cover
        return None
