"""Prices: one catalogue (app/pricing.py) in integer cents, every recurring price ending in .99, checkout
charging exactly the catalogue's cents, and the frontend copy (lib/pricing.ts) agreeing with it."""
import re
from pathlib import Path

import pytest

from app import pricing, seed
from app.payments import subscriptions
from app.routers import billing as billing_router
from conftest import bearer, signup
from test_billing_checkout import pack_completed, plan_completed, stripe  # noqa: F401  (the fixture)
from test_payments import post_event

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND_PRICING = BACKEND.parent / "lib" / "pricing.ts"
FRONTEND_MOCK_DATA = BACKEND.parent / "lib" / "mock-data.ts"


@pytest.fixture(autouse=True)
def clean_subscriptions():
    subscriptions.reset_memory()
    yield
    subscriptions.reset_memory()


@pytest.fixture
def user(client):
    data = signup(client, email="buyer@example.com", role="admin", name="Bea")
    return {"headers": bearer(data["token"]), "id": data["user"]["id"]}


# --------------------------------------------------------------------------- #
# The catalogue
# --------------------------------------------------------------------------- #
def test_every_recurring_price_ends_in_99():
    assert pricing.PLAN_PRICE_CENTS == {"free": 0, "plus": 999, "pro": 1999}
    recurring = pricing.recurring_prices()
    assert {k for k in recurring if k.startswith("plan:")} == {"plan:free", "plan:plus", "plan:pro"}
    for key, cents in recurring.items():
        assert isinstance(cents, int) and not isinstance(cents, bool), key
        assert cents == 0 or cents % 100 == 99, f"{key} = {cents}"
    # Only the free plan costs nothing.
    assert [k for k, c in recurring.items() if c == 0] == ["plan:free"]


def test_credit_packs_are_one_off_and_keep_their_prices():
    # Packs aren't subscriptions: the bids pack stays $9.90 until the client decides otherwise.
    assert pricing.PACK_PRICE_CENTS == {"bids": 990, "profiles": 599}
    assert billing_router.CREDIT_PACKS["bids"]["priceCents"] == 990 and billing_router.CREDIT_PACKS["bids"]["price"] == 9.9


def test_a_price_that_breaks_the_rule_is_refused(monkeypatch):
    pricing.check_prices()
    for bad in (1900, 2000, 19.99, -1, True):
        monkeypatch.setitem(pricing.PLAN_PRICE_CENTS, "pro", bad)
        with pytest.raises(pricing.PricingError, match="plan:pro"):
            pricing.check_prices()
    monkeypatch.setitem(pricing.PLAN_PRICE_CENTS, "pro", 1999)
    monkeypatch.setitem(pricing.ADDON_MONTHLY_CENTS, "ad3", 1900)
    with pytest.raises(pricing.PricingError, match="addon:ad3"):
        pricing.check_prices()
    monkeypatch.setitem(pricing.ADDON_MONTHLY_CENTS, "ad3", 1999)
    monkeypatch.setitem(pricing.PACK_PRICE_CENTS, "bids", 9.9)
    with pytest.raises(pricing.PricingError, match="pack:bids"):
        pricing.check_prices()


def test_dollars_and_labels_come_from_cents():
    assert [pricing.plan_price(p) for p in ("free", "plus", "pro")] == [0, 9.99, 19.99]
    assert pricing.usd(1999) == "$19.99" and pricing.usd(990) == "$9.90" and pricing.usd(19999) == "$199.99"
    assert pricing.monthly_label(2999) == "$29.99/mo"


def test_seed_plans_carry_dollars_and_cents_from_the_catalogue():
    by_id = {p["id"]: p for p in seed.SUBSCRIPTION_PLANS}
    for plan_id, cents in pricing.PLAN_PRICE_CENTS.items():
        assert by_id[plan_id]["priceCents"] == cents and by_id[plan_id]["price"] == cents / 100
    assert {k: p["priceCents"] for k, p in billing_router.PAID_PLANS.items()} == {"plus": 999, "pro": 1999}


def test_every_monthly_addon_ends_in_99_and_comes_from_the_catalogue():
    monthly = {a["id"]: a["price"] for a in seed.ADDON_MARKETPLACE if a["price"].endswith("/mo")}
    assert monthly, "the add-on marketplace has monthly add-ons"
    for addon_id, label in monthly.items():
        assert label.endswith(".99/mo"), f"{addon_id}: {label}"
    # A monthly add-on can't skip the catalogue (and so the .99 check at import).
    assert monthly == {k: pricing.monthly_label(c) for k, c in pricing.ADDON_MONTHLY_CENTS.items()}
    assert monthly["ad3"] == "$19.99/mo"
    # Per-project, per-block and per-minute add-ons aren't subscriptions and keep their prices.
    others = {a["id"]: a["price"] for a in seed.ADDON_MARKETPLACE if a["id"] not in monthly}
    assert others == {"ad4": "$199/project", "ad5": "$150/10h", "ad6": "$0.40/min"}


