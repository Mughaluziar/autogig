"""Billing — plan, credits and purchases, owned by the server.

Real checkout goes through Stripe when STRIPE_SECRET_KEY is set: plans are
subscriptions with a free trial (one per account), credit packs are one-off
payments, and the signed webhook (routers/payments.py forwards it here) is
what actually changes the plan or adds credits. The browser never does.

GET  /api/user-monetization      -> {plan, bidCredits, profileCredits, purchases}
GET  /api/billing-history        -> purchases, newest first
GET  /api/billing/checkout-config -> what the checkout page can offer right now (plans and packs
                                 described for the caller's account type)
GET  /api/billing/receipts/{id}  -> a receipt for one of the caller's purchases
POST /api/billing/checkout       {plan: "plus"|"pro"} or {pack: "bids"|"profiles", method?}
                                 -> {url} of Stripe's hosted checkout; 503 when Stripe isn't set up
POST /api/billing/portal         -> {url} of Stripe's billing portal (card, invoices, cancel)
POST /api/billing/subscription/cancel {cancel: bool} -> cancel or resume at period end
POST /api/billing/subscription/change {plan: "plus"|"pro"} -> move the active plan, prorated (Stripe Price by
                                 lookup key, created once)
GET  /api/billing/checkout/{session_id}/status -> {status: open|processing|complete|expired, ...}; applies a paid
                                 session the webhook hasn't delivered yet
POST /api/billing/spend          {kind: "profile"} -> spend one profile credit;
                                 402 when none are left (Pro is unlimited)

Without Stripe, outside production, /billing/credits and /billing/upgrade
simulate a purchase (status "Simulated", no money moves) so the app can be
tried end to end. They're refused once Stripe is configured (use checkout)
and in production (no free upgrades by API call).

Refunds and failed renewals (signed webhook too):
  charge.refunded for a credit pack   records a "Refunded" purchase (negative amount) and notifies the user.
                                      Partial refund: the credits stay (a goodwill refund). Full refund: the pack's
                                      credits are taken back, but only what's left, never below zero, so credits
                                      already spent stay spent. Plan (subscription) refunds don't change the plan;
                                      cancel the subscription in Stripe to end it.
  invoice.payment_failed              the subscription goes past_due and the user is told to update their card
                                      in Manage billing (Stripe's billing portal). invoice.paid makes it active again.

Bid credits are spent by the server itself when a real bid goes out (see
routers/freelancer.py and routers/automation.py, and for freelancer accounts their
bids in the freelancer pool, pool/credits.py), never by the browser.

Account types: the plans are the same for everyone, but a freelancer account uses
them for bids in the freelancer pool, so the catalog describes them that way, and
profile slots (agency marketplace profiles) aren't sold to freelancers.

Prices: app/pricing.py is the one place they're set, in integer cents. Plans and packs
carry `price` (dollars, what clients already read) and `priceCents`; every amount sent
to Stripe or checked against a Stripe amount is the cents.
"""
import logging
import re
import time
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, model_validator
from pymongo import ReturnDocument

from .. import db, pricing, repo
from ..auth import current_user
from ..config import get_settings
from ..payments import stripe_api, subscriptions
from ..seed import SUBSCRIPTION_PLANS
from .activity import send_sale_alert

log = logging.getLogger("autopilot.billing")

router = APIRouter(tags=["billing"])

CREDIT_PACKS = {
    "bids": {"label": "10 Job Bids", "field": "bidCredits", "credits": 10,
             "price": pricing.pack_price("bids"), "priceCents": pricing.pack_price_cents("bids")},
    "profiles": {"label": "1 Platform Profile", "field": "profileCredits", "credits": 1,
                 "price": pricing.pack_price("profiles"), "priceCents": pricing.pack_price_cents("profiles")},
}
# The simulated upgrade's purchase label; its price is the Pro plan's (PAID_PLANS["pro"]).
PRO_UPGRADE_LABEL = "Pro plan — unlimited bids & profiles"
TRIAL_DAYS = 3
# What a paid plan adds on top of the free plan. Pro is unlimited (spend_credit
# skips it); Plus tops up bids every billing period.
PLAN_GRANTS = {
    "plus": {"start": {"bidCredits": 50, "profileCredits": 3}, "renewal": {"bidCredits": 50}},
    "pro": {"start": {}, "renewal": {}},
}
PAID_PLANS = {p["id"]: p for p in SUBSCRIPTION_PLANS if p["id"] in PLAN_GRANTS}
ENDED = ("canceled", "unpaid", "incomplete_expired")
# What each plan does for a freelancer account (the plans and prices are the same; see pool/credits.py).
FREELANCER_FEATURES = {
    "free": ["10 spec bids included", "Message agencies about your specs and contracts", "Earnings and payout records"],
    "plus": ["50 spec bids every month", "Unused bids carry over", "Everything in Basic"],
    "pro": ["Unlimited spec bids", "No bid packs needed", "Everything in Plus"],
}
FREELANCER_AUDIENCE = {"free": "Start bidding in the pool", "plus": "Freelancers bidding every week",
                       "pro": "Full-time freelancers"}
