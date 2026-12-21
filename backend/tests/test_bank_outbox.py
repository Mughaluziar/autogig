"""Bank deposits and withdrawals go through the provider outbox: processing until the rail settles, reversed when it
fails, returned when the bank sends it back; payouts that fail are credited back to the member; bank accounts carry
the provider's handle."""
import json

import pytest

from conftest import bearer, run, signup
from app.capital import ledger
from app.config import get_settings
from app.providers import outbox, registry, webhooks
from app.providers.base import RailResult
from app.providers.simulated import SimulatedRails
from test_capital import freelancer, investor, key, make_order, owner, uid  # noqa: F401
from test_marketplace import fund_wallet, verify_identity

SECRET = "whsec_simulated_test_secret_123"


@pytest.fixture
def signed(monkeypatch):
    monkeypatch.setattr(get_settings(), "provider_webhook_secrets", f"simulated:{SECRET}")


def post_event(client, payload):
    body = json.dumps(payload).encode()
    return client.post("/api/providers/webhooks/simulated", content=body,
                       headers={"X-Provider-Signature": webhooks.sign(SECRET, body)})


def wallet(client, email):
    return ledger.usd(run(client, ledger.balances), f"wallet:{uid(client, email)}")


def withdraw(client, headers, acct, cents, idem=None):
    return client.post("/api/banking/transfers", headers=headers, json={
        "kind": "withdraw", "amountCents": cents, "idempotencyKey": idem or key(), "bankAccountId": acct["id"]})


def op_for(client, transfer_id):
    return run(client, outbox.operations.find_one, {"idem_key": f"bank:{transfer_id}"})


def member(client, email="bank@example.com", cents=500_00):
    headers = bearer(signup(client, email=email)["token"])
    acct = fund_wallet(client, headers, cents)
    verify_identity(client, headers)
    return headers, acct


def test_simulated_rail_settles_at_once_and_records_the_operation(client):
    headers, acct = member(client)
    res = withdraw(client, headers, acct, 100_00)
    assert res.status_code == 200 and res.json()["transfer"]["status"] == "completed"
    op = op_for(client, res.json()["transfer"]["id"])
    assert op["kind"] == "payout" and op["status"] == "settled" and op["subject"]["type"] == "bank_transfer"
    assert op["destination"]["provider_ref"].startswith("sim_ba_")
    deposit = run(client, outbox.operations.find, {"kind": "collection", "subject.type": "bank_transfer"})
    assert len(deposit) == 1 and deposit[0]["status"] == "settled"
    assert wallet(client, "bank@example.com") == 400_00
    assert ledger.usd(run(client, ledger.balances), "clearing:bank_payouts") == 0


def test_async_withdrawal_stays_processing_until_the_webhook_settles_it(client, signed):
    headers, acct = member(client)
    registry.use("payment_rails", SimulatedRails(async_mode=True))
    res = withdraw(client, headers, acct, 100_00)
    transfer = res.json()["transfer"]
    assert transfer["status"] == "processing" and wallet(client, "bank@example.com") == 400_00   # held
    assert ledger.usd(run(client, ledger.balances), "clearing:bank_payouts") == 100_00
    ref = op_for(client, transfer["id"])["provider_ref"]
    post_event(client, {"id": "evt_1", "type": "operation.settled", "data": {"reference": ref}})
    done = [t for t in client.get("/api/banking/transfers", headers=headers).json() if t["id"] == transfer["id"]][0]
    assert done["status"] == "completed" and ledger.usd(run(client, ledger.balances), "clearing:bank_payouts") == 0

    # The bank returns it later: the money comes back to the balance and the member is told.
    post_event(client, {"id": "evt_2", "type": "operation.returned", "data": {"reference": ref, "reason": "R03"}})
    post_event(client, {"id": "evt_3", "type": "operation.returned", "data": {"reference": ref, "reason": "R03"}})
    returned = [t for t in client.get("/api/banking/transfers", headers=headers).json() if t["id"] == transfer["id"]][0]
    assert returned["status"] == "returned" and wallet(client, "bank@example.com") == 500_00
    titles = [n["title"] for n in client.get("/api/notifications", headers=headers).json()]
    assert "Bank transfer returned" in titles


