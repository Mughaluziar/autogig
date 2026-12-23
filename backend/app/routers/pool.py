"""Freelancer pool — the agency-to-freelancer fulfilment loop (README §1, step 3-5).

An agency (role admin) broadcasts a spec. Freelancers bid hours x rate blind: a
freelancer sees how many bids there are, never anyone else's bid. The agency
awards one bid, which creates a contract with milestones. The freelancer marks
a milestone delivered, the agency approves it, and an earning is recorded. The
agency then records the payout.

What this does NOT do: move money. "Paid" is the agency recording that it paid
the freelancer outside the app. There is no Stripe Connect transfer yet, and the
UI says so.

Bid credits (pool/credits.py): a freelancer's first bid on a spec spends one bid
credit from their plan; Pro is unlimited. Closing a spec without hiring refunds them.

Authorization: every agency action checks the spec/contract belongs to the
caller; every freelancer action checks the bid/contract is theirs. A freelancer
cannot see another freelancer's bid.
"""
import logging
from decimal import Decimal
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import db, ratelimit, repo
from ..auth import current_user, is_unproven, require_roles
from ..config import get_settings
from ..pool import credits, store

log = logging.getLogger("autopilot.pool")
router = APIRouter(tags=["pool"])

freelancer_only = require_roles("freelancer")
agency_only = require_roles("admin")
MAX_MILESTONES = 12
# Spam limits for agencies that haven't proven their email address.
UNPROVEN_OPEN_SPECS = 5
UNPROVEN_SPECS_PER_DAY = 10
UNPROVEN_SPECS_PER_MINUTE = 3


def _usd(cents: int | None) -> float | None:
    return None if cents is None else round(cents / 100, 2)


def _cents(amount: float) -> int:
    cents = Decimal(str(amount)) * 100
    if not cents.is_finite() or cents < 1 or cents != cents.to_integral_value():
        raise HTTPException(422, "Enter an amount of at least $0.01 in whole cents.")
    return int(cents)


# --------------------------------------------------------------------------- #
# Output shapes
# --------------------------------------------------------------------------- #
def spec_out(spec: dict, *, bids_in: int, my_bid: dict | None = None, bids: list[dict] | None = None) -> dict:
    out = {
        "id": spec["id"], "title": spec["title"], "summary": spec.get("summary", ""), "stack": spec.get("stack", []),
        "estHours": spec["est_hours"], "deadline": spec["deadline"], "maxRate": _usd(spec.get("max_rate_cents")),
        "status": spec["status"], "bidsIn": bids_in, "createdAt": spec.get("created_at"),
    }
    if my_bid is not None:
        out["myBid"] = bid_out(my_bid, spec["title"])
    if bids is not None:
        out["bids"] = [bid_out(b, spec["title"], with_freelancer=True) for b in bids]
    return out


def bid_out(bid: dict, spec_title: str = "", *, with_freelancer: bool = False) -> dict:
    out = {
        "id": bid["id"], "specId": bid["spec_id"], "spec": spec_title or bid.get("spec_title", ""),
        "hours": bid["hours"], "rate": _usd(bid["rate_cents"]), "total": _usd(bid["hours"] * bid["rate_cents"]),
        "note": bid.get("note", ""), "status": bid["status"], "submitted": bid.get("created_at"),
        "updatedAt": bid.get("updated_at"), "decidedAt": bid.get("decided_at"),
    }
    if with_freelancer:
        out["freelancerId"] = bid["freelancer_id"]
        out["freelancerName"] = bid.get("freelancer_name", "")
    return out


