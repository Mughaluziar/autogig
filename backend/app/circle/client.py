"""Circle Web3 Services client, sandbox only.

Safety rules enforced here (not just in config):
- the API key must be a sandbox key (`TEST_API_KEY:...`); anything else is refused before a request is made;
- the chain is fixed to BASE-SEPOLIA and the token to testnet USDC; callers cannot choose another;
- every mutating call carries a UUID idempotency key derived from the caller's key (UUIDv5), so a retried request can
  never create a second wallet or send a second transfer;
- the API key and entity secret never appear in logs, errors or responses.
"""
import base64
import re
import uuid

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from ..config import get_settings

BASE_URL = "https://api.circle.com"
BLOCKCHAIN = "BASE-SEPOLIA"
USDC_TESTNET_ADDRESS = "0x036CbD53842c5426634e7929541eC2318f3dCF7e"   # Circle USDC on Base Sepolia
_NAMESPACE = uuid.UUID("5f0f6a3e-62a1-4c0d-9d57-0c1a1c8f9d11")
_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")


class CircleError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def configured() -> bool:
    return bool((get_settings().circle_api_key or "").strip())


def _key() -> str:
    key = (get_settings().circle_api_key or "").strip()
    if not key:
        raise CircleError("Circle sandbox isn't configured (CIRCLE_API_KEY is not set).", 503)
    if not key.startswith("TEST_API_KEY:"):
        raise CircleError("Only Circle sandbox keys (TEST_API_KEY:...) are accepted.", 503)
    return key


def status() -> dict:
    s = get_settings()
    key = (s.circle_api_key or "").strip()
    return {"mode": "sandbox", "blockchain": BLOCKCHAIN, "apiKeyConfigured": bool(key),
            "apiKeyIsSandbox": key.startswith("TEST_API_KEY:") if key else None,
            "entitySecretConfigured": bool((s.circle_entity_secret or "").strip()),
            "walletSetConfigured": bool((s.circle_wallet_set_id or "").strip()),
            "realMoney": False}


def idem(*parts: str) -> str:
    return str(uuid.uuid5(_NAMESPACE, "|".join(parts)))


async def _request(method: str, path: str, *, json: dict | None = None, transport=None) -> dict:
    headers = {"Authorization": f"Bearer {_key()}", "Accept": "application/json"}
    try:
        async with httpx.AsyncClient(base_url=BASE_URL, timeout=20, transport=transport) as http:
            res = await http.request(method, path, json=json, headers=headers)
    except httpx.HTTPError as exc:
        raise CircleError(f"Circle is unreachable ({type(exc).__name__}).", 502)
    if res.status_code == 401:
        raise CircleError("Circle rejected the API key.", 502)
    if res.status_code >= 400:
        try:
            message = str(res.json().get("message") or "")[:200]
        except ValueError:
            message = ""
        raise CircleError(f"Circle returned {res.status_code}. {message}".strip(), 502 if res.status_code >= 500 else 422)
    try:
        return res.json()
    except ValueError:
        raise CircleError("Circle returned an unreadable response.", 502)


_transport = None   # tests inject httpx.MockTransport


async def call(method: str, path: str, json: dict | None = None) -> dict:
    return await _request(method, path, json=json, transport=_transport)


async def verify_auth() -> dict:
    """Cheap authenticated read: the entity's public key. Proves the key works without moving anything."""
    data = (await call("GET", "/v1/w3s/config/entity/publicKey")).get("data") or {}
    return {"authenticated": bool(data.get("publicKey"))}


