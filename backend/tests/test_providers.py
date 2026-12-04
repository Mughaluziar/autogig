"""Provider integration layer: the outbox of money movements, signed and de-duplicated webhooks, issuer card
authorizations, adapter selection that fails closed, and readiness."""
import json
import time

import pytest

from conftest import bearer, run, signup
from app import records
from app.capital import store as cstore
from app.config import Settings, get_settings
from app.providers import outbox, registry, webhooks
from app.providers.base import RailResult
from app.providers.simulated import SimulatedRails
from test_capital import freelancer, investor, key, make_order, owner, uid  # noqa: F401  (owner is a fixture)
from test_marketplace import fund_wallet

SECRET = "whsec_simulated_test_secret_123"


@pytest.fixture
def signed(monkeypatch):
    monkeypatch.setattr(get_settings(), "provider_webhook_secrets", f"simulated:{SECRET}")


def post_event(client, payload, *, secret=SECRET, timestamp=None, raw=None):
    body = raw if raw is not None else json.dumps(payload).encode()
    return client.post("/api/providers/webhooks/simulated", content=body,
                       headers={"X-Provider-Signature": webhooks.sign(secret, body, timestamp)})


async def _enqueue(idem="op-1", amount=100_00):
    return await outbox.enqueue("payout", amount_cents=amount, subject_type="test", subject_id="s1", user_id="u1",
                                destination={"type": "bank_account", "last4": "6789"}, idem_key=idem)


async def _get(op_id):
    return await outbox.operations.get(op_id)


# ------------------------------------------------------------------------------------------------------------ outbox
def test_outbox_records_each_operation_once_and_settles_on_dispatch(client):
    op = run(client, _enqueue)
    assert run(client, _enqueue)["id"] == op["id"]                              # idempotent on the key
    assert op["status"] == "queued" and op["provider"] == "simulated"
    counts = run(client, outbox.dispatch_due)
    assert counts["dispatched"] == 1 and counts["settled"] == 1
    done = run(client, _get, op["id"])
    assert done["status"] == "settled" and done["provider_ref"].startswith("sim_tr_") and done["attempts"] == 1
    assert [h["status"] for h in done["history"]] == ["queued", "submitting", "settled"]
    assert run(client, outbox.dispatch_due)["dispatched"] == 0                   # nothing sent twice


def test_settlement_event_must_match_the_operations_provider(client):
    registry.use("payment_rails", SimulatedRails(async_mode=True))
    op = run(client, _enqueue)
    run(client, outbox.dispatch_due)
    submitted = run(client, _get, op["id"])
    async def wrong_provider():
        return await outbox.apply_event("operation.settled", submitted["provider_ref"], {},
                                        provider="another_provider")
    assert run(client, wrong_provider) is None
    assert run(client, _get, op["id"])["status"] == "submitted"


class FlakyRails:
    name, live = "flaky", False

    def __init__(self, failures, retryable=True):
        self.failures, self.retryable, self.calls = failures, retryable, 0

    async def submit(self, operation):
        self.calls += 1
        if self.calls <= self.failures:
            return RailResult("failed", error="upstream timeout", retryable=self.retryable)
        return RailResult("settled", f"flaky_{self.calls}")


async def _due_now(op_id):
    op = await outbox.operations.get(op_id)
    return await outbox.operations.update(op_id, {"next_attempt_at": records.now()}, expect_version=op["version"])


def test_retryable_failures_back_off_then_fail_with_a_flag(client, owner):
    rails = FlakyRails(failures=99)
    registry.use("payment_rails", rails)
    op = run(client, _enqueue)
    run(client, outbox.dispatch_due)
    first = run(client, _get, op["id"])
    assert first["status"] == "queued" and first["last_error"] == "upstream timeout"
    assert records.aware(first["next_attempt_at"]) > records.now()               # backing off
    for _ in range(outbox.MAX_ATTEMPTS - 1):
        run(client, _due_now, op["id"])
        run(client, outbox.dispatch_due)
    failed = run(client, _get, op["id"])
    assert failed["status"] == "failed" and failed["attempts"] == outbox.MAX_ATTEMPTS and rails.calls == outbox.MAX_ATTEMPTS
    flags = client.get("/api/compliance/flags", headers=owner).json()
    assert [f["rule"] for f in flags] == ["provider.operation_failed"]
    registry.use("payment_rails", FlakyRails(failures=0))
    assert client.post(f"/api/compliance/providers/operations/{op['id']}/retry", headers=owner).json()["status"] == "queued"
    run(client, outbox.dispatch_due)
    assert run(client, _get, op["id"])["status"] == "settled"


