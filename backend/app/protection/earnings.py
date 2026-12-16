"""Historical earnings verification: what a member earned, month by month, from sources AutoGig can verify itself.

Counted
  platform_orders   completed, fixed-price USD orders the marketplace's own API verified (orders store)
  card_payments     client payments received through AutoGig pay links and confirmed by the card processor's signed
                    webhook, net of refunds; payments the member marked paid by hand are self-reported and excluded
  pool_paid         AutoGig pool milestones an agency approved and recorded as paid, but only from agencies whose account
                    is at least COUNTERPARTY_MIN_AGE_DAYS old and that share no private email domain with the member
                    (a fresh or related "client" is the classic way to manufacture an income history)
Not counted (and listed in `excluded` so the member and the reviewer see why): manual pay-link marks, approved-but-unpaid
pool milestones, non-USD or hourly orders, and pool income from new or related accounts.

The month of an income item is when the money was confirmed (paid_at, completed time), not when the work was agreed.
"""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from .. import db, records

COUNTERPARTY_MIN_AGE_DAYS = 30
PUBLIC_DOMAINS = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "proton.me", "protonmail.com",
                  "aol.com", "live.com", "msn.com", "gmx.com", "mail.com", "yandex.com", "zoho.com", "example.com"}
SOURCE_LABELS = {
    "platform_orders": "Orders verified through the marketplace's API",
    "card_payments": "Client payments confirmed by the card processor",
    "pool_paid": "AutoGig pool milestones paid by established agencies",
}


