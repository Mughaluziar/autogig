"""Stripe Connect payouts: Express accounts, onboarding and dashboard links, the Connect webhook, and the
stripe_connect payment rail behind the outbox. Stripe itself is faked at stripe_api._post/_get (no network)."""
import json

import pytest

from conftest import bearer, run, signup
from app import repo
from app.config import get_settings
from app.payments import connect, stripe_api
from app.providers import outbox, registry
from test_payments import SECRET, signed

CONNECT_SECRET = "whsec_connect_test_secret"


class FakeStripe:
    def __init__(self):
        self.posts: list[tuple[str, dict, str | None]] = []
        self.gets: list[tuple[str, object]] = []
        self.account = {"id": "acct_1", "charges_enabled": False, "payouts_enabled": False,
                        "details_submitted": False, "requirements": {"currently_due": ["individual.dob.day"]}}
        self.fail_transfer: int | None = None

    async def post(self, settings, path, form, what, *, idem_key=None, account=None):
        self.posts.append((path, dict(form), idem_key))
        if path == "/accounts":
            return dict(self.account)
        if path == "/account_links":
            return {"url": "https://connect.stripe.com/setup/e/acct_1/abc"}
        if path.endswith("/login_links"):
            return {"url": "https://connect.stripe.com/express/acct_1/xyz"}
        if path == "/transfers":
            if self.fail_transfer:
                raise stripe_api.StripeError("nope", status=self.fail_transfer)
            return {"id": "tr_" + idem_key[-8:].replace("-", "x"), "amount": int(form["amount"])}
        raise AssertionError(f"unexpected POST {path}")

    async def get(self, settings, path, params, what, *, account=None):
        self.gets.append((path, params))
        if path.startswith("/accounts/"):
            return dict(self.account)
        raise AssertionError(f"unexpected GET {path}")


@pytest.fixture
def stripe(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "stripe_secret_key", "sk_test_123")
    monkeypatch.setattr(s, "stripe_webhook_secret", SECRET)
    monkeypatch.setattr(s, "stripe_connect_webhook_secret", CONNECT_SECRET)
    fake = FakeStripe()
    monkeypatch.setattr(stripe_api, "_post", fake.post)
    monkeypatch.setattr(stripe_api, "_get", fake.get)
    return fake


@pytest.fixture
def freelancer(client):
    data = signup(client, email="fay@example.com", role="freelancer", name="Fay")
    return {"headers": bearer(data["token"]), "id": data["user"]["id"]}


def connect_event(etype, obj, *, event_id=None, account="acct_1") -> bytes:
    return json.dumps({"id": event_id or f"evt_{etype}_{obj.get('id')}", "type": etype, "account": account,
                       "data": {"object": obj}}).encode()


def post_connect(client, body: bytes, secret=CONNECT_SECRET):
    return client.post("/api/payments/stripe/connect-webhook", content=body, headers=signed(body, secret=secret))


def onboard(client, user):
    res = client.post("/api/payouts/stripe-account/onboard", headers=user["headers"])
    assert res.status_code == 200, res.text
    return res.json()


def enable_payouts(client, stripe):
    stripe.account.update(payouts_enabled=True, charges_enabled=True, details_submitted=True, requirements={})
    assert post_connect(client, connect_event("account.updated", stripe.account, event_id="evt_enable")).status_code == 200


# --------------------------------------------------------------------------- #
# Account, onboarding, dashboard
# --------------------------------------------------------------------------- #
def test_without_stripe_the_payout_account_is_off(client, freelancer):
    data = client.get("/api/payouts/stripe-account", headers=freelancer["headers"]).json()
    assert data["configured"] is False and data["connected"] is False and data["status"] == "not_connected"
    assert client.post("/api/payouts/stripe-account/onboard", headers=freelancer["headers"]).status_code == 503
    assert client.get("/api/payouts/stripe-account").status_code == 401


def test_onboarding_creates_one_express_account_and_returns_to_the_earnings_page(client, freelancer, stripe):
    first = onboard(client, freelancer)
    assert first["url"].startswith("https://connect.stripe.com/") and first["account"]["status"] == "onboarding"
    onboard(client, freelancer)
    creates = [p for p in stripe.posts if p[0] == "/accounts"]
    assert len(creates) == 1
    form, idem = creates[0][1], creates[0][2]
    assert form["type"] == "express" and form["capabilities[transfers][requested]"] == "true"
    assert idem == f"autogig:connect:account:{freelancer['id']}:0" and form["metadata[user_id]"] == freelancer["id"]
    link = [p for p in stripe.posts if p[0] == "/account_links"][0][1]
    assert link["return_url"].endswith("/freelancer/earnings?stripe=return") and link["type"] == "account_onboarding"
    status = client.get("/api/payouts/stripe-account", headers=freelancer["headers"]).json()
    assert status["connected"] and status["requirementsDue"] == ["individual.dob.day"] and not status["payoutsEnabled"]


def test_agency_accounts_return_to_money(client, stripe):
    agency = {"headers": bearer(signup(client, email="a@example.com")["token"])}
    onboard(client, agency)
    link = [p for p in stripe.posts if p[0] == "/account_links"][0][1]
    assert link["refresh_url"].endswith("/dashboard/money?stripe=refresh")


