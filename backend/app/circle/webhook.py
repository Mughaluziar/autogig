"""Circle webhook authenticity and idempotent recording.

Circle signs each notification: `X-Circle-Signature` is a base64 ECDSA (SHA-256, DER) signature over the raw body and
`X-Circle-Key-Id` names the public key, fetched from Circle (`/v2/notifications/publicKey/{id}`) and cached. Anything
that doesn't verify is refused with 401 before the body is parsed. Each notificationId is stored once; a repeat is
answered 200 `duplicate` and never processed twice. Confirmed, failed, denied and cancelled testnet transactions are
recorded in `circle_transactions` (one row per Circle transaction id, state kept current) as evidence; transfers we
started (`circle_transfers`, circle/store.py) follow every state. Nothing moves a balance in the pool ledger.
"""
import base64
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .. import records
from ..records import Unique
from . import client

MAX_BODY = 64 * 1024
CONFIRMED = ("CONFIRMED", "COMPLETE")
FAILED = ("FAILED", "DENIED", "CANCELLED")
RECORDED = CONFIRMED + FAILED
_KEY_ID = re.compile(r"^[0-9a-fA-F-]{8,64}$")
_keys: dict[str, object] = {}

events = records.collection("circle_events", uniques=[Unique(("notification_id",), "one_per_notification", "Already received.")],
                            indexes=[[("created_at", -1)]])
transactions = records.collection("circle_transactions", uniques=[Unique(("circle_tx_id",), "one_per_tx", "Already recorded.")],
                                  indexes=[[("created_at", -1)]])


class WebhookError(Exception):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


async def _public_key(key_id: str):
    if key_id in _keys:
        return _keys[key_id]
    if not _KEY_ID.match(key_id):
        raise WebhookError("Unknown signing key.", 401)
    try:
        data = (await client.call("GET", f"/v2/notifications/publicKey/{key_id}")).get("data") or {}
        key = serialization.load_der_public_key(base64.b64decode(data["publicKey"]))
    except (client.CircleError, KeyError, ValueError, TypeError):
        raise WebhookError("Couldn't load the signing key.", 401)
    if len(_keys) > 20:
        _keys.clear()
    _keys[key_id] = key
    return key


async def verify(signature: str | None, key_id: str | None, body: bytes) -> None:
    if not signature or not key_id:
        raise WebhookError("Missing signature.", 401)
    key = await _public_key(key_id)
    try:
        key.verify(base64.b64decode(signature), body, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, TypeError):
        raise WebhookError("Signature doesn't match.", 401)


async def receive(signature: str | None, key_id: str | None, body: bytes) -> dict:
    if not client.configured():
        raise WebhookError("Circle sandbox isn't enabled.", 503)
    if len(body) > MAX_BODY:
        raise WebhookError("Event too large.", 413)
    await verify(signature, key_id, body)
    try:
        payload = json.loads(body)
        nid = str(payload["notificationId"])[:80]
        kind = str(payload.get("notificationType") or "")[:60]
        note = payload.get("notification") or {}
        if not isinstance(note, dict):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise WebhookError("Malformed event.", 400)
    if kind == "webhooks.test":
        return {"status": "ok"}
    try:
        await events.insert({"notification_id": nid, "type": kind})
    except records.Conflict:
        return {"status": "duplicate"}
    state = str(note.get("state") or "")[:30]
    if kind.startswith("transactions.") and note.get("id") and state:
        from . import store
        tx_id = str(note["id"])[:64]
        await store.update_state(tx_id, state, tx_hash=str(note.get("txHash") or ""),
                                 error_reason=str(note.get("errorReason") or "") or None)
        if state in RECORDED:
            await _record_transaction(tx_id, state, kind, note)
            return {"status": "processed", "recorded": True, "state": state}
    return {"status": "processed", "recorded": False}


async def _record_transaction(tx_id: str, state: str, kind: str, note: dict) -> None:
    fields = {"state": state, "tx_hash": str(note.get("txHash") or "")[:80],
              "error_reason": str(note.get("errorReason") or "")[:200] or None}
    try:
        await transactions.insert({"circle_tx_id": tx_id, **fields, "direction": kind.split(".", 1)[1][:20],
                                   "blockchain": str(note.get("blockchain") or "")[:20],
                                   "amounts": [str(a)[:30] for a in (note.get("amounts") or [])][:5],
                                   "wallet_id": str(note.get("walletId") or "")[:64],
                                   "destination": str(note.get("destinationAddress") or "")[:64]})
        return
    except records.Conflict:
        pass
    row = await transactions.find_one({"circle_tx_id": tx_id})
    # CONFIRMED -> COMPLETE moves forward; a late CONFIRMED after COMPLETE (or a failure) doesn't move it back.
    if row and row.get("state") != state and row.get("state") not in ("COMPLETE", *FAILED):
        await transactions.update(row["id"], {**fields, "tx_hash": fields["tx_hash"] or row.get("tx_hash", "")},
                                  expect_version=row["version"])
