"""Circle sandbox records: transfers are stored and followed to a final state (poll and webhook), failed states are
recorded, and members get one lazily created sandbox wallet behind the simulated-modules gate. Circle is mocked."""
import pytest

from conftest import bearer, signup
from app.circle import client as circle, store as circle_store, webhook as hook
from app.config import get_settings
from test_circle_sandbox import ADDR, WALLET, note, post, sandbox  # noqa: F401  (sandbox is a fixture)


@pytest.fixture
def owner(client):
    return bearer(signup(client, email="owner@example.com")["token"])


def tx_states(box, states: dict):
    """Make GET /v1/w3s/transactions/{id} answer from `states`."""
    original = circle.call

    async def fake(method, path, json=None):
        if path.startswith("/v1/w3s/transactions/"):
            tx = path.rsplit("/", 1)[1]
            box["calls"].append((method, path, json))
            return {"data": {"transaction": {"id": tx, "state": states[tx], "txHash": "0xfeed",
                                             **({"errorReason": "INSUFFICIENT_TOKEN"} if states[tx] == "FAILED" else {})}}}
        return await original(method, path, json)
    return fake


def test_transfer_is_recorded_once_and_polled_to_a_final_state(client, sandbox, owner, monkeypatch):
    body = {"idempotencyKey": "t-12345678", "walletId": WALLET, "destination": ADDR, "amountUsdc": "2"}
    first = client.post("/api/circle/transfers", headers=owner, json=body)
    assert first.status_code == 200, first.text
    assert client.post("/api/circle/transfers", headers=owner, json=body).status_code == 200
    rows = client.get("/api/circle/transfers", headers=owner).json()["transfers"]
    assert len(rows) == 1 and rows[0]["state"] == "INITIATED" and rows[0]["final"] is False
    assert rows[0]["amountUsdc"] == "2" and rows[0]["destination"] == ADDR

    states = {WALLET: "CONFIRMED"}
    monkeypatch.setattr(circle, "call", tx_states(sandbox, states))
    out = client.portal.call(circle_store.run_circle_transfer_poll)
    assert out["checked"] == 1 and out["changed"] == 1 and out["final"] == 0
    states[WALLET] = "COMPLETE"
    assert client.portal.call(circle_store.run_circle_transfer_poll)["final"] == 1
    row = client.get("/api/circle/transfers", headers=owner).json()["transfers"][0]
    assert row["state"] == "COMPLETE" and row["final"] is True and row["txHash"] == "0xfeed"
    # Final transfers aren't asked about again.
    assert client.portal.call(circle_store.run_circle_transfer_poll)["checked"] == 0


def test_poll_records_a_failure_reason_and_does_nothing_without_a_key(client, sandbox, owner, monkeypatch):
    client.post("/api/circle/transfers", headers=owner,
                json={"idempotencyKey": "t-87654321", "walletId": WALLET, "destination": ADDR, "amountUsdc": "1"})
    monkeypatch.setattr(circle, "call", tx_states(sandbox, {WALLET: "FAILED"}))
    client.portal.call(circle_store.run_circle_transfer_poll)
    row = client.get("/api/circle/transfers?final=true", headers=owner).json()["transfers"][0]
    assert row["state"] == "FAILED" and row["errorReason"] == "INSUFFICIENT_TOKEN"
    monkeypatch.setattr(get_settings(), "circle_api_key", None)
    assert client.portal.call(circle_store.run_circle_transfer_poll) == {"skipped": "circle-not-configured"}


def test_webhook_records_failed_denied_and_cancelled_and_moves_transfers(client, sandbox, owner):
    client.post("/api/circle/transfers", headers=owner,
                json={"idempotencyKey": "t-11112222", "walletId": WALLET, "destination": ADDR, "amountUsdc": "1"})
    out = post(client, sandbox, {**note(nid="n-f", tx=WALLET, state="DENIED"), "notificationType": "transactions.outbound"})
    assert out.json() == {"status": "processed", "recorded": True, "state": "DENIED"}
    for i, state in enumerate(("FAILED", "CANCELLED")):
        assert post(client, sandbox, note(nid=f"n-x{i}", tx=f"tx-fail-{i}000", state=state)).json()["recorded"] is True
    failed = client.get("/api/circle/failed", headers=owner).json()["transactions"]
    assert {t["state"] for t in failed} == {"DENIED", "FAILED", "CANCELLED"}
    assert client.get("/api/circle/confirmed", headers=owner).json()["transactions"] == []
    row = client.get("/api/circle/transfers", headers=owner).json()["transfers"][0]
    assert row["state"] == "DENIED" and row["final"] is True
    # A confirmation that follows doesn't overwrite the final state.
    post(client, sandbox, note(nid="n-late", tx=WALLET, state="COMPLETE"))
    assert client.get("/api/circle/transfers", headers=owner).json()["transfers"][0]["state"] == "DENIED"


def test_confirmed_then_complete_updates_one_row(client, sandbox, owner):
    post(client, sandbox, note(nid="n-1", state="CONFIRMED"))
    post(client, sandbox, note(nid="n-2", state="COMPLETE"))
    rows = client.portal.call(hook.transactions.find, {})
    assert len(rows) == 1 and rows[0]["state"] == "COMPLETE"


def test_member_wallet_is_created_once_and_gated(client, sandbox, monkeypatch):
    member = bearer(signup(client, email="m@example.com")["token"])
    assert client.get("/api/circle/my-wallet", headers=member).json()["exists"] is False
    first = client.post("/api/circle/my-wallet", headers=member)
    assert first.status_code == 200, first.text
    data = first.json()
    assert data["address"] == ADDR and data["realMoney"] is False and data["blockchain"] == "BASE-SEPOLIA"
    assert client.post("/api/circle/my-wallet", headers=member).json()["walletId"] == data["walletId"]
    assert len([c for c in sandbox["calls"] if c[1] == "/v1/w3s/developer/wallets"]) == 1
    assert client.get("/api/circle/my-wallet", headers=member).json()["exists"] is True
    assert client.get("/api/circle/my-wallet/balances", headers=member).status_code == 200
    # Staff routes stay staff-only.
    assert client.get("/api/circle/transfers", headers=member).status_code == 403
    # The simulated-modules gate applies.
    monkeypatch.setattr(get_settings(), "simulated_modules", "off")
    assert client.post("/api/circle/my-wallet", headers=member).status_code == 403


def test_member_wallet_without_circle_is_a_clear_503(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "circle_api_key", None)
    member = bearer(signup(client, email="m2@example.com")["token"])
    assert client.get("/api/circle/my-wallet", headers=member).json()["configured"] is False
    res = client.post("/api/circle/my-wallet", headers=member)
    assert res.status_code == 503 and "CIRCLE_API_KEY" in res.json()["detail"]
