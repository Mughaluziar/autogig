"""Partner statement reconciliation (R10.9, acceptance test AT-10).

Insurers, brokers and the payout partner send periodic statements: the policies they hold for AutoGig members, the
premiums they received, the commissions they paid and the payouts they made. Benefits operations import one as CSV or
JSON lines; every line is matched against AutoGig's own records, and every record AutoGig holds for that partner and
period is matched back against the statement. What doesn't agree becomes a reconcile issue (admin.reconcile) until a
corrected statement replaces it.

Line fields (CSV header or JSON keys)
  type            policy | premium | commission | payout
  reference       policy: the insurer's policy reference; premium: the policy reference; commission: the commission
                  reference (enrollment id:period, as AutoGig sent it); payout: the payout reference
  amount_cents    integer cents (or `amount` in dollars, e.g. 12.50); required for premium, commission and payout
  period          YYYY-MM, premium lines (defaults to the statement's period)
  status          policy lines: active | cancelled | lapsed (default active)

Import is idempotent: the same file for the same partner returns the first import. A different file for a period that
already has one is refused unless `replace` is set, which supersedes the earlier import (kept for the audit trail).
Statements never change a member's record: an insurer's statement is evidence for a person to look at, not an event
(coverage still changes only through the insurer's signed event or status poll).
"""
import csv
import hashlib
import io
import json
from datetime import datetime
from decimal import Decimal, InvalidOperation

from .. import records
from ..compliance import audit
from . import store
from .partners import registry

TYPES = ("policy", "premium", "commission", "payout")
POLICY_STATUSES = ("active", "cancelled", "lapsed")
MAX_LINES = 5_000
MAX_BYTES = 2 * 1024 * 1024


class StatementError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _period_ok(period: str) -> bool:
    try:
        datetime.strptime(period, "%Y-%m")
        return True
    except (TypeError, ValueError):
        return False


def _cents(row: dict) -> int | None:
    raw = row.get("amount_cents")
    if raw not in (None, ""):
        try:
            return int(str(raw).strip())
        except ValueError:
            return None
    raw = row.get("amount")
    if raw in (None, ""):
        return None
    try:
        return int((Decimal(str(raw).strip().replace(",", "")) * 100).to_integral_value())
    except InvalidOperation:
        return None


def parse(content: str, fmt: str) -> list[dict]:
    if fmt == "csv":
        reader = csv.DictReader(io.StringIO(content))
        if not reader.fieldnames or "type" not in [f.strip().lower() for f in reader.fieldnames]:
            raise StatementError("The CSV needs a header row with at least type, reference and amount_cents.")
        rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in reader]
    elif fmt == "jsonl":
        rows = []
        for n, text in enumerate(content.splitlines(), 1):
            if not text.strip():
                continue
            try:
                row = json.loads(text)
            except ValueError:
                raise StatementError(f"Line {n} isn't valid JSON.")
            if not isinstance(row, dict):
                raise StatementError(f"Line {n} isn't a JSON object.")
            rows.append({str(k).lower(): v for k, v in row.items()})
    else:
        raise StatementError("The format is csv or jsonl.")
    if not rows:
        raise StatementError("The statement has no lines.")
    if len(rows) > MAX_LINES:
        raise StatementError(f"A statement has at most {MAX_LINES} lines; split it by period.")
    return rows


def _normalise(row: dict, n: int, period: str) -> dict:
    kind = str(row.get("type") or "").strip().lower()
    ref = str(row.get("reference") or "").strip()[:120]
    line = {"n": n, "type": kind, "reference": ref, "amount_cents": _cents(row),
            "period": str(row.get("period") or period).strip()[:7], "status": str(row.get("status") or "").strip().lower()[:20]}
    if kind not in TYPES:
        line["problem"] = "Unknown line type."
    elif not ref:
        line["problem"] = "No reference."
    elif kind != "policy" and line["amount_cents"] is None:
        line["problem"] = "No readable amount."
    elif kind == "premium" and not _period_ok(line["period"]):
        line["problem"] = "Period is YYYY-MM."
    elif kind == "policy" and (line["status"] or "active") not in POLICY_STATUSES:
        line["problem"] = "Policy status is active, cancelled or lapsed."
    if kind == "policy":
        line["status"] = line["status"] or "active"
    return line


def _issue(line: dict | None, kind: str, detail: str, severity: str = "medium", subject: str = "") -> dict:
    return {"kind": kind, "subject": subject or (line or {}).get("reference", ""), "detail": detail, "severity": severity,
            "line": (line or {}).get("n")}