def test_dashboard_needs_submitted_details_and_refresh_reads_stripe(client, freelancer, stripe):
    assert client.post("/api/payouts/stripe-account/dashboard", headers=freelancer["headers"]).status_code == 404
    onboard(client, freelancer)
    assert client.post("/api/payouts/stripe-account/dashboard", headers=freelancer["headers"]).status_code == 409
    stripe.account.update(details_submitted=True, payouts_enabled=True, requirements={})
    status = client.get("/api/payouts/stripe-account?refresh=true", headers=freelancer["headers"]).json()
    assert status["status"] == "active" and status["payoutsEnabled"] is True
    res = client.post("/api/payouts/stripe-account/dashboard", headers=freelancer["headers"])
    assert res.status_code == 200 and res.json()["url"].startswith("https://connect.stripe.com/express/")


# --------------------------------------------------------------------------- #
# Connect webhook
# --------------------------------------------------------------------------- #
def test_connect_webhook_needs_its_own_secret(client, freelancer, stripe, monkeypatch):
    body = connect_event("account.updated", stripe.account)
    assert post_connect(client, body, secret=SECRET).status_code == 400      # the platform secret doesn't sign it
    monkeypatch.setattr(get_settings(), "stripe_connect_webhook_secret", None)
    assert post_connect(client, body).status_code == 503


def test_account_updated_tracks_flags_once_and_notifies(client, freelancer, stripe):
    onboard(client, freelancer)
    enable_payouts(client, stripe)
    again = post_connect(client, connect_event("account.updated", stripe.account, event_id="evt_enable"))
    assert again.json().get("duplicate") is True
    status = client.get("/api/payouts/stripe-account", headers=freelancer["headers"]).json()
    assert status["status"] == "active"
    titles = [n["title"] for n in run(client, repo.list_for, "notifications", freelancer["id"])]
    assert titles.count("Payouts are ready") == 1


def test_payout_events_and_deauthorization(client, freelancer, stripe):
    onboard(client, freelancer)
    post_connect(client, connect_event("payout.failed", {"id": "po_1", "amount": 12_00,
                                                          "failure_message": "Account closed"}))
    status = client.get("/api/payouts/stripe-account", headers=freelancer["headers"]).json()
    assert status["lastPayout"]["status"] == "failed" and status["lastPayout"]["failure_message"] == "Account closed"
    post_connect(client, connect_event("payout.paid", {"id": "po_2", "amount": 30_00}))
    assert client.get("/api/payouts/stripe-account", headers=freelancer["headers"]).json()["lastPayout"]["status"] == "paid"
    post_connect(client, connect_event("account.application.deauthorized", {"id": "ca_1"}))
    status = client.get("/api/payouts/stripe-account", headers=freelancer["headers"]).json()
    assert status["connected"] is False and status["deauthorized"] is True
    # Connecting again makes a new account (a new idempotency key generation).
    stripe.account["id"] = "acct_2"
    onboard(client, freelancer)
    assert [p[2] for p in stripe.posts if p[0] == "/accounts"][-1].endswith(":1")
    assert client.get("/api/payouts/stripe-account", headers=freelancer["headers"]).json()["accountId"] == "acct_2"


def test_events_for_unknown_accounts_are_ignored(client, stripe):
    res = post_connect(client, connect_event("account.updated", {**stripe.account, "id": "acct_zzz"}, account="acct_zzz"))
    assert res.status_code == 200 and res.json() == {"received": True}


# --------------------------------------------------------------------------- #
# The stripe_connect payment rail
# --------------------------------------------------------------------------- #
async def _payout(user_id, idem="op-c1", amount=45_00):
    return await outbox.enqueue("payout", amount_cents=amount, subject_type="advance", subject_id="adv1",
                                user_id=user_id, destination={"type": "stripe_connect"}, idem_key=idem)


def test_live_rail_needs_approval(client, stripe, monkeypatch):
    monkeypatch.setattr(get_settings(), "payment_rails_provider", "stripe_connect")
    with pytest.raises(registry.ProviderUnavailable):
        registry.rails()
    monkeypatch.setattr(get_settings(), "finance_providers_approved", True)
    assert registry.rails().name == "stripe_connect"
    assert any("FINANCE_PROVIDERS_APPROVED" in p for p in get_settings().production_problems())  # production refuses


@pytest.fixture
def connect_rail(monkeypatch):
    monkeypatch.setattr(get_settings(), "payment_rails_provider", "stripe_connect")
    monkeypatch.setattr(get_settings(), "finance_providers_approved", True)


def test_payout_to_a_member_without_payouts_fails_readably_and_is_not_retried(client, freelancer, stripe, connect_rail):
    op = run(client, _payout, freelancer["id"])
    run(client, outbox.dispatch_due)
    done = run(client, outbox.operations.get, op["id"])
    assert done["status"] == "failed" and "hasn't connected" in done["last_error"]
    onboard(client, freelancer)
    op2 = run(client, _payout, freelancer["id"], "op-c2")
    run(client, outbox.dispatch_due)
    done = run(client, outbox.operations.get, op2["id"])
    assert done["status"] == "failed" and "can't receive payouts yet" in done["last_error"]
    assert not [p for p in stripe.posts if p[0] == "/transfers"]


