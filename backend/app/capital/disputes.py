"""Protection disputes. SIMULATED SETTLEMENT.

Three kinds:
  claim_decision  the freelancer appeals a claim that was denied, or found ineligible, within 30 days of the decision
  payout_amount   the freelancer disputes a paid claim's shortfall (the fund couldn't pay it all)
  project         a client dispute on a covered order: opened by the system when the platform reports the order as
                  disputed (or by the freelancer), and closed when the platform settles it. A loss the platform then
                  reports opens a claim the normal way.

Workflow: open -> under_review / awaiting_platform -> resolved (upheld | overturned | closed), or withdrawn.
Messages between the freelancer and reviewers live on the dispute. Overturning a decision doesn't pay by itself: the
resolver proposes a payout, which goes to the approval queue (kind dispute_payout) and needs a different approver;
two approvers over the claim threshold, or when the payout overrides the platform's evidence (an ineligible claim).
Whoever made the original decision can't decide its appeal. Every step is audited. Reviewers have 10 days (SLA).
"""
from datetime import timedelta

from .. import records, repo
from ..compliance import approvals, audit, finance_config
from ..compliance.permissions import SYSTEM
from ..orders import store as order_store
from ..records import Unique
from . import ledger, store
from .ledger import line
from .policy import PENDING_LOSS_STATUSES, TRUSTED_STATUS_SOURCES

KINDS = ("claim_decision", "payout_amount", "project")
LIVE = ("open", "under_review", "awaiting_platform", "awaiting_approval")
STAFF_STATUSES = ("under_review", "awaiting_platform")
APPEAL_WINDOW_DAYS = 30
SLA_DAYS = 10
MAX_MESSAGES = 100

disputes = records.collection(
    "protection_disputes",
    uniques=[Unique(("subject_key",), "one_live_dispute_per_subject", "There's already an open dispute about this.",
                    partial={"live": True})],
    indexes=[[("user_id", 1), ("created_at", -1)], [("status", 1), ("due_at", 1)], [("live", 1), ("kind", 1)]],
)


class DisputeError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _msg(author: dict, role: str, text: str) -> dict:
    return {"author": author.get("email") or ("Autopilot" if role == "system" else "You"), "author_id": author.get("id"),
            "role": role, "text": text[:2000], "at": records.now()}


async def _save(dispute: dict, fields: dict) -> dict:
    updated = await disputes.update(dispute["id"], fields, expect_version=dispute["version"])
    if updated is None:
        raise DisputeError("This dispute changed meanwhile. Refresh and try again.", 409)
    return updated


async def open_dispute(user_id: str, *, kind: str, reason: str, claim_id: str | None = None,
                       coverage_id: str | None = None, by_system: bool = False) -> dict:
    reason = (reason or "").strip()
    if kind not in KINDS:
        raise DisputeError("Choose what you're disputing: a claim decision, a payout amount, or a client dispute.")
    if not by_system and len(reason) < 20:
        raise DisputeError("Tell us what happened in at least a couple of sentences.")
    claim = cover = None
    if kind in ("claim_decision", "payout_amount"):
        claim = await store.get("capital_claims", claim_id or "", user_id=user_id)
        if claim is None:
            raise DisputeError("Claim not found.", 404)
        cover = await store.get("capital_coverages", claim["coverage_id"])
        decided = store.aware(claim.get("reviewed_at") or claim.get("paid_at") or claim.get("updated_at")
                              or claim["created_at"])
        if records.now() - decided > timedelta(days=APPEAL_WINDOW_DAYS):
            raise DisputeError(f"Disputes must be opened within {APPEAL_WINDOW_DAYS} days of the decision.", 409)
        if kind == "claim_decision" and claim["status"] not in ("denied", "ineligible"):
            raise DisputeError("Only a denied or ineligible claim can be appealed.", 409)
        if kind == "payout_amount" and not (claim["status"] == "paid" and claim.get("shortfall_cents", 0) > 0):
            raise DisputeError("Only a claim that was paid short can have its payout disputed.", 409)
        subject_key = f"claim:{claim['id']}"
    else:
        cover = await store.get("capital_coverages", coverage_id or "", user_id=user_id)
        if cover is None:
            raise DisputeError("Cover not found.", 404)
        if cover["status"] != "active":
            raise DisputeError(f"This cover is {cover['status']}.", 409)
        subject_key = f"coverage:{cover['id']}"
    author = SYSTEM if by_system else {"id": user_id, "email": ""}
    try:
        dispute = await disputes.insert({
            "user_id": user_id, "kind": kind, "status": "awaiting_platform" if by_system else "open", "live": True,
            "subject_key": subject_key, "claim_id": claim["id"] if claim else None, "coverage_id": cover["id"],
            "order_id": cover["order_id"], "platform": cover["platform"], "order_title": cover.get("order_title"),
            "tier": cover.get("tier"), "reason": reason[:2000] or "The platform reports a client dispute on this order.",
            "messages": [_msg(author, "system" if by_system else "member",
                              reason or "The platform reports a client dispute on this order.")],
            "due_at": records.now() + timedelta(days=SLA_DAYS), "opened_by": "system" if by_system else "member",
            "resolution": None,
        })
    except records.Conflict as exc:
        raise DisputeError(str(exc), 409)
    await audit.record(SYSTEM if by_system else {"id": user_id, "kind": "user"}, "dispute.opened", "dispute",
                       dispute["id"], user_id=user_id, detail={"kind": kind, "subject": subject_key})
    if not by_system:
        from .service import _notify_operators
        await _notify_operators("Protection dispute opened", f"{kind.replace('_', ' ')} on {cover['platform']} order.")
    return dispute


