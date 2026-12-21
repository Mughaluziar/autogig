"""Recovering from missed Stripe webhooks (event replay, the checkout status check), the extra billing events
(async failure, expiry, trial ending, bank authentication) and prorated plan changes. Stripe is faked."""
import json
import time

import pytest

from conftest import run
from app import repo
from app.payments import events as event_log, replay, stripe_api, subscriptions
from test_billing_checkout import billing, clean_state, invoice_paid, plan_completed, stripe, user  # noqa: F401
from test_payments import create_link, notifications, post_event


def as_event(body: bytes, created: int) -> dict:
    return {**json.loads(body), "created": created}


# --------------------------------------------------------------------------- #
# Event replay
# --------------------------------------------------------------------------- #
@pytest.fixture
def listed(monkeypatch):
    state = {"pages": [], "calls": []}

    async def fake(settings, *, created_gte, types, starting_after=None, limit=100):
        state["calls"].append({"since": created_gte, "types": list(types), "after": starting_after})
        return state["pages"].pop(0) if state["pages"] else {"data": [], "has_more": False}
    monkeypatch.setattr(stripe_api, "list_events", fake)
    return state


def test_replay_does_nothing_without_stripe(client):
    assert run(client, replay.run_stripe_event_replay) == {"skipped": "stripe-not-configured"}


def test_replay_applies_missed_events_once_and_moves_the_cursor(client, user, stripe, listed):
    now = int(time.time())
    missed = as_event(plan_completed(user["id"], plan="plus", trial=0), now - 600)
    listed["pages"] = [{"data": [missed], "has_more": False}]
    out = run(client, replay.run_stripe_event_replay)
    assert out["applied"] == 1 and out["errors"] == 0
    assert billing(client, user)["plan"] == "plus"
    assert "customer.subscription.trial_will_end" in listed["calls"][0]["types"]
    assert listed["calls"][0]["since"] <= now - replay.FIRST_RUN_LOOKBACK + 5

    # Next run reads from the stored cursor; the same event again is a duplicate, and the webhook too.
    listed["pages"] = [{"data": [missed], "has_more": False}]
    out = run(client, replay.run_stripe_event_replay)
    assert out["duplicates"] == 1 and out["applied"] == 0
    assert listed["calls"][1]["since"] >= now - replay.REPLAY_OVERLAP - 5
    assert post_event(client, plan_completed(user["id"], plan="plus", trial=0)).json().get("duplicate") is True
    assert len([p for p in billing(client, user)["purchases"] if "Plus" in p["item"]]) == 1


def test_replay_pages_and_processes_oldest_first(client, user, stripe, listed):
    now = int(time.time())
    start = as_event(plan_completed(user["id"], plan="plus", trial=0), now - 900)
    renewal = as_event(invoice_paid(user["id"], 2900, invoice_id="in_r"), now - 300)
    listed["pages"] = [{"data": [renewal], "has_more": True}, {"data": [start], "has_more": False}]
    out = run(client, replay.run_stripe_event_replay)
    assert out["seen"] == 2 and out["applied"] == 2 and listed["calls"][1]["after"] == renewal["id"]
    assert billing(client, user)["bidCredits"] >= 50 + 50  # the plan started before the renewal topped it up


def test_a_failing_event_stays_retryable(client, user, stripe, listed, monkeypatch):
    from app.routers import billing as billing_router
    now = int(time.time())
    listed["pages"] = [{"data": [as_event(plan_completed(user["id"], plan="plus", trial=0), now - 7200)], "has_more": False}]

    async def boom(event):
        raise RuntimeError("db down")
    monkeypatch.setattr(billing_router, "handle_stripe_event", boom)
    out = run(client, replay.run_stripe_event_replay)
    assert out["errors"] == 1 and out["next"] <= now - 7200
    assert run(client, event_log.recent)[0]["outcome"] == "error"


def test_owner_can_run_the_replay(client, stripe, listed):
    from conftest import bearer, signup
    owner = bearer(signup(client, email="owner@example.com")["token"])
    assert client.post("/api/payments/stripe/replay", headers=owner).json()["seen"] == 0
    other = bearer(signup(client, email="x@example.com")["token"])
    assert client.post("/api/payments/stripe/replay", headers=other).status_code == 403


