"""Benefits operations: the staff side of the Protection & Benefits Center.

  dashboard        counts per area, each fund's totals, ledger verification, partners and their call health,
                   commissions (expected, received, variance), assistance budget, sponsored programs, liquidity
  reconcile        the exceptions a person must look at (acceptance test AT-10): active cover without an insurer
                   reference, premiums held but not remitted, commissions overdue or different from expected, paid
                   grants without a payout reference, settled savings transfers missing from the ledger, a broken hash
                   chain, and an advance book that disagrees with its records
                   and every unresolved line of an imported partner statement (statements.py, R10.9)
  partners         suspend or reactivate a partner; record readiness items (live use still needs
                   PROTECTION_LIVE_APPROVED, which production refuses in this release)
  search           enrollments and claims across members, by status, partner or member email (staff views; a claim's
                   detail decrypts its description and is audited)
  override         `manual_admin` status change with a mandatory reason, for what an insurer confirmed outside its API
                   (a phone call, a letter). It can never make cover active without the insurer's policy reference and
                   effective date
  commissions      manual entry of a commission an insurer paid outside its API (a cheque, a statement settlement)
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
from .. import db
from . import assistance, events, fieldcrypt, insurance, ledger, liquidity, statements, store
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
    for t in await store.savings_transfers.find({"status": "processing"}, limit=10_000):
        if records.aware(t["created_at"]) < now - timedelta(days=5):
            add("savings_transfer_processing", t["id"], "The bank hasn't settled or returned this transfer in 5 days.")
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
    for issue in await statements.open_issues():
        issues.append({"kind": issue["kind"], "subject": issue["subject"], "detail": issue["detail"],
                       "severity": issue["severity"], "source": "partner_statement", "statement": issue["statement"],
                       "partner": issue["partner"], "period": issue["period"], "line": issue.get("line")})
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


# ------------------------------------------------------------------------------------------------- search and detail
async def _member_filter(email: str | None) -> dict | None:
    if not email:
        return {}
    user = await db.find_user(email.strip().lower())
    return {"user_id": user["id"]} if user else None


async def search_enrollments(*, status: str | None = None, partner: str | None = None, email: str | None = None,
                             kind: str | None = None, limit: int = 100) -> list[dict]:
    query = await _member_filter(email)
    if query is None:
        return []
    if status:
        query["status"] = status
    if partner:
        query["partner"] = partner
    if kind:
        query["kind"] = kind
    rows = await store.enrollments.find(query, limit=min(max(limit, 1), 500))
    return [{**e, "coverage_state": insurance.coverage_state(e)} for e in rows]


async def search_claims(*, status: str | None = None, partner: str | None = None, email: str | None = None,
                        limit: int = 100) -> list[dict]:
    query = await _member_filter(email)
    if query is None:
        return []
    if status:
        query["status"] = status
    if partner:
        query["partner"] = partner
    rows = await store.claims.find(query, limit=min(max(limit, 1), 500))
    return [{k: v for k, v in r.items() if k != "description"} for r in rows]    # the text is in the audited detail


async def claim_detail(actor: dict, claim_id: str) -> dict:
    claim = await store.claims.get(claim_id)
    if claim is None:
        raise AdminError("Claim not found.", 404)
    await audit.record(actor, "insurance.claim_viewed", "insurance_claim", claim_id, user_id=claim["user_id"])
    enr = await store.enrollments.get(claim["enrollment_id"])
    return {"claim": fieldcrypt.open_fields(claim, "description"), "documents": await insurance.claim_documents(claim_id),
            "enrollment": {**enr, "coverage_state": insurance.coverage_state(enr)} if enr else None}


# --------------------------------------------------------------------------------------------------------- override
MIN_REASON = 15


async def override_enrollment(actor: dict, enrollment_id: str, *, status: str, reason: str, provider_ref: str = "",
                              effective_date: str = "", expires_on: str = "") -> dict:
    """Record a status the insurer confirmed outside its API. Mandatory reason, audited, and never `active` without the
    insurer's policy reference and effective date (on the record already or given here)."""
    from .store import ENROLLMENT_STATUSES
    reason = " ".join((reason or "").split())[:500]
    if len(reason) < MIN_REASON:
        raise AdminError(f"Give the reason and the insurer's evidence (at least {MIN_REASON} characters).", 422)
    if status not in ENROLLMENT_STATUSES:
        raise AdminError("Unknown status.", 422)
    enr = await store.enrollments.get(enrollment_id)
    if enr is None:
        raise AdminError("Enrollment not found.", 404)
    if enr["status"] == status:
        raise AdminError(f"The enrollment is already {status}.", 409)
    extra: dict = {"override_reason": reason, "override_by": actor.get("id")}
    if status in ("active", "cancel_requested"):
        ref = (provider_ref or enr.get("provider_ref") or "").strip()[:80]
        effective = insurance._day(effective_date or enr.get("effective_date"))
        expires = insurance._day(expires_on or enr.get("expires_on"))
        if not ref or effective is None:
            raise AdminError("Cover can't be marked active without the insurer's policy reference and effective date.", 422)
        if expires is not None and expires <= effective:
            raise AdminError("The expiry date must be after the effective date.", 422)
        clash = await store.enrollments.find_one({"partner": enr["partner"], "provider_ref": ref})
        if clash and clash["id"] != enr["id"]:
            raise AdminError("Another enrollment already holds this policy reference.", 409)
        extra.update(provider_ref=ref, effective_date=effective.isoformat(),
                     expires_on=expires.isoformat() if expires else None,
                     renewal_date=enr.get("renewal_date") or (expires.isoformat() if expires else None), open=True)
    try:
        out = await insurance._transition(enr, status, source="manual_admin", extra=extra)
    except records.Conflict as exc:
        raise AdminError(str(exc), 409)
    await audit.record(actor, "insurance.enrollment_overridden", "insurance_enrollment", enr["id"], user_id=enr["user_id"],
                       detail={"from": enr["status"], "to": status, "reason": reason})
    await insurance._tell(enr["user_id"], "Your plan's status was updated",
                          f"{enr['product_name']}: {insurance.coverage_state(out)['label']}. Recorded by benefits operations "
                          "from the insurer's confirmation.")
    return {**out, "coverage_state": insurance.coverage_state(out)}