AGENCY_ONLY_PACKS = ("profiles",)


def _is_freelancer(user: dict) -> bool:
    return user.get("role") == "freelancer"


def _plans_for(user: dict) -> list[dict]:
    if not _is_freelancer(user):
        return [{**p, "interval": pricing.PLAN_INTERVAL} for p in SUBSCRIPTION_PLANS]
    return [{**p, "interval": pricing.PLAN_INTERVAL, "features": FREELANCER_FEATURES[p["id"]], "audience": FREELANCER_AUDIENCE[p["id"]]}
            for p in SUBSCRIPTION_PLANS]


def _plan_page(user: dict) -> str:
    """Where the account manages its plan (the Stripe billing portal returns here)."""
    return "/freelancer/billing" if _is_freelancer(user) else "/dashboard/money/plan"


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _purchase(item: str, amount: float, status: str = "Simulated", **extra) -> dict:
    return {"id": f"po-{uuid4().hex[:12]}", "item": item, "amount": amount, "status": status, "date": _now_iso(), **extra}


def _iso(ts) -> str | None:
    if isinstance(ts, (int, float)) and ts > 0:
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def _sub_view(sub: dict) -> dict | None:
    if not sub.get("subscription_id"):
        return None
    return {
        "plan": sub.get("plan"), "status": sub.get("status"), "trialEnd": sub.get("trial_end"),
        "currentPeriodEnd": sub.get("current_period_end"), "cancelAtPeriodEnd": bool(sub.get("cancel_at_period_end")),
        "canManage": bool(sub.get("customer_id")),
    }


def _simulation_allowed() -> bool:
    settings = get_settings()
    return not stripe_api.configured(settings) and settings.environment != "production"


def _refuse_simulation() -> None:
    settings = get_settings()
    if stripe_api.configured(settings):
        raise HTTPException(409, "Purchases go through checkout now. Nothing was charged.")
    if settings.environment == "production":
        raise HTTPException(403, "Online checkout isn't live yet, so nothing was charged.")


@router.get("/user-monetization")
async def get_monetization(user: dict = Depends(current_user)):
    return await repo.get_billing(user["id"])


@router.get("/billing-history")
async def billing_history(user: dict = Depends(current_user)):
    return (await repo.get_billing(user["id"]))["purchases"]


_RECEIPT_NOTES = {
    "Paid": "Paid through Stripe. Stripe's own receipt (with the card or wallet used) is under Manage billing.",
    "Trial": "A free trial started. Nothing was charged.",
    "Ended": "The plan ended. Nothing was charged.",
    "Simulated": "Simulated purchase on a development server: no payment was taken and no money moved.",
    "Refunded": "Refunded through Stripe to the original card or wallet. Banks usually show it within 5 to 10 days.",
}


@router.get("/billing/receipts/{purchase_id}")
async def receipt(purchase_id: str, user: dict = Depends(current_user)):
    """A receipt for one of the caller's own purchases, built from the server's record (never from the browser)."""
    billing = await repo.get_billing(user["id"])
    found = next((p for p in billing.get("purchases") or [] if p.get("id") == purchase_id[:64]), None)
    if not found:
        raise HTTPException(404, "Purchase not found.")
    account = await db.find_user(user["email"]) or {}
    status = str(found.get("status") or "")
    return {
        "number": "AP-" + str(found["id"]).removeprefix("po-").upper(),
        "purchaseId": found["id"], "date": found.get("date"), "item": found.get("item") or found.get("description") or "",
        "amount": round(float(found.get("amount") or 0), 2), "currency": "USD", "status": status,
        "recurring": bool(found.get("recurring")), "charged": status == "Paid" and float(found.get("amount") or 0) > 0,
        # The purchase record doesn't keep the card/crypto split, so say only what is known.
        "paymentMethod": found.get("method") or ("Stripe" if status in ("Paid", "Refunded") else None),
        "billedTo": {"name": account.get("name", ""), "email": user["email"], "company": account.get("company", "")},
        "issuer": "AutoGig",
        "note": _RECEIPT_NOTES.get(status, ""),
    }


@router.get("/billing/checkout-config")
async def checkout_config(user: dict = Depends(current_user)):
    settings = get_settings()
    sub = await subscriptions.get(user["id"])
    billing = await repo.get_billing(user["id"])
    return {
        "live": stripe_api.configured(settings),
        "cryptoLive": stripe_api.crypto_enabled(settings),
        "simulated": _simulation_allowed(),
        "trialDays": TRIAL_DAYS,
        "trialAvailable": not sub.get("trial_used"),
        "plan": billing.get("plan", "free"),
        "plans": _plans_for(user),
        "packs": [{"id": k, "label": v["label"], "price": v["price"], "priceCents": v["priceCents"], "credits": v["credits"]}
                  for k, v in CREDIT_PACKS.items()
                  if not (_is_freelancer(user) and k in AGENCY_ONLY_PACKS)],
        "subscription": _sub_view(sub),
        "planPage": _plan_page(user),
    }


