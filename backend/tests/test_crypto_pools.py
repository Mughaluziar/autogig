"""Crypto investment pools (simulated USDC): deposits from the USDC balance and from a linked wallet with simulated
confirmations; the withdrawal queue (approval, notice period, liquidity, first-in first-out); allocations that realise
income or losses; investor payouts declared from realised income and approved by a second person. The books balance,
and every pool balances on its own, after every flow."""
from datetime import timedelta

import pytest

from conftest import bearer, run, signup
from app import datarights, db
from app.capital import crypto_pools as cp, ledger, treasury
from test_capital import assert_books_balance, key, owner, uid, verify  # noqa: F401
from test_compliance_core import staff
from test_marketplace import fund_wallet

POOL, NOTICE_POOL = "early_pay_usdc", "marketplace_usdc"
WALLET = "0x" + "ab" * 20


class Clock:
    def __init__(self):
        self.offset = timedelta(0)

    def advance(self, **kw):
        self.offset += timedelta(**kw)


@pytest.fixture
def clock(monkeypatch):
    c, real = Clock(), cp._now
    monkeypatch.setattr(cp, "_now", lambda: real() + c.offset)
    return c


def investor(client, owner, email, usdc_cents=0):
    headers = bearer(signup(client, email=email, role="investor")["token"])
    verify(client, owner, headers, email, roles=("investor",))
    if usdc_cents:
        fund_wallet(client, headers, usdc_cents)
        res = client.post("/api/banking/transfers", headers=headers,
                          json={"kind": "to_usdc", "amountCents": usdc_cents, "idempotencyKey": key()})
        assert res.status_code == 200, res.text
    return headers


def link_wallet(client, headers, address=WALLET):
    res = client.post("/api/banking/crypto/addresses", headers=headers,
                      json={"label": "My Base wallet", "address": address, "source": "manual"})
    assert res.status_code == 200, res.text
    return res.json()["id"]


def deposit(client, headers, cents, pool=POOL, *, source="usdc_balance", wallet_id=None, accept=True, idem=None):
    return client.post(f"/api/crypto-pools/{pool}/deposits", headers=headers, json={
        "amountCents": cents, "source": source, "walletId": wallet_id, "acceptTerms": accept,
        "idempotencyKey": idem or key()})


def withdraw(client, headers, cents=None, pool=POOL, *, destination="usdc_balance", wallet_id=None, everything=False):
    body = {"destination": destination, "walletId": wallet_id, "idempotencyKey": key()}
    body |= {"all": True} if everything else {"amountCents": cents}
    return client.post(f"/api/crypto-pools/{pool}/withdrawals", headers=headers, json=body)


