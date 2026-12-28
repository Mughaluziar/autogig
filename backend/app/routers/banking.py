"""Banking API. SIMULATED SETTLEMENT — no bank or chain is contacted.

Any signed-in role:
GET    /api/banking/overview                     balances, linked accounts, recent transfers
GET    /api/banking/accounts                     POST {holder, nickname, routing, accountNumber, kind}
POST   /api/banking/accounts/{id}/verify         {amounts: [cents, cents]}  (micro-deposits)
DELETE /api/banking/accounts/{id}
GET    /api/banking/transfers                    POST {kind, amountCents, idempotencyKey, bankAccountId?, address?,
                                                       cryptoAddressId?, recipientEmail?, note?}
GET    /api/banking/transactions                 ?currency&direction&category&from&to&q&before&limit  (ledger history)
GET    /api/banking/transactions.csv             same filters, as a spreadsheet-safe CSV
GET    /api/banking/crypto/addresses             POST {label, address, source, signature}; DELETE /{id}  (own wallets
                                                 on Base; signature over the message from POST .../challenge {address})
GET    /api/banking/cards                        POST (issue); POST /{id}/status {action}; POST /{id}/controls {...}
POST   /api/banking/cards/{id}/simulate          {merchant, category, channel, amountCents, idempotencyKey}
POST   /api/banking/cards/transactions/{id}/refund
GET    /api/banking/statements?month=YYYY-MM
POST   /api/banking/advance-payout               {advanceId, currency: usd|usdc}
GET    /api/banking/financing/estimate           indicative range from verified revenue
GET    /api/banking/financing                    POST an application; POST /{id}/withdraw
Platform owners:
GET    /api/banking/admin/financing              POST /api/banking/admin/financing/{id} {status, note}
"""
from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from ..auth import current_user, require_owner
from ..capital import banking, cards, ledger, store
from .capital import _call, _out, advance_out

router = APIRouter(prefix="/banking", tags=["banking"])