def contract_out(contract: dict, spec: dict | None = None) -> dict:
    """A contract with its milestones. `spec` (the spec it was awarded from) adds the brief: deadline, summary, stack."""
    milestones = contract.get("milestones", [])
    done = sum(1 for m in milestones if m["status"] == "approved")
    brief = spec or {}
    return {
        "id": contract["id"], "specId": contract["spec_id"], "title": contract["title"],
        "hours": contract["hours"], "rate": _usd(contract["rate_cents"]), "value": _usd(contract["total_cents"]),
        "status": contract["status"], "milestonesDone": done, "milestonesTotal": len(milestones),
        "freelancerId": contract["freelancer_id"], "freelancerName": contract.get("freelancer_name", ""),
        "createdAt": contract.get("created_at"), "completedAt": contract.get("completed_at"),
        "deadline": brief.get("deadline"), "summary": brief.get("summary", ""), "stack": brief.get("stack", []),
        "milestones": [{"id": m["id"], "title": m["title"], "amount": _usd(m["amount_cents"]), "status": m["status"],
                        "deliveryNote": m.get("delivery_note", ""), "rejectionNote": m.get("rejection_note", ""),
                        "deliveredAt": m.get("delivered_at"), "approvedAt": m.get("approved_at"),
                        "sentBackAt": m.get("sent_back_at")}
                       for m in milestones],
    }


async def contracts_out(contracts: list[dict]) -> list[dict]:
    """contract_out for a list, each with its spec's brief (one read per distinct spec)."""
    specs: dict[str, dict | None] = {}
    for c in contracts:
        if c["spec_id"] not in specs:
            specs[c["spec_id"]] = await store.get("specs", c["spec_id"])
    return [contract_out(c, specs[c["spec_id"]]) for c in contracts]


def _stamp() -> str:
    """Now, in the same text form the store returns for created_at (milestones live inside the contract document)."""
    return store.now().strftime("%Y-%m-%dT%H:%M:%SZ")


def earning_out(row: dict) -> dict:
    return {"id": row["id"], "contractId": row["contract_id"], "contract": row["contract_title"],
            "milestone": row["milestone_title"], "amount": _usd(row["amount_cents"]), "status": row["status"],
            "approvedAt": row.get("created_at"), "paidAt": row.get("paid_at"),
            "freelancerId": row["freelancer_id"], "freelancerName": row.get("freelancer_name", "")}


# --------------------------------------------------------------------------- #
# Freelancer
# --------------------------------------------------------------------------- #
@router.get("/pool/specs")
async def open_specs(user: dict = Depends(freelancer_only)):
    """Open specs. Each shows how many bids are in, and the caller's own bid: never anyone else's."""
    specs = await store.find("specs", {"status": "open"})
    mine = {b["spec_id"]: b for b in await store.find("bids", {"freelancer_id": user["id"]})}
    out = []
    for spec in specs:
        out.append(spec_out(spec, bids_in=await store.count("bids", {"spec_id": spec["id"], "status": "submitted"}),
                            my_bid=mine.get(spec["id"]) if mine.get(spec["id"]) and mine[spec["id"]]["status"] != "withdrawn" else None))
    return out


class BidBody(BaseModel):
    hours: int = Field(ge=1, le=5000)
    rate: float = Field(gt=0, le=2000)
    note: str = Field(default="", max_length=1000)


