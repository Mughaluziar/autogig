"""Benefits operations: the staff side of the Protection & Benefits Center.

  dashboard        counts per area, each fund's totals, ledger verification, partners and their call health,
                   commissions (expected, received, variance), assistance budget, sponsored programs, liquidity
  reconcile        the exceptions a person must look at (acceptance test AT-10): active cover without an insurer
                   reference, premiums held but not remitted, commissions overdue or different from expected, paid
                   grants without a payout reference, settled savings transfers missing from the ledger, a broken hash
                   chain, and an advance book that disagrees with its records
  partners         suspend or reactivate a partner; record readiness items (live use still needs
                   PROTECTION_LIVE_APPROVED, which production refuses in this release)
  simulate_event   outside production only: sign an event with the sandbox partner's derived secret and send it
                   through the real webhook receiver, so operators can walk a policy, claim or payout through its states
"""
import json
import secrets
from datetime import timedelta

from .. import records
from ..compliance import approvals, audit, risk
from ..config import get_settings
from ..providers import webhooks
from . import assistance, events, ledger, liquidity, store
from .partners import registry

KINDS = ("income_bridge", "assistance_grant", "liquidity_allocation", "sponsored_program")


class AdminError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


async def _count(coll, query: dict) -> int:
    return len(await coll.find(query, limit=10_000))


async def dashboard() -> dict:
    bal = await ledger.balances()
    calls = await registry.recent_calls(limit=500)
    by_partner: dict[str, dict] = {}
    for c in calls:
        row = by_partner.setdefault(c["partner"], {"calls": 0, "failed": 0})
        row["calls"] += 1
        row["failed"] += c["status"] != "ok"
    partners = []
    for p in await registry.listing():
        ok, reasons = registry.live_allowed(p)
        partners.append({"slug": p["slug"], "name": p["name"], "kind": p.get("kind"), "status": p.get("status", "active"),
                         "capabilities": p.get("capabilities"), "adapter": p.get("adapter") or "simulated",
                         "commissionBps": p.get("commission_bps", 0), "premiumCollection": p.get("premium_collection"),
                         "liveAllowed": ok, "liveBlockers": reasons, "readiness": p.get("readiness") or {},
                         "health": by_partner.get(p["slug"], {"calls": 0, "failed": 0})})
    comms = await store.commissions.find({}, limit=10_000)
    pending_approvals = [a for a in await approvals.listing(status="open", limit=500) if a["kind"] in KINDS]
    return {
        "settlement": "simulated", "liveApproved": bool(get_settings().protection_live_approved),
        "funds": ledger.fund_totals(bal), "fundCatalog": ledger.FUNDS, "ledger": await ledger.verify(),
        "counts": {
            "enrollmentsActive": await _count(store.enrollments, {"status": "active"}),
            "enrollmentsPending": await _count(store.enrollments, {"status": {"$in": ["submitted", "pending_provider"]}}),
            "claimsOpen": await _count(store.claims, {"status": {"$in": ["submitted", "sent", "under_review"]}}),
            "assistanceOpen": await _count(store.assistance_applications, {"open": True}),
            "legalRequests": await _count(store.legal_requests, {}),
            "incidentsOpen": await _count(store.cyber_incidents, {"status": "open"}),
            "savingsAccounts": await _count(store.savings_accounts, {"live": True}),
            "monitoring": await _count(store.monitoring, {"live": True}),
        },
        "commissions": {"expectedCents": sum(c["expected_cents"] for c in comms),
                        "receivedCents": sum(c.get("received_cents", 0) for c in comms),
                        "variance": sum(c["status"] == "variance" for c in comms),
                        "outstanding": sum(c["status"] == "expected" for c in comms),
                        "byPartner": _by_partner(comms)},
        "assistance": await assistance.budget(),
        "sponsoredPrograms": await store.sponsored_programs.find({}, limit=100),
        "liquidity": await liquidity.status(),
        "partners": partners, "approvals": pending_approvals,
    }


def _by_partner(comms: list[dict]) -> list[dict]:
    out: dict[str, dict] = {}
    for c in comms:
        row = out.setdefault(c["partner"], {"partner": c["partner"], "expectedCents": 0, "receivedCents": 0})
        row["expectedCents"] += c["expected_cents"]
        row["receivedCents"] += c.get("received_cents", 0)
    return sorted(out.values(), key=lambda r: r["partner"])