IDEM = dict(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def account_out(account: dict) -> dict:
    out = _out(account, drop=("version", "user_id", "micro_deposits", "routing", "fingerprint", "provider_ref"))
    out["routingLast4"] = account["routing"][-4:]
    # Simulated settlement: no deposit reaches a real bank, so show the two
    # amounts the bank would have received. Removed with a real partner.
    if account["status"] == "pending" and ledger.SETTLEMENT == "simulated":
        out["simulatedDeposits"] = account["micro_deposits"]
    return out


def transfer_out(record: dict) -> dict:
    return _out(record, drop=("version", "user_id", "idem", "counterparty_id", "sender_label"))


def address_out(record: dict) -> dict:
    return _out(record, drop=("version", "user_id", "address_lower", "live"))


def card_out(card: dict | None) -> dict | None:
    if card is None:
        return None
    out = _out(card, drop=("version", "user_id", "live", "spend_day", "spend_cents", "provider_ref"))
    out["spentTodayCents"] = cards.spent_today(card)
    out["expires"] = cards.expires_label(card)
    return out


def card_txn_out(txn: dict) -> dict:
    out = _out(txn, drop=("version", "user_id", "idem", "day", "reserved"))
    if txn.get("decline_reason"):
        out["declineText"] = cards.DECLINE_TEXT.get(txn["decline_reason"], "Declined.")
    return out


def application_out(app: dict) -> dict:
    return _out(app, drop=("version", "user_id"))


@router.get("/overview")
async def overview(user: dict = Depends(current_user)):
    data = await banking.overview(user["id"])
    return {**data, "accounts": [account_out(a) for a in data["accounts"]],
            "transfers": [transfer_out(t) for t in data["transfers"]],
            "applications": [application_out(a) for a in data["applications"]],
            "cryptoAddresses": [address_out(a) for a in await banking.crypto_addresses(user["id"])],
            "card": card_out(await cards.current(user["id"]))}


class AccountBody(BaseModel):
    holder: str = Field(max_length=120)
    nickname: str = Field(default="", max_length=40)
    routing: str = Field(max_length=20)
    account_number: str = Field(alias="accountNumber", max_length=30)
    kind: str = Field(default="checking", max_length=10)


class VerifyBody(BaseModel):
    amounts: list[int] = Field(min_length=2, max_length=2)


@router.get("/accounts")
async def accounts(user: dict = Depends(current_user)):
    return [account_out(a) for a in await store.find("bank_accounts", {"user_id": user["id"]})
            if a["status"] != "removed"]


@router.post("/accounts")
async def add_account(body: AccountBody, user: dict = Depends(current_user)):
    result = await _call(banking.add_bank_account(user["id"], holder=body.holder, nickname=body.nickname,
                                                  routing=body.routing, account_number=body.account_number,
                                                  kind=body.kind))
    return result if isinstance(result, JSONResponse) else account_out(result)


@router.post("/accounts/{account_id}/verify")
async def verify_account(account_id: str, body: VerifyBody, user: dict = Depends(current_user)):
    result = await _call(banking.verify_bank_account(user["id"], account_id, body.amounts))
    return result if isinstance(result, JSONResponse) else account_out(result)


@router.delete("/accounts/{account_id}")
async def remove_account(account_id: str, user: dict = Depends(current_user)):
    result = await _call(banking.remove_bank_account(user["id"], account_id))
    return result if isinstance(result, JSONResponse) else {"status": "ok"}


class TransferBody(BaseModel):
    kind: str = Field(max_length=20)
    amount_cents: int = Field(alias="amountCents", gt=0)
    idempotency_key: str = Field(alias="idempotencyKey", **IDEM)
    bank_account_id: str | None = Field(default=None, alias="bankAccountId", max_length=64)
    address: str | None = Field(default=None, max_length=64)
    crypto_address_id: str | None = Field(default=None, alias="cryptoAddressId", max_length=64)
    recipient_email: str | None = Field(default=None, alias="recipientEmail", max_length=320)
    note: str | None = Field(default=None, max_length=300)


@router.get("/transfers")
async def transfers(user: dict = Depends(current_user)):
    return [transfer_out(t) for t in await store.find("bank_transfers", {"user_id": user["id"]}, limit=500)
            if t["status"] != "posting"]


@router.post("/transfers")
async def create_transfer(body: TransferBody, user: dict = Depends(current_user)):
    result = await _call(banking.transfer(user["id"], kind=body.kind, amount_cents=body.amount_cents,
                                          idem=body.idempotency_key, bank_account_id=body.bank_account_id,
                                          address=body.address, crypto_address_id=body.crypto_address_id,
                                          recipient_email=body.recipient_email, note=body.note))
    if isinstance(result, JSONResponse):
        return result
    return {"transfer": transfer_out(result), "balances": await banking.balances_for(user["id"])}


def _history_filters(currency, direction, category, start, end, q) -> dict:
    return {"currency": currency, "direction": direction, "category": category, "start": start, "end": end, "search": q}


@router.get("/transactions")
async def transactions(currency: str | None = Query(default=None, max_length=4),
                       direction: str | None = Query(default=None, max_length=3),
                       category: str | None = Query(default=None, max_length=12),
                       start: str | None = Query(default=None, alias="from", max_length=10),
                       end: str | None = Query(default=None, alias="to", max_length=10),
                       q: str | None = Query(default=None, max_length=80),
                       before: int | None = Query(default=None, ge=1),
                       limit: int = Query(default=50, ge=1, le=200),
                       user: dict = Depends(current_user)):
    return await _call(banking.transactions(user["id"], before=before, limit=limit,
                                            **_history_filters(currency, direction, category, start, end, q)))


@router.get("/transactions.csv")
async def transactions_csv(currency: str | None = Query(default=None, max_length=4),
                           direction: str | None = Query(default=None, max_length=3),
                           category: str | None = Query(default=None, max_length=12),
                           start: str | None = Query(default=None, alias="from", max_length=10),
                           end: str | None = Query(default=None, alias="to", max_length=10),
                           q: str | None = Query(default=None, max_length=80),
                           user: dict = Depends(current_user)):
    result = await _call(banking.transactions_csv(user["id"], **_history_filters(currency, direction, category, start, end, q)))
    if isinstance(result, JSONResponse):
        return result
    return Response(result, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="autopilot-transactions.csv"', "Cache-Control": "no-store"})


# --------------------------------------------------------------------------- #
# Linked crypto wallets
# --------------------------------------------------------------------------- #
class AddressBody(BaseModel):
    label: str = Field(default="", max_length=60)
    address: str = Field(max_length=64)
    source: str = Field(default="manual", max_length=20)
    signature: str | None = Field(default=None, max_length=200)


class ChallengeBody(BaseModel):
    address: str = Field(max_length=64)


@router.post("/crypto/addresses/challenge")
async def crypto_address_challenge(body: ChallengeBody, user: dict = Depends(current_user)):
    """Step 1 of linking a wallet: the message to sign with it (personal_sign). Expires in ten minutes."""
    return await _call(banking.crypto_address_challenge(user["id"], body.address))


@router.get("/crypto/addresses")
async def crypto_addresses(user: dict = Depends(current_user)):
    return [address_out(a) for a in await banking.crypto_addresses(user["id"])]


@router.post("/crypto/addresses")
async def add_crypto_address(body: AddressBody, user: dict = Depends(current_user)):
    result = await _call(banking.add_crypto_address(user["id"], label=body.label, address=body.address,
                                                    source=body.source, signature=body.signature))
    return result if isinstance(result, JSONResponse) else address_out(result)


@router.delete("/crypto/addresses/{address_id}")
async def remove_crypto_address(address_id: str, user: dict = Depends(current_user)):
    result = await _call(banking.remove_crypto_address(user["id"], address_id))
    return result if isinstance(result, JSONResponse) else {"status": "ok"}


# --------------------------------------------------------------------------- #
# Virtual debit card (simulated)
# --------------------------------------------------------------------------- #
class CardStatusBody(BaseModel):
    action: str = Field(max_length=10)


class CardControlsBody(BaseModel):
    per_transaction_limit_cents: int | None = Field(default=None, alias="perTransactionLimitCents", gt=0)
    daily_limit_cents: int | None = Field(default=None, alias="dailyLimitCents", gt=0)
    online_enabled: bool | None = Field(default=None, alias="onlineEnabled")
    atm_enabled: bool | None = Field(default=None, alias="atmEnabled")


class CardPurchaseBody(BaseModel):
    merchant: str = Field(default="", max_length=60)
    category: str = Field(default="other", max_length=20)
    channel: str = Field(default="online", max_length=10)
    amount_cents: int = Field(alias="amountCents", gt=0)
    idempotency_key: str = Field(alias="idempotencyKey", **IDEM)


@router.get("/cards")
async def card_overview(user: dict = Depends(current_user)):
    return {
        "settlement": ledger.SETTLEMENT, "card": card_out(await cards.current(user["id"])),
        "transactions": [card_txn_out(t) for t in await cards.transactions_for(user["id"])],
        "limits": {"minLimitCents": cards.MIN_LIMIT_CENTS, "maxPerTransactionCents": cards.MAX_PER_TRANSACTION_CENTS,
                   "maxDailyCents": cards.MAX_DAILY_CENTS},
        "categories": list(cards.CATEGORIES), "channels": list(cards.CHANNELS),
        "balances": await banking.balances_for(user["id"]),
    }


@router.post("/cards")
async def issue_card(user: dict = Depends(current_user)):
    result = await _call(cards.issue(user["id"]))
    return result if isinstance(result, JSONResponse) else card_out(result)


@router.post("/cards/{card_id}/status")
async def card_status(card_id: str, body: CardStatusBody, user: dict = Depends(current_user)):
    result = await _call(cards.set_status(user["id"], card_id, body.action))
    return result if isinstance(result, JSONResponse) else card_out(result)


@router.post("/cards/{card_id}/controls")
async def card_controls(card_id: str, body: CardControlsBody, user: dict = Depends(current_user)):
    result = await _call(cards.update_controls(user["id"], card_id, per_transaction_cents=body.per_transaction_limit_cents,
                                               daily_cents=body.daily_limit_cents, online=body.online_enabled,
                                               atm=body.atm_enabled))
    return result if isinstance(result, JSONResponse) else card_out(result)


@router.post("/cards/{card_id}/simulate")
async def card_simulate(card_id: str, body: CardPurchaseBody, user: dict = Depends(current_user)):
    result = await _call(cards.authorize(user["id"], card_id, merchant=body.merchant, category=body.category,
                                         channel=body.channel, amount_cents=body.amount_cents, idem=body.idempotency_key))
    if isinstance(result, JSONResponse):
        return result
    return {"transaction": card_txn_out(result), "card": card_out(await store.get("debit_cards", card_id, user_id=user["id"])),
            "balances": await banking.balances_for(user["id"])}


@router.post("/cards/transactions/{txn_id}/refund")
async def card_refund(txn_id: str, user: dict = Depends(current_user)):
    result = await _call(cards.refund(user["id"], txn_id))
    if isinstance(result, JSONResponse):
        return result
    return {"transaction": card_txn_out(result), "balances": await banking.balances_for(user["id"])}


@router.get("/statements")
async def statements(month: str = Query(max_length=7), user: dict = Depends(current_user)):
    return await _call(banking.statement(user["id"], month))


class PayoutBody(BaseModel):
    advance_id: str = Field(alias="advanceId", min_length=1, max_length=64)
    currency: str = Field(default="usdc", max_length=4)


@router.post("/advance-payout")
async def advance_payout(body: PayoutBody, user: dict = Depends(current_user)):
    result = await _call(banking.payout_advance(user["id"], body.advance_id, body.currency))
    if isinstance(result, JSONResponse):
        return result
    return {"advance": advance_out(result), "balances": await banking.balances_for(user["id"])}


@router.get("/financing/estimate")
async def financing_estimate(user: dict = Depends(current_user)):
    return await banking.financing_estimate(user["id"])


class FinancingBody(BaseModel):
    amount_cents: int = Field(alias="amountCents", gt=0)
    product: str = Field(max_length=20)
    purpose: str = Field(max_length=1200)
    business_type: str = Field(alias="businessType", max_length=20)
    years_in_business: str = Field(alias="yearsInBusiness", max_length=5)
    team_size: int = Field(default=1, alias="teamSize", ge=1, le=10_000)
    monthly_revenue_cents: int = Field(default=0, alias="monthlyRevenueCents", ge=0)
    consent: bool = False


@router.get("/financing")
async def financing(user: dict = Depends(current_user)):
    return [application_out(a) for a in await store.find("financing_applications", {"user_id": user["id"]}, limit=50)]


@router.post("/financing")
async def apply(body: FinancingBody, user: dict = Depends(current_user)):
    result = await _call(banking.apply_for_financing(
        user, amount_cents=body.amount_cents, product=body.product, purpose=body.purpose,
        business_type=body.business_type, years_in_business=body.years_in_business, team_size=body.team_size,
        monthly_revenue_cents=body.monthly_revenue_cents, consent=body.consent))
    return result if isinstance(result, JSONResponse) else application_out(result)


@router.post("/financing/{app_id}/withdraw")
async def withdraw_application(app_id: str, user: dict = Depends(current_user)):
    result = await _call(banking.withdraw_application(user["id"], app_id))
    return result if isinstance(result, JSONResponse) else application_out(result)


class ReviewBody(BaseModel):
    status: str = Field(max_length=20)
    note: str = Field(default="", max_length=300)


@router.get("/admin/financing")
async def admin_financing(owner: dict = Depends(require_owner)):
    rows = await store.find("financing_applications", {"status": {"$in": ["submitted", "in_review"]}}, limit=500)
    return [application_out(a) | {"userId": a["user_id"]} for a in rows]


@router.post("/admin/financing/{app_id}")
async def admin_review(app_id: str, body: ReviewBody, owner: dict = Depends(require_owner)):
    result = await _call(banking.review_application(owner, app_id, body.status, body.note))
    return result if isinstance(result, JSONResponse) else application_out(result)
