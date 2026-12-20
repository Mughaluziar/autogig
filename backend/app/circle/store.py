"""Circle sandbox records: transfers we started, and one developer-controlled wallet per member.

Collections
  circle_transfers   one row per Circle transaction id we created (POST /v1/w3s/developer/transactions/transfer): source
                     wallet, destination address, testnet USDC amount, Circle's state and tx hash, who started it.
                     `final` turns true on COMPLETE, FAILED, DENIED or CANCELLED; run_circle_transfer_poll() reads the
                     rest from Circle and the webhook moves them as notifications arrive.
  circle_wallets     one Base Sepolia wallet per member, created on first request (UUIDv5 idempotency key from the user
                     id, so two concurrent first requests get the same wallet). Holds the Circle wallet id and its public
                     address only.

Sandbox only, testnet only: nothing here credits a pool, banking or ledger balance (docs/circle-sandbox.md).
"""
import logging
from datetime import timedelta

from .. import records
from ..records import Unique
from . import client

log = logging.getLogger("autopilot.circle")

FINAL_STATES = ("COMPLETE", "FAILED", "DENIED", "CANCELLED")
FAILED_STATES = ("FAILED", "DENIED", "CANCELLED")
# Stop asking Circle about a transfer that hasn't finished after this long; staff see it as stale.
POLL_GIVE_UP = timedelta(days=3)

transfers = records.collection(
    "circle_transfers",
    uniques=[Unique(("circle_tx_id",), "one_row_per_circle_tx", "This transfer is already recorded.")],
    indexes=[[("final", 1), ("created_at", 1)], [("user_id", 1), ("created_at", -1)]],
)
wallets = records.collection(
    "circle_wallets",
    uniques=[Unique(("user_id",), "one_circle_wallet_per_user", "This account already has a sandbox wallet.")],
)


def transfer_view(row: dict) -> dict:
    created = records.aware(row.get("created_at"))
    return {"id": row["id"], "circleTxId": row.get("circle_tx_id"), "walletId": row.get("wallet_id"),
            "destination": row.get("destination"), "amountUsdc": row.get("amount_usdc"), "state": row.get("state"),
            "txHash": row.get("tx_hash") or None, "final": bool(row.get("final")), "stale": bool(row.get("stale")),
            "errorReason": row.get("error_reason") or None, "blockchain": client.BLOCKCHAIN,
            "createdAt": created.isoformat() if hasattr(created, "isoformat") else None}


async def record_transfer(*, circle_tx_id: str, state: str, wallet_id: str, destination: str, amount_usdc: str,
                          key: str, user_id: str | None) -> dict | None:
    if not circle_tx_id:
        return None
    existing = await transfers.find_one({"circle_tx_id": circle_tx_id})
    if existing:
        return existing  # the same idempotency key answered with the same Circle transaction
    try:
        return await transfers.insert({
            "circle_tx_id": circle_tx_id[:64], "state": (state or "INITIATED")[:30], "wallet_id": wallet_id[:64],
            "destination": destination[:64], "amount_usdc": amount_usdc[:20], "key": key[:80], "user_id": user_id,
            "tx_hash": "", "final": (state or "") in FINAL_STATES, "stale": False, "error_reason": None,
        })
    except records.Conflict:
        return await transfers.find_one({"circle_tx_id": circle_tx_id})


async def update_state(circle_tx_id: str, state: str, *, tx_hash: str = "", error_reason: str | None = None) -> dict | None:
    """Move a transfer to Circle's latest state. Final states don't move again."""
    for _ in range(4):
        row = await transfers.find_one({"circle_tx_id": circle_tx_id})
        if row is None or row.get("final"):
            return row
        fields = {"state": state[:30], "final": state in FINAL_STATES}
        if tx_hash:
            fields["tx_hash"] = tx_hash[:80]
        if error_reason:
            fields["error_reason"] = error_reason[:200]
        if row.get("state") == fields["state"] and not tx_hash and not error_reason:
            return row
        updated = await transfers.update(row["id"], fields, expect_version=row["version"])
        if updated:
            return updated
    return None


async def run_circle_transfer_poll(limit: int = 50) -> dict:
    """Ask Circle about every unfinished transfer. Scheduled; does nothing without a Circle sandbox key."""
    if not client.configured():
        return {"skipped": "circle-not-configured"}
    counts = {"checked": 0, "changed": 0, "final": 0, "stale": 0, "errors": 0}
    now = records.now()
    for row in await transfers.find({"final": False}, limit=limit, sort="created_at", descending=False):
        if records.aware(row["created_at"]) < now - POLL_GIVE_UP:
            if await transfers.update(row["id"], {"final": True, "stale": True}, expect_version=row["version"]):
                counts["stale"] += 1
            continue
        counts["checked"] += 1
        try:
            tx = await client.get_transaction(row["circle_tx_id"])
        except client.CircleError as exc:
            counts["errors"] += 1
            log.warning("circle transfer poll: %s (%s)", row["circle_tx_id"], exc.status)
            continue
        state = str(tx.get("state") or "")
        if not state:
            continue
        updated = await update_state(row["circle_tx_id"], state, tx_hash=str(tx.get("txHash") or ""),
                                     error_reason=str(tx.get("errorReason") or "") or None)
        if updated and (updated.get("state") != row.get("state") or updated.get("tx_hash") != row.get("tx_hash")):
            counts["changed"] += 1
            counts["final"] += int(bool(updated.get("final")))
    return counts


# --------------------------------------------------------------------------- #
# Per-member sandbox wallets
# --------------------------------------------------------------------------- #
def wallet_view(row: dict | None) -> dict:
    base = {"mode": "sandbox", "blockchain": client.BLOCKCHAIN, "token": "USDC (testnet)", "realMoney": False,
            "configured": client.configured()}
    if not row:
        return {**base, "exists": False, "walletId": None, "address": None}
    return {**base, "exists": True, "walletId": row.get("wallet_id"), "address": row.get("address")}


async def wallet_of(user_id: str) -> dict | None:
    return await wallets.find_one({"user_id": user_id})


async def ensure_wallet(user_id: str) -> dict:
    row = await wallet_of(user_id)
    if row:
        return row
    client._key()  # a clear "not configured / not a sandbox key" before anything else
    created = await client.create_wallet(f"member:{user_id}")
    if not created.get("id") or not created.get("address"):
        raise client.CircleError("Circle created no wallet.", 502)
    try:
        return await wallets.insert({"user_id": user_id, "wallet_id": str(created["id"])[:64],
                                     "address": str(created["address"])[:64],
                                     "blockchain": str(created.get("blockchain") or client.BLOCKCHAIN)[:20]})
    except records.Conflict:
        return await wallet_of(user_id) or {}
