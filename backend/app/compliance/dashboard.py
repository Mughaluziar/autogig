"""Read models for the compliance dashboard. Nothing here writes, except `ledger_integrity`, which raises a critical
risk flag when a check fails.

Scans are bounded (SCAN_LIMIT records per collection): fine for the demo and early production volumes; a reporting
store or MongoDB aggregations replace them before volumes grow past that.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone

from .. import db, records
from ..capital import ledger, store as capital_store
from . import approvals, audit, finance_config, risk

SCAN_LIMIT = 10_000


def _tally(rows: list[dict], key: str) -> dict[str, int]:
    return dict(Counter(str(r.get(key)) for r in rows))


async def overview() -> dict:
    from ..capital.disputes import disputes
    from ..providers import outbox, registry
    from ..verification.service import TYPES, checks

    now = records.now()
    all_checks = await checks.find({}, limit=SCAN_LIMIT)
    verification = {t: _tally([c for c in all_checks if c["type"] == t], "status") for t in TYPES}
    verified_users = {c["user_id"] for c in all_checks if c["type"] == "identity" and c["status"] == "passed"}
    legacy = await capital_store.find("capital_profiles", {"kyc.status": "verified"}, limit=SCAN_LIMIT)
    verified_users |= {p["user_id"] for p in legacy}
    legacy_pending = await capital_store.find("capital_profiles", {"kyc.status": "pending"}, limit=SCAN_LIMIT)

    live_flags = await risk.flags.find({"live": True}, limit=SCAN_LIMIT)
    pending = await approvals.approvals.find({"status": {"$in": list(approvals.OPEN)}}, limit=SCAN_LIMIT)
    oldest = min((records.aware(a["created_at"]) for a in pending), default=None)
    live_disputes = await disputes.find({"live": True}, limit=SCAN_LIMIT)
    claims = await capital_store.find("capital_claims", {}, limit=SCAN_LIMIT)
    advances = await capital_store.find("capital_advances", {}, limit=SCAN_LIMIT)
    covers = await capital_store.find("capital_coverages", {"status": "active"}, limit=SCAN_LIMIT)
    bal = await ledger.balances()
    since = (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    config = await finance_config.current()
    return {
        "asOf": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "settlement": ledger.SETTLEMENT,
        "verification": {"byType": verification, "verifiedUsers": len(verified_users),
                         "inReview": sum(1 for c in all_checks if c["status"] == "in_review"),
                         "legacyPending": len(legacy_pending)},
        "flags": {"open": len(live_flags), "bySeverity": _tally(live_flags, "severity"),
                  "byRule": dict(Counter(f["rule"] for f in live_flags).most_common(8))},
        "approvals": {"open": len(pending), "byKind": _tally(pending, "kind"),
                      "awaitingSecond": sum(1 for a in pending if a["status"] == "pending"
                                            and len([d for d in a.get("decisions") or [] if d["decision"] == "approve"]) >= 1),
                      "oldestHours": int((now - oldest).total_seconds() // 3600) if oldest else None,
                      "dualControl": approvals.dual_control()},
        "disputes": {"open": len(live_disputes), "byKind": _tally(live_disputes, "kind"),
                     "overdue": sum(1 for d in live_disputes if records.aware(d["due_at"]) < now)},
        "claims": {"byStatus": _tally(claims, "status")},
        "advances": {"byStatus": _tally(advances, "status"), "outstandingCents": ledger.usd(bal, "pool:advances")},
        "protection": {"fundCents": ledger.usd(bal, "protection:cash"), "activeCovers": len(covers),
                       "byTier": _tally(covers, "tier"),
                       "exposureCents": sum(int(c.get("covered_cents") or 0) for c in covers)},
        "audit": {"last24h": await audit.count_since(since)},
        "providers": {**registry.readiness(), "operations": await outbox.summary()},
        "config": {"version": config["number"], "activatedAt": config.get("activated_at")},
    }


async def ledger_integrity(*, raise_flag: bool = True) -> dict:
    """The treasury's journal checks (zero-sum, replay, contiguity, balanced entries, no negative balances) plus
    the early-payment sub-ledger: what the advance records say is outstanding must equal pool:advances."""
    from ..capital import treasury
    from ..providers import outbox

    report = await treasury.overview()
    checks = list(report["checks"])
    advances = await capital_store.find("capital_advances", {}, limit=SCAN_LIMIT)
    disbursed = [a for a in advances if a.get("disbursed_seq")]
    expected = sum(a["principal_cents"] - a.get("principal_repaid_cents", 0) - a.get("principal_covered_cents", 0)
                   - a.get("written_off_cents", 0) for a in disbursed)
    in_flight = sum(1 for a in advances for r in a.get("repayments") or [] if not r.get("posted"))
    actual = ledger.usd(await ledger.balances(), "pool:advances")
    ok = expected == actual or in_flight > 0
    checks.append({"key": "advance_subledger", "label": "Early-payment records agree with the ledger", "ok": ok,
                   "detail": (f"Outstanding principal on {len(disbursed)} early payments is ${actual / 100:,.2f}, as "
                              "the ledger says." if expected == actual else
                              f"{in_flight} repayment(s) are mid-flight; the scheduled reconcile finishes them." if ok else
                              f"Records say ${expected / 100:,.2f} outstanding; the ledger says ${actual / 100:,.2f}.")})
    missing = []
    for a in disbursed:
        if not await outbox.operations.find_one({"idem_key": f"advance:{a['id']}:payout"}):
            missing.append(a["id"])
    checks.append({"key": "payouts_recorded", "label": "Every disbursed early payment has a payout operation",
                   "ok": not missing,
                   "detail": "Each disbursement is queued for (or settled by) the payment provider." if not missing else
                   f"{len(missing)} disbursement(s) have no provider operation (made before the outbox existed, or "
                   "interrupted); reconcile before switching a live provider on."})
    from ..capital import crypto_pools
    checks += await crypto_pools.integrity()
    result = {"ok": all(c["ok"] for c in checks if c["key"] != "payouts_recorded"), "checks": checks,
              "seq": report["seq"], "asOf": report["asOf"]}
    if raise_flag and not result["ok"]:
        failing = [c["key"] for c in checks if not c["ok"]]
        await risk.raise_flag("ledger.integrity", user_id=None, subject_type="ledger", subject_id="capital",
                              detail={"failing": failing}, dedupe="ledger.integrity:capital")
    return result


async def user_case(user_id: str) -> dict:
    """Everything compliance holds on one person, for the drill-down."""
    from ..capital.disputes import disputes
    from ..providers import outbox
    from ..verification import service as verification

    account = await db.find_user_by_id(user_id)
    state = await verification.state(user_id)
    return {
        "account": {"userId": user_id, "email": (account or {}).get("email"), "role": (account or {}).get("role"),
                    "createdAt": (account or {}).get("created_at"), "exists": account is not None},
        "verification": state,
        "flags": await risk.flags.find({"user_id": user_id}, limit=200),
        "approvals": await approvals.listing(user_id=user_id, limit=100),
        "advances": await capital_store.find("capital_advances", {"user_id": user_id}, limit=100),
        "coverages": await capital_store.find("capital_coverages", {"user_id": user_id}, limit=100),
        "claims": await capital_store.find("capital_claims", {"user_id": user_id}, limit=100),
        "disputes": await disputes.find({"user_id": user_id}, limit=100),
        "operations": await outbox.operations.find({"user_id": user_id}, limit=100),
        "audit": await audit.query(user_id=user_id, limit=100),
    }


def iso(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return value