class CheckoutBody(BaseModel):
    plan: Literal["plus", "pro"] | None = None
    pack: Literal["bids", "profiles"] | None = None
    method: Literal["card", "crypto"] = "card"

    @model_validator(mode="after")
    def _one(self):
        if (self.plan is None) == (self.pack is None):
            raise ValueError("choose a plan or a credit pack")
        if self.plan and self.method != "card":
            raise ValueError("plans are paid by card")
        return self


@router.post("/billing/checkout")
async def start_checkout(body: CheckoutBody, user: dict = Depends(current_user)):
    settings = get_settings()
    if body.pack in AGENCY_ONLY_PACKS and _is_freelancer(user):
        raise HTTPException(422, "Profile slots are for agency accounts. Nothing was charged.")
    if not stripe_api.configured(settings):
        raise HTTPException(503, "Online checkout isn't switched on yet, so nothing was charged.")
    billing = await repo.get_billing(user["id"])
    sub = await subscriptions.get(user["id"])
    active = sub.get("subscription_id") and sub.get("status") not in ENDED
    site = settings.site_url
    meta = {"user_id": user["id"]}
    try:
        if body.plan:
            plan = PAID_PLANS[body.plan]
            if active:
                same = sub.get("plan") == body.plan
                raise HTTPException(409, f"You're already on {plan['name']}." if same else
                                    "You already have a paid plan. Change it from Manage billing.")
            trial = TRIAL_DAYS if not sub.get("trial_used") else 0
            session = await stripe_api.create_subscription_session(
                settings, amount_cents=plan["priceCents"], name=f"AutoGig {plan['name']}",
                interval=pricing.PLAN_INTERVAL, trial_days=trial,
                metadata={**meta, "kind": "plan", "plan": body.plan, "trial_days": trial},
                success_url=f"{site}/checkout/success?plan={body.plan}&session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=f"{site}/checkout?plan={body.plan}&cancelled=1",
                client_reference_id=user["id"], customer_id=sub.get("customer_id"), customer_email=user["email"],
            )
        else:
            pack = CREDIT_PACKS[body.pack]
            if billing.get("plan") == "pro":
                raise HTTPException(409, "Pro already includes unlimited bids and profiles.")
            if body.method == "crypto" and not stripe_api.crypto_enabled(settings):
                raise HTTPException(503, "Crypto payments aren't switched on yet. Pay by card instead.")
            session = await stripe_api.create_checkout_session(
                settings, amount_cents=pack["priceCents"], name=f"AutoGig · {pack['label']}",
                method="crypto" if body.method == "crypto" else "card",
                metadata={**meta, "kind": "pack", "pack": body.pack},
                success_url=f"{site}/checkout/success?pack={body.pack}&session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=f"{site}/checkout?pack={body.pack}&cancelled=1",
                client_reference_id=user["id"],
            )
    except stripe_api.StripeError:
        raise HTTPException(502, "The payment provider didn't respond, so nothing was charged. Try again in a moment.")
    return {"url": session["url"], "sessionId": session.get("id"),
            "expiresAt": int(time.time()) + stripe_api.SESSION_TTL_SECONDS - 10}


@router.get("/billing/checkout-status")
async def checkout_status(session_id: str, user: dict = Depends(current_user)):
    """Read only this account's fulfilled checkout. A scan is never proof of payment."""
    subscription = await subscriptions.get(user["id"])
    return {"fulfilled": bool(session_id) and subscription.get("last_fulfilled") == session_id}


@router.post("/billing/portal")
async def billing_portal(user: dict = Depends(current_user)):
    settings = get_settings()
    if not stripe_api.configured(settings):
        raise HTTPException(503, "Online billing isn't switched on yet.")
    sub = await subscriptions.get(user["id"])
    if not sub.get("customer_id"):
        raise HTTPException(404, "There's no paid plan on this account yet.")
    try:
        url = await stripe_api.create_portal_session(settings, customer_id=sub["customer_id"],
                                                     return_url=f"{settings.site_url}{_plan_page(user)}")
    except stripe_api.StripeError:
        raise HTTPException(502, "The billing page couldn't be opened. Try again in a moment.")
    return {"url": url}


class CancelBody(BaseModel):
    cancel: bool = True


@router.post("/billing/subscription/cancel")
async def cancel_subscription(body: CancelBody, user: dict = Depends(current_user)):
    settings = get_settings()
    if not stripe_api.configured(settings):
        raise HTTPException(503, "Online billing isn't switched on yet.")
    sub = await subscriptions.get(user["id"])
    if not sub.get("subscription_id") or sub.get("status") in ENDED:
        raise HTTPException(404, "There's no active plan to cancel.")
    try:
        await stripe_api.set_cancel_at_period_end(settings, sub["subscription_id"], body.cancel)
    except stripe_api.StripeError:
        raise HTTPException(502, "The payment provider didn't respond. Nothing changed.")
    sub = await subscriptions.update(user["id"], {"cancel_at_period_end": body.cancel})
    await repo.log_activity(user["id"], "Billing", "Plan set to cancel at period end" if body.cancel else "Plan cancellation undone")
    return {"subscription": _sub_view(sub)}


