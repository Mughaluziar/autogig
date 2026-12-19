"""Circle sandbox routes (docs/circle-sandbox.md). Testnet only; moves no pool, banking or ledger balance.

Staff (`finance.configure`): status, auth check, wallet sets, wallets, balances, transfers (recorded in circle_transfers),
transaction lookup, confirmed/failed transactions and the transfer list.
Members, gated like the other simulated money modules (SIMULATED_MODULES, modules_gate.require_simulated_access):
  GET  /api/circle/my-wallet            {mode, blockchain, token, realMoney:false, configured, exists, walletId, address}
  POST /api/circle/my-wallet            creates the member's sandbox wallet on first use (idempotent), same shape
  GET  /api/circle/my-wallet/balances   {balances: [{symbol, amount}]} testnet balances
Public: the ECDSA-signed webhook.
"""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..circle import client, store, webhook
from ..compliance.permissions import actor_of, require
from ..modules_gate import require_simulated_access

ACT = require("finance.configure")
router = APIRouter(prefix="/circle", tags=["circle"])
public_router = APIRouter(prefix="/circle", tags=["circle"])


class KeyBody(BaseModel):
    idempotency_key: str = Field(alias="idempotencyKey", min_length=8, max_length=80)


class TransferBody(KeyBody):
    wallet_id: str = Field(alias="walletId", max_length=64)
    destination: str = Field(max_length=64)
    amount_usdc: str = Field(alias="amountUsdc", max_length=20)


async def _run(coro):
    try:
        return await coro
    except client.CircleError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


@router.get("/status")
async def status(staff: dict = Depends(ACT)):
    return client.status()


@router.post("/verify")
async def verify(staff: dict = Depends(ACT)):
    return await _run(client.verify_auth())


@router.post("/wallet-sets")
async def wallet_set(body: KeyBody, staff: dict = Depends(ACT)):
    return await _run(client.create_wallet_set(body.idempotency_key))


@router.post("/wallets")
async def wallet(body: KeyBody, staff: dict = Depends(ACT)):
    return await _run(client.create_wallet(body.idempotency_key))


@router.get("/wallets/{wallet_id}/balances")
async def balances(wallet_id: str, staff: dict = Depends(ACT)):
    return await _run(client.balances(wallet_id))


@router.post("/transfers")
async def transfer(body: TransferBody, staff: dict = Depends(ACT)):
    return await _run(client.transfer(body.idempotency_key, body.wallet_id, body.destination, body.amount_usdc,
                                      user_id=staff.get("id")))


@router.get("/transfers")
async def transfers(final: bool | None = None, staff: dict = Depends(ACT)):
    """Transfers started from here, newest first, with Circle's latest state."""
    query = {} if final is None else {"final": final}
    return {"transfers": [store.transfer_view(t) for t in await store.transfers.find(query, limit=100)]}


@router.post("/transfers/poll")
async def poll_transfers(staff: dict = Depends(ACT)):
    """Run the scheduled status poll now."""
    return await store.run_circle_transfer_poll()


@router.get("/transactions/{tx_id}")
async def transaction(tx_id: str, staff: dict = Depends(ACT)):
    return await _run(client.get_transaction(tx_id))


@router.get("/confirmed")
async def confirmed(staff: dict = Depends(ACT)):
    return {"transactions": await webhook.transactions.find({"state": {"$in": list(webhook.CONFIRMED)}}, limit=100)}


@router.get("/failed")
async def failed(staff: dict = Depends(ACT)):
    return {"transactions": await webhook.transactions.find({"state": {"$in": list(webhook.FAILED)}}, limit=100)}


@router.get("/my-wallet")
async def my_wallet(user: dict = Depends(require_simulated_access)):
    return store.wallet_view(await store.wallet_of(user["id"]))


@router.post("/my-wallet")
async def create_my_wallet(user: dict = Depends(require_simulated_access)):
    """The member's Base Sepolia deposit address, created on first use. Testnet USDC only; deposits are not
    credited to any AutoGig balance."""
    try:
        row = await store.ensure_wallet(user["id"])
    except client.CircleError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})
    return store.wallet_view(row)


@router.get("/my-wallet/balances")
async def my_wallet_balances(user: dict = Depends(require_simulated_access)):
    row = await store.wallet_of(user["id"])
    if not row:
        return JSONResponse(status_code=404, content={"detail": "Create your sandbox wallet first."})
    return await _run(client.balances(row["wallet_id"]))


@public_router.post("/webhook")
async def receive(request: Request):
    body = await request.body()
    try:
        return await webhook.receive(request.headers.get("x-circle-signature"), request.headers.get("x-circle-key-id"), body)
    except webhook.WebhookError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})