@router.post("/pool/specs/{spec_id}/bid")
async def place_bid(spec_id: str, body: BidBody, user: dict = Depends(freelancer_only)):
    spec = await store.get("specs", spec_id[:64])
    if not spec or spec["status"] != "open":
        raise HTTPException(404, "This spec isn't open for bids.")
    rate_cents = _cents(body.rate)
    if spec.get("max_rate_cents") and rate_cents > spec["max_rate_cents"]:
        cap = spec["max_rate_cents"]
        shown = f"{cap // 100:,}" if cap % 100 == 0 else f"{cap / 100:,.2f}"
        raise HTTPException(422, f"The agency's maximum rate for this spec is ${shown}/h.")
    account = await db.find_user(user["email"]) or {}
    fields = {"spec_id": spec["id"], "spec_title": spec["title"], "freelancer_id": user["id"],
              "freelancer_name": account.get("name") or user["email"].split("@")[0], "hours": body.hours,
              "rate_cents": rate_cents, "note": body.note.strip(), "status": "submitted"}
    existing = next(iter(await store.find("bids", {"spec_id": spec["id"], "freelancer_id": user["id"]})), None)
    if existing:
        # Editing, or bidding again after withdrawing: the spec's credit was already paid for.
        if existing["status"] not in ("submitted", "withdrawn"):
            raise HTTPException(409, "Your bid on this spec was already decided.")
        bid = await store.update("bids", existing["id"], {**{k: fields[k] for k in ("hours", "rate_cents", "note", "status")},
                                                           "updated_at": store.now()},
                                 expect={"status": existing["status"]})
        if not bid:
            raise HTTPException(409, "Your bid changed at the same time. Reload and try again.")
    else:
        if credits.enabled():
            billing = await repo.spend_credit(user["id"], "bid")
            if billing is None:
                raise HTTPException(402, "You're out of bid credits. Top up or upgrade in Billing & Plan to keep bidding.")
            fields["credit"] = "plan" if billing.get("plan") == "pro" else "spent"
        bid = await store.insert("bids", fields)
        if not bid:
            if fields.get("credit") == "spent":
                await repo.refund_credit(user["id"], "bid")
            raise HTTPException(409, "You already have a bid on this spec.")
    # The spec may have been awarded while we wrote: the bid then stays 'submitted' for a closed spec, so recheck.
    fresh = await store.get("specs", spec["id"])
    if not fresh or fresh["status"] != "open":
        await store.update("bids", bid["id"], {"status": "rejected", "decided_at": store.now()})
        if not existing:
            await credits.refund(bid)
        raise HTTPException(409, "This spec was just closed. Your bid wasn't accepted.")
    await repo.notify(spec["owner_id"], "New bid", f"A bid arrived on \"{spec['title']}\".", "info")
    return {**bid_out(bid, spec["title"]), "updated": bool(existing)}


@router.delete("/pool/specs/{spec_id}/bid")
async def withdraw_bid(spec_id: str, user: dict = Depends(freelancer_only)):
    bid = next(iter(await store.find("bids", {"spec_id": spec_id[:64], "freelancer_id": user["id"]})), None)
    if not bid or bid["status"] != "submitted":
        raise HTTPException(404, "You have no open bid on this spec.")
    done = await store.update("bids", bid["id"], {"status": "withdrawn", "updated_at": store.now()}, expect={"status": "submitted"})
    if not done:
        raise HTTPException(409, "Your bid was just decided and can't be withdrawn.")
    return {"ok": True}


@router.get("/pool/my-bids")
async def my_bids(user: dict = Depends(freelancer_only)):
    return [bid_out(b) for b in await store.find("bids", {"freelancer_id": user["id"]}) if b["status"] != "withdrawn"]


@router.get("/pool/my-contracts")
async def my_contracts(user: dict = Depends(freelancer_only)):
    return await contracts_out(await store.find("contracts", {"freelancer_id": user["id"]}))


async def _mutate_contract(contract_id: str, mutate) -> dict:
    """Read-modify-write with an optimistic version check, so two simultaneous
    changes to one contract's milestones cannot overwrite each other."""
    for _ in range(4):
        contract = await store.get("contracts", contract_id[:64])
        if not contract:
            raise HTTPException(404, "Contract not found.")
        fields = mutate(contract)
        saved = await store.update("contracts", contract["id"], {**fields, "version": contract.get("version", 0) + 1},
                                   expect={"version": contract.get("version", 0)})
        if saved:
            return saved
    raise HTTPException(409, "The contract changed at the same time. Try again.")


def _milestone(contract: dict, milestone_id: str) -> dict:
    found = next((m for m in contract.get("milestones", []) if m["id"] == milestone_id), None)
    if not found:
        raise HTTPException(404, "Milestone not found.")
    return found


class DeliverBody(BaseModel):
    note: str = Field(default="", max_length=2000)