# ----------------------------------------------------------------------------------------------- manual commissions
async def record_commission(actor: dict, *, partner: str, reference: str, amount_cents: int, note: str) -> dict:
    """A commission the insurer paid outside its API. Booked exactly like a signed commission event (operations fund)."""
    p = await registry.get(partner)
    reference = reference.strip()[:120]
    note = " ".join((note or "").split())[:300]
    if not reference:
        raise AdminError("Give the commission reference (enrollment id:period, or the insurer's).", 422)
    if not 1 <= amount_cents <= 10_000_000_00:
        raise AdminError("Enter the amount received in cents.", 422)
    if len(note) < 10:
        raise AdminError("Say where the payment came from (at least 10 characters).", 422)
    row = await store.commissions.find_one({"partner": p["slug"], "reference": reference})
    if row is None:
        try:
            await store.commissions.insert({"partner": p["slug"], "reference": reference, "enrollment_id": None,
                                            "user_id": None, "period": records.now().strftime("%Y-%m"),
                                            "premium_cents": 0, "rate_bps": 0, "expected_cents": amount_cents,
                                            "received_cents": 0, "status": "expected", "source": "manual",
                                            "simulated": True})
        except records.Conflict:
            pass
    out = await insurance.receive_commission(p["slug"], reference, amount_cents)
    if out is None:
        raise AdminError("The commission couldn't be recorded.", 409)
    out = await store.commissions.update(out["id"], {"entered_by": actor.get("id"), "entry_note": note},
                                         expect_version=out["version"]) or out
    await audit.record(actor, "insurance.commission_entered", "insurance_commission", out["id"],
                       detail={"partner": p["slug"], "reference": reference, "amount_cents": amount_cents, "note": note})
    return out


__all__ = ["dashboard", "reconcile", "set_partner_status", "set_readiness", "simulate_event", "search_enrollments",
           "search_claims", "claim_detail", "override_enrollment", "record_commission"]
