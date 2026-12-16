"""Crypto liquidity for freelancer funding: approval-gated draws from a crypto pool into the Safety Net advance book,
exposure limits and reserves, separate ledgers, integrity, returns, and live transfers kept off."""
from conftest import run
from app.capital import ledger as capital_ledger
from app.capital import crypto_pools
from app.config import get_settings
from protection_helpers import approve, fund_facility, officer, ops, seed_pool
from test_capital import owner  # noqa: F401  (fixture)


def status(client, headers):
    return client.get("/api/protection/admin/liquidity", headers=headers).json()


def test_draw_needs_approval_and_moves_both_ledgers_consistently(client, owner):
    seed_pool(client, 1_000_000_00)
    admin = ops(client, owner)
    res = client.post("/api/protection/admin/liquidity/draws", headers=admin, json={"amountCents": 20_000_00})
    assert res.status_code == 200 and res.json()["status"] == "pending_approval"
    bal = run(client, capital_ledger.balances)
    assert capital_ledger.usd(bal, "bridge:cash") == 0                     # nothing moves before approval
    # The requester can't approve their own request.
    assert client.post(f"/api/compliance/approvals/{res.json()['approvalId']}/decision", headers=admin,
                       json={"approve": True}).status_code == 403
    assert approve(client, owner, res.json()["approvalId"])["status"] == "executed"
    bal = run(client, capital_ledger.balances)
    assert capital_ledger.usd(bal, "bridge:cash") == 20_000_00 and -capital_ledger.usd(bal, "bridge:facility") == 20_000_00
    assert capital_ledger.usd(bal, "cpool:early_pay_usdc:deployed") == 20_000_00
    st = status(client, admin)
    assert st["ok"] and st["integrity"]["facilityMatchesAllocations"] and st["book"]["memberCapCents"] == 1_000_00
    assert st["liveTransfers"] is False and st["pool"]["exposureBps"] == 200


def test_exposure_cap_and_pool_reserve_are_enforced(client, owner):
    seed_pool(client, 100_000_00)
    admin = ops(client, owner)
    res = client.post("/api/protection/admin/liquidity/draws", headers=admin, json={"amountCents": 30_000_00})
    assert res.status_code == 409 and "NAV" in res.json()["detail"]        # 30% of NAV > 25% limit
    assert client.put("/api/protection/admin/liquidity/limits", headers=admin,
                      json={"max_nav_bps": 9_000}).status_code == 422       # limits are bounded
    assert client.post("/api/protection/admin/liquidity/status", headers=admin, json={"status": "paused"}).status_code == 200
    res = client.post("/api/protection/admin/liquidity/draws", headers=admin, json={"amountCents": 5_000_00})
    assert res.status_code == 409 and "paused" in res.json()["detail"]


def test_return_capital_keeps_the_loss_reserve(client, owner):
    admin = fund_facility(client, owner, 100_000_00)
    alloc = status(client, admin)["allocations"][0]
    res = client.post(f"/api/protection/admin/liquidity/allocations/{alloc['id']}/return", headers=admin,
                      json={"returnedCents": 100_000_00})
    assert res.status_code == 200 and res.json()["status"] == "returned"
    bal = run(client, capital_ledger.balances)
    assert capital_ledger.usd(bal, "bridge:cash") == 0 and capital_ledger.usd(bal, "bridge:facility") == 0
    pool_alloc = run(client, lambda: crypto_pools.allocations.get(alloc["poolAllocationId"]))
    assert pool_alloc["status"] == "settled" and pool_alloc["returned_cents"] == 100_000_00
    assert status(client, admin)["ok"]


def test_live_transfers_are_refused(client, owner, monkeypatch):
    seed_pool(client)
    admin = ops(client, owner)
    monkeypatch.setattr(get_settings(), "liquidity_live_transfers", True)
    res = client.post("/api/protection/admin/liquidity/draws", headers=admin, json={"amountCents": 5_000_00})
    assert res.status_code == 503 and "regulatory approval" in res.json()["detail"]


def test_viewing_needs_protection_view_and_acting_needs_manage(client, owner):
    from test_compliance_core import staff
    auditor = staff(client, owner, "auditor@example.com", ["auditor"])
    assert client.get("/api/protection/admin/liquidity", headers=auditor).status_code == 200
    assert client.post("/api/protection/admin/liquidity/draws", headers=auditor, json={"amountCents": 5_000_00}).status_code == 403
    analyst = officer(client, owner, "o2@example.com")
    assert client.get("/api/protection/admin/dashboard", headers=analyst).status_code == 403
