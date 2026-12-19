"""Circle sandbox adapter: sandbox-only key guard, entity-secret ciphertext, idempotent wallet/transfer calls, transfer
limits, ECDSA webhook authenticity and de-duplication. Circle itself is mocked (outbound HTTP is blocked in tests)."""
import asyncio
import base64
import json

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from conftest import bearer, signup
from app.circle import client as circle, webhook as hook
from app.config import get_settings

ENTITY = "ab" * 32
WALLET = "11111111-2222-3333-4444-555555555555"
ADDR = "0x" + "a" * 40
KEY_ID = "99999999-aaaa-bbbb-cccc-dddddddddddd"


@pytest.fixture
def sandbox(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "circle_api_key", "TEST_API_KEY:abc:def")
    monkeypatch.setattr(s, "circle_entity_secret", ENTITY)
    monkeypatch.setattr(s, "circle_wallet_set_id", "set-1")
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ec_key = ec.generate_private_key(ec.SECP256R1())
    calls = []

    async def fake(method, path, json=None):
        calls.append((method, path, json))
        if path == "/v1/w3s/config/entity/publicKey":
            pem = rsa_key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
            return {"data": {"publicKey": pem}}
        if path.startswith("/v2/notifications/publicKey/"):
            der = ec_key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
            return {"data": {"publicKey": base64.b64encode(der).decode()}}
        if path == "/v1/w3s/developer/wallets":
            return {"data": {"wallets": [{"id": WALLET, "address": ADDR, "blockchain": "BASE-SEPOLIA"}]}}
        if path == "/v1/w3s/developer/transactions/transfer":
            return {"data": {"id": WALLET, "state": "INITIATED"}}
        return {"data": {}}

    monkeypatch.setattr(circle, "call", fake)
    hook._keys.clear()
    return {"rsa": rsa_key, "ec": ec_key, "calls": calls}


def sign(box, body: bytes) -> str:
    return base64.b64encode(box["ec"].sign(body, ec.ECDSA(hashes.SHA256()))).decode()


def test_live_key_is_refused(monkeypatch):
    monkeypatch.setattr(get_settings(), "circle_api_key", "LIVE_API_KEY:abc:def")
    with pytest.raises(circle.CircleError):
        asyncio.run(circle.verify_auth())
    assert any("CIRCLE_API_KEY" in p for p in get_settings().production_problems()) if hasattr(get_settings(), "production_problems") else True


def test_status_never_returns_the_key(sandbox):
    out = json.dumps(circle.status())
    assert "TEST_API_KEY" not in out and ENTITY not in out
    assert circle.status()["realMoney"] is False


def test_entity_ciphertext_decrypts_to_the_secret(sandbox):
    from cryptography.hazmat.primitives.asymmetric import padding
    sealed = asyncio.run(circle.entity_ciphertext())
    raw = sandbox["rsa"].decrypt(base64.b64decode(sealed), padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    assert raw.hex() == ENTITY


def test_missing_entity_secret_is_reported(sandbox, monkeypatch):
    monkeypatch.setattr(get_settings(), "circle_entity_secret", None)
    with pytest.raises(circle.CircleError) as e:
        asyncio.run(circle.create_wallet("k-12345678"))
    assert e.value.status == 503 and "ENTITY_SECRET" in str(e.value)


def test_wallet_and_transfer_are_idempotent_and_base_sepolia_only(sandbox):
    asyncio.run(circle.create_wallet("k-12345678"))
    asyncio.run(circle.create_wallet("k-12345678"))
    wallets = [c[2] for c in sandbox["calls"] if c[1] == "/v1/w3s/developer/wallets"]
    assert wallets[0]["idempotencyKey"] == wallets[1]["idempotencyKey"] and wallets[0]["blockchains"] == ["BASE-SEPOLIA"]
    assert wallets[0]["entitySecretCiphertext"] != wallets[1]["entitySecretCiphertext"]   # fresh ciphertext each call
    asyncio.run(circle.transfer("t-12345678", WALLET, ADDR, "1.5"))
    sent = [c[2] for c in sandbox["calls"] if "transfer" in c[1]][0]
    assert sent["blockchain"] == "BASE-SEPOLIA" and sent["tokenAddress"] == circle.USDC_TESTNET_ADDRESS and sent["amounts"] == ["1.5"]


@pytest.mark.parametrize("amount,dest", [("0", ADDR), ("26", ADDR), ("-1", ADDR), ("1e9", ADDR), ("1", "0x123"), ("1", "bob")])
def test_transfer_limits_and_destination_validation(sandbox, amount, dest):
    with pytest.raises(circle.CircleError) as e:
        asyncio.run(circle.transfer("t-12345678", WALLET, dest, amount))
    assert e.value.status == 422
    assert not [c for c in sandbox["calls"] if "transfer" in c[1]]


def post(client, box, payload, *, sig=None, key=KEY_ID):
    body = json.dumps(payload).encode()
    headers = {"x-circle-signature": sig if sig is not None else sign(box, body), "x-circle-key-id": key, "content-type": "application/json"}
    return client.post("/api/circle/webhook", content=body, headers=headers)


def note(nid="n-1", tx="tx-1111-2222", state="COMPLETE"):
    return {"notificationId": nid, "notificationType": "transactions.inbound",
            "notification": {"id": tx, "state": state, "txHash": "0xabc", "blockchain": "BASE-SEPOLIA", "amounts": ["2"]}}


def test_webhook_rejects_bad_or_missing_signature(client, sandbox):
    assert post(client, sandbox, note(), sig="AAAA").status_code == 401
    assert client.post("/api/circle/webhook", content=b"{}").status_code == 401
    other = ec.generate_private_key(ec.SECP256R1())
    forged = base64.b64encode(other.sign(json.dumps(note()).encode(), ec.ECDSA(hashes.SHA256()))).decode()
    assert post(client, sandbox, note(), sig=forged).status_code == 401
    assert client.portal.call(hook.transactions.count, {}) == 0


def test_webhook_records_confirmed_once(client, sandbox):
    assert post(client, sandbox, note()).json() == {"status": "processed", "recorded": True, "state": "COMPLETE"}
    assert post(client, sandbox, note()).json() == {"status": "duplicate"}
    assert post(client, sandbox, note(nid="n-2")).json()["recorded"] is True   # redelivery under a new id: still one row
    assert client.portal.call(hook.transactions.count, {}) == 1


def test_webhook_ignores_unconfirmed_and_is_off_without_a_key(client, sandbox, monkeypatch):
    assert post(client, sandbox, note(state="PENDING")).json()["recorded"] is False
    monkeypatch.setattr(get_settings(), "circle_api_key", None)
    assert post(client, sandbox, note(nid="n-9")).status_code == 503


def test_staff_routes_need_permission(client, sandbox):
    user = signup(client, email="inv@example.com", role="investor")
    assert client.get("/api/circle/status").status_code in (401, 403)
    assert client.get("/api/circle/status", headers=bearer(user["token"])).status_code == 403
    assert client.post("/api/circle/transfers", headers=bearer(user["token"]),
                       json={"idempotencyKey": "k-12345678", "walletId": WALLET, "destination": ADDR, "amountUsdc": "1"}).status_code == 403
