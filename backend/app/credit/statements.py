"""Monthly borrower statement for one credit agreement (Project Credit or a Safety Net advance): the schedule, what was
paid in the month, and the balance owed at the start and end of it. JSON for the screen and CSV for download.

  openingOwedCents   principal + fee still owed at the start of the month (0 before the agreement started)
  rows               disbursement, repayments and write-off dated inside the month, each with the balance after it
  closingOwedCents   still owed at the end of the month (after any write-off, nothing is owed on this platform)
  installments       the full schedule with each installment's state at the end of the month (paid, part_paid, due,
                     overdue, upcoming)

Amounts are integer cents. SIMULATED: a statement of a simulation, not a regulated loan statement.
"""
import csv
import io
import re
from datetime import datetime, timezone

from ..capital import store
from . import service


def _bounds(month: str) -> tuple[datetime, datetime]:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month or ""):
        raise service.CreditError("Use a month like 2026-11.", 422)
    year, mon = int(month[:4]), int(month[5:])
    return (datetime(year, mon, 1, tzinfo=timezone.utc),
            datetime(year + (mon == 12), mon % 12 + 1, 1, tzinfo=timezone.utc))


def months(agr: dict) -> list[str]:
    """Every month from the one the agreement started in to now (or the month it closed), newest first."""
    start = store.aware(agr.get("accepted_at") or agr["created_at"])
    end = store.aware(agr.get("closed_at")) or service.now()
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + (m == 12), m % 12 + 1)
    return out[::-1]


def _installment_state(inst: dict, end: datetime, paid: int) -> str:
    total = inst["principal_cents"] + inst["fee_cents"]
    if paid >= total:
        return "paid"
    due = store.aware(inst["due_at"])
    if due < end and due <= service.now():
        return "overdue"
    if due < end:
        return "due"
    return "part_paid" if paid else "upcoming"


async def monthly(user_id: str, agreement_id: str, month: str | None = None) -> dict:
    agr = await store.get("credit_agreements", agreement_id, user_id=user_id)
    if not agr:
        raise service.CreditError("Agreement not found.", 404)
    available = months(agr)
    month = month or available[0]
    start, end = _bounds(month)
    if month not in available:
        raise service.CreditError(f"Statements exist for {available[-1]} to {available[0]}.", 404)
    b = service.book(agr)
    total = agr["principal_cents"] + agr["fee_total_cents"]
    started = store.aware(agr.get("accepted_at") or agr["created_at"])
    payments = sorted(agr.get("repayments") or [], key=lambda r: store.aware(r["at"]))

    def owed_at(moment: datetime) -> int:
        if moment <= started:
            return 0
        defaulted = store.aware(agr.get("defaulted_at"))
        if agr["status"] == "defaulted" and defaulted and defaulted < moment:
            return 0                     # written off: collected outside the platform from then on
        paid = sum(r["amount_cents"] for r in payments if store.aware(r["at"]) < moment)
        return max(0, total - paid)

    opening = owed_at(start)
    rows, balance = [], opening
    if start <= started < end:
        balance = total
        rows.append({"date": started, "type": "disbursement",
                     "description": f"{b.label} of ${agr['principal_cents'] / 100:,.2f} sent to your AutoGig balance; "
                                    f"${total / 100:,.2f} repayable",
                     "amountCents": agr["principal_cents"], "principalCents": agr["principal_cents"],
                     "feeCents": agr["fee_total_cents"], "balanceOwedCents": balance})
    for r in payments:
        at = store.aware(r["at"])
        if start <= at < end:
            balance = max(0, balance - r["amount_cents"])
            rows.append({"date": at, "type": "repayment",
                         "description": "Repayment from your AutoGig balance" if r.get("source") == "wallet"
                         else "Repayment", "amountCents": -r["amount_cents"], "principalCents": -r["principal_cents"],
                         "feeCents": -r["fee_cents"], "balanceOwedCents": balance, "reference": r["id"]})
    defaulted_at = store.aware(agr.get("defaulted_at"))
    if defaulted_at and start <= defaulted_at < end:
        rows.append({"date": defaulted_at, "type": "default",
                     "description": f"Agreement in default; ${agr.get('written_off_cents', 0) / 100:,.2f} of principal "
                                    "written off", "amountCents": 0, "principalCents": 0, "feeCents": 0,
                     "balanceOwedCents": 0})
    closing = owed_at(end) if end <= service.now() else (
        0 if agr["status"] == "defaulted" else service.total_open(agr["schedule"]))

    # Installment state at the end of the month: payments up to then, applied oldest first, fee before principal.
    paid_by_end = sum(r["amount_cents"] for r in payments if store.aware(r["at"]) < end)
    blank = [dict(i, principal_paid_cents=0, fee_paid_cents=0) for i in agr["schedule"]]
    replayed, _, _ = service.apply_payment(blank, paid_by_end)
    installments = []
    for inst in replayed:
        paid = inst["principal_paid_cents"] + inst["fee_paid_cents"]
        installments.append({"n": inst["n"], "dueAt": store.aware(inst["due_at"]),
                             "amountCents": inst["principal_cents"] + inst["fee_cents"],
                             "principalCents": inst["principal_cents"], "feeCents": inst["fee_cents"], "paidCents": paid,
                             "state": _installment_state(inst, end, paid),
                             "dueThisMonth": start <= store.aware(inst["due_at"]) < end})
    nxt = next((i for i in installments if i["state"] != "paid" and store.aware(i["dueAt"]) >= end), None)
    return {
        "month": month, "availableMonths": available, "periodStart": start, "periodEnd": end,
        "agreement": {"id": agr["id"], "reference": agr["id"][:8], "title": agr["title"], "product": b.product,
                      "productLabel": b.label, "status": agr["status"], "principalCents": agr["principal_cents"],
                      "feeTotalCents": agr["fee_total_cents"], "totalRepayableCents": total, "startedAt": started},
        "openingOwedCents": opening, "closingOwedCents": closing,
        "paidThisMonthCents": sum(-r["amountCents"] for r in rows if r["type"] == "repayment"),
        "dueThisMonthCents": sum(i["amountCents"] for i in installments if i["dueThisMonth"]),
        "nextInstallment": nxt, "rows": rows, "installments": installments,
        "settlement": "simulated", "notice": service.SIM,
    }


def _cell(value) -> str:
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def to_csv(statement: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    a = statement["agreement"]
    w.writerow(["Statement", statement["month"], _cell(a["title"]), a["reference"], a["productLabel"]])
    w.writerow(["Opening balance owed", f"{statement['openingOwedCents'] / 100:.2f}"])
    w.writerow([])
    w.writerow(["Date", "Type", "Description", "Amount", "Principal", "Fee", "Balance owed"])
    for r in statement["rows"]:
        w.writerow([r["date"].strftime("%Y-%m-%d"), r["type"], _cell(r["description"]), f"{r['amountCents'] / 100:.2f}",
                    f"{r['principalCents'] / 100:.2f}", f"{r['feeCents'] / 100:.2f}", f"{r['balanceOwedCents'] / 100:.2f}"])
    w.writerow([])
    w.writerow(["Closing balance owed", f"{statement['closingOwedCents'] / 100:.2f}"])
    w.writerow([])
    w.writerow(["Installment", "Due", "Amount", "Paid", "State"])
    for i in statement["installments"]:
        w.writerow([i["n"], i["dueAt"].strftime("%Y-%m-%d"), f"{i['amountCents'] / 100:.2f}", f"{i['paidCents'] / 100:.2f}",
                    i["state"]])
    w.writerow([])
    w.writerow(["Simulated statement: no real money moved."])
    return buf.getvalue()