@router.post("/pool/contracts/{contract_id}/milestones/{milestone_id}/deliver")
async def deliver_milestone(contract_id: str, milestone_id: str, body: DeliverBody, user: dict = Depends(freelancer_only)):
    mine = await store.get("contracts", contract_id[:64])
    if not mine or mine["freelancer_id"] != user["id"]:
        raise HTTPException(404, "Contract not found.")

    def mutate(contract):
        if contract["status"] != "active":
            raise HTTPException(409, f"This contract is {contract['status']}.")
        m = _milestone(contract, milestone_id)
        if m["status"] != "pending":
            raise HTTPException(409, f"This milestone is already {m['status']}.")
        m.update({"status": "delivered", "delivery_note": body.note.strip(), "rejection_note": "", "delivered_at": _stamp()})
        return {"milestones": contract["milestones"]}
    saved = await _mutate_contract(contract_id, mutate)
    await repo.notify(saved["owner_id"], "Milestone delivered", f"\"{saved['title']}\": a milestone is ready for review.", "info")
    return contract_out(saved, await store.get("specs", saved["spec_id"]))


@router.get("/pool/bid-credits")
async def bid_credits(user: dict = Depends(freelancer_only)):
    """What bidding costs this freelancer right now, and which bids used a credit (newest first)."""
    billing = await repo.get_billing(user["id"])
    used = [{"specId": b["spec_id"], "spec": b.get("spec_title", ""), "credit": b["credit"], "status": b["status"],
             "at": b.get("created_at")}
            for b in await store.find("bids", {"freelancer_id": user["id"]}) if b.get("credit")]
    return {"enabled": credits.enabled(), "plan": billing.get("plan", "free"), "unlimited": billing.get("plan") == "pro",
            "left": max(0, int(billing.get("bidCredits") or 0)), "used": used[:50],
            "rules": "Your first bid on a spec uses one bid credit. Editing it, withdrawing it and bidding again on the "
                     "same spec are free. If the agency closes the spec without hiring anyone, the credit comes back."}


@router.get("/pool/earnings")
async def my_earnings(user: dict = Depends(freelancer_only)):
    rows = await store.find("earnings", {"freelancer_id": user["id"]})
    approved = sum(r["amount_cents"] for r in rows if r["status"] == "approved")
    paid = sum(r["amount_cents"] for r in rows if r["status"] == "paid")
    this_month = datetime.now(timezone.utc).strftime("%Y-%m")
    month = sum(r["amount_cents"] for r in rows if str(r.get("created_at", ""))[:7] == this_month)
    return {"summary": {"totalEarned": _usd(approved + paid), "pendingPayout": _usd(approved), "paid": _usd(paid),
                        "thisMonth": _usd(month)},
            "entries": [earning_out(r) for r in rows],
            "payoutsNote": "Payouts are recorded by your agency. AutoGig does not transfer money yet."}