def test_a_crashing_adapter_is_retried_and_a_dead_workers_lease_is_recovered(client):
    class Boom:
        name, live = "boom", False

        async def submit(self, operation):
            raise ConnectionError("reset by peer")
    registry.use("payment_rails", Boom())
    op = run(client, _enqueue)
    run(client, outbox.dispatch_due)
    assert run(client, _get, op["id"])["last_error"].startswith("ConnectionError")

    async def stuck():
        current = await outbox.operations.get(op["id"])
        return await outbox.operations.update(op["id"], {"status": "submitting",
                                                         "lease_until": records.now()}, expect_version=current["version"])
    run(client, stuck)
    registry.use("payment_rails", SimulatedRails())
    counts = run(client, outbox.dispatch_due)
    assert counts["leasesRecovered"] == 1 and run(client, _get, op["id"])["status"] == "settled"


# ---------------------------------------------------------------------------------------------------------- webhooks
def test_webhooks_are_refused_without_a_secret_or_a_valid_signature(client, owner, signed, monkeypatch):
    event = {"id": "evt_1", "type": "noop", "data": {}}
    assert post_event(client, event, secret="whsec_wrong_secret_value_00000").status_code == 401
    assert post_event(client, event, timestamp=int(time.time()) - 600).status_code == 401  # replay window
    assert client.post("/api/providers/webhooks/simulated", content=b"{}").status_code == 401
    flag = client.get("/api/compliance/flags", headers=owner).json()
    assert [f["rule"] for f in flag] == ["provider.bad_signature"] and flag[0]["occurrences"] == 3
    assert post_event(client, event).json() == {"status": "processed", "result": {"ignored": True}}
    assert post_event(client, event).json()["status"] == "duplicate"
    assert post_event(client, None, raw=b"not json").status_code == 400
    monkeypatch.setattr(get_settings(), "provider_webhook_secrets", "")
    assert post_event(client, event).status_code == 503


def test_async_settlement_and_bank_returns_arrive_by_webhook(client, owner, signed):
    registry.use("payment_rails", SimulatedRails(async_mode=True))
    op = run(client, _enqueue)
    run(client, outbox.dispatch_due)
    submitted = run(client, _get, op["id"])
    assert submitted["status"] == "submitted"
    ref = submitted["provider_ref"]
    settled = post_event(client, {"id": "evt_s", "type": "operation.settled", "data": {"reference": ref}}).json()
    assert settled["result"] == {"matched": True, "status": "settled"}
    returned = post_event(client, {"id": "evt_r", "type": "operation.returned",
                                   "data": {"reference": ref, "reason": "R03 no account"}}).json()
    assert returned["result"]["status"] == "returned"
    assert "provider.operation_returned" in [f["rule"] for f in client.get("/api/compliance/flags", headers=owner).json()]
    # Out of order: a late "settled" after the return changes nothing.
    late = post_event(client, {"id": "evt_s2", "type": "operation.settled", "data": {"reference": ref}}).json()
    assert late["result"]["status"] == "returned"