async def get_for(user_id: str | None, dispute_id: str) -> dict:
    dispute = await disputes.get(dispute_id, user_id=user_id)
    if dispute is None:
        raise DisputeError("Dispute not found.", 404)
    return dispute


async def add_message(actor: dict, dispute_id: str, text: str, *, staff: bool) -> dict:
    text = (text or "").strip()
    if not text:
        raise DisputeError("Write a message.")
    dispute = await get_for(None if staff else actor["id"], dispute_id)
    if staff and dispute["user_id"] == actor["id"]:
        raise DisputeError("You can't work your own dispute.", 403)
    if dispute["status"] not in LIVE:
        raise DisputeError("This dispute is closed.", 409)
    if len(dispute.get("messages") or []) >= MAX_MESSAGES:
        raise DisputeError("This dispute has too many messages; contact support.", 409)
    fields = {"messages": (dispute.get("messages") or []) + [_msg(actor, "staff" if staff else "member", text)]}
    if staff and dispute["status"] == "open":
        fields["status"] = "under_review"
    dispute = await _save(dispute, fields)
    await audit.record(actor, "dispute.message", "dispute", dispute_id, user_id=dispute["user_id"],
                       detail={"from": "staff" if staff else "member", "length": len(text)})
    if staff:
        await repo.notify(dispute["user_id"], "New message on your dispute", text[:200], "info")
    return dispute


async def set_status(actor: dict, dispute_id: str, status: str) -> dict:
    if status not in STAFF_STATUSES:
        raise DisputeError("Set under_review or awaiting_platform.")
    dispute = await get_for(None, dispute_id)
    if dispute["user_id"] == actor["id"]:
        raise DisputeError("You can't work your own dispute.", 403)
    if dispute["status"] not in ("open", "under_review", "awaiting_platform"):
        raise DisputeError(f"This dispute is {dispute['status'].replace('_', ' ')}.", 409)
    dispute = await _save(dispute, {"status": status, "assigned_to": actor.get("email")})
    await audit.record(actor, "dispute.status", "dispute", dispute_id, user_id=dispute["user_id"], detail={"status": status})
    return dispute


async def withdraw(user_id: str, dispute_id: str) -> dict:
    dispute = await get_for(user_id, dispute_id)
    if dispute["status"] not in ("open", "under_review", "awaiting_platform"):
        raise DisputeError(f"This dispute is {dispute['status'].replace('_', ' ')} and can't be withdrawn.", 409)
    dispute = await _save(dispute, {"status": "withdrawn", "live": False, "closed_at": records.now()})
    await audit.record({"id": user_id, "kind": "user"}, "dispute.withdrawn", "dispute", dispute_id, user_id=user_id,
                       detail={})
    return dispute


async def _max_payout(dispute: dict, claim: dict) -> int:
    from .service import _claim_amount
    if dispute["kind"] == "payout_amount":
        return int(claim.get("shortfall_cents") or 0)
    cover = await store.get("capital_coverages", claim["coverage_id"])
    return await _claim_amount(cover)