# --------------------------------------------------------------------------- #
# Agency
# --------------------------------------------------------------------------- #
class SpecBody(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    summary: str = Field(default="", max_length=4000)
    stack: list[str] = Field(default_factory=list, max_length=15)
    estHours: int = Field(ge=1, le=5000)
    deadline: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    maxRate: float | None = Field(default=None, gt=0, le=2000)


async def _limit_unproven_posting(user: dict) -> None:
    if not is_unproven(await db.find_user(user["email"])):
        return
    ok, wait = await ratelimit.allow("auth", f"spec:{user['id']}", UNPROVEN_SPECS_PER_MINUTE)
    if not ok:
        raise HTTPException(429, "You're posting too quickly. Wait a moment and try again.",
                            headers={"Retry-After": str(wait)})
    mine = await store.find("specs", {"owner_id": user["id"]})
    if sum(1 for s in mine if s["status"] == "open") >= UNPROVEN_OPEN_SPECS:
        raise HTTPException(429, f"Until your email is verified you can have {UNPROVEN_OPEN_SPECS} open specs. "
                                 "Close one to post another.")
    # The store returns times as "YYYY-MM-DDTHH:MM:SSZ" text, which sorts in time order.
    since = (store.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if sum(1 for s in mine if s["created_at"] >= since) >= UNPROVEN_SPECS_PER_DAY:
        raise HTTPException(429, f"Until your email is verified you can post {UNPROVEN_SPECS_PER_DAY} specs a day. "
                                 "Try again tomorrow.")


@router.post("/pool/admin/specs")
async def create_spec(body: SpecBody, user: dict = Depends(agency_only)):
    try:
        due = date.fromisoformat(body.deadline)
    except ValueError:
        raise HTTPException(422, "Enter a valid deadline.")
    if due < date.today():
        raise HTTPException(422, "The deadline can't be in the past.")
    await _limit_unproven_posting(user)
    spec = await store.insert("specs", {
        "owner_id": user["id"], "title": body.title.strip(), "summary": body.summary.strip(),
        "stack": [s.strip()[:40] for s in body.stack if s.strip()], "est_hours": body.estHours, "deadline": body.deadline,
        "max_rate_cents": _cents(body.maxRate) if body.maxRate else None, "status": "open"})
    await repo.log_activity(user["id"], "Freelancer pool", f"Broadcast spec \"{spec['title']}\"")
    return spec_out(spec, bids_in=0)


async def _own_spec(spec_id: str, user: dict) -> dict:
    spec = await store.get("specs", spec_id[:64])
    if not spec or spec["owner_id"] != user["id"]:
        raise HTTPException(404, "Spec not found.")
    return spec


@router.get("/pool/admin/specs")
async def agency_specs(user: dict = Depends(agency_only)):
    await recover_pending(owner_id=user["id"])
    out = []
    for spec in await store.find("specs", {"owner_id": user["id"]}):
        bids = [b for b in await store.find("bids", {"spec_id": spec["id"]}) if b["status"] != "withdrawn"]
        out.append(spec_out(spec, bids_in=sum(1 for b in bids if b["status"] == "submitted"), bids=bids))
    return out


class AwardMilestone(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    amount: float = Field(gt=0, le=10_000_000)


class AwardBody(BaseModel):
    bidId: str = Field(max_length=64)
    milestones: list[AwardMilestone] = Field(default_factory=list, max_length=MAX_MILESTONES)


async def _finish_award(spec: dict) -> dict:
    """Complete an atomically claimed award after a request or process failure."""
    bid = await store.get("bids", spec["awarded_bid_id"])
    if not bid or bid["spec_id"] != spec["id"]:
        raise RuntimeError("Claimed pool award has no matching bid")
    contract = next(iter(await store.find("contracts", {"spec_id": spec["id"]}, limit=1)), None)
    if not contract:
        contract = await store.insert("contracts", {
            "spec_id": spec["id"], "bid_id": bid["id"], "owner_id": spec["owner_id"],
            "freelancer_id": bid["freelancer_id"], "freelancer_name": bid.get("freelancer_name", ""),
            "title": spec["title"], "hours": bid["hours"], "rate_cents": bid["rate_cents"],
            "total_cents": spec["award_total_cents"], "status": "active",
            "milestones": spec["award_milestones"], "version": 0,
        })
        if not contract:  # Another request won the unique spec_id insert.
            contract = next(iter(await store.find("contracts", {"spec_id": spec["id"]}, limit=1)), None)
    if not contract:
        raise RuntimeError("Claimed pool award could not create its contract")
    await store.update("bids", bid["id"], {"status": "awarded", "decided_at": store.now()}, expect={"status": "submitted"})
    async for other in store.iter_records("bids", {"spec_id": spec["id"]}):
        if other["id"] != bid["id"] and other["status"] == "submitted":
            await store.update("bids", other["id"], {"status": "rejected", "decided_at": store.now()}, expect={"status": "submitted"})
    await store.update("specs", spec["id"], {"status": "awarded", "contract_id": contract["id"]},
                       expect={"status": "awarding"})
    return contract


async def _ensure_earning(contract: dict, milestone: dict) -> None:
    if milestone["status"] != "approved":
        return
    await store.insert("earnings", {
        "contract_id": contract["id"], "owner_id": contract["owner_id"],
        "freelancer_id": contract["freelancer_id"],
        "freelancer_name": contract.get("freelancer_name", ""),
        "contract_title": contract["title"], "milestone_id": milestone["id"],
        "milestone_title": milestone["title"], "amount_cents": milestone["amount_cents"],
        "status": "approved",
    })


async def recover_pending(*, owner_id: str | None = None) -> dict:
    """Idempotently repair interrupted awards and approved earnings."""
    awards = earnings = 0
    scope = {"owner_id": owner_id} if owner_id else {}
    async for spec in store.iter_records("specs", {**scope, "status": "awarding"}):
        await _finish_award(spec)
        awards += 1
    async for spec in store.iter_records("specs", {**scope, "status": "closed"}):
        async for bid in store.iter_records("bids", {"spec_id": spec["id"], "status": "submitted"}):
            await store.update("bids", bid["id"], {"status": "rejected", "decided_at": store.now()}, expect={"status": "submitted"})
        await credits.refund_open_bids(spec["id"])
    async for contract in store.iter_records("contracts", scope):
        for milestone in contract.get("milestones", []):
            if milestone["status"] == "approved":
                await _ensure_earning(contract, milestone)
                earnings += 1
    return {"awards_checked": awards, "approved_milestones_checked": earnings}


@router.post("/pool/admin/specs/{spec_id}/award")
async def award(spec_id: str, body: AwardBody, user: dict = Depends(agency_only)):
    spec = await _own_spec(spec_id, user)
    if spec["status"] == "awarding":
        if spec.get("awarded_bid_id") != body.bidId:
            raise HTTPException(409, "This spec is being awarded to another bid.")
        return contract_out(await _finish_award(spec), spec)
    if spec["status"] != "open":
        raise HTTPException(409, f"This spec is already {spec['status']}.")
    bid = await store.get("bids", body.bidId)
    if not bid or bid["spec_id"] != spec["id"] or bid["status"] != "submitted":
        raise HTTPException(404, "That bid isn't available to award.")
    # A contract is a payment commitment, so both sides need a proven address. (An unproven agency never gets here.)
    freelancer = await db.find_user_by_id(bid["freelancer_id"])
    if get_settings().email_verification and freelancer and not db.is_email_verified(freelancer):
        raise HTTPException(409, "This freelancer hasn't verified their email address yet, so a contract can't be "
                                 "awarded. Ask them to verify it, then award.")
    total = bid["hours"] * bid["rate_cents"]
    if body.milestones:
        amounts = [_cents(m.amount) for m in body.milestones]
        if sum(amounts) != total:
            raise HTTPException(422, f"Milestones must add up to the bid total (${_usd(total):,.2f}).")
        milestones = [{"id": f"m{i + 1}", "title": m.title.strip(), "amount_cents": a, "status": "pending"}
                      for i, (m, a) in enumerate(zip(body.milestones, amounts))]
    else:
        milestones = [{"id": "m1", "title": "Delivery", "amount_cents": total, "status": "pending"}]
    # Persist the chosen terms in the atomic claim so an interrupted award can resume.
    claimed = await store.update("specs", spec["id"], {
        "status": "awarding", "awarded_bid_id": bid["id"], "award_total_cents": total,
        "award_milestones": milestones,
    },
                                 expect={"status": "open"})
    if not claimed:
        raise HTTPException(409, f"This spec is already {spec['status']}.")
    contract = await _finish_award(claimed)
    await repo.notify(bid["freelancer_id"], "You won a spec", f"Your bid on \"{spec['title']}\" was awarded.", "success")
    await repo.log_activity(user["id"], "Freelancer pool", f"Awarded \"{spec['title']}\"")
    return contract_out(contract, spec)


@router.post("/pool/admin/specs/{spec_id}/close")
async def close_spec(spec_id: str, user: dict = Depends(agency_only)):
    spec = await _own_spec(spec_id, user)
    if not await store.update("specs", spec["id"], {"status": "closed"}, expect={"status": "open"}):
        raise HTTPException(409, f"This spec is already {spec['status']}.")
    for bid in await store.find("bids", {"spec_id": spec["id"]}):
        if bid["status"] == "submitted":
            await store.update("bids", bid["id"], {"status": "rejected", "decided_at": store.now()})
    # Nobody was hired, so nobody's bid had a chance: give the credits back.
    refunded = await credits.refund_open_bids(spec["id"])
    return {"ok": True, "creditsRefunded": refunded}


@router.get("/pool/admin/contracts")
async def agency_contracts(user: dict = Depends(agency_only)):
    return await contracts_out(await store.find("contracts", {"owner_id": user["id"]}))


async def _own_contract(contract_id: str, user: dict) -> dict:
    contract = await store.get("contracts", contract_id[:64])
    if not contract or contract["owner_id"] != user["id"]:
        raise HTTPException(404, "Contract not found.")
    return contract


@router.post("/pool/admin/contracts/{contract_id}/milestones/{milestone_id}/approve")
async def approve_milestone(contract_id: str, milestone_id: str, user: dict = Depends(agency_only)):
    await _own_contract(contract_id, user)
    approved: dict = {}

    def mutate(contract):
        m = _milestone(contract, milestone_id)
        if m["status"] != "delivered":
            raise HTTPException(409, "Only a delivered milestone can be approved.")
        m.update({"status": "approved", "approved_at": _stamp()})
        approved.update(m)
        fields: dict = {"milestones": contract["milestones"]}
        if all(x["status"] == "approved" for x in contract["milestones"]):
            fields.update({"status": "completed", "completed_at": store.now()})
        return fields
    saved = await _mutate_contract(contract_id, mutate)
    await _ensure_earning(saved, approved)
    await repo.notify(saved["freelancer_id"], "Milestone approved", f"\"{saved['title']}\": {approved['title']} was approved.", "success")
    return contract_out(saved, await store.get("specs", saved["spec_id"]))


class RejectBody(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


@router.post("/pool/admin/contracts/{contract_id}/milestones/{milestone_id}/reject")
async def reject_milestone(contract_id: str, milestone_id: str, body: RejectBody, user: dict = Depends(agency_only)):
    await _own_contract(contract_id, user)

    def mutate(contract):
        m = _milestone(contract, milestone_id)
        if m["status"] != "delivered":
            raise HTTPException(409, "Only a delivered milestone can be sent back.")
        m.update({"status": "pending", "rejection_note": body.reason.strip(), "sent_back_at": _stamp()})
        return {"milestones": contract["milestones"]}
    saved = await _mutate_contract(contract_id, mutate)
    await repo.notify(saved["freelancer_id"], "Milestone sent back", f"\"{saved['title']}\": changes were requested.", "warning")
    return contract_out(saved, await store.get("specs", saved["spec_id"]))


@router.get("/pool/admin/earnings")
async def agency_earnings(user: dict = Depends(agency_only)):
    rows = await store.find("earnings", {"owner_id": user["id"]})
    return {"entries": [earning_out(r) for r in rows],
            "owed": _usd(sum(r["amount_cents"] for r in rows if r["status"] == "approved")),
            "note": "Marking an earning paid only records that you paid the freelancer. AutoGig does not move money."}


@router.post("/pool/admin/earnings/{earning_id}/mark-paid")
async def mark_paid(earning_id: str, user: dict = Depends(agency_only)):
    row = await store.get("earnings", earning_id[:64])
    if not row or row["owner_id"] != user["id"]:
        raise HTTPException(404, "Earning not found.")
    saved = await store.update("earnings", row["id"], {"status": "paid", "paid_at": store.now()}, expect={"status": "approved"})
    if not saved:
        raise HTTPException(409, "This earning is already marked paid.")
    await repo.notify(row["freelancer_id"], "Payout recorded", f"Your agency recorded a payout for \"{row['contract_title']}\".", "success")
    return {**earning_out(saved), "recordedOnly": True}