# --------------------------------------------------------------------------- #
# What the API serves
# --------------------------------------------------------------------------- #
def test_public_plans_and_checkout_config_show_the_new_prices(client, user):
    plans = {p["id"]: p for p in client.get("/api/plans").json()}
    assert (plans["plus"]["price"], plans["plus"]["priceCents"]) == (9.99, 999)
    assert (plans["pro"]["price"], plans["pro"]["priceCents"]) == (19.99, 1999)
    assert (plans["free"]["price"], plans["free"]["priceCents"]) == (0, 0)
    cfg = client.get("/api/billing/checkout-config", headers=user["headers"]).json()
    assert {p["id"]: (p["price"], p["priceCents"], p["interval"]) for p in cfg["plans"]} == {
        "free": (0, 0, "month"), "plus": (9.99, 999, "month"), "pro": (19.99, 1999, "month")}
    assert {p["id"]: (p["price"], p["priceCents"]) for p in cfg["packs"]} == {"bids": (9.9, 990), "profiles": (5.99, 599)}


# --------------------------------------------------------------------------- #
# Checkout and the simulated upgrade
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("plan_id, cents", [("plus", 999), ("pro", 1999)])
def test_plan_checkout_sends_exactly_the_catalogue_cents(client, user, stripe, plan_id, cents):  # noqa: F811
    res = client.post("/api/billing/checkout", json={"plan": plan_id}, headers=user["headers"])
    assert res.status_code == 200, res.text
    call = stripe["subs"][-1]
    assert call["amount_cents"] == cents and type(call["amount_cents"]) is int
    assert call["interval"] == "month"


@pytest.mark.parametrize("pack_id, cents", [("bids", 990), ("profiles", 599)])
def test_pack_checkout_sends_exactly_the_catalogue_cents(client, user, stripe, pack_id, cents):  # noqa: F811
    assert client.post("/api/billing/checkout", json={"pack": pack_id}, headers=user["headers"]).status_code == 200
    call = stripe["payments"][-1]
    assert call["amount_cents"] == cents and type(call["amount_cents"]) is int


def test_a_paid_plan_records_the_catalogue_price(client, user, stripe):  # noqa: F811
    post_event(client, plan_completed(user["id"], "plus", trial=0))
    paid = client.get("/api/user-monetization", headers=user["headers"]).json()["purchases"][0]
    assert paid["status"] == "Paid" and paid["amount"] == 9.99


def test_a_pack_payment_one_cent_short_adds_nothing(client, user, stripe):  # noqa: F811
    start = client.get("/api/user-monetization", headers=user["headers"]).json()["bidCredits"]
    post_event(client, pack_completed(user["id"], "bids", amount=989))
    assert client.get("/api/user-monetization", headers=user["headers"]).json()["bidCredits"] == start
    post_event(client, pack_completed(user["id"], "bids", amount=990, session_id="cs_pay_2"))
    assert client.get("/api/user-monetization", headers=user["headers"]).json()["bidCredits"] == start + 10


def test_the_simulated_upgrade_records_the_pro_price(client, user, monkeypatch):
    alerts = []

    async def sale_alert(user_id, kind, item, amount):
        alerts.append(amount)

    monkeypatch.setattr(billing_router, "send_sale_alert", sale_alert)
    res = client.post("/api/billing/upgrade", headers=user["headers"])
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["purchase"]["amount"] == 19.99 and body["purchase"]["recurring"] is True
    assert body["monetization"]["plan"] == "pro"
    assert alerts == [19.99]
    assert not hasattr(billing_router, "PRO_PLAN")  # no second Pro price to drift from the catalogue


# --------------------------------------------------------------------------- #
# The frontend copy agrees (skipped where only backend/ is deployed)
# --------------------------------------------------------------------------- #
def _ts_catalogue(source: str, name: str) -> dict[str, int]:
    found = re.search(rf"export const {name}\s*=\s*\{{(.*?)\}}", source, re.S)
    assert found, f"{name} not found in lib/pricing.ts"
    return {k: int(v) for k, v in re.findall(r"(\w+)\s*:\s*(\d+)", found.group(1))}


@pytest.mark.skipif(not FRONTEND_PRICING.exists(), reason="frontend not checked out next to backend/")
def test_frontend_prices_match_the_backend():
    source = FRONTEND_PRICING.read_text(encoding="utf-8")
    assert _ts_catalogue(source, "PLAN_PRICE_CENTS") == pricing.PLAN_PRICE_CENTS
    assert _ts_catalogue(source, "PACK_PRICE_CENTS") == pricing.PACK_PRICE_CENTS
    assert _ts_catalogue(source, "ADDON_MONTHLY_CENTS") == pricing.ADDON_MONTHLY_CENTS


@pytest.mark.skipif(not FRONTEND_MOCK_DATA.exists(), reason="frontend not checked out next to backend/")
def test_frontend_mock_data_has_no_monthly_price_off_the_rule():
    literals = re.findall(r'"\$[\d,]+(?:\.\d+)?/mo"', FRONTEND_MOCK_DATA.read_text(encoding="utf-8"))
    assert [p for p in literals if not p.endswith('.99/mo"')] == []
