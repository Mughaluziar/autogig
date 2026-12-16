"""Limits that several writers can reach at once: the liquidity facility's draw limits and a sponsored program's budget."""
import asyncio

from conftest import run
from app.capital import ledger as capital_ledger
from app.compliance.permissions import SYSTEM
from app.protection import ledger, liquidity, sponsored, store
from protection_helpers import approve, consent, key, officer, ops, seed_pool
from test_capital import owner  # noqa: F401  (fixture)
from test_protection_center import give_income, setup_member


async def _pending(amount: int) -> dict:
    fac = await liquidity.facility()
    return await store.allocations.insert({
        "facility_id": fac["id"], "pool": fac["pool"], "program": liquidity.PROGRAM, "principal_cents": amount,
        "status": "deploying", "note": "", "settlement": "simulated", "requested_by": {"id": "t", "email": ""}})


def test_draws_executing_together_stay_within_the_limits(client, owner):
    seed_pool(client, 100_000_00)   # 25% of NAV: room for one 20,000 draw, not two
    ops(client, owner)

    async def both():
        a, b = await _pending(20_000_00), await _pending(20_000_00)
        return await asyncio.gather(liquidity._finish_draw(a, SYSTEM), liquidity._finish_draw(b, SYSTEM), return_exceptions=True)

    results = run(client, both)
    assert sum(isinstance(r, dict) and r["status"] == "deployed" for r in results) == 1
    bal = run(client, capital_ledger.balances)
    assert -capital_ledger.usd(bal, "bridge:facility") == 20_000_00 == capital_ledger.usd(bal, "cpool:early_pay_usdc:deployed")


def test_one_draw_finished_twice_at_once_moves_money_once(client, owner):
    seed_pool(client, 1_000_000_00)
    ops(client, owner)

    async def twice():
        rec = await _pending(20_000_00)
        return await asyncio.gather(liquidity._finish_draw(rec, SYSTEM), liquidity._finish_draw(rec, SYSTEM))

    assert [r["status"] for r in run(client, twice)] == ["deployed", "deployed"]
    assert -capital_ledger.usd(run(client, capital_ledger.balances), "bridge:facility") == 20_000_00


def test_overlapping_sponsored_runs_stay_within_the_monthly_budget(client, owner, monkeypatch):
    admin = ops(client, owner)
    program = client.post("/api/protection/admin/sponsored", headers=admin, json={
        "name": "Accident cover", "productId": "sandbox_carrier:occ", "option": "basic",
        "minVerifiedCents90d": 1_000_00, "monthlyBudgetCents": 1_000_00}).json()
    approve(client, owner, program["approvalId"])
    approve(client, officer(client, owner), program["approvalId"])
    give_income(monkeypatch, {0: 1_500_00})
    premium = 0
    for email in ("one@example.com", "two@example.com"):
        fl = setup_member(client, email=email, partners=("sandbox_carrier",))
        consent(client, fl, "disclosure:sponsored_coverage")
        enr = client.post(f"/api/protection/sponsored/{program['id']}/opt-in", headers=fl, json={"idempotencyKey": key()}).json()
        client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl)
        premium = enr["premiumCents"]
    client.post("/api/protection/admin/operations/fund", headers=admin, json={"amountCents": 500_00, "idempotencyKey": key()})

    async def overlap():
        row = await store.sponsored_programs.get(program["id"])
        await store.sponsored_programs.update(row["id"], {"monthly_budget_cents": premium}, expect_version=row["version"])
        # Both runs read "nothing spent yet" before either one posts.
        async def nothing_spent(*_):
            await asyncio.sleep(0)
            return 0
        monkeypatch.setattr(sponsored, "_spent", nothing_spent)
        return await asyncio.gather(sponsored.pay_premiums(), sponsored.pay_premiums())

    run(client, overlap)
    bal = run(client, ledger.balances)
    assert bal["operations:sponsored_premiums"] == premium