def test_failed_withdrawal_is_reversed_and_frees_the_daily_limit(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "bank_daily_withdrawal_cents", 150_00)
    headers, acct = member(client)

    class Failing:
        name, live = "simulated", False

        async def submit(self, operation):
            return RailResult("failed", error="account closed")
    registry.use("payment_rails", Failing())
    res = withdraw(client, headers, acct, 100_00)
    assert res.json()["transfer"]["status"] == "failed" and wallet(client, "bank@example.com") == 500_00
    assert "Bank transfer failed" in [n["title"] for n in client.get("/api/notifications", headers=headers).json()]
    registry.use("payment_rails", None)
    failed_op = op_for(client, res.json()["transfer"]["id"])
    assert failed_op["reversed_at"]                                              # can't be retried into a double payout
    with pytest.raises(outbox.OutboxError):
        run(client, outbox.retry, {"id": "staff", "email": "s@example.com"}, failed_op["id"])
    assert withdraw(client, headers, acct, 100_00).status_code == 200            # the failed one didn't use the limit
    over = withdraw(client, headers, acct, 100_00)
    assert over.status_code == 409 and "a day" in over.json()["detail"]
    assert wallet(client, "bank@example.com") == 400_00


def test_async_deposit_reaches_the_balance_only_when_settled(client, signed):
    headers = bearer(signup(client, email="dep@example.com")["token"])
    registry.use("payment_rails", SimulatedRails(async_mode=True))
    acct = client.post("/api/banking/accounts", headers=headers, json={
        "holder": "Test Person", "routing": "021000021", "accountNumber": "000123456789", "kind": "checking"}).json()
    client.post(f"/api/banking/accounts/{acct['id']}/verify", headers=headers, json={"amounts": acct["simulatedDeposits"]})
    res = client.post("/api/banking/transfers", headers=headers, json={
        "kind": "deposit", "amountCents": 200_00, "idempotencyKey": key(), "bankAccountId": acct["id"]})
    transfer = res.json()["transfer"]
    assert transfer["status"] == "processing" and wallet(client, "dep@example.com") == 0
    ref = op_for(client, transfer["id"])["provider_ref"]
    post_event(client, {"id": "evt_d1", "type": "operation.settled", "data": {"reference": ref}})
    assert wallet(client, "dep@example.com") == 200_00


def test_withdrawal_needs_verified_identity_with_requirements(client):
    headers = bearer(signup(client, email="nokyc@example.com")["token"])
    acct = fund_wallet(client, headers, 100_00)
    res = withdraw(client, headers, acct, 10_00)
    assert res.status_code == 403 and res.json()["requires"] == ["identity"] and res.json()["levelNeeded"] == 2