async def resolve(actor: dict, dispute_id: str, *, outcome: str, note: str, payout_cents: int | None = None) -> dict:
    """Staff with compliance.approve (checked by the route)."""
    note = (note or "").strip()
    if len(note) < 10:
        raise DisputeError("Explain the decision; the member reads it.")
    dispute = await get_for(None, dispute_id)
    if dispute["user_id"] == actor["id"]:
        raise DisputeError("You can't decide your own dispute.", 403)
    if dispute["status"] not in ("open", "under_review", "awaiting_platform"):
        raise DisputeError(f"This dispute is {dispute['status'].replace('_', ' ')}.", 409)
    allowed = ("closed",) if dispute["kind"] == "project" else ("upheld", "overturned")
    if outcome not in allowed:
        raise DisputeError(f"Choose {' or '.join(allowed)}.")
    claim = await store.get("capital_claims", dispute["claim_id"]) if dispute.get("claim_id") else None
    if claim and actor.get("email") and actor["email"] in (claim.get("reviewed_by") or "").split(", "):
        raise DisputeError("You decided the original claim; a different person must decide the appeal.", 403)
    resolution = {"outcome": outcome, "note": note[:1000], "by": actor.get("email"), "at": records.now()}
    if outcome != "overturned":
        dispute = await _save(dispute, {"status": "resolved", "live": False, "resolution": resolution,
                                         "closed_at": records.now(),
                                         "messages": dispute["messages"] + [_msg(actor, "staff", note)]})
        await audit.record(actor, f"dispute.{outcome}", "dispute", dispute_id, user_id=dispute["user_id"],
                           detail={"note": note})
        await repo.notify(dispute["user_id"], "Dispute decided", note[:200], "info")
        return dispute
    maximum = await _max_payout(dispute, claim)
    amount = maximum if payout_cents is None else payout_cents
    if not 1 <= amount <= maximum:
        raise DisputeError(f"Choose a payout between $0.01 and ${maximum / 100:,.2f}.")
    limits = (await finance_config.current())["config"]["approvals"]
    overrides_evidence = claim["status"] == "ineligible"
    required = 2 if amount > limits["claim_dual_over_cents"] or overrides_evidence else 1
    dispute = await _save(dispute, {"status": "awaiting_approval", "resolution": {**resolution, "amount_cents": amount},
                                    "messages": dispute["messages"] + [_msg(actor, "staff", note)]})
    try:
        approval = await approvals.request(
            "dispute_payout", subject_type="dispute", subject_id=dispute_id, subject_user_id=dispute["user_id"],
            summary=f"Overturn on appeal: pay ${amount / 100:,.2f} on {dispute['platform']} order "
                    f"{dispute.get('order_title') or ''}".strip(),
            amount_cents=amount, required=required, requested_by=actor,
            risk={"overrides_platform_evidence": overrides_evidence},
            context={"kind": dispute["kind"], "claim_status": claim["status"], "note": note[:300]},
            ttl_hours=limits["ttl_hours"])
    except approvals.ApprovalError as exc:
        await _save(dispute, {"status": "under_review", "resolution": None})
        raise DisputeError(str(exc), exc.status)
    dispute = await _save(dispute, {"approval_id": approval["id"]})
    await audit.record(actor, "dispute.overturn_proposed", "dispute", dispute_id, user_id=dispute["user_id"],
                       detail={"amount_cents": amount, "required": approval["required"], "note": note})
    return dispute


async def _pay_topup(claim: dict, amount: int, idem: str) -> int:
    """Pay more on a claim that was paid short, from what the fund holds now. Returns what was paid."""
    from ..providers import outbox
    if await outbox.has_returned_premium():
        raise approvals.ExecutionRefused("Protection payouts are paused while a returned premium awaits accounting review.")
    from .service import _bank_destination
    fund = ledger.usd(await ledger.balances(), "protection:cash")
    pay = max(0, min(amount, fund))
    if pay == 0:
        return 0
    cover = await store.get("capital_coverages", claim["coverage_id"])
    lines = [line("protection:payouts", pay), line("protection:cash", -pay)]
    if cover["kind"] == "advance":
        lines += [line("pool:cash", pay), line("pool:losses", -pay)]
    entry = await ledger.post("protection_payout", lines, memo=f"Protection top-up on claim {claim['id']} (dispute)",
                              refs={"user_id": claim["user_id"], "claim_id": claim["id"]}, idem=idem,
                              check=ledger.require_non_negative("protection:cash"))
    if cover["kind"] != "advance":
        await outbox.enqueue("payout", amount_cents=pay, subject_type="claim", subject_id=claim["id"],
                             user_id=claim["user_id"], destination=await _bank_destination(claim["user_id"]),
                             idem_key=idem, ledger_seq=entry["seq"], memo="Protection payout after dispute")
    return pay