class ChangeBody(BaseModel):
    plan: Literal["plus", "pro"]


@router.post("/billing/subscription/change")
async def change_subscription(body: ChangeBody, user: dict = Depends(current_user)):
    """Move an active subscription to the other paid plan. Stripe prorates: an upgrade bills the difference for the
    rest of the period on the next invoice, a downgrade leaves a credit. Monthly only."""
    settings = get_settings()
    if not stripe_api.configured(settings):
        raise HTTPException(503, "Online billing isn't switched on yet.")
    sub = await subscriptions.get(user["id"])
    if not sub.get("subscription_id") or sub.get("status") in ENDED:
        raise HTTPException(404, "There's no active plan to change. Choose a plan at checkout instead.")
    if sub.get("plan") == body.plan:
        raise HTTPException(409, f"You're already on {PAID_PLANS[body.plan]['name']}.")
    if sub.get("status") in ("past_due", "incomplete"):
        raise HTTPException(409, "Update your card with Manage billing first; the last payment didn't go through.")
    plan = PAID_PLANS[body.plan]
    try:
        price_id = await stripe_api.ensure_price(
            settings, lookup_key=stripe_api.plan_lookup_key(body.plan, pricing.PLAN_INTERVAL, plan["priceCents"]),
            amount_cents=plan["priceCents"], name=f"AutoGig {plan['name']}", interval=pricing.PLAN_INTERVAL)
        remote = await stripe_api.retrieve_subscription(settings, sub["subscription_id"])
        items = [i for i in ((remote.get("items") or {}).get("data") or []) if isinstance(i, dict) and i.get("id")]
        if len(items) != 1:
            raise HTTPException(409, "This subscription can't be changed here. Use Manage billing.")
        updated = await stripe_api.change_subscription_price(
            settings, subscription_id=sub["subscription_id"], item_id=str(items[0]["id"]), price_id=price_id,
            metadata={"user_id": user["id"], "plan": body.plan},
            # Counting completed changes keeps A -> B -> A -> B from replaying Stripe's cached answer to the first B.
            idem_key=f"autogig:plan-change:{sub['subscription_id']}:{body.plan}:{sub.get('plan_changes', 0)}:{int(time.time() // 600)}")
    except stripe_api.StripeError:
        raise HTTPException(502, "The payment provider didn't respond. Your plan didn't change.")
    await _apply_plan_change(user["id"], body.plan)
    sub = await subscriptions.update(user["id"], {
        "status": str(updated.get("status") or sub.get("status")), "cancel_at_period_end": False,
        "plan_changes": sub.get("plan_changes", 0) + 1,
        "current_period_end": _iso(stripe_api.subscription_period_end(updated)) or sub.get("current_period_end"),
    })
    return {"subscription": _sub_view(sub), "plan": body.plan, "monetization": await repo.get_billing(user["id"])}


_SESSION_RE = re.compile(r"^cs_[A-Za-z0-9_]{8,250}$")


@router.get("/billing/checkout/{session_id}/status")
async def checkout_status(session_id: str, user: dict = Depends(current_user)):
    """The checkout success page asks this. It reads the session from Stripe and, when it's paid and the webhook
    hasn't arrived yet, applies it the same way the webhook would (both paths are idempotent per session), so the
    plan or credits show up at once even when a webhook is late or lost."""
    settings = get_settings()
    if not stripe_api.configured(settings):
        raise HTTPException(503, "Online checkout isn't switched on yet.")
    if not _SESSION_RE.match(session_id):
        raise HTTPException(404, "Checkout not found.")
    try:
        session = await stripe_api.retrieve_checkout_session(settings, session_id)
    except stripe_api.StripeError as exc:
        if exc.status == 404:
            raise HTTPException(404, "Checkout not found.")
        raise HTTPException(502, "The payment provider didn't respond. Try again in a moment.")
    meta = session.get("metadata") or {}
    owner = str(meta.get("user_id") or session.get("client_reference_id") or "")
    if owner != user["id"] or meta.get("kind") not in ("plan", "pack"):
        raise HTTPException(404, "Checkout not found.")
    status, paid = str(session.get("status") or ""), str(session.get("payment_status") or "")
    applied = False
    if status == "complete" and (meta.get("kind") == "plan" or paid == "paid"):
        result = await _session_completed(session)
        applied = bool(result.get("plan") or result.get("pack") or result.get("duplicate"))
    state = ("complete" if applied else "expired" if status == "expired"
             else "processing" if status == "complete" else "open")
    return {"sessionId": session_id, "kind": meta.get("kind"), "plan": meta.get("plan"), "pack": meta.get("pack"),
            "status": state, "paymentStatus": paid, "monetization": await repo.get_billing(user["id"])}


# --------------------------------------------------------------------------- #
# Simulated purchases (development only, no Stripe)
# --------------------------------------------------------------------------- #
class CreditsBody(BaseModel):
    kind: Literal["bids", "profiles"]


