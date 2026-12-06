"""Crypto investment pools API (docs/crypto-pools.md). SIMULATED SETTLEMENT.

Every response carries `settlement: "simulated"`: no USDC is held or moved and no chain is contacted.

Investors (simulated-module access; depositing also needs capital.service.investor_check to pass):
GET  /api/crypto-pools                                pools, my positions, USDC balance, linked wallets, what blocks me
GET  /api/crypto-pools/activity?pool=                 my deposits, withdrawals and payouts received
GET  /api/crypto-pools/{slug}                         one pool with my position and my activity in it
POST /api/crypto-pools/{slug}/deposits                {amountCents, source: usdc_balance | linked_wallet, walletId?,
                                                       acceptTerms, idempotencyKey}
POST /api/crypto-pools/{slug}/withdrawals             {amountCents | all, destination: usdc_balance | linked_wallet,
                                                       walletId?, idempotencyKey}
POST /api/crypto-pools/withdrawals/{id}/cancel        while waiting for approval or in the queue
PUT  /api/crypto-pools/{slug}/preference              {payoutPreference: usdc_balance | reinvest}

Operators (compliance.view to read, finance.configure to act). Large withdrawals and every payout are decided in the
compliance console's approval queue (POST /api/compliance/approvals/{id}/decision), with separation of duties:
GET  /api/crypto-pools/admin/overview                 books, holders, allocations, queue, payouts, integrity checks
POST /api/crypto-pools/admin/{slug}/allocations       {amountCents, program, note}         deploy liquid USDC
POST /api/crypto-pools/admin/allocations/{id}/settle  {returnedCents, note}                what came back
POST /api/crypto-pools/admin/{slug}/payouts/preview   {amountCents}                        posts nothing
POST /api/crypto-pools/admin/{slug}/payouts           {amountCents, period, note}          declare; asks for approval
POST /api/crypto-pools/admin/{slug}/status            {status: open | paused}
POST /api/crypto-pools/admin/run                      confirmations, queues and interrupted steps, now
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..auth import current_user
from ..capital import crypto_pools as pools
from ..capital.ledger import LedgerRejected
from ..capital.service import CapitalError
from ..compliance.permissions import actor_of, require

router = APIRouter(prefix="/crypto-pools", tags=["crypto-pools"])
admin_router = APIRouter(prefix="/crypto-pools/admin", tags=["crypto-pools"])

VIEW = require("compliance.view")
ACT = require("finance.configure")
_DROP = ("version", "idem", "_id")
_KEY = dict(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def _camel(key: str) -> str:
    head, *rest = key.split("_")
    return head + "".join(part.title() for part in rest)


def out(value):
    """Records and read models as JSON: camelCase keys, ISO-8601 UTC times, store internals dropped."""
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, dict):
        return {_camel(k): out(v) for k, v in value.items() if k not in _DROP}
    if isinstance(value, list):
        return [out(v) for v in value]
    return value


async def _call(coro):
    try:
        return out(await coro)
    except CapitalError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc), "reasons": exc.reasons})
    except LedgerRejected as exc:
        return JSONResponse(status_code=409, content={"detail": str(exc), "reasons": []})


# --------------------------------------------------------------------------------------------------------- investors
class DepositBody(BaseModel):
    amount_cents: int = Field(alias="amountCents", gt=0)
    source: str = Field(max_length=20)
    wallet_id: str | None = Field(default=None, alias="walletId", max_length=64)
    accept_terms: bool = Field(default=False, alias="acceptTerms")
    idempotency_key: str = Field(alias="idempotencyKey", **_KEY)


class WithdrawBody(BaseModel):
    amount_cents: int | None = Field(default=None, alias="amountCents", gt=0)
    all: bool = False
    destination: str = Field(max_length=20)
    wallet_id: str | None = Field(default=None, alias="walletId", max_length=64)
    idempotency_key: str = Field(alias="idempotencyKey", **_KEY)


class PreferenceBody(BaseModel):
    payout_preference: str = Field(alias="payoutPreference", max_length=20)


@router.get("")
async def overview(user: dict = Depends(current_user)):
    return await _call(pools.investor_overview(user["id"]))


@router.get("/activity")
async def activity(pool: str | None = Query(default=None, max_length=40), user: dict = Depends(current_user)):
    return await _call(pools.my_activity(user["id"], pool))


@router.get("/{slug}")
async def pool_detail(slug: str, user: dict = Depends(current_user)):
    return await _call(pools.pool_detail(user["id"], slug))


@router.post("/{slug}/deposits")
async def deposit(slug: str, body: DepositBody, user: dict = Depends(current_user)):
    return await _call(pools.deposit(user["id"], slug, body.amount_cents, body.idempotency_key, source=body.source,
                                     wallet_id=body.wallet_id, accept_terms=body.accept_terms))


@router.post("/{slug}/withdrawals")
async def withdraw(slug: str, body: WithdrawBody, user: dict = Depends(current_user)):
    if not body.all and body.amount_cents is None:
        return JSONResponse(status_code=422, content={"detail": "Give an amount, or withdraw everything.",
                                                      "reasons": []})
    return await _call(pools.request_withdrawal(
        user["id"], slug, None if body.all else body.amount_cents, body.idempotency_key,
        destination=body.destination, wallet_id=body.wallet_id, everything=body.all))


@router.post("/withdrawals/{withdrawal_id}/cancel")
async def cancel_withdrawal(withdrawal_id: str, user: dict = Depends(current_user)):
    return await _call(pools.cancel_withdrawal(user["id"], withdrawal_id))


@router.put("/{slug}/preference")
async def preference(slug: str, body: PreferenceBody, user: dict = Depends(current_user)):
    return await _call(pools.set_preference(user["id"], slug, body.payout_preference))


# --------------------------------------------------------------------------------------------------------- operators
class AllocationBody(BaseModel):
    amount_cents: int = Field(alias="amountCents", gt=0)
    program: str = Field(max_length=40)
    note: str = Field(default="", max_length=200)


class SettleBody(BaseModel):
    returned_cents: int = Field(alias="returnedCents", ge=0)
    note: str = Field(default="", max_length=200)


class PreviewBody(BaseModel):
    amount_cents: int = Field(alias="amountCents", gt=0)


class PayoutBody(BaseModel):
    amount_cents: int = Field(alias="amountCents", gt=0)
    period: str = Field(default="", max_length=40)
    note: str = Field(default="", max_length=300)


class StatusBody(BaseModel):
    status: str = Field(max_length=10)


@admin_router.get("/overview")
async def admin_overview(staff: dict = Depends(VIEW)):
    return await _call(pools.admin_overview())


@admin_router.post("/{slug}/allocations")
async def admin_deploy(slug: str, body: AllocationBody, staff: dict = Depends(ACT)):
    return await _call(pools.deploy(actor_of(staff), slug, body.amount_cents, body.program, body.note))


@admin_router.post("/allocations/{allocation_id}/settle")
async def admin_settle(allocation_id: str, body: SettleBody, staff: dict = Depends(ACT)):
    return await _call(pools.settle(actor_of(staff), allocation_id, body.returned_cents, body.note))


@admin_router.post("/{slug}/payouts/preview")
async def admin_payout_preview(slug: str, body: PreviewBody, staff: dict = Depends(ACT)):
    return await _call(pools.payout_preview(slug, body.amount_cents))


@admin_router.post("/{slug}/payouts")
async def admin_declare_payout(slug: str, body: PayoutBody, staff: dict = Depends(ACT)):
    return await _call(pools.declare_payout(actor_of(staff), slug, body.amount_cents, body.period, body.note))


@admin_router.post("/{slug}/status")
async def admin_status(slug: str, body: StatusBody, staff: dict = Depends(ACT)):
    result = await _call(pools.set_status(actor_of(staff), slug, body.status))
    return result if isinstance(result, JSONResponse) else {"slug": slug, "status": result["status"]}


@admin_router.post("/run")
async def admin_run(staff: dict = Depends(ACT)):
    return await _call(pools.run_jobs())