def test_failed_early_payment_payout_is_credited_to_the_balance_and_cannot_be_retried(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    order = make_order(client, "fl@example.com")
    quote = client.post("/api/capital/advances/quote", headers=fl, json={"orderId": order["id"]}).json()
    adv = client.post(f"/api/capital/advances/{quote['id']}/accept", headers=fl, json={"acceptTerms": True}).json()

    class Failing:
        name, live = "simulated", False

        async def submit(self, operation):
            return RailResult("failed", error="invalid account")
    registry.use("payment_rails", Failing())
    run(client, outbox.dispatch_due)
    op = run(client, outbox.operations.find_one, {"idem_key": f"advance:{adv['id']}:payout"})
    assert op["status"] == "failed" and op["reversed_at"] and op["effects_pending"] is False
    assert wallet(client, "fl@example.com") == adv["principalCents"]
    assert ledger.usd(run(client, ledger.balances), outbox.PAYOUT_RETURNS) == -adv["principalCents"]
    assert "Payout couldn't reach your bank" in [n["title"] for n in client.get("/api/notifications", headers=fl).json()]
    retry = client.post(f"/api/compliance/providers/operations/{op['id']}/retry", headers=owner)
    assert retry.status_code == 409 and "reversed" in retry.json()["detail"]
    run(client, outbox.dispatch_due)                                    # reconciliation changes nothing more
    assert wallet(client, "fl@example.com") == adv["principalCents"]


def test_withdrawal_interrupted_after_the_hold_is_resumed_by_the_jobs(client, monkeypatch):
    """The process dies after the money is held but before it is queued: the next job run finishes it, once."""
    from datetime import timedelta

    from app.capital import banking, store
    headers, acct = member(client)

    async def die(*args, **kwargs):
        raise RuntimeError("process died")

    with monkeypatch.context() as m:
        m.setattr(outbox, "enqueue", die)
        assert withdraw(client, headers, acct, 100_00, idem="interrupted-0001").status_code == 500
    stuck = run(client, store.find, "bank_transfers", {"idem": "interrupted-0001"})[0]
    assert wallet(client, "bank@example.com") == 400_00 and stuck["status"] != "completed"
    assert run(client, banking.resume_pending_transfers) == 0                  # too recent: a request may still own it
    later = store.now() + timedelta(minutes=10)
    assert run(client, banking.resume_pending_transfers, later) == 1
    assert run(client, banking.resume_pending_transfers, later) == 0
    assert run(client, store.get, "bank_transfers", stuck["id"])["status"] == "completed"
    assert wallet(client, "bank@example.com") == 400_00
    assert ledger.usd(run(client, ledger.balances), "clearing:bank_payouts") == 0


def _interrupted(client, monkeypatch, headers, acct, idem):
    """The process dies after the hold, before the status is written: the record is still `posting`."""
    from app.capital import banking, store

    async def die(*args, **kwargs):
        raise RuntimeError("process died")

    with monkeypatch.context() as m:
        m.setattr(banking, "_update", die)
        assert withdraw(client, headers, acct, 100_00, idem=idem).status_code == 500
    return run(client, store.find, "bank_transfers", {"idem": idem})[0]


def test_withdrawal_stuck_before_its_status_was_written_is_resumed(client, monkeypatch):
    from datetime import timedelta

    from app.capital import banking, store
    headers, acct = member(client)
    stuck = _interrupted(client, monkeypatch, headers, acct, "interrupted-0002")
    assert stuck["status"] == "posting" and wallet(client, "bank@example.com") == 400_00
    assert run(client, banking.resume_pending_transfers, store.now() + timedelta(minutes=10)) == 1
    assert run(client, store.get, "bank_transfers", stuck["id"])["status"] == "completed"
    assert wallet(client, "bank@example.com") == 400_00
    assert ledger.usd(run(client, ledger.balances), "clearing:bank_payouts") == 0


def test_transfer_booked_by_the_previous_release_is_not_paid_twice(client, monkeypatch):
    from datetime import timedelta

    from app.capital import banking, market, store
    headers, acct = member(client)

    async def die(*args, **kwargs):
        raise RuntimeError("process died")

    with monkeypatch.context() as m:
        m.setattr(banking, "_start_bank_transfer", die)
        assert withdraw(client, headers, acct, 100_00, idem="old-release-0001").status_code == 500
    stuck = run(client, store.find, "bank_transfers", {"idem": "old-release-0001"})[0]
    lines = [ledger.line(market.wallet(stuck["user_id"]), -100_00), ledger.line("external:bank", 100_00)]
    run(client, lambda: ledger.post("bank_withdraw", lines, memo="old release", idem=f"bank:{stuck['id']}"))
    assert run(client, banking.resume_pending_transfers, store.now() + timedelta(minutes=10)) == 1
    assert run(client, store.get, "bank_transfers", stuck["id"])["status"] == "completed"
    assert wallet(client, "bank@example.com") == 400_00
    assert not run(client, outbox.operations.find_one, {"idem_key": f"bank:{stuck['id']}"})


def test_transfer_that_never_moved_money_is_closed_not_run(client, monkeypatch):
    from datetime import timedelta

    from app.capital import banking, store
    headers, acct = member(client)

    async def die(*args, **kwargs):
        raise RuntimeError("process died")

    with monkeypatch.context() as m:
        m.setattr(banking, "_start_bank_transfer", die)
        assert withdraw(client, headers, acct, 100_00, idem="never-moved-0001").status_code == 500
    stuck = run(client, store.find, "bank_transfers", {"idem": "never-moved-0001"})[0]
    assert run(client, banking.resume_pending_transfers, store.now() + timedelta(minutes=10)) == 1
    assert run(client, store.get, "bank_transfers", stuck["id"])["status"] == "failed"
    assert wallet(client, "bank@example.com") == 500_00
    assert not run(client, outbox.operations.find_one, {"idem_key": f"bank:{stuck['id']}"})