@router.post("/billing/credits")
async def buy_credits(body: CreditsBody, user: dict = Depends(current_user)):
    _refuse_simulation()
    if body.kind in AGENCY_ONLY_PACKS and _is_freelancer(user):
        raise HTTPException(422, "Profile slots are for agency accounts.")
    pack = CREDIT_PACKS[body.kind]
    purchase = _purchase(pack["label"], pack["price"])
    billing = await repo.record_purchase(user["id"], purchase, add_credits={pack["field"]: pack["credits"]})
    await repo.log_activity(user["id"], "Operator", f"Added {pack['label']} — {pricing.usd(pack['priceCents'])} (simulated checkout)")
    await send_sale_alert(user["id"], "purchase", f"{pack['label']} (simulated)", pack["price"])
    return {"purchase": purchase, "monetization": billing}


@router.post("/billing/upgrade")
async def upgrade(user: dict = Depends(current_user)):
    _refuse_simulation()
    pro = PAID_PLANS["pro"]
    purchase = _purchase(PRO_UPGRADE_LABEL, pro["price"], recurring=True)
    billing = await repo.record_purchase(user["id"], purchase, plan="pro")
    await repo.log_activity(user["id"], "Operator", "Upgraded to Pro plan (simulated checkout)")
    await send_sale_alert(user["id"], "upgrade", "Pro plan (simulated)", pro["price"])
    return {"purchase": purchase, "monetization": billing}


class SpendBody(BaseModel):
    kind: Literal["profile"]


@router.post("/billing/spend")
async def spend(body: SpendBody, user: dict = Depends(current_user)):
    billing = await repo.spend_credit(user["id"], body.kind)
    if billing is None:
        raise HTTPException(402, "No profile credits left.")
    return {"monetization": billing}


# --------------------------------------------------------------------------- #
# Stripe webhook events for plans and credit packs
# --------------------------------------------------------------------------- #
BILLING_EVENTS = (
    "checkout.session.completed", "checkout.session.async_payment_succeeded",
    "checkout.session.async_payment_failed", "checkout.session.expired",
    "customer.subscription.updated", "customer.subscription.deleted", "customer.subscription.trial_will_end",
    "invoice.paid", "invoice.payment_failed", "invoice.payment_action_required", "charge.refunded",
)


async def _take_back_credits(user_id: str, field: str, n: int) -> int:
    """Remove up to n credits, never below zero, in one atomic step (a bid may
    spend one at the same moment). Returns how many were removed."""
    if n <= 0:
        return 0
    await repo._ensure_billing(user_id)  # a new account's default credits live only in DEFAULT_BILLING until then
    if not db.enabled():
        doc = repo._mem_docs["billing"].get(user_id)
        if not doc:
            return 0
        removed = max(0, min(n, int(doc.get(field) or 0)))
        doc[field] -= removed
        return removed
    before = await db._get_db().billing.find_one_and_update(
        {"_id": user_id}, [{"$set": {field: {"$max": [0, {"$subtract": [f"${field}", n]}]}}}],
        projection={field: 1}, return_document=ReturnDocument.BEFORE,
    )
    return max(0, min(n, int((before or {}).get(field) or 0)))


async def _pack_refunded(charge: dict) -> dict | None:
    """charge.refunded for a credit pack. None when the charge isn't one (an
    invoice pay link), so the caller handles it. Applied once per increase of
    Stripe's cumulative amount_refunded."""
    meta = charge.get("metadata") or {}
    if meta.get("pay_token"):
        return None
    payment_intent = str(charge.get("payment_intent") or "")[:255]
    amount, refunded = charge.get("amount"), charge.get("amount_refunded")
    if not payment_intent:
        return None
    user_id = str(meta.get("user_id") or "") if meta.get("kind") == "pack" else ""
    if not user_id:
        found = await subscriptions.find_pack_payment(payment_intent)
        if not found:
            return None
        user_id = found[0]
    if not isinstance(amount, int) or not isinstance(refunded, int) or refunded <= 0:
        return {"received": True}
    # A pack bought before pack payments were recorded: its charge metadata says what it was.
    pack_id = str(meta.get("pack") or "")
    if pack_id in CREDIT_PACKS:
        await subscriptions.record_pack_payment(user_id, payment_intent, pack_id, amount)
    found = await subscriptions.find_pack_payment(payment_intent)
    record = found[1] if found else {}
    pack = CREDIT_PACKS.get(str(record.get("pack") or pack_id))
    if not pack:
        return {"received": True}
    paid = int(record.get("amount_cents") or amount)
    total = min(refunded, paid)
    full = bool(charge.get("refunded")) or total >= paid
    before = await subscriptions.advance_pack_refund(user_id, payment_intent, total, full=full)
    if before is None:
        return {"received": True, "duplicate": True}
    delta = total - int(before.get("refunded_cents") or 0)
    removed = await _take_back_credits(user_id, pack["field"], pack["credits"]) if full and not before.get("full") else 0
    unit = "bid" if pack["field"] == "bidCredits" else "profile"
    took = f"{removed} {unit} credit{'s' if removed != 1 else ''} removed" if removed else "no unused credits left to remove"
    item = f"Refund · {pack['label']}" + (f" ({took})" if full else " (partial)")
    await repo.record_purchase(user_id, _purchase(item, -delta / 100, "Refunded"))
    if full:
        body = (f"${delta / 100:,.2f} for {pack['label']} went back to your card. "
                + (f"The pack's unused credits were removed ({removed})." if removed else "Its credits were already used, so nothing was removed."))
    else:
        body = f"${delta / 100:,.2f} of {pack['label']} went back to your card. Your credits stay."
    await repo.notify(user_id, "Refund issued", body)
    await repo.log_activity(user_id, "Billing", f"Refunded ${delta / 100:,.2f} for {pack['label']}" + (f", {took}" if full else ""))
    return {"received": True, "refunded": delta}