def when(value) -> datetime | None:
    """A stored time as an aware datetime. Account documents keep ISO strings ("2026-12-15T10:00:00Z"); records keep
    datetimes. Anything unreadable is None."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    value = records.aware(value) if value else None
    return value if isinstance(value, datetime) else None


def _month(value) -> str | None:
    value = records.aware(value)
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).strftime("%Y-%m")
    if isinstance(value, str) and len(value) >= 7:
        return value[:7]
    return None


def _cents(amount) -> int:
    try:
        return int((Decimal(str(amount)) * 100).to_integral_value())
    except (InvalidOperation, TypeError, ValueError):
        return 0


def month_keys(now: datetime, months: int) -> list[str]:
    keys, y, m = [], now.year, now.month
    for _ in range(months):
        keys.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(keys))


def _domain(email: str) -> str:
    return (email or "").rsplit("@", 1)[-1].lower()


async def _orders(user_id: str) -> list[tuple[str, int, str]]:
    from ..orders import store as order_store
    out = []
    for order in await order_store.list_orders(user_id, {"status": "completed", "verification_status": "verified"},
                                               limit=5000):
        if order.get("pricing") != "fixed" or (order.get("currency") or "").upper() != "USD":
            continue
        month = _month(order.get("completed_at") or order.get("sort_at") or order.get("order_created_at"))
        cents = _cents(order.get("amount"))
        if month and cents > 0:
            out.append((month, cents, f"order:{order['id']}"))
    return out


async def _card_payments(user_id: str) -> tuple[list[tuple[str, int, str]], int]:
    from ..payments import store as pay_store
    out, manual = [], 0
    for link in await pay_store.list_for_user(user_id):
        for m in link.get("milestones") or []:
            if m.get("status") != "paid":
                continue
            if m.get("paid_via") in (None, "manual"):
                manual += int(m.get("amount_cents") or 0)
                continue
            if m.get("dispute"):
                continue
            net = int(m.get("amount_paid_cents") or m.get("amount_cents") or 0) - int(m.get("refunded_cents") or 0)
            month = _month(m.get("paid_at"))
            if month and net > 0:
                out.append((month, net, f"paylink:{link['id']}:{m['id']}"))
    return out, manual


async def _pool(user_id: str, member_email: str, now: datetime) -> tuple[list[tuple[str, int, str, str]], dict]:
    from ..pool import store as pool_store
    rows = await pool_store.find("earnings", {"freelancer_id": user_id}, limit=5000)
    accepted, excluded = [], {"pending_cents": 0, "new_counterparty_cents": 0, "related_counterparty_cents": 0}
    owners: dict[str, dict | None] = {}
    member_domain = _domain(member_email)
    for row in rows:
        cents = int(row.get("amount_cents") or 0)
        if row.get("status") != "paid":
            excluded["pending_cents"] += cents
            continue
        owner_id = row.get("owner_id") or ""
        if owner_id not in owners:
            owners[owner_id] = await db.find_user_by_id(owner_id) if owner_id else None
        owner = owners[owner_id]
        created = when((owner or {}).get("created_at"))
        if owner is None or created is None or (now - created).days < COUNTERPARTY_MIN_AGE_DAYS:
            excluded["new_counterparty_cents"] += cents
            continue
        if member_domain and member_domain not in PUBLIC_DOMAINS and _domain(owner.get("email", "")) == member_domain:
            excluded["related_counterparty_cents"] += cents
            continue
        month = _month(row.get("paid_at") or row.get("created_at"))
        if month and cents > 0:
            accepted.append((month, cents, f"pool:{row['id']}", owner_id))
    return accepted, excluded


async def history(user_id: str, *, months: int = 24, now: datetime | None = None) -> dict:
    now = now or records.now()
    account = await db.find_user_by_id(user_id) or {}
    keys = month_keys(now, months)
    by_month: dict[str, dict[str, int]] = {k: {s: 0 for s in SOURCE_LABELS} for k in keys}
    counterparties: dict[str, int] = defaultdict(int)
    last_item: str | None = None
    first_item: str | None = None
    items12 = 0
    window12 = set(keys[-12:])

    orders = await _orders(user_id)
    cards, manual_cents = await _card_payments(user_id)
    pool, pool_excluded = await _pool(user_id, account.get("email", ""), now)
    items = [(m, c, ref, "platform_orders", None) for m, c, ref in orders] + \
            [(m, c, ref, "card_payments", None) for m, c, ref in cards] + \
            [(m, c, ref, "pool_paid", owner) for m, c, ref, owner in pool]
    for month, cents, ref, source, owner in items:
        if month in by_month:
            by_month[month][source] += cents
        if owner:
            counterparties[owner] += cents
        last_item = max(last_item or month, month)
        if month in by_month:
            first_item = min(first_item or month, month)
        items12 += month in window12

    series = [{"month": k, **by_month[k], "total": sum(by_month[k].values())} for k in keys]
    last12 = series[-12:]
    totals12 = [m["total"] for m in last12]
    active = [t for t in totals12 if t > 0]
    total12 = sum(totals12)
    avg12 = total12 // 12
    avg_active = total12 // len(active) if active else 0
    mean = total12 / 12 if totals12 else 0
    variance = sum((t - mean) ** 2 for t in totals12) / 12 if totals12 else 0
    cv_permille = int((variance ** 0.5) / mean * 1000) if mean else 0
    months_since = None
    if last_item:
        ly, lm = map(int, last_item.split("-"))
        months_since = (now.year - ly) * 12 + (now.month - lm)
    counter_total = sum(counterparties.values())
    top_share = max(counterparties.values()) * 10_000 // counter_total if counter_total else 0
    prior = [m["total"] for m in series[-12:-1]]
    prior_avg = sum(prior) // len(prior) if prior else 0
    spike_bps = series[-1]["total"] * 10_000 // prior_avg if prior_avg else (10_000 if series[-1]["total"] else 0)
    return {
        "months": series, "sources": SOURCE_LABELS,
        "summary": {"total12Cents": total12, "avgMonthly12Cents": avg12, "avgActiveMonthCents": avg_active,
                    "monthsWithIncome12": len(active), "monthsSinceLastIncome": months_since,
                    "lastIncomeMonth": last_item, "firstIncomeMonth": first_item, "items12": items12,
                    "volatilityPermille": cv_permille,
                    "currentMonthCents": series[-1]["total"], "currentVsPriorAvgBps": spike_bps,
                    "poolCounterparties": len(counterparties), "topCounterpartyShareBps": top_share},
        "excluded": {"manualPayLinkCents": manual_cents, "poolPendingCents": pool_excluded["pending_cents"],
                     "poolNewCounterpartyCents": pool_excluded["new_counterparty_cents"],
                     "poolRelatedCounterpartyCents": pool_excluded["related_counterparty_cents"]},
        "asOf": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


async def verified_items(user_id: str, *, now: datetime | None = None) -> list[dict]:
    """Every verified income item (the same rules as `history`), for features that act on each payment, such as savings
    automation. `ref` is stable per item, so acting on an item twice is detectable."""
    now = now or records.now()
    account = await db.find_user_by_id(user_id) or {}
    cards, _manual = await _card_payments(user_id)
    pool, _excluded = await _pool(user_id, account.get("email", ""), now)
    items = [{"month": m, "cents": c, "ref": r, "source": "platform_orders"} for m, c, r in await _orders(user_id)]
    items += [{"month": m, "cents": c, "ref": r, "source": "card_payments"} for m, c, r in cards]
    items += [{"month": m, "cents": c, "ref": r, "source": "pool_paid"} for m, c, r, _o in pool]
    return items