async def _approve_payout(approval: dict, actor: dict) -> None:
    from .service import _pay_claim, _update
    from ..providers import outbox
    if await outbox.has_returned_premium():
        raise approvals.ExecutionRefused("Protection payouts are paused while a returned premium awaits accounting review.")
    dispute = await disputes.get(approval["subject"]["id"])
    if dispute is None:
        raise approvals.ExecutionRefused("The dispute no longer exists.")
    if dispute["status"] == "resolved":
        return
    if dispute["status"] != "awaiting_approval":
        raise approvals.ExecutionRefused(f"The dispute is {dispute['status']}.")
    amount = dispute["resolution"]["amount_cents"]
    claim = await store.get("capital_claims", dispute["claim_id"])
    if dispute["kind"] == "claim_decision":
        if claim["status"] in ("denied", "ineligible"):
            fund = ledger.usd(await ledger.balances(), "protection:cash")
            payout = max(0, min(amount, fund))
            claim = await _update("capital_claims", claim, {
                "status": "paying", "payout_cents": payout, "shortfall_cents": amount - payout, "amount_cents": amount,
                "review_note": f"Overturned on appeal: {dispute['resolution']['note'][:200]}",
                "overturned_by_dispute": dispute["id"]})
        if claim["status"] == "paying":
            claim = await _pay_claim(claim)
        paid = claim.get("paid_cents", 0)
    else:
        paid = await _pay_topup(claim, amount, f"dispute:{dispute['id']}:payout")
        claim = await _update("capital_claims", claim, {"paid_cents": claim.get("paid_cents", 0) + paid,
                                                        "shortfall_cents": max(0, claim.get("shortfall_cents", 0) - paid)})
    resolution = {**dispute["resolution"], "paid_cents": paid,
                  "approved_by": [d["by"]["email"] for d in approval.get("decisions") or [] if d["decision"] == "approve"]}
    await disputes.update(dispute["id"], {"status": "resolved", "live": False, "resolution": resolution,
                                          "closed_at": records.now()}, expect_version=dispute["version"])
    await audit.record(actor, "dispute.overturned", "dispute", dispute["id"], user_id=dispute["user_id"],
                       detail={"paid_cents": paid, "proposed_cents": amount})
    await repo.notify(dispute["user_id"], "Dispute decided in your favour",
                      f"${paid / 100:,.2f} paid (simulated)." + (" The fund couldn't pay all of it right now."
                                                                  if paid < amount else ""), "success")


async def _back_to_review(approval: dict, why: str) -> None:
    dispute = await disputes.get(approval["subject"]["id"])
    if dispute is None or dispute["status"] != "awaiting_approval":
        return
    await disputes.update(dispute["id"], {"status": "under_review", "resolution": None, "messages": dispute["messages"] + [
        _msg(SYSTEM, "system", why)]}, expect_version=dispute["version"])


async def _reject_payout(approval: dict, actor: dict) -> None:
    note = next((d["note"] for d in reversed(approval.get("decisions") or []) if d["decision"] == "reject"), "")
    await _back_to_review(approval, f"The proposed payout wasn't approved: {note}")


async def _expire_payout(approval: dict) -> None:
    await _back_to_review(approval, "The proposed payout wasn't approved in time; the dispute is back under review.")


approvals.register("dispute_payout", approvals.Handler(permission="compliance.approve", on_approved=_approve_payout,
                                                       on_rejected=_reject_payout, on_expired=_expire_payout))


async def run_jobs() -> dict:
    """Open a project dispute when the platform reports a covered order as disputed; close it when the platform
    settles the dispute (a reported loss then opens a claim through the normal claim job)."""
    opened = closed = 0
    for cover in await store.find("capital_coverages", {"status": "active"}, limit=5000):
        order = await order_store.get_order(cover["user_id"], cover["order_id"])
        if not order:
            continue
        disputed = order.get("status") in PENDING_LOSS_STATUSES and order.get("status_source") in TRUSTED_STATUS_SOURCES
        live = await disputes.find_one({"subject_key": f"coverage:{cover['id']}", "live": True})
        if disputed and live is None:
            try:
                await open_dispute(cover["user_id"], kind="project", coverage_id=cover["id"], reason="", by_system=True)
                opened += 1
            except DisputeError:
                pass
        elif live and not disputed and live["status"] == "awaiting_platform":
            note = f"{cover['platform']} reports the order as {order.get('status')}; the client dispute is over."
            await disputes.update(live["id"], {"status": "resolved", "live": False, "closed_at": records.now(),
                                               "resolution": {"outcome": "closed", "note": note, "by": "system",
                                                              "at": records.now()},
                                               "messages": live["messages"] + [_msg(SYSTEM, "system", note)]},
                                  expect_version=live["version"])
            await audit.record(SYSTEM, "dispute.closed", "dispute", live["id"], user_id=live["user_id"],
                               detail={"platform_status": order.get("status")})
            closed += 1
    return {"disputesOpened": opened, "disputesClosed": closed}


async def listing(*, user_id: str | None = None, status: str | None = None, limit: int = 200) -> list[dict]:
    query: dict = {}
    if user_id:
        query["user_id"] = user_id
    if status == "open":
        query["live"] = True
    elif status:
        query["status"] = status
    return await disputes.find(query, limit=limit)
