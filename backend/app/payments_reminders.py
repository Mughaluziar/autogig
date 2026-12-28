"""Client payment reminders for pay links (R7.4).

A pay link's milestones carry a due date (the milestone's own `due`, or the invoice's `due` when the milestone has
none). For each milestone still due, the link's owner is reminded once DUE_SOON_DAYS before the date and once when it
is overdue (up to OVERDUE_WINDOW_DAYS late, so turning this on doesn't flood anyone with reminders for old invoices).
Each reminder is recorded in `pay_link_reminders` (unique per link, milestone and kind), so the job can run any number
of times and on several workers.

Reminders go to the owner: in the app, and by email to the account's own (verified) address when an email provider is
configured (app/email.py; otherwise nothing is sent). AutoGig doesn't email the client on its own: a pay link doesn't store the
client's address (the owner types it each time they send the invoice), and the client never agreed to reminders from
AutoGig. The owner's reminder links back to the invoice so they can resend it from there.

Run by `run_payment_reminders()` on a schedule (hourly is plenty: every reminder is once-only).
"""
import logging
from datetime import date, timedelta

from . import db, records, repo
from . import email as mail
from .payments import store as pay_store
from .records import Unique

log = logging.getLogger("autopilot.payments.reminders")

DUE_SOON_DAYS = 3
OVERDUE_WINDOW_DAYS = 30
KINDS = ("due_soon", "overdue")

reminders = records.collection(
    "pay_link_reminders",
    uniques=[Unique(("link_id", "milestone_id", "kind"), "one_pay_link_reminder", "This reminder was already sent.")],
    indexes=[[("user_id", 1), ("created_at", -1)]])


def _day(text) -> date | None:
    try:
        return date.fromisoformat(str(text)[:10]) if text else None
    except ValueError:
        return None


def _money(cents: int) -> str:
    return f"${cents / 100:,.2f}"


async def _open_links() -> list[dict]:
    """Every active link with a milestone still due. Read-only use of the pay-link store."""
    if not db.enabled():
        rows = [d for d in pay_store._mem if d.get("active", True) and any(m.get("status") == "due" for m in d["milestones"])]
        return [pay_store._clean(d) for d in rows]
    cursor = pay_store._coll().find({"active": {"$ne": False}, "milestones.status": "due"})
    return [pay_store._clean(d) async for d in cursor]


def due_reminders(link: dict, today: date) -> list[dict]:
    """The reminders a link is owed today (before de-duplication)."""
    out = []
    for m in link.get("milestones") or []:
        if m.get("status") != "due":
            continue
        due = _day(m.get("due")) or _day(link.get("due"))
        if due is None:
            continue
        if due - timedelta(days=DUE_SOON_DAYS) <= today <= due:
            out.append({"milestone": m, "kind": "due_soon", "due": due})
        elif due < today <= due + timedelta(days=OVERDUE_WINDOW_DAYS):
            out.append({"milestone": m, "kind": "overdue", "due": due})
    return out


def _text(link: dict, m: dict, kind: str, due: date, today: date) -> tuple[str, str]:
    number = link.get("number") or "an invoice"
    client = f" from {link['client']}" if link.get("client") else ""
    what = f"{number} · {m.get('title') or 'Payment'} ({_money(int(m.get('amount_cents') or 0))})"
    if kind == "due_soon":
        days = (due - today).days
        return ("Payment due today" if days == 0 else f"Payment due in {days} day{'s' if days != 1 else ''}",
                f"{what}{client} is due on {due:%b} {due.day}. Resend the invoice from Invoices if the client needs a "
                "reminder.")
    late = (today - due).days
    return ("Payment overdue", f"{what}{client} was due on {due:%b} {due.day} and is {late} day{'s' if late != 1 else ''} "
            "late. Resend the invoice or contact the client from Invoices.")


async def _email_owner(user_id: str, title: str, body: str) -> None:
    """The same reminder, to the account owner's own address only. Never to the client."""
    if not mail.enabled():
        return
    try:
        account = await db.find_user_by_id(user_id)
        if account and db.is_email_verified(account):
            await mail.send_email(account["email"], *mail.pay_link_reminder_email(account.get("name", ""), title, body))
    except Exception as exc:  # the in-app reminder is already there
        log.warning("pay-link reminder email failed (%s)", type(exc).__name__)


_indexed = False


async def run_payment_reminders(today: date | None = None) -> dict:
    global _indexed
    if not _indexed:                 # this module isn't imported at startup, so its unique index is made here
        await reminders.ensure_indexes()
        _indexed = True
    today = today or records.now().date()
    counts = {"links": 0, "dueSoon": 0, "overdue": 0}
    for link in await _open_links():
        counts["links"] += 1
        for r in due_reminders(link, today):
            m = r["milestone"]
            try:
                await reminders.insert({"user_id": link["user_id"], "link_id": link["id"],
                                        "invoice_id": link.get("invoice_id"), "milestone_id": m["id"], "kind": r["kind"],
                                        "due": r["due"].isoformat(), "amount_cents": int(m.get("amount_cents") or 0)})
            except records.Conflict:
                continue
            title, body = _text(link, m, r["kind"], r["due"], today)
            try:
                await repo.notify(link["user_id"], title, body, "warning" if r["kind"] == "overdue" else "info")
            except Exception as exc:  # pragma: no cover - the reminder is recorded; a lost notice isn't retried
                log.warning("pay-link reminder notice failed (%s)", type(exc).__name__)
            await _email_owner(link["user_id"], title, body)
            counts["dueSoon" if r["kind"] == "due_soon" else "overdue"] += 1
    return counts


async def for_user(user_id: str) -> list[dict]:
    return await reminders.find({"user_id": user_id}, limit=200)


__all__ = ["run_payment_reminders", "due_reminders", "for_user", "reminders"]
