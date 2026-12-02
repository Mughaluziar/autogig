"""Verification center API (the signed-in member's own checks). SIMULATED provider until partner APIs are approved.

GET  /api/verification                         level, what each level unlocks, latest check per type, bank accounts
GET  /api/verification/checks                  my check history
GET  /api/verification/disclosures/{type}      background or credit disclosure text and version
POST /api/verification/consents                {type, version, accepted}
POST /api/verification/identity                {legalName, dateOfBirth, country, idType, idNumber}
POST /api/verification/background              (needs identity + consent)
POST /api/verification/credit                  (needs identity + consent; US only; soft pull)
POST /api/verification/income                  {declaredAnnualCents, source, method}
POST /api/verification/bank-accounts/{id}      {method: instant | micro_deposits, amounts?}

The identity document number and date of birth are sent to the provider and never stored: a check keeps the last
four characters, the birth year and a keyed fingerprint (to spot one document on two accounts).
"""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..auth import current_user
from ..security import client_ip
from ..verification import service
from .capital import _iso, _out

router = APIRouter(prefix="/verification", tags=["verification"])


def _fail(exc: service.VerificationError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


async def _call(coro):
    try:
        return await coro
    except service.VerificationError as exc:
        return _fail(exc)


def check_out(check: dict | None) -> dict | None:
    if check is None:
        return None
    return _out(check, drop=("version", "user_id", "inflight", "fingerprint", "provider_ref", "consent_id"))


@router.get("")
async def overview(user: dict = Depends(current_user)):
    state = await service.state(user["id"])
    return _iso({
        "level": state["level"], "levels": service.LEVELS, "identityOk": state["identity_ok"],
        "legacyIdentity": state["legacy_identity"], "bankOk": state["bank_ok"], "incomeOk": state["income_ok"],
        "backgroundOk": state["background_ok"],
        "checks": {t: check_out(c) for t, c in state["checks"].items()},
        "bankAccounts": [{"id": a["id"], "nickname": a["nickname"], "last4": a["last4"], "holder": a["holder"],
                          "status": a["status"], "check": check_out(state["bank_checks"].get(a["id"]))}
                         for a in state["bank_accounts"]],
        "disclosures": {t: {"version": d["version"], "title": d["title"]} for t, d in service.DISCLOSURES.items()},
        "simulated": True,
    })


@router.get("/checks")
async def history(user: dict = Depends(current_user)):
    return [check_out(c) for c in await service.checks.find({"user_id": user["id"]}, limit=100)]


@router.get("/disclosures/{check_type}")
async def disclosure(check_type: str, user: dict = Depends(current_user)):
    if check_type not in service.DISCLOSURES:
        return JSONResponse(status_code=404, content={"detail": "No disclosure for that check."})
    return {"type": check_type, **service.DISCLOSURES[check_type]}


class ConsentBody(BaseModel):
    type: str = Field(max_length=20)
    version: str = Field(max_length=20)
    accepted: bool = False


@router.post("/consents")
async def consent(body: ConsentBody, request: Request, user: dict = Depends(current_user)):
    result = await _call(service.record_consent(user, body.type, version=body.version, accepted=body.accepted,
                                                ip=client_ip(request), user_agent=request.headers.get("user-agent", "")))
    return result if isinstance(result, JSONResponse) else {"id": result["id"], "type": result["type"],
                                                            "version": result["disclosure_version"], "createdAt": _iso(result["created_at"])}


class IdentityBody(BaseModel):
    legal_name: str = Field(alias="legalName", max_length=120)
    date_of_birth: str = Field(alias="dateOfBirth", max_length=10)
    country: str = Field(max_length=2)
    id_type: str = Field(alias="idType", max_length=20)
    id_number: str = Field(alias="idNumber", max_length=30)


@router.post("/identity")
async def identity(body: IdentityBody, user: dict = Depends(current_user)):
    result = await _call(service.start_identity(user, legal_name=body.legal_name, date_of_birth=body.date_of_birth,
                                                country=body.country, id_type=body.id_type, id_number=body.id_number))
    return result if isinstance(result, JSONResponse) else check_out(result)


@router.post("/background")
async def background(user: dict = Depends(current_user)):
    result = await _call(service.start_background(user))
    return result if isinstance(result, JSONResponse) else check_out(result)


@router.post("/credit")
async def credit(user: dict = Depends(current_user)):
    result = await _call(service.start_credit(user))
    return result if isinstance(result, JSONResponse) else check_out(result)


class IncomeBody(BaseModel):
    declared_annual_cents: int = Field(alias="declaredAnnualCents", gt=0)
    source: str = Field(max_length=30)
    method: str = Field(max_length=30)


@router.post("/income")
async def income(body: IncomeBody, user: dict = Depends(current_user)):
    result = await _call(service.start_income(user, declared_annual_cents=body.declared_annual_cents,
                                              source=body.source, method=body.method))
    return result if isinstance(result, JSONResponse) else check_out(result)


class BankBody(BaseModel):
    method: str = Field(max_length=20)
    amounts: list[int] | None = Field(default=None, max_length=2)


@router.post("/bank-accounts/{account_id}")
async def bank_account(account_id: str, body: BankBody, user: dict = Depends(current_user)):
    result = await _call(service.start_bank_account(user, account_id, method=body.method, amounts=body.amounts))
    return result if isinstance(result, JSONResponse) else check_out(result)