def test_payout_becomes_a_transfer_with_the_operation_idempotency_key(client, freelancer, stripe, connect_rail):
    onboard(client, freelancer)
    enable_payouts(client, stripe)
    op = run(client, _payout, freelancer["id"])
    assert op["provider"] == "stripe_connect"
    counts = run(client, outbox.dispatch_due)
    assert counts["settled"] == 1
    path, form, idem = [p for p in stripe.posts if p[0] == "/transfers"][0]
    assert idem == "op-c1" and form["destination"] == "acct_1" and form["amount"] == "4500" and form["currency"] == "usd"
    done = run(client, outbox.operations.get, op["id"])
    assert done["status"] == "settled" and done["provider_ref"].startswith("tr_")
    # A reversal (a platform event) returns the operation.
    body = json.dumps({"id": "evt_rev", "type": "transfer.reversed",
                       "data": {"object": {"id": done["provider_ref"], "object": "transfer"}}}).encode()
    res = client.post("/api/payments/stripe/webhook", content=body, headers=signed(body))
    assert res.status_code == 200 and res.json()["status"] == "returned"
    assert run(client, outbox.operations.get, op["id"])["status"] == "returned"


def test_stripe_outages_are_retried_but_rejections_are_not(client, freelancer, stripe, connect_rail):
    onboard(client, freelancer)
    enable_payouts(client, stripe)
    stripe.fail_transfer = 503
    op = run(client, _payout, freelancer["id"])
    run(client, outbox.dispatch_due)
    assert run(client, outbox.operations.get, op["id"])["status"] == "queued"
    stripe.fail_transfer = 400
    op2 = run(client, _payout, freelancer["id"], "op-c9")
    run(client, outbox.dispatch_due)
    assert run(client, outbox.operations.get, op2["id"])["status"] == "failed"


def test_collections_are_refused_by_the_connect_rail(client, freelancer, stripe):
    from app.providers.base import RailResult
    result = run(client, connect.StripeConnectRails().submit, {"kind": "collection", "user_id": freelancer["id"]})
    assert isinstance(result, RailResult) and result.status == "failed" and not result.retryable


def test_destination_charges_are_optional(monkeypatch):
    import asyncio

    sent = {}

    async def fake_post(self, url, data=None, headers=None):
        sent.update(data)

        class R:
            status_code = 200

            def json(self):
                return {"id": "cs_1", "url": "https://checkout.stripe.com/x"}
        return R()

    import httpx
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    settings = get_settings()
    asyncio.run(stripe_api.create_checkout_session(
        settings, amount_cents=10_00, name="x", method="card", metadata={}, success_url="s", cancel_url="c",
        client_reference_id="u"))
    assert not any("transfer_data" in k for k in sent)
    asyncio.run(stripe_api.create_checkout_session(
        settings, amount_cents=10_00, name="x", method="card", metadata={}, success_url="s", cancel_url="c",
        client_reference_id="u", transfer_destination="acct_9", application_fee_cents=50))
    assert sent["payment_intent_data[transfer_data][destination]"] == "acct_9"
    assert sent["payment_intent_data[application_fee_amount]"] == "50"
    with pytest.raises(stripe_api.StripeError):
        asyncio.run(stripe_api.create_checkout_session(
            settings, amount_cents=10_00, name="x", method="card", metadata={}, success_url="s", cancel_url="c",
            client_reference_id="u", transfer_destination="acct_9", application_fee_cents=10_00))


def test_readiness_connect_checks(monkeypatch):
    from app.payments import readiness
    s = get_settings()
    monkeypatch.setattr(s, "stripe_connect_webhook_secret", None)
    checks = {c["id"]: c for c in readiness.connect_config_checks(s)}
    assert checks["connect_webhook_secret"]["status"] == "pass" and checks["connect_rails"]["status"] == "pass"
    monkeypatch.setattr(s, "payment_rails_provider", "stripe_connect")
    checks = {c["id"]: c for c in readiness.connect_config_checks(s)}
    assert checks["connect_webhook_secret"]["status"] == "fail" and checks["connect_rails"]["status"] == "fail"
    assert "transfer.reversed" in readiness.platform_events(s)
    monkeypatch.setattr(s, "stripe_webhook_secret", "whsec_same_secret_value_123")
    monkeypatch.setattr(s, "stripe_connect_webhook_secret", "whsec_same_secret_value_123")
    checks = {c["id"]: c for c in readiness.connect_config_checks(s)}
    assert checks["connect_webhook_secret"]["status"] == "fail" and "own" in checks["connect_webhook_secret"]["detail"]
    endpoint = readiness._connect_endpoint_checks(s, [{"url": "https://api.example.com/api/payments/stripe/connect-webhook",
                                                       "status": "enabled", "enabled_events": ["account.updated"]}])[0]
    assert endpoint["status"] == "fail" and "payout.paid" in endpoint["detail"]