# --------------------------------------------------------------------------------------------- flows that use them
def test_early_payments_queue_a_payout_that_moving_to_the_balance_cancels(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    order = make_order(client, "fl@example.com")
    quote = client.post("/api/capital/advances/quote", headers=fl, json={"orderId": order["id"]}).json()
    adv = client.post(f"/api/capital/advances/{quote['id']}/accept", headers=fl, json={"acceptTerms": True}).json()
    ops = client.get("/api/compliance/providers", headers=owner).json()["recent"]
    assert [(o["kind"], o["amountCents"], o["status"], o["subject"]["id"]) for o in ops] == [
        ("payout", adv["principalCents"], "queued", adv["id"])]
    assert ops[0]["destination"] == {"type": "none", "note": "No verified bank account on file."}
    res = client.post("/api/banking/advance-payout", headers=fl, json={"advanceId": adv["id"], "currency": "usd"})
    assert res.status_code == 200, res.text
    assert client.get("/api/compliance/providers", headers=owner).json()["recent"][0]["status"] == "cancelled"

    order2 = make_order(client, "fl@example.com")
    quote2 = client.post("/api/capital/advances/quote", headers=fl, json={"orderId": order2["id"],
                                                                         "principalCents": 100_00}).json()
    adv2 = client.post(f"/api/capital/advances/{quote2['id']}/accept", headers=fl, json={"acceptTerms": True}).json()
    client.post("/api/compliance/providers/dispatch", headers=owner)
    late = client.post("/api/banking/advance-payout", headers=fl, json={"advanceId": adv2["id"], "currency": "usd"})
    assert late.status_code == 409 and "already sent" in late.json()["detail"]


def test_issuer_authorization_webhooks_use_the_cards_own_controls_and_balance(client, owner, signed):
    fl = freelancer(client, owner)
    fund_wallet(client, fl, 50_00)
    card = client.post("/api/banking/cards", headers=fl).json()
    assert "providerRef" not in card
    user_id = uid(client, "fl@example.com")
    ref = run(client, cstore.find, "debit_cards", {"user_id": user_id})[0]["provider_ref"]
    auth = {"card_reference": ref, "amount_cents": 20_00, "merchant": "Figma", "category": "software",
            "channel": "online", "authorization_id": "auth_1"}
    ok = post_event(client, {"id": "evt_a1", "type": "card.authorization.request", "data": auth}).json()
    assert ok["result"]["approved"] is True
    again = post_event(client, {"id": "evt_a1b", "type": "card.authorization.request", "data": auth}).json()
    assert again["result"]["transaction_id"] == ok["result"]["transaction_id"]    # same authorization, no double spend
    big = post_event(client, {"id": "evt_a2", "type": "card.authorization.request",
                              "data": {**auth, "amount_cents": 40_00, "authorization_id": "auth_2"}}).json()
    assert big["result"] == {**big["result"], "approved": False, "decline_reason": "insufficient_funds"}
    unknown = post_event(client, {"id": "evt_a3", "type": "card.authorization.request",
                                  "data": {**auth, "card_reference": "nope", "authorization_id": "auth_3"}}).json()
    assert unknown["result"] == {"approved": False, "decline_reason": "unknown_card"}
    assert client.get("/api/banking/overview", headers=fl).json()["balances"]["usdCents"] == 30_00


# ------------------------------------------------------------------------------------------- selection and readiness
def test_adapters_fail_closed_and_readiness_reports_what_is_missing(client, owner, monkeypatch):
    monkeypatch.setattr(get_settings(), "payment_rails_provider", "acmebank")
    with pytest.raises(registry.ProviderUnavailable, match="no adapter"):
        registry.rails()
    monkeypatch.setitem(registry.RAILS, "acmebank", SimulatedRails)
    with pytest.raises(registry.ProviderUnavailable, match="FINANCE_PROVIDERS_APPROVED"):
        registry.rails()
    view = client.get("/api/compliance/providers", headers=owner).json()["readiness"]
    rails = next(c for c in view["capabilities"] if c["capability"] == "payment_rails")
    assert rails["mode"] == "blocked" and {c["id"]: c["ok"] for c in rails["checks"]} == {
        "adapter": True, "approved": False, "webhook_secret": False}
    assert not view["allSimulated"]
    # Dispatch stops (operations wait) rather than sending through an unapproved provider.
    run(client, _enqueue)
    assert client.post("/api/compliance/providers/dispatch", headers=owner).json()["blocked"] is True


def test_production_refuses_unapproved_providers_and_single_person_control():
    base = {"environment": "production", "secret_key": "x" * 40}
    problems = Settings(**base, payment_rails_provider="acmebank", finance_dual_control=False).production_problems()
    assert any("FINANCE_DUAL_CONTROL" in p for p in problems)
    assert any("acmebank" in p and "FINANCE_PROVIDERS_APPROVED" in p for p in problems)
    assert any("FINANCE_PROVIDERS_APPROVED must remain false" in p
               for p in Settings(**base, finance_providers_approved=True).production_problems())


def test_operations_are_listed_for_staff_only(client, owner):
    member = bearer(signup(client, email="member@example.com")["token"])
    assert client.get("/api/compliance/providers", headers=member).status_code == 403
    assert client.post("/api/compliance/providers/dispatch", headers=member).status_code == 403