async def reconcile() -> dict:
    now = records.now()
    issues = []

    def add(kind: str, subject: str, detail: str, severity: str = "medium"):
        issues.append({"kind": kind, "subject": subject, "detail": detail, "severity": severity})

    for e in await store.enrollments.find({"status": "active"}, limit=10_000):
        if not e.get("provider_ref") or not e.get("effective_date"):
            add("coverage_without_reference", e["id"], "Active cover without an insurer policy reference.", "high")
    for p in await store.premiums.find({"remitted": False, "collected_by": "autogig_agency_bill"}, limit=10_000):
        if records.aware(p["created_at"]) < now - timedelta(days=30):
            add("premium_not_remitted", p["id"], f"Premium for {p['period']} held more than 30 days.")
    for c in await store.commissions.find({}, limit=10_000):
        if c["status"] == "expected" and records.aware(c["created_at"]) < now - timedelta(days=60):
            add("commission_overdue", c["reference"], f"{c['partner']} commission expected more than 60 days ago.")
        if c["status"] == "variance":
            add("commission_variance", c["reference"],
                f"Received {c['received_cents']} cents, expected {c['expected_cents']} cents.")
    for a in await store.assistance_applications.find({"status": "paid"}, limit=10_000):
        if not a.get("payout_reference"):
            add("grant_without_payout", a["id"], "Grant marked paid without a payout reference.", "high")
    for t in await store.savings_transfers.find({"status": "settled"}, limit=10_000):
        if not await ledger.find_by_idem(f"savings:{t['id']}"):
            add("savings_not_in_ledger", t["id"], "Settled savings transfer missing from the ledger.", "high")
    check = await ledger.verify()
    if not check["ok"]:
        add("ledger_chain", "protection_journal", "; ".join(check["problems"][:3]), "critical")
        await risk.raise_flag("protection.ledger_integrity", user_id=None, subject_type="protection_ledger",
                              subject_id="protection_journal", detail={"problems": check["problems"][:5]},
                              dedupe="protection.ledger_integrity")
    liq = await liquidity.status()
    if not liq["ok"]:
        add("advance_book", "bridge", f"Integrity: {liq['integrity']}", "high")
    return {"ok": not issues, "issues": issues, "checkedAt": now}


async def set_partner_status(actor: dict, slug: str, status: str) -> dict:
    if status not in ("active", "suspended"):
        raise AdminError("A partner is active or suspended.", 422)
    partner = await registry.get(slug)
    out = await store.partners.update(partner["id"], {"status": status}, expect_version=partner["version"])
    if out is None:
        raise AdminError("The partner changed meanwhile.", 409)
    await audit.record(actor, f"protection.partner_{status}", "protection_partner", slug)
    return out


async def set_readiness(actor: dict, slug: str, item: str, done: bool, reference: str = "") -> dict:
    if item not in registry.READINESS:
        raise AdminError("Unknown readiness item.", 422)
    partner = await registry.get(slug)
    readiness = dict(partner.get("readiness") or {})
    readiness[item] = {"done": True, "reference": reference[:120], "by": actor.get("id"), "at": records.now()} if done else None
    out = await store.partners.update(partner["id"], {"readiness": readiness}, expect_version=partner["version"])
    if out is None:
        raise AdminError("The partner changed meanwhile.", 409)
    await audit.record(actor, "protection.partner_readiness", "protection_partner", slug, detail={"item": item, "done": done})
    return out


async def simulate_event(actor: dict, partner: str, event_type: str, data: dict) -> dict:
    if get_settings().environment == "production":
        raise AdminError("Simulated partner events are off in production.", 403)
    secret = events.sandbox_secret(partner)
    if not secret:
        raise AdminError("Only sandbox partners can send simulated events.", 422)
    if not event_type.startswith(events.PREFIXES):
        raise AdminError("Unknown event type.", 422)
    body = json.dumps({"id": f"sim-{secrets.token_hex(8)}", "type": event_type, "data": data or {}}).encode()
    try:
        result = await webhooks.receive(partner, webhooks.sign(secret, body), body)
    except webhooks.WebhookError as exc:
        raise AdminError(str(exc), exc.status)
    await audit.record(actor, "protection.simulated_event", "protection_partner", partner, detail={"type": event_type})
    return result


__all__ = ["dashboard", "reconcile", "set_partner_status", "set_readiness", "simulate_event"]