# --------------------------------------------------------------------------- #
# Checkout status (the success page)
# --------------------------------------------------------------------------- #
@pytest.fixture
def sessions(monkeypatch):
    store = {}

    async def fake(settings, session_id):
        if session_id not in store:
            raise stripe_api.StripeError("missing", status=404)
        return store[session_id]
    monkeypatch.setattr(stripe_api, "retrieve_checkout_session", fake)
    return store


def test_checkout_status_applies_a_paid_session_the_webhook_missed(client, user, stripe, sessions):
    sessions["cs_pack_12345"] = {"id": "cs_pack_12345", "status": "complete", "payment_status": "paid",
                                 "amount_total": 999, "currency": "usd", "client_reference_id": user["id"],
                                 "payment_intent": "pi_pack", "metadata": {"user_id": user["id"], "kind": "pack", "pack": "bids"}}
    before = billing(client, user)["bidCredits"]
    res = client.get("/api/billing/checkout/cs_pack_12345/status", headers=user["headers"])
    assert res.status_code == 200 and res.json()["status"] == "complete" and res.json()["pack"] == "bids"
    assert billing(client, user)["bidCredits"] == before + 10
    # Asking again, or the late webhook, adds nothing.
    client.get("/api/billing/checkout/cs_pack_12345/status", headers=user["headers"])
    assert billing(client, user)["bidCredits"] == before + 10


def test_checkout_status_is_private_and_reports_open_sessions(client, user, stripe, sessions):
    from conftest import bearer, signup
    sessions["cs_open_12345"] = {"id": "cs_open_12345", "status": "open", "payment_status": "unpaid",
                                 "metadata": {"user_id": user["id"], "kind": "plan", "plan": "pro"}}
    assert client.get("/api/billing/checkout/cs_open_12345/status", headers=user["headers"]).json()["status"] == "open"
    other = bearer(signup(client, email="other@example.com")["token"])
    assert client.get("/api/billing/checkout/cs_open_12345/status", headers=other).status_code == 404
    assert client.get("/api/billing/checkout/cs_missing_1/status", headers=user["headers"]).status_code == 404
    assert client.get("/api/billing/checkout/not-a-session/status", headers=user["headers"]).status_code == 404


def test_checkout_status_needs_stripe(client, user):
    assert client.get("/api/billing/checkout/cs_x_12345678/status", headers=user["headers"]).status_code == 503


# --------------------------------------------------------------------------- #
# More events
# --------------------------------------------------------------------------- #
def ev(etype, obj, event_id=None) -> bytes:
    return json.dumps({"id": event_id or f"evt_{etype}", "type": etype, "data": {"object": obj}}).encode()


def test_trial_will_end_and_action_required_notify_once(client, user, stripe):
    post_event(client, plan_completed(user["id"], plan="plus", trial=3))
    sub = {"id": "sub_1", "object": "subscription", "status": "trialing", "trial_end": int(time.time()) + 3 * 86400,
           "metadata": {"user_id": user["id"]}, "default_payment_method": None}
    assert post_event(client, ev("customer.subscription.trial_will_end", sub)).status_code == 200
    post_event(client, ev("customer.subscription.trial_will_end", sub, "evt_tw_again"))
    trial = notifications(client, user["id"], "Your trial ends soon")
    assert len(trial) == 1 and "Add a card" in trial[0]["body"]

    inv = {"id": "in_auth", "object": "invoice", "subscription": "sub_1", "amount_due": 2900,
           "hosted_invoice_url": "https://invoice.stripe.com/i/acct_1/test_abc",
           "subscription_details": {"metadata": {"user_id": user["id"]}}}
    res = post_event(client, ev("invoice.payment_action_required", inv))
    assert res.json()["status"] == "action_required"
    confirm = notifications(client, user["id"], "Confirm your payment")
    assert len(confirm) == 1 and "https://invoice.stripe.com/i/acct_1/test_abc" in confirm[0]["body"]


def test_async_failure_and_expiry_change_nothing_but_tell_the_payer(client, user, stripe):
    before = billing(client, user)["bidCredits"]
    session = {"id": "cs_async_1", "object": "checkout.session", "payment_status": "unpaid", "amount_total": 999,
               "currency": "usd", "metadata": {"user_id": user["id"], "kind": "pack", "pack": "bids"}}
    post_event(client, ev("checkout.session.async_payment_failed", session))
    post_event(client, ev("checkout.session.expired", {**session, "id": "cs_exp_1"}))
    assert billing(client, user)["bidCredits"] == before
    assert len(notifications(client, user["id"], "Payment didn't go through")) == 1