async def entity_ciphertext() -> str:
    secret = (get_settings().circle_entity_secret or "").strip()
    if not secret:
        raise CircleError("CIRCLE_ENTITY_SECRET is not set; Circle needs it to create wallets and transfer.", 503)
    try:
        raw = bytes.fromhex(secret)
    except ValueError:
        raise CircleError("CIRCLE_ENTITY_SECRET must be 64 hex characters.", 503)
    if len(raw) != 32:
        raise CircleError("CIRCLE_ENTITY_SECRET must be 64 hex characters.", 503)
    pem = ((await call("GET", "/v1/w3s/config/entity/publicKey")).get("data") or {}).get("publicKey")
    if not pem:
        raise CircleError("Circle returned no entity public key.", 502)
    public = serialization.load_pem_public_key(pem.encode())
    sealed = public.encrypt(raw, padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    return base64.b64encode(sealed).decode()   # a fresh ciphertext per request: Circle rejects reuse


async def create_wallet(key: str) -> dict:
    s = get_settings()
    if not (s.circle_wallet_set_id or "").strip():
        raise CircleError("CIRCLE_WALLET_SET_ID is not set; create a wallet set first.", 503)
    body = {"idempotencyKey": idem("wallet", key), "entitySecretCiphertext": await entity_ciphertext(),
            "blockchains": [BLOCKCHAIN], "count": 1, "walletSetId": s.circle_wallet_set_id.strip(), "accountType": "EOA"}
    wallets = ((await call("POST", "/v1/w3s/developer/wallets", body)).get("data") or {}).get("wallets") or []
    if not wallets:
        raise CircleError("Circle created no wallet.", 502)
    w = wallets[0]
    return {"id": w.get("id"), "address": w.get("address"), "blockchain": w.get("blockchain")}


async def create_wallet_set(key: str, name: str = "AutoGig sandbox") -> dict:
    body = {"idempotencyKey": idem("walletset", key), "entitySecretCiphertext": await entity_ciphertext(), "name": name[:60]}
    ws = ((await call("POST", "/v1/w3s/developer/walletSets", body)).get("data") or {}).get("walletSet") or {}
    return {"id": ws.get("id")}


async def balances(wallet_id: str) -> dict:
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", wallet_id or ""):
        raise CircleError("Invalid wallet id.", 422)
    rows = ((await call("GET", f"/v1/w3s/wallets/{wallet_id}/balances")).get("data") or {}).get("tokenBalances") or []
    return {"balances": [{"symbol": (r.get("token") or {}).get("symbol"), "amount": r.get("amount")} for r in rows]}


async def transfer(key: str, wallet_id: str, destination: str, amount_usdc: str, *, user_id: str | None = None) -> dict:
    """Send testnet USDC. The transfer is recorded in circle_transfers (circle/store.py) and followed to a final
    state by the webhook and run_circle_transfer_poll()."""
    cap = get_settings().circle_max_transfer_usdc
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", wallet_id or ""):
        raise CircleError("Invalid wallet id.", 422)
    if not _ADDRESS.match(destination or ""):
        raise CircleError("Destination must be a 0x address.", 422)
    if not re.fullmatch(r"\d{1,6}(\.\d{1,6})?", amount_usdc or "") or not (0 < float(amount_usdc) <= cap):
        raise CircleError(f"Amount must be between 0 and {cap} testnet USDC.", 422)
    body = {"idempotencyKey": idem("transfer", key, wallet_id, destination.lower(), amount_usdc),
            "entitySecretCiphertext": await entity_ciphertext(), "walletId": wallet_id,
            "destinationAddress": destination, "amounts": [amount_usdc], "blockchain": BLOCKCHAIN,
            "tokenAddress": USDC_TESTNET_ADDRESS, "feeLevel": "MEDIUM"}
    data = (await call("POST", "/v1/w3s/developer/transactions/transfer", body)).get("data") or {}
    from . import store  # store imports this module
    row = await store.record_transfer(circle_tx_id=str(data.get("id") or ""), state=str(data.get("state") or ""),
                                      wallet_id=wallet_id, destination=destination, amount_usdc=amount_usdc, key=key,
                                      user_id=user_id)
    return {"id": data.get("id"), "state": data.get("state"), "recordId": (row or {}).get("id")}


async def get_transaction(tx_id: str) -> dict:
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", tx_id or ""):
        raise CircleError("Invalid transaction id.", 422)
    t = ((await call("GET", f"/v1/w3s/transactions/{tx_id}")).get("data") or {}).get("transaction") or {}
    return {"id": t.get("id"), "state": t.get("state"), "txHash": t.get("txHash"), "blockchain": t.get("blockchain"),
            "amounts": t.get("amounts"), "confirmed": t.get("state") in ("CONFIRMED", "COMPLETE"),
            "errorReason": t.get("errorReason")}