async def _match(partner: str, period: str, lines: list[dict]) -> tuple[list[dict], list[dict]]:
    issues: list[dict] = []
    seen = {t: set() for t in TYPES}
    enrollments = await store.enrollments.find({"partner": partner, "provider_ref": {"$type": "string"}}, limit=10_000)
    by_policy = {e["provider_ref"]: e for e in enrollments}
    for line in lines:
        if line.get("problem"):
            line["result"] = "unreadable"
            issues.append(_issue(line, "statement_line_unreadable", f"Line {line['n']}: {line['problem']}", "low"))
            continue
        ref, kind = line["reference"], line["type"]
        seen[kind].add(ref if kind != "premium" else (ref, line["period"]))
        if kind == "policy":
            enr = by_policy.get(ref)
            if enr is None:
                line["result"] = "unmatched"
                issues.append(_issue(line, "statement_policy_unknown",
                                     f"{partner} lists policy {ref}, which AutoGig has no record of.", "high"))
                continue
            ours_active = enr["status"] in ("active", "cancel_requested")
            if (line["status"] == "active") != ours_active:
                line["result"] = "mismatch"
                issues.append(_issue(line, "statement_policy_status",
                                     f"{partner} says {line['status']}; AutoGig's record is {enr['status']}.", "high"))
            else:
                line["result"] = "matched"
            line["record_id"] = enr["id"]
        elif kind == "premium":
            enr = by_policy.get(ref)
            row = await store.premiums.find_one({"enrollment_id": enr["id"], "period": line["period"]}) if enr else None
            if row is None:
                line["result"] = "unmatched"
                issues.append(_issue(line, "statement_premium_unknown",
                                     f"{partner} reports a {line['period']} premium on {ref} that AutoGig has no record of."))
                continue
            line["record_id"] = row["id"]
            if row["amount_cents"] != line["amount_cents"]:
                line["result"] = "mismatch"
                issues.append(_issue(line, "statement_premium_amount",
                                     f"{partner} reports {line['amount_cents']} cents; AutoGig recorded {row['amount_cents']}."))
            else:
                line["result"] = "matched"
        elif kind == "commission":
            row = await store.commissions.find_one({"partner": partner, "reference": ref})
            if row is None:
                line["result"] = "unmatched"
                issues.append(_issue(line, "statement_commission_unknown",
                                     f"{partner} reports a commission AutoGig never expected ({ref})."))
                continue
            line["record_id"] = row["id"]
            ours = row["received_cents"] if row["status"] in ("received", "reconciled", "variance") else row["expected_cents"]
            if ours != line["amount_cents"]:
                line["result"] = "mismatch"
                issues.append(_issue(line, "statement_commission_amount",
                                     f"{partner} reports {line['amount_cents']} cents; AutoGig has {ours}."))
            else:
                line["result"] = "matched"
        else:
            row = await store.assistance_applications.find_one({"payout_partner": partner, "payout_reference": ref})
            if row is None:
                line["result"] = "unmatched"
                issues.append(_issue(line, "statement_payout_unknown",
                                     f"{partner} reports payout {ref}, which AutoGig never sent.", "high"))
                continue
            line["record_id"] = row["id"]
            if row["amount_cents"] != line["amount_cents"] or row["status"] not in ("paying", "paid"):
                line["result"] = "mismatch"
                issues.append(_issue(line, "statement_payout_mismatch",
                                     f"{partner} reports {line['amount_cents']} cents; AutoGig's grant is "
                                     f"{row['amount_cents']} cents and {row['status']}.", "high"))
            else:
                line["result"] = "matched"
    # The other way round: what AutoGig holds for this partner and period that the statement leaves out. Only for the
    # line types the statement covers (a commission-only statement says nothing about policies).
    covered = {line["type"] for line in lines if not line.get("problem")}
    if "policy" in covered:
        for enr in enrollments:
            if enr["status"] in ("active", "cancel_requested") and enr["provider_ref"] not in seen["policy"]:
                issues.append(_issue(None, "statement_policy_missing", f"AutoGig shows policy {enr['provider_ref']} "
                                     f"active, but {partner}'s statement doesn't list it.", "high", enr["provider_ref"]))
    if "premium" in covered:
        refs = {e["id"]: e["provider_ref"] for e in enrollments}
        for row in await store.premiums.find({"partner": partner, "period": period}, limit=10_000):
            if (refs.get(row["enrollment_id"]), row["period"]) not in seen["premium"]:
                issues.append(_issue(None, "statement_premium_missing", f"AutoGig recorded a {period} premium of "
                                     f"{row['amount_cents']} cents that {partner}'s statement doesn't list.", subject=row["id"]))
    if "commission" in covered:
        for row in await store.commissions.find({"partner": partner, "period": period}, limit=10_000):
            if row["reference"] not in seen["commission"]:
                issues.append(_issue(None, "statement_commission_missing", f"Commission {row['reference']} "
                                     f"({row['expected_cents']} cents expected) isn't on {partner}'s statement.",
                                     subject=row["reference"]))
    if "payout" in covered:
        for row in await store.assistance_applications.find({"payout_partner": partner,
                                                             "status": {"$in": ["paying", "paid"]}}, limit=10_000):
            month = records.aware(row.get("paid_at") or row.get("updated_at"))
            if month and month.strftime("%Y-%m") == period and row.get("payout_reference") not in seen["payout"]:
                issues.append(_issue(None, "statement_payout_missing", f"Grant payout {row.get('payout_reference')} "
                                     f"isn't on {partner}'s statement.", "high", row["id"]))
    return lines, issues