def test_pay_link_async_failure_notifies_the_owner(client, user, stripe):
    link = create_link(client, user)
    m = link["milestones"][0]
    body = ev("checkout.session.async_payment_failed", {
        "id": "cs_pl_1", "object": "checkout.session", "payment_status": "unpaid",
        "metadata": {"pay_token": link["token"], "milestone_id": m["id"], "method": "crypto"}})
    assert post_event(client, body).status_code == 200
    assert len(notifications(client, user["id"], "Client payment didn't go through")) == 1


# --------------------------------------------------------------------------- #
# Plan changes with proration
# --------------------------------------------------------------------------- #
@pytest.fixture
def prices(monkeypatch):
    state = {"prices": {}, "posts": []}

    async def fake_get(settings, path, params, what, *, account=None):
        if path == "/prices":
            key = dict(params)["lookup_keys[]"]
            found = state["prices"].get(key)
            return {"data": [found] if found else []}
        if path.startswith("/subscriptions/"):
            return {"id": path.rsplit("/", 1)[1], "items": {"data": [{"id": "si_1", "price": {"id": "price_old"}}]}}
        raise AssertionError(path)

    async def fake_post(settings, path, form, what, *, idem_key=None, account=None):
        state["posts"].append((path, dict(form), idem_key))
        if path == "/products":
            return {"id": "prod_1"}
        if path == "/prices":
            price = {"id": f"price_{len(state['prices']) + 1}", "unit_amount": int(form["unit_amount"]), "currency": "usd"}
            state["prices"][form["lookup_key"]] = price
            return price
        if path.startswith("/subscriptions/"):
            return {"id": "sub_1", "status": "active", "items": {"data": [{"current_period_end": 1_900_000_000}]}}
        raise AssertionError(path)
    monkeypatch.setattr(stripe_api, "_get", fake_get)
    monkeypatch.setattr(stripe_api, "_post", fake_post)
    return state


def test_plan_change_prorates_and_reuses_the_price(client, user, stripe, prices):
    post_event(client, plan_completed(user["id"], plan="plus", trial=0))
    res = client.post("/api/billing/subscription/change", headers=user["headers"], json={"plan": "pro"})
    assert res.status_code == 200, res.text
    assert res.json()["plan"] == "pro" and res.json()["monetization"]["plan"] == "pro"
    change = [p for p in prices["posts"] if p[0] == "/subscriptions/sub_1"][0][1]
    assert change["proration_behavior"] == "create_prorations" and change["items[0][id]"] == "si_1"
    assert change["metadata[plan]"] == "pro"
    price_form = [p for p in prices["posts"] if p[0] == "/prices"][0]
    assert price_form[1]["lookup_key"].startswith("autogig_pro_month_") and price_form[1]["recurring[interval]"] == "month"
    assert price_form[2].startswith("autogig:price:")
    assert run(client, subscriptions.get, user["id"])["plan"] == "pro"

    # Back to Plus and to Pro again: the Pro price already exists, no second product or price.
    client.post("/api/billing/subscription/change", headers=user["headers"], json={"plan": "plus"})
    client.post("/api/billing/subscription/change", headers=user["headers"], json={"plan": "pro"})
    assert len([p for p in prices["posts"] if p[0] == "/prices"]) == 2
    assert client.post("/api/billing/subscription/change", headers=user["headers"], json={"plan": "pro"}).status_code == 409


def test_plan_change_needs_an_active_subscription(client, user, stripe, prices):
    assert client.post("/api/billing/subscription/change", headers=user["headers"], json={"plan": "pro"}).status_code == 404
    assert client.post("/api/billing/subscription/change", headers=user["headers"], json={"plan": "free"}).status_code == 422


def test_subscription_updated_with_another_plan_follows_it(client, user, stripe):
    from test_billing_checkout import sub_event
    post_event(client, plan_completed(user["id"], plan="plus", trial=0))
    post_event(client, sub_event(user["id"], "active", event_id="evt_planmove", metadata={"user_id": user["id"], "plan": "pro"}))
    assert billing(client, user)["plan"] == "pro"
    assert run(client, repo.get_billing, user["id"])["plan"] == "pro"