async def _payment_failed(invoice: dict, event_id: str) -> dict:
    """invoice.payment_failed: a renewal (or the first charge after a trial)
    was declined. The plan stays while Stripe retries; the user updates the
    card in the billing portal."""
    sub_id = stripe_api.invoice_subscription_id(invoice)
    meta = stripe_api.invoice_subscription_metadata(invoice)
    user_id = str(meta.get("user_id") or "") or await subscriptions.find_user_by_subscription(sub_id)
    if not user_id:
        return {"received": True}
    attempt = invoice.get("attempt_count") if isinstance(invoice.get("attempt_count"), int) else 0
    if not await subscriptions.claim(user_id, f"pf:{invoice.get('id') or event_id}:{attempt}"):
        return {"received": True, "duplicate": True}
    sub = await subscriptions.get(user_id)
    if not sub_id or sub.get("subscription_id") != sub_id or sub.get("status") in ENDED:
        # An older subscription, or one that already ended (its "plan ended" notice says so): nothing to keep.
        await repo.log_activity(user_id, "Billing", "A payment for an ended or replaced plan failed")
        return {"received": True}
    await subscriptions.update(user_id, {"status": "past_due"})
    plan = PAID_PLANS.get(sub.get("plan") or "")
    amount = invoice.get("amount_due")
    what = (f"${amount / 100:,.2f} " if isinstance(amount, int) and amount > 0 else "") + \
        (f"for your {plan['name']} plan" if plan else "for your plan")
    retry = _iso(invoice.get("next_payment_attempt"))
    when = f" Stripe tries again on {retry[:10]}." if retry else ""
    account = await db.find_user_by_id(user_id) or {}
    page = "Billing" if _is_freelancer(account) else "Money → Plan & credits"
    await repo.notify(user_id, "Payment failed",
                      f"We couldn't charge your card {what}.{when} Update your card with Manage billing on {page} "
                      "to keep your plan.", kind="warning")
    await repo.log_activity(user_id, "Billing", f"Plan payment failed (attempt {attempt or 1})")
    return {"received": True, "pastDue": True}


async def _user_for_subscription(sub_id: str, meta: dict) -> str:
    return str(meta.get("user_id") or "") or (await subscriptions.find_user_by_subscription(sub_id) if sub_id else "") or ""


async def _plan_page_name(user_id: str) -> str:
    account = await db.find_user_by_id(user_id) or {}
    return "Billing" if _is_freelancer(account) else "Money → Plan & credits"


async def _session_failed(session: dict) -> dict:
    """checkout.session.async_payment_failed: a delayed payment (crypto) for a pack didn't settle."""
    meta = session.get("metadata") or {}
    user_id = str(meta.get("user_id") or session.get("client_reference_id") or "")
    pack = CREDIT_PACKS.get(str(meta.get("pack") or ""))
    if not user_id or meta.get("kind") != "pack" or not pack:
        return {"received": True}
    if not await subscriptions.claim(user_id, f"cf:{session.get('id') or ''}"):
        return {"received": True, "duplicate": True}
    await repo.notify(user_id, "Payment didn't go through",
                      f"Your payment for {pack['label']} didn't settle, so nothing was charged and no credits were "
                      "added. Try again by card.", kind="warning")
    await repo.log_activity(user_id, "Billing", f"Payment for {pack['label']} failed to settle")
    return {"received": True, "status": "failed"}


def _https_url(value) -> str | None:
    return value if isinstance(value, str) and value.startswith("https://") and len(value) < 2000 else None


async def _action_required(invoice: dict, event_id: str) -> dict:
    """invoice.payment_action_required: the bank wants the cardholder to confirm (3-D Secure). Stripe's hosted
    invoice page lets them do it."""
    sub_id = stripe_api.invoice_subscription_id(invoice)
    user_id = await _user_for_subscription(sub_id, stripe_api.invoice_subscription_metadata(invoice))
    if not user_id:
        return {"received": True}
    if not await subscriptions.claim(user_id, f"pa:{invoice.get('id') or event_id}"):
        return {"received": True, "duplicate": True}
    url = _https_url(invoice.get("hosted_invoice_url"))
    amount = invoice.get("amount_due")
    what = f"${amount / 100:,.2f} for your plan" if isinstance(amount, int) and amount > 0 else "your plan payment"
    where = f" Confirm it here: {url}" if url else f" Confirm it from Manage billing on {await _plan_page_name(user_id)}."
    await repo.notify(user_id, "Confirm your payment",
                      f"Your bank needs you to confirm {what} before it goes through.{where}", kind="warning")
    await repo.log_activity(user_id, "Billing", "Plan payment needs confirmation (bank authentication)")
    return {"received": True, "status": "action_required", **({"url": url} if url else {})}


