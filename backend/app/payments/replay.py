"""Missed-webhook recovery: re-read recent Stripe events and apply any the webhook never delivered.

run_stripe_event_replay() lists GET /v1/events from a stored cursor, oldest first, and passes each event through the
same claim + handler path as the webhook (routers/payments.process_event). Events the webhook already applied are
answered as duplicates by the event log (payments/events.py), so running this often is harmless.

Collection
  payments_sync_state   one document per cursor (id "stripe_event_replay"): the `created` timestamp to read from next,
                        when the last run happened and what it found. No personal data.

The cursor trails the newest event by REPLAY_OVERLAP so an event that Stripe lists a little late is still seen; the
first run looks back FIRST_RUN_LOOKBACK. Stripe keeps events for 30 days. Only the platform account's events are
listed: events on connected accounts (account.updated, payout.*) are refreshed by GET /api/payouts/stripe-account
?refresh=true instead. Without STRIPE_SECRET_KEY the job does nothing.
"""
import logging
import time

from .. import records
from ..config import get_settings
from . import connect, readiness, stripe_api

log = logging.getLogger("autopilot.payments")

state = records.collection("payments_sync_state")
CURSOR_ID = "stripe_event_replay"
REPLAY_OVERLAP = 10 * 60
FIRST_RUN_LOOKBACK = 3 * 24 * 3600
MAX_PAGES = 10


def replay_types() -> list[str]:
    types = list(readiness.REQUIRED_EVENTS)
    if (get_settings().payment_rails_provider or "").strip().lower() == connect.RAIL_NAME:
        types += list(connect.PLATFORM_CONNECT_EVENTS)
    return types[:20]


async def _cursor() -> dict | None:
    return await state.get(CURSOR_ID)


async def _save_cursor(row: dict | None, fields: dict) -> None:
    if row is None:
        try:
            await state.insert(fields, record_id=CURSOR_ID)
            return
        except records.Conflict:
            row = await _cursor()
    if row is not None:
        await state.update(row["id"], fields, expect_version=row["version"])


async def run_stripe_event_replay(*, now: float | None = None) -> dict:
    settings = get_settings()
    if not stripe_api.configured(settings):
        return {"skipped": "stripe-not-configured"}
    from ..routers.payments import process_event  # the webhook's own path; imported late (router imports this module)

    current = time.time() if now is None else now
    row = await _cursor()
    since = int((row or {}).get("created_gte") or current - FIRST_RUN_LOOKBACK)
    found: list[dict] = []
    starting_after = None
    truncated = False
    try:
        for page_no in range(MAX_PAGES):
            page = await stripe_api.list_events(settings, created_gte=since, types=replay_types(),
                                                starting_after=starting_after)
            data = [e for e in page.get("data") or [] if isinstance(e, dict) and e.get("id")]
            found += data
            if not page.get("has_more") or not data:
                break
            truncated = page_no == MAX_PAGES - 1
            starting_after = str(data[-1]["id"])
    except stripe_api.StripeError as exc:
        log.warning("stripe event replay: listing failed (%s)", exc.status)
        return {"error": "list-failed", "status": exc.status, "since": since}

    if truncated:
        log.warning("stripe event replay: more than %s pages since %s; older events in the window were skipped",
                    MAX_PAGES, since)
    counts = {"seen": len(found), "applied": 0, "duplicates": 0, "errors": 0, "truncated": truncated}
    oldest_error = None
    for event in sorted(found, key=lambda e: int(e.get("created") or 0)):
        created = int(event.get("created") or 0)
        try:
            result = await process_event(event)
        except Exception:  # noqa: BLE001 - one bad event mustn't stop the rest; it stays retryable in the log
            log.exception("stripe event replay: %s failed", event.get("id"))
            counts["errors"] += 1
            oldest_error = created if oldest_error is None else min(oldest_error, created)
            continue
        counts["duplicates" if result.get("duplicate") else "applied"] += 1
    # Everything older than the overlap has been listed; the overlap is read again next time.
    next_cursor = max(since, int(current) - REPLAY_OVERLAP)
    if oldest_error is not None:
        next_cursor = min(next_cursor, oldest_error)
    await _save_cursor(row, {"created_gte": next_cursor, "last_run_at": records.now(), "last_counts": counts})
    return {**counts, "since": since, "next": next_cursor}