def detail(client, headers, pool=POOL):
    res = client.get(f"/api/crypto-pools/{pool}", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def usdc(client, headers):
    return client.get("/api/crypto-pools", headers=headers).json()["balances"]["usdcCents"]


def deploy(client, owner, cents, pool=POOL, program="early_payments"):
    res = client.post(f"/api/crypto-pools/admin/{pool}/allocations", headers=owner,
                      json={"amountCents": cents, "program": program, "note": "test"})
    return res


def settle(client, owner, allocation_id, returned):
    res = client.post(f"/api/crypto-pools/admin/allocations/{allocation_id}/settle", headers=owner,
                      json={"returnedCents": returned})
    assert res.status_code == 200, res.text
    return res.json()


def earn(client, owner, principal, returned, pool=POOL, program="early_payments"):
    """Realise `returned - principal` of income (or a loss) through a deployment that comes back."""
    res = deploy(client, owner, principal, pool, program)
    assert res.status_code == 200, res.text
    return settle(client, owner, res.json()["id"], returned)


def decide(client, headers, approval_id, approve=True, note=""):
    return client.post(f"/api/compliance/approvals/{approval_id}/decision", headers=headers,
                       json={"approve": approve, "note": note})


def assert_pool_books(client):
    assert_books_balance(client)
    bal = run(client, ledger.balances)
    for slug in cp._SPECS:
        assert sum(v for a, v in bal.get("USD", {}).items() if a.startswith(f"cpool:{slug}:")) == 0, slug
        assert cp.liquid_cents(bal, slug) >= 0
    assert sum(bal.get(cp.SHARE_UNIT, {}).values()) == 0
    failing = [c for c in run(client, cp.integrity) if not c["ok"]]
    failing += [c for c in run(client, treasury.overview)["checks"] if not c["ok"]]
    assert not failing, failing


# ---------------------------------------------------------------------------------------------------------- deposits
def test_depositing_needs_a_verified_investor_and_the_pools_risk_disclosure(client, owner):
    stranger = bearer(signup(client, email="new@example.com", role="investor")["token"])
    res = deposit(client, stranger, 500_00)
    assert res.status_code == 403 and "Identity verification isn't complete." in res.json()["reasons"]

    inv = investor(client, owner, "inv@example.com", 2_000_00)
    res = deposit(client, inv, 500_00, accept=False)
    assert res.status_code == 422 and "risk disclosure" in res.json()["detail"]
    assert deposit(client, inv, 99_00).status_code == 422  # below the pool minimum
    first = deposit(client, inv, 500_00)
    assert first.status_code == 200 and first.json()["status"] == "credited", first.text
    assert deposit(client, inv, 100_00, accept=False).status_code == 200  # accepted once per pool
    assert detail(client, inv)["position"]["termsAcceptedAt"]

    paused = client.post(f"/api/crypto-pools/admin/{POOL}/status", headers=owner, json={"status": "paused"})
    assert paused.status_code == 200 and paused.json()["status"] == "paused"
    assert deposit(client, inv, 100_00).status_code == 409
    assert client.post(f"/api/crypto-pools/admin/{POOL}/status", headers=inv, json={"status": "open"}).status_code == 403
    assert client.get("/api/crypto-pools/admin/overview", headers=inv).status_code == 403
    assert_pool_books(client)


def test_balance_deposits_mint_shares_at_nav_and_are_idempotent(client, owner):
    a = investor(client, owner, "a@example.com", 1_000_00)
    idem = key()
    first = deposit(client, a, 1_000_00, idem=idem).json()
    again = deposit(client, a, 1_000_00, idem=idem).json()
    assert again["id"] == first["id"] and usdc(client, a) == 0
    pos = detail(client, a)["position"]
    assert pos["valueCents"] == 1_000_00 and pos["shares"] == 1000 and pos["depositedCents"] == 1_000_00

    earn(client, owner, 500_00, 600_00)  # 100 USDC of realised income: NAV 1,100
    pool = detail(client, a)["pool"]
    assert pool["navCents"] == 1_100_00 and pool["sharePriceCents"] == 110 and pool["incomeCents"] == 100_00

    b = investor(client, owner, "b@example.com", 1_100_00)
    deposit(client, b, 1_100_00)
    assert detail(client, b)["position"]["shares"] == 1000  # bought at 1.10
    assert detail(client, a)["position"]["gainCents"] == 100_00

    broke = deposit(client, b, 500_00)
    assert broke.status_code == 409 and "Not enough USDC" in broke.json()["detail"]
    failed = client.get("/api/crypto-pools/activity", headers=b).json()["deposits"][0]
    assert failed["status"] == "failed"
    rows = client.get("/api/banking/transactions?category=investing", headers=a).json()["rows"]
    assert [r["kind"] for r in rows] == ["cpool_deposit"] and rows[0]["usdcCents"] == -1_000_00
    assert_pool_books(client)


def test_a_wallet_deposit_is_credited_only_after_its_simulated_confirmations(client, owner, clock):
    inv = investor(client, owner, "inv@example.com")
    assert deposit(client, inv, 300_00, source="linked_wallet", wallet_id="nope").status_code == 404
    wallet = link_wallet(client, inv)
    rec = deposit(client, inv, 300_00, source="linked_wallet", wallet_id=wallet).json()
    assert rec["status"] == "confirming" and rec["confirmations"] == 0 and rec["confirmationsRequired"] == 3
    assert rec["txHash"].startswith("0x") and len(rec["txHash"]) == 66 and rec["wallet"]["address"] == WALLET
    assert not [e for e in run(client, ledger.entries) if e["kind"] == "cpool_deposit"]

    clock.advance(seconds=cp.CONFIRMATION_SECONDS)
    data = detail(client, inv)
    assert data["activity"]["deposits"][0]["confirmations"] == 1 and data["position"]["valueCents"] == 0

    clock.advance(seconds=2 * cp.CONFIRMATION_SECONDS)
    data = detail(client, inv)
    assert data["activity"]["deposits"][0]["status"] == "credited"
    assert data["position"]["valueCents"] == 300_00
    entry = next(e for e in run(client, ledger.entries) if e["kind"] == "cpool_deposit")
    assert {"account": "external:chain", "unit": "USD", "amount": -300_00} in entry["lines"]
    assert_pool_books(client)


# ------------------------------------------------------------------------------------------------------- withdrawals
def test_small_withdrawals_are_paid_at_once_and_wallet_sends_confirm(client, owner, clock):
    inv = investor(client, owner, "inv@example.com", 1_000_00)
    deposit(client, inv, 1_000_00)
    paid = withdraw(client, inv, 250_00).json()
    assert paid["status"] == "completed" and paid["paidCents"] == 250_00 and usdc(client, inv) == 250_00

    wallet = link_wallet(client, inv)
    sent = withdraw(client, inv, destination="linked_wallet", wallet_id=wallet, everything=True).json()
    assert sent["status"] == "sending" and sent["paidCents"] == 750_00 and sent["txHash"].startswith("0x")
    clock.advance(seconds=cp.CONFIRMATIONS * cp.CONFIRMATION_SECONDS)
    data = detail(client, inv)
    assert data["activity"]["withdrawals"][0]["status"] == "completed"
    assert data["position"]["shares"] == 0 and data["position"]["withdrawnCents"] == 1_000_00
    assert withdraw(client, inv, 10_00).status_code == 409  # nothing left
    assert_pool_books(client)


def test_large_withdrawals_wait_for_a_compliance_decision(client, owner):
    inv = investor(client, owner, "inv@example.com", 20_000_00)
    deposit(client, inv, 20_000_00)
    big = withdraw(client, inv, 12_000_00).json()
    assert big["status"] == "pending_approval" and big["approvalId"]
    assert withdraw(client, inv, 100_00).status_code == 409  # one open withdrawal per pool
    queue = client.get("/api/compliance/approvals", headers=owner).json()
    assert [(a["kind"], a["amountCents"], a["required"]) for a in queue] == [("pool_withdrawal", 12_000_00, 1)]
    assert decide(client, inv, big["approvalId"]).status_code == 403  # nobody decides their own case

    assert decide(client, owner, big["approvalId"]).json()["status"] == "executed"
    assert detail(client, inv)["activity"]["withdrawals"][0]["status"] == "completed"
    assert usdc(client, inv) == 12_000_00

    again = withdraw(client, inv, 8_000_00).json()  # under the 10,000 threshold: paid at once
    assert again["status"] == "completed"
    deposit(client, inv, 11_000_00)
    held = withdraw(client, inv, 10_000_00).json()
    assert decide(client, owner, held["approvalId"], approve=False).status_code == 422  # a rejection needs a reason
    assert decide(client, owner, held["approvalId"], approve=False, note="Source of funds unclear").status_code == 200
    rejected = detail(client, inv)
    assert rejected["activity"]["withdrawals"][0]["status"] == "rejected"
    assert rejected["activity"]["withdrawals"][0]["declineNote"] == "Source of funds unclear"
    assert rejected["position"]["valueCents"] == 11_000_00

    cancel_me = withdraw(client, inv, 10_500_00).json()
    res = client.post(f"/api/crypto-pools/withdrawals/{cancel_me['id']}/cancel", headers=inv)
    assert res.status_code == 200 and res.json()["status"] == "cancelled"
    approval = client.get(f"/api/compliance/approvals/{cancel_me['approvalId']}", headers=owner).json()
    assert approval["status"] == "cancelled"
    assert_pool_books(client)


def test_withdrawals_wait_for_liquidity_first_in_first_out(client, owner):
    a = investor(client, owner, "a@example.com", 1_000_00)
    b = investor(client, owner, "b@example.com", 1_000_00)
    deposit(client, a, 1_000_00)
    deposit(client, b, 1_000_00)
    out = deploy(client, owner, 1_800_00).json()
    assert deploy(client, owner, 300_00).status_code == 409  # only 200 is liquid

    first = withdraw(client, a, 500_00).json()
    assert first["status"] == "queued" and first["waitingReason"] == "liquidity"
    second = withdraw(client, b, 100_00).json()
    assert second["status"] == "queued"  # 100 would fit, but it doesn't jump the queue

    settle(client, owner, out["id"], 1_900_00)  # capital back with 100 of income: the queue is paid in order
    statuses = [detail(client, h)["activity"]["withdrawals"][0] for h in (a, b)]
    assert [(w["status"], w["paidCents"]) for w in statuses] == [("completed", 500_00), ("completed", 100_00)]
    assert usdc(client, a) == 500_00 and usdc(client, b) == 100_00
    assert_pool_books(client)


def test_a_notice_period_holds_withdrawals_until_it_ends(client, owner, clock):
    inv = investor(client, owner, "inv@example.com", 1_000_00)
    deposit(client, inv, 1_000_00, NOTICE_POOL)
    rec = withdraw(client, inv, 300_00, NOTICE_POOL).json()
    assert rec["status"] == "queued" and not rec.get("waitingReason")
    clock.advance(hours=71)
    assert detail(client, inv, NOTICE_POOL)["activity"]["withdrawals"][0]["status"] == "queued"
    clock.advance(hours=1, seconds=1)
    assert detail(client, inv, NOTICE_POOL)["activity"]["withdrawals"][0]["status"] == "completed"
    assert usdc(client, inv) == 300_00
    assert_pool_books(client)


def test_run_jobs_finishes_a_withdrawal_interrupted_after_it_was_posted(client, owner, clock, monkeypatch):
    inv = investor(client, owner, "inv@example.com", 1_000_00)
    deposit(client, inv, 1_000_00, NOTICE_POOL)
    withdraw(client, inv, 400_00, NOTICE_POOL)
    clock.advance(hours=73)
    real_move = cp._move

    async def crash_when_completing(coll, record, fields, **kw):
        if fields.get("status") == "completed":
            raise RuntimeError("process stopped")
        return await real_move(coll, record, fields, **kw)

    monkeypatch.setattr(cp, "_move", crash_when_completing)
    with pytest.raises(RuntimeError):
        run(client, cp.process_queue, NOTICE_POOL)
    monkeypatch.setattr(cp, "_move", real_move)
    stuck = run(client, cp.withdrawals.find, {"status": "paying"})
    assert len(stuck) == 1

    monkeypatch.setattr(cp, "STALE_SECONDS", -1)
    run(client, cp.run_jobs)
    run(client, cp.run_jobs)
    assert run(client, cp.withdrawals.get, stuck[0]["id"])["status"] == "completed"
    assert len([e for e in run(client, ledger.entries) if e["kind"] == "cpool_withdrawal"]) == 1
    assert usdc(client, inv) == 400_00
    assert_pool_books(client)


# ----------------------------------------------------------------------------------------------------------- payouts
def test_payouts_come_from_realised_income_pro_rata_with_a_second_persons_approval(client, owner):
    a = investor(client, owner, "a@example.com", 1_000_00)
    b = investor(client, owner, "b@example.com", 2_000_00)
    deposit(client, a, 1_000_00)
    deposit(client, b, 2_000_00)
    assert client.put(f"/api/crypto-pools/{POOL}/preference", headers=b,
                      json={"payoutPreference": "reinvest"}).status_code == 200
    finance = staff(client, owner, "finance@example.com", ["finance_admin"])

    declare = lambda cents, who=finance: client.post(  # noqa: E731
        f"/api/crypto-pools/admin/{POOL}/payouts", headers=who, json={"amountCents": cents, "period": "November 2026"})
    assert declare(100_00).status_code == 409  # no realised income yet: never from capital
    earn(client, owner, 3_000_00, 3_150_00)
    assert declare(200_00).status_code == 409  # more than the 150 realised
    preview = client.post(f"/api/crypto-pools/admin/{POOL}/payouts/preview", headers=finance,
                          json={"amountCents": 100_00}).json()
    assert preview["holders"] == 2 and preview["problems"] == [] and preview["undistributedCents"] == 150_00

    payout = declare(100_00).json()
    assert payout["status"] == "pending_approval" and payout["period"] == "November 2026"
    assert [(x["amountCents"], x["preference"]) for x in payout["allocations"]] == [(66_67, "reinvest"),
                                                                                  (33_33, "usdc_balance")]
    pool = detail(client, a)["pool"]
    assert pool["payableCents"] == 100_00 and pool["navCents"] == 3_050_00  # set aside at the record date
    assert declare(10_00).status_code == 409  # one payout in progress per pool
    assert decide(client, finance, payout["approvalId"]).status_code == 403  # no approval permission

    assert decide(client, owner, payout["approvalId"]).json()["status"] == "executed"
    assert usdc(client, a) == 33_33
    pa, pb = detail(client, a)["position"], detail(client, b)["position"]
    assert pa["payoutsCents"] == 33_33 and pb["payoutsCents"] == 0 and pb["reinvestedCents"] == 66_67
    # B kept 2/3 of the 150 income by reinvesting its 66.67; A took 33.33 as cash (computed independently)
    assert pb["valueCents"] == 2_100_00 and pa["valueCents"] == 1_016_66
    received = client.get("/api/crypto-pools/activity", headers=a).json()["payouts"]
    assert [(p["period"], p["amountCents"], p["reinvested"]) for p in received] == [("November 2026", 33_33, False)]
    assert detail(client, a)["pool"]["payouts"][0]["totalCents"] == 100_00

    # The person who declares a payout can't also approve it; a rejection reverses it.
    second = declare(20_00, owner).json()
    assert decide(client, owner, second["approvalId"]).status_code == 403
    officer = staff(client, owner, "officer@example.com", ["compliance_officer"])
    assert decide(client, officer, second["approvalId"], approve=False, note="Wait for the quarter").status_code == 200
    pool = detail(client, a)["pool"]
    assert pool["payableCents"] == 0 and pool["distributedCents"] == 100_00 and pool["undistributedCents"] == 50_00
    assert_pool_books(client)


def test_a_withdrawal_takes_its_share_of_undistributed_income_so_a_payout_never_returns_capital(client, owner):
    a = investor(client, owner, "a@example.com", 1_000_00)
    b = investor(client, owner, "b@example.com", 1_000_00)
    deposit(client, a, 1_000_00)
    deposit(client, b, 1_000_00)
    earn(client, owner, 2_000_00, 2_100_00)  # 100 of income: 50 belongs to each holder
    paid = withdraw(client, a, everything=True).json()
    assert paid["status"] == "completed" and paid["paidCents"] == 1_050_00  # A's 50 left with A
    pool = detail(client, b)["pool"]
    assert pool["incomeCents"] == 100_00 and pool["withdrawnIncomeCents"] == 50_00 and pool["undistributedCents"] == 50_00

    declare = lambda cents: client.post(  # noqa: E731
        f"/api/crypto-pools/admin/{POOL}/payouts", headers=owner, json={"amountCents": cents, "period": "December 2026"})
    assert declare(50_01).status_code == 409  # B's 50 is all that is left to pay
    payout = declare(50_00).json()
    officer = staff(client, owner, "officer@example.com", ["compliance_officer"])
    assert decide(client, officer, payout["approvalId"]).json()["status"] == "executed"
    data = detail(client, b)
    assert data["position"]["payoutsCents"] == 50_00 and data["position"]["valueCents"] == 1_000_00
    assert data["pool"]["sharePriceCents"] == 100 and data["pool"]["undistributedCents"] == 0  # B's capital untouched
    assert_pool_books(client)


def test_a_withdrawal_takes_its_share_of_net_losses_with_it(client, owner):
    a = investor(client, owner, "a@example.com", 1_000_00)
    b = investor(client, owner, "b@example.com", 1_000_00)
    deposit(client, a, 1_000_00)
    deposit(client, b, 1_000_00)
    earn(client, owner, 2_000_00, 1_900_00)  # a 100 loss: 50 each
    assert withdraw(client, a, everything=True).json()["paidCents"] == 950_00
    assert detail(client, b)["pool"]["undistributedCents"] == -50_00  # only B's half of the loss stays
    earn(client, owner, 950_00, 1_030_00)  # 80 of income: the first 50 makes good B's loss
    assert detail(client, b)["pool"]["undistributedCents"] == 30_00
    declare = lambda cents: client.post(  # noqa: E731
        f"/api/crypto-pools/admin/{POOL}/payouts", headers=owner, json={"amountCents": cents, "period": "December 2026"})
    assert declare(30_01).status_code == 409
    assert declare(30_00).status_code == 200
    assert_pool_books(client)


def test_withdrawals_cannot_spend_cash_set_aside_for_a_payout(client, owner):
    inv = investor(client, owner, "inv@example.com", 1_000_00)
    deposit(client, inv, 1_000_00)
    earn(client, owner, 1_000_00, 1_100_00)
    out = deploy(client, owner, 1_000_00).json()  # 100 liquid left
    finance = staff(client, owner, "finance@example.com", ["finance_admin"])
    payout = client.post(f"/api/crypto-pools/admin/{POOL}/payouts", headers=finance,
                         json={"amountCents": 100_00, "period": "Q4"}).json()
    waiting = withdraw(client, inv, 50_00).json()
    assert waiting["status"] == "queued" and waiting["waitingReason"] == "liquidity"
    assert decide(client, owner, payout["approvalId"]).json()["status"] == "executed"
    assert usdc(client, inv) == 100_00
    settle(client, owner, out["id"], 1_000_00)
    assert detail(client, inv)["activity"]["withdrawals"][0]["status"] == "completed"
    assert usdc(client, inv) == 150_00
    assert_pool_books(client)


def test_a_loss_is_shared_by_holders_and_shown_in_their_gain(client, owner):
    inv = investor(client, owner, "inv@example.com", 2_000_00)
    deposit(client, inv, 2_000_00)
    earn(client, owner, 1_000_00, 800_00)  # 200 written off
    pool = detail(client, inv)["pool"]
    assert pool["lossesCents"] == 200_00 and pool["navCents"] == 1_800_00 and pool["undistributedCents"] == -200_00
    assert detail(client, inv)["position"]["gainCents"] == -200_00
    finance = staff(client, owner, "finance@example.com", ["finance_admin"])
    assert client.post(f"/api/crypto-pools/admin/{POOL}/payouts", headers=finance,
                       json={"amountCents": 1_00}).status_code == 409
    assert_pool_books(client)


# ------------------------------------------------------------------------------------------------- reporting, rights
def test_treasury_lists_pool_accounts_by_name_and_holders_only_in_aggregate(client, owner):
    inv = investor(client, owner, "inv@example.com", 500_00)
    deposit(client, inv, 500_00)
    report = run(client, treasury.overview)
    groups = {(g["key"], g["unit"]): g for g in report["groups"]}
    assert [a["account"] for a in groups[("cpool", "USD")]["accounts"]] == [
        "cpool:early_pay_usdc:capital", "cpool:early_pay_usdc:cash"]
    shares = groups[("cpshares", cp.SHARE_UNIT)]
    assert [a["account"] for a in shares["accounts"]] == ["cpshares:early_pay_usdc:issued"]
    assert shares["aggregate"]["count"] == 1 and uid(client, "inv@example.com") not in str(report)
    integrity = client.get("/api/compliance/ledger-integrity", headers=owner).json()
    assert {"crypto_pools_balanced", "crypto_pools_payable", "crypto_pools_liquid"} <= {c["key"] for c in integrity["checks"]}
    assert integrity["ok"]


def test_holding_pool_shares_blocks_account_deletion(client, owner):
    inv = investor(client, owner, "inv@example.com", 500_00)
    deposit(client, inv, 500_00)
    user = run(client, db.find_user, "inv@example.com")
    assert any("crypto pool" in b for b in run(client, datarights.blockers, user))
    withdraw(client, inv, everything=True)
    assert not any("crypto pool" in b for b in run(client, datarights.blockers, user))