def _summary(lines: list[dict], issues: list[dict]) -> dict:
    count = {r: sum(1 for x in lines if x.get("result") == r) for r in ("matched", "mismatch", "unmatched", "unreadable")}
    totals = {t: sum(x["amount_cents"] or 0 for x in lines if x["type"] == t and not x.get("problem")) for t in TYPES
              if t != "policy"}
    return {"lines": len(lines), **count, "issues": len(issues), "totalsCents": totals}


async def import_statement(actor: dict, *, partner: str, period: str, fmt: str, content: str, replace: bool = False) -> dict:
    if not _period_ok(period):
        raise StatementError("The statement period is a month, for example 2026-12.")
    if not content or len(content.encode()) > MAX_BYTES:
        raise StatementError(f"Send a statement of up to {MAX_BYTES // (1024 * 1024)} MB.")
    p = await registry.get(partner)
    digest = hashlib.sha256(f"{p['slug']}|{period}|{fmt}|{content.strip()}".encode()).hexdigest()
    same = await store.partner_statements.find_one({"partner": p["slug"], "digest": digest})
    if same:
        return {**same, "duplicate": True}
    live = await store.partner_statements.find_one({"partner": p["slug"], "period": period, "superseded": False})
    if live and not replace:
        raise StatementError("A different statement for this partner and period is already imported. Send it again "
                             "with replace to supersede the earlier one.", 409)
    lines = [_normalise(r, n, period) for n, r in enumerate(parse(content, fmt), 1)]
    lines, issues = await _match(p["slug"], period, lines)
    if live:
        moved = await store.partner_statements.update(live["id"], {"superseded": True, "superseded_at": records.now()},
                                                      expect_version=live["version"])
        if moved is None:
            raise StatementError("The earlier statement changed meanwhile. Try again.", 409)
    try:
        row = await store.partner_statements.insert({
            "partner": p["slug"], "period": period, "format": fmt, "digest": digest, "superseded": False,
            "supersedes": (live or {}).get("id"), "lines": lines, "issues": issues, "summary": _summary(lines, issues),
            "imported_by": actor.get("id"), "simulated": (p.get("adapter") or "simulated") == "simulated"})
    except records.Conflict:
        again = await store.partner_statements.find_one({"partner": p["slug"], "digest": digest})
        if again:
            return {**again, "duplicate": True}
        raise StatementError("Another statement for this period was imported at the same time.", 409)
    await audit.record(actor, "protection.statement_imported", "protection_partner_statement", row["id"],
                       detail={"partner": p["slug"], "period": period, "lines": len(lines), "issues": len(issues),
                               "replaced": (live or {}).get("id")})
    return row


async def listing(partner: str | None = None, limit: int = 100) -> list[dict]:
    rows = await store.partner_statements.find({"partner": partner} if partner else {}, limit=limit)
    return [{k: v for k, v in r.items() if k not in ("lines", "issues")} for r in rows]


async def detail(statement_id: str) -> dict | None:
    return await store.partner_statements.get(statement_id)


async def open_issues() -> list[dict]:
    """Issues of every statement that hasn't been superseded, for admin.reconcile."""
    out = []
    for row in await store.partner_statements.find({"superseded": False}, limit=1000):
        for issue in row.get("issues") or []:
            out.append({**issue, "statement": row["id"], "partner": row["partner"], "period": row["period"]})
    return out


__all__ = ["import_statement", "listing", "detail", "open_issues", "parse", "StatementError"]