async def _trial_will_end(sub: dict) -> dict:
    """customer.subscription.trial_will_end: Stripe sends it three days before the trial ends."""
    sub_id = str(sub.get("id") or "")
    user_id = await _user_for_subscription(sub_id, sub.get("metadata") or {})
    if not user_id:
        return {"received": True}
    if not await subscriptions.claim(user_id, f"tw:{sub_id}:{sub.get('trial_end')}"):
        return {"received": True, "duplicate": True}
    current = await subscriptions.get(user_id)
    if current.get("subscription_id") != sub_id or current.get("status") in ENDED:
        return {"received": True}
    plan = PAID_PLANS.get(current.get("plan") or "")
    when = _iso(sub.get("trial_end"))
    has_card = bool(sub.get("default_payment_method"))
    body = (f"Your {plan['name'] if plan else 'plan'} trial ends" + (f" on {when[:10]}" if when else " soon") + ". "
            + (f"Your card will be charged ${plan['price']:,.2f} a month after that. Cancel before then if you don't want to continue."
               if has_card and plan else
               f"Add a card with Manage billing on {await _plan_page_name(user_id)} to keep the plan; without one it ends with the trial."))
    await repo.notify(user_id, "Your trial ends soon", body)
    return {"received": True, "status": "trial_will_end"}


async def _apply_plan_change(user_id: str, plan_id: str) -> None:
    """Switch the account between paid plans (proration is Stripe's side). Plus' monthly bids come with its next
    renewal; switching doesn't add credits, so switching back and forth can't mint them."""
    await subscriptions.update(user_id, {"plan": plan_id})
    billing = await repo.get_billing(user_id)
    if billing.get("plan") == plan_id:
        return
    plan = PAID_PLANS[plan_id]
    await repo.record_purchase(user_id, _purchase(f"Switched to {plan['name']} plan (prorated)", 0, "Paid", recurring=True),
                               plan=plan_id)
    await repo.notify(user_id, f"You're on {plan['name']}",
                      "Your plan changed. Stripe prorates the difference on your next invoice.")
    await repo.log_activity(user_id, "Billing", f"Plan changed to {plan['name']}")


async def _end_plan(user_id: str, sub_id: str, reason: str) -> None:
    sub = await subscriptions.get(user_id)
    if sub.get("subscription_id") != sub_id:
        return  # an older subscription; the current one decides the plan
    billing = await repo.get_billing(user_id)
    if billing.get("plan") in PLAN_GRANTS:
        await repo.record_purchase(user_id, _purchase(f"{PAID_PLANS[billing['plan']]['name']} plan ended", 0, "Ended"), plan="free")
        await repo.notify(user_id, "Your plan ended", f"{reason} You're back on the free Basic plan.", kind="warning")
        await repo.log_activity(user_id, "Billing", f"Plan ended ({reason.rstrip('.')})")


async def _session_completed(session: dict) -> dict:
    meta = session.get("metadata") or {}
    kind, user_id = meta.get("kind"), str(meta.get("user_id") or session.get("client_reference_id") or "")
    session_id = str(session.get("id") or "")
    if not user_id:
        return {"received": True}
    if kind == "plan":
        plan_id = meta.get("plan")
        plan = PAID_PLANS.get(plan_id)
        if not plan or session.get("status") not in (None, "complete"):
            return {"received": True}
        if not await subscriptions.claim(user_id, f"cs:{session_id}"):
            return {"received": True, "duplicate": True}
        trial = int(meta.get("trial_days") or 0)
        await subscriptions.update(user_id, {
            "customer_id": session.get("customer"), "subscription_id": session.get("subscription"),
            "plan": plan_id, "status": "trialing" if trial else "active", "cancel_at_period_end": False,
            **({"trial_used": True, "trial_end": _iso(time.time() + trial * 86400)} if trial else {}),
        })
        item = f"{plan['name']} plan — {trial}-day free trial" if trial else f"{plan['name']} plan — monthly"
        await repo.record_purchase(
            user_id, _purchase(item, 0 if trial else plan["price"], "Trial" if trial else "Paid", recurring=True),
            plan=plan_id, add_credits=PLAN_GRANTS[plan_id]["start"] or None,
        )
        await subscriptions.update(user_id, {"last_fulfilled": session_id})
        await repo.notify(user_id, f"Welcome to {plan['name']}",
                          f"Your {trial}-day free trial has started." if trial else f"Your {plan['name']} plan is active.")
        await repo.log_activity(user_id, "Billing", f"Started {plan['name']} ({'trial' if trial else 'paid'}) through Stripe")
        await send_sale_alert(user_id, "upgrade", f"{plan['name']} plan{' trial' if trial else ''}", 0 if trial else plan["price"])
        return {"received": True, "plan": plan_id}
    if kind == "pack":
        pack = CREDIT_PACKS.get(str(meta.get("pack") or ""))
        if not pack:
            return {"received": True}
        if session.get("payment_status") != "paid":
            return {"received": True, "pending": True}
        amount = session.get("amount_total")
        if session.get("currency") != "usd" or not isinstance(amount, int) or amount < pack["priceCents"]:
            log.warning("credit pack session %s: amount %s doesn't cover the pack", session_id, amount)
            return {"received": True}
        if not await subscriptions.claim(user_id, f"cs:{session_id}"):
            return {"received": True, "duplicate": True}
        await subscriptions.record_pack_payment(user_id, str(session.get("payment_intent") or "")[:255], meta["pack"], amount)
        await repo.record_purchase(user_id, _purchase(pack["label"], amount / 100, "Paid"), add_credits={pack["field"]: pack["credits"]})
        await subscriptions.update(user_id, {"last_fulfilled": session_id})
        await repo.notify(user_id, f"{pack['label']} added", f"Paid ${amount / 100:,.2f}. Your credits are ready to use.")
        await send_sale_alert(user_id, "purchase", pack["label"], amount / 100)
        return {"received": True, "pack": meta.get("pack")}
    return {"received": True}


