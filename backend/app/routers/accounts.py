"""Marketplace accounts and their verification (app/accounts). Agency accounts only.

GET    /api/marketplace-accounts                     {accounts, platforms}
GET    /api/marketplace-accounts/platforms           {platforms}
POST   /api/marketplace-accounts                     {platform, handle, profileUrl?}   add (self-declared)
PATCH  /api/marketplace-accounts/{id}                {handle?, profileUrl?}            a new handle resets verification
DELETE /api/marketplace-accounts/{id}
POST   /api/marketplace-accounts/{id}/code           a code to put in the public profile
POST   /api/marketplace-accounts/{id}/verify/profile read the profile and look for the code
POST   /api/marketplace-accounts/{id}/verify/email   {eml: base64 of the downloaded .eml file}
POST   /api/marketplace-accounts/import              {accounts: [{platform, handle, profileUrl?}]}  from the workspace

The contract for the page is docs/marketplace-accounts.md.
"""
import base64
import binascii
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from ..accounts import email_proof, platforms, service
from ..auth import current_user

router = APIRouter(prefix="/marketplace-accounts", tags=["accounts"])

_EML_CHARS = (email_proof.MAX_EML_BYTES // 3 + 1) * 4 + 50_000      # base64 of the largest file, with line breaks


class AccountIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: str = Field(min_length=1, max_length=60)
    handle: str = Field(min_length=1, max_length=120)
    profileUrl: str | None = Field(default=None, max_length=500)


class AccountPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    handle: str | None = Field(default=None, min_length=1, max_length=120)
    profileUrl: str | None = Field(default=None, max_length=500)


class EmailBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eml: str = Field(min_length=1, max_length=_EML_CHARS)


class ImportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accounts: list[Any] = Field(max_length=50)      # rows that aren't accounts are skipped, not refused


def _platforms() -> list[dict]:
    return [p.out() for p in platforms.PLATFORMS]


@router.get("")
async def list_accounts(user: dict = Depends(current_user)):
    return {"accounts": await service.list_out(user["id"]), "platforms": _platforms()}


@router.get("/platforms")
async def list_platforms(user: dict = Depends(current_user)):
    return {"platforms": _platforms()}


@router.post("", status_code=201)
async def add_account(body: AccountIn, user: dict = Depends(current_user)):
    acc = await service.add(user, body.platform, body.handle, body.profileUrl)
    return await service.one_out(user["id"], acc)


@router.post("/import")
async def import_accounts(body: ImportBody, response: Response, user: dict = Depends(current_user)):
    result = await service.import_rows(user, [r for r in body.accounts if isinstance(r, dict)])
    if result["imported"]:
        response.status_code = 201
    return {**result, "accounts": await service.list_out(user["id"])}


@router.patch("/{account_id}")
async def update_account(account_id: str, body: AccountPatch, user: dict = Depends(current_user)):
    acc = await service.update(user, account_id, body.handle, body.profileUrl)
    return await service.one_out(user["id"], acc)


@router.delete("/{account_id}")
async def remove_account(account_id: str, user: dict = Depends(current_user)):
    await service.remove(user, account_id)
    return {"ok": True}


@router.post("/{account_id}/code")
async def issue_code(account_id: str, user: dict = Depends(current_user)):
    return await service.one_out(user["id"], await service.issue_code(user, account_id))


@router.post("/{account_id}/verify/profile")
async def verify_profile(account_id: str, user: dict = Depends(current_user)):
    return await service.one_out(user["id"], await service.check_profile(user, account_id))


@router.post("/{account_id}/verify/email")
async def verify_email(account_id: str, body: EmailBody, user: dict = Depends(current_user)):
    try:
        raw = base64.b64decode("".join(body.eml.split()), validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "Send the .eml file's contents as base64.") from None
    if len(raw) > email_proof.MAX_EML_BYTES:
        raise HTTPException(413, "This file is too large. Upload a single email under 1 MB.")
    return await service.one_out(user["id"], await service.check_email(user, account_id, raw))
