"""Circle sandbox routes (docs/circle-sandbox.md). Staff-only except the signed webhook. Testnet only; moves no pool balance."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..circle import client, webhook
from ..compliance.permissions import actor_of, require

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
    return await _run(client.transfer(body.idempotency_key, body.wallet_id, body.destination, body.amount_usdc))


@router.get("/transactions/{tx_id}")
async def transaction(tx_id: str, staff: dict = Depends(ACT)):
    return await _run(client.get_transaction(tx_id))


@router.get("/confirmed")
async def confirmed(staff: dict = Depends(ACT)):
    return {"transactions": await webhook.transactions.find({}, limit=100)}


@public_router.post("/webhook")
async def receive(request: Request):
    body = await request.body()
    try:
        return await webhook.receive(request.headers.get("x-circle-signature"), request.headers.get("x-circle-key-id"), body)
    except webhook.WebhookError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})