async def handle_stripe_event(event: dict) -> dict | None:
    """Apply a Stripe event that belongs to billing. Returns None when the
    event is someone else's (an invoice pay link), so the caller handles it."""
    etype = event.get("type")
    if etype not in BILLING_EVENTS:
        return None
    obj = (event.get("data") or {}).get("object") or {}
    event_id = str(event.get("id") or "")

    if etype.startswith("checkout.session."):
        if (obj.get("metadata") or {}).get("kind") not in ("plan", "pack"):
            return None
        if etype == "checkout.session.expired":
            return {"received": True}  # the page timed out; nothing was charged and nothing changes
        if etype == "checkout.session.async_payment_failed":
            return await _session_failed(obj)
        return await _session_completed(obj)

    if etype == "charge.refunded":
        return await _pack_refunded(obj)

    if etype == "invoice.payment_failed":
        return await _payment_failed(obj, event_id)

    if etype == "invoice.payment_action_required":
        return await _action_required(obj, event_id)

    if etype == "customer.subscription.trial_will_end":
        return await _trial_will_end(obj)

    if etype.startswith("customer.subscription."):
        sub_id = str(obj.get("id") or "")
        user_id = str((obj.get("metadata") or {}).get("user_id") or "") or await subscriptions.find_user_by_subscription(sub_id)
        if not user_id:
            return {"received": True}
        if not await subscriptions.claim(user_id, f"ev:{event_id}"):
            return {"received": True, "duplicate": True}
        status = "canceled" if etype.endswith(".deleted") else str(obj.get("status") or "")
        current = await subscriptions.get(user_id)
        new_plan = str((obj.get("metadata") or {}).get("plan") or "")
        if current.get("subscription_id") == sub_id and status not in ENDED and new_plan in PAID_PLANS \
                and new_plan != current.get("plan"):
            await _apply_plan_change(user_id, new_plan)  # changed elsewhere, or our own change's local write was lost
        if current.get("subscription_id") in (None, sub_id):
            await subscriptions.update(user_id, {
                "subscription_id": sub_id, "customer_id": obj.get("customer") or current.get("customer_id"),
                "status": status, "trial_end": _iso(obj.get("trial_end")),
                "current_period_end": _iso(stripe_api.subscription_period_end(obj)),
                "cancel_at_period_end": bool(obj.get("cancel_at_period_end")),
            })
        if status in ENDED:
            reason = "The trial ended without a card on file." if obj.get("trial_end") and not obj.get("default_payment_method") \
                else "Your subscription was cancelled."
            await _end_plan(user_id, sub_id, reason)
        return {"received": True, "status": status}

    # invoice.paid — a renewal (or the first charge after a trial).
    sub_id = stripe_api.invoice_subscription_id(obj)
    meta = stripe_api.invoice_subscription_metadata(obj)
    user_id = str(meta.get("user_id") or "") or await subscriptions.find_user_by_subscription(sub_id)
    amount = obj.get("amount_paid")
    if not user_id or not isinstance(amount, int) or amount <= 0:
        return {"received": True}
    if not await subscriptions.claim(user_id, f"in:{obj.get('id') or event_id}"):
        return {"received": True, "duplicate": True}
    sub = await subscriptions.get(user_id)
    plan_id = sub.get("plan") if sub.get("subscription_id") == sub_id else meta.get("plan")
    plan = PAID_PLANS.get(plan_id or "")
    name = f"{plan['name']} plan — monthly" if plan else "Subscription payment"
    renewal = PLAN_GRANTS[plan_id]["renewal"] if plan and obj.get("billing_reason") == "subscription_cycle" else {}
    await repo.record_purchase(user_id, _purchase(name, amount / 100, "Paid", recurring=True), add_credits=renewal or None)
    if sub.get("subscription_id") == sub_id:
        await subscriptions.update(user_id, {"status": "active"})
    await repo.log_activity(user_id, "Billing", f"Paid ${amount / 100:,.2f} for {name}")
    return {"received": True, "paid": True}
