"""Account settings: where you're signed in, two-step sign-in, sign-in methods, and display preferences.

Every route is under /me/, so a personal API key can't call any of them (security._KEY_BLOCKED). Changes that would
let someone keep or widen access (turning two-step on, linking a sign-in method) need the password, or, for an account
without one, a sign-in from the last 10 minutes. Turning two-step off needs that and a current code.

Contract for the page: docs/account-settings.md.
"""
import time
from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import auth, db, email as mail, oauth, refresh, repo, session as sessions
from ..account_settings import devices, preferences, two_step
from ..auth import current_user

router = APIRouter(tags=["account settings"])

FRESH_SIGN_IN_SECONDS = 600
SETUP_ATTEMPTS = 5


async def _account(user: dict) -> dict:
    doc = await db.find_user(user["email"])
    if not doc or doc["id"] != user["id"]:
        raise HTTPException(401, "This account no longer exists.")
    return doc


def _claims(request: Request) -> dict:
    return getattr(request.state, "claims", None) or {}


async def _confirm(doc: dict, password: str | None, request: Request) -> None:
    """Proof that the account owner is at the keyboard: the password (wrong guesses count toward the sign-in lockout),
    or, for an account that signs in only with Google, Apple, GitHub or Microsoft, a sign-in from the last 10 minutes.
    A token re-issued inside a session keeps its original sign-in time, so it doesn't count as a new sign-in."""
    if doc.get("password_hash"):
        await auth.check_login_allowed(doc["email"])
        if not password or not auth.verify_password(doc, password):
            if password:
                await auth.record_login_failure(doc["email"])
            raise HTTPException(403, "Enter your current password to continue.")
        return
    claims = _claims(request)
    signed_in = claims.get("auth_time") or claims.get("iat") or 0
    if time.time() - signed_in > FRESH_SIGN_IN_SECONDS:
        raise HTTPException(403, "Sign in again to continue: this change needs a sign-in from the last 10 minutes.")


async def _notify(doc: dict, change: str) -> None:
    if mail.enabled() and db.is_email_verified(doc):
        try:
            await mail.send_email(doc["email"], *mail.security_change_email(doc.get("name", ""), change))
        except Exception:
            pass                          # a notice must never undo or fail the change itself


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------------------------------------------
# Where you're signed in
# --------------------------------------------------------------------------------------------------------------
@router.get("/me/sessions")
async def list_sessions(request: Request, user: dict = Depends(current_user)):
    doc = await _account(user)
    claims = _claims(request)
    jti, family = claims.get("jti", ""), str(claims.get("rf") or "")
    rows = await devices.list_for(doc, jti)
    mobile = await refresh.rows_for(doc, family)               # each native device sign-in, with its refresh token
    if jti and not family and not any(r["current"] for r in rows):
        # This session's row may be missing (another server removed it, or it was never written): add it now.
        await devices.touch(request, claims, force=True)
        rows = await devices.list_for(doc, jti)
    out = rows + mobile
    out.sort(key=lambda r: not r["current"])                   # this session first
    return {"sessions": out}


@router.delete("/me/sessions/{session_id}")
async def end_session(session_id: str, request: Request, user: dict = Depends(current_user)):
    doc = await _account(user)
    claims = _claims(request)
    jti, family = claims.get("jti", ""), str(claims.get("rf") or "")
    row = await devices.find(doc, session_id)
    if row is None:
        device = await refresh.find_by_public_id(doc, session_id)
        if device is None:
            raise HTTPException(404, "That session has already ended.")
        if device["_id"] == family:
            raise HTTPException(409, "This is the session you're using now. Use Sign out instead.")
        await refresh.revoke_family(device["_id"], "ended_by_user")
        await repo.log_activity(doc["id"], "Security", f"Signed out a session ({device.get('device') or 'unknown device'})")
        return {"ok": True, "sessions": [*await devices.list_for(doc, jti), *await refresh.rows_for(doc, family)]}
    if row["id"] == jti:
        raise HTTPException(409, "This is the session you're using now. Use Sign out instead.")
    await devices.end(doc, row)
    await repo.log_activity(doc["id"], "Security", f"Signed out a session ({row.get('device') or 'unknown device'})")
    return {"ok": True, "sessions": [*await devices.list_for(doc, jti), *await refresh.rows_for(doc, family)]}


@router.post("/me/sessions/sign-out-others")
async def end_other_sessions(request: Request, response: Response, user: dict = Depends(current_user)):
    """Every other session ends at once (session_version moves on, as after a password change). This browser gets a
    fresh session that keeps its sign-in method and time."""
    doc = await _account(user)
    updated = await db.compare_and_update_user(doc["email"], doc["id"], "session_version", doc.get("session_version"),
                                               {}, bump_session=True)
    if not updated:
        raise HTTPException(409, "Your sessions just changed. Reload the page and try again.")
    await devices.forget_all(doc["id"])
    family = auth.carried(request)["family"]
    await refresh.revoke_all(doc["id"], "signed_out_others", keep=family)
    from . import auth as auth_routes         # (imported here: routers.auth imports modules that import this one)
    token = auth.create_access_token(db._public_user(updated), email_verified=not auth_routes._needs_verification(updated),
                                     session_version=updated.get("session_version", 0), **auth.carried(request))
    if family:                                # this native sign-in stays: it follows the new session version
        await refresh.rebind(family, updated, jwt.decode(token, options={"verify_signature": False}))
    await repo.log_activity(doc["id"], "Security", "Signed out of every other session")
    return sessions.issue(request, response, {"ok": True, "token": token})


# --------------------------------------------------------------------------------------------------------------
# Two-step sign-in
# --------------------------------------------------------------------------------------------------------------
class PasswordBody(BaseModel):
    password: str | None = Field(default=None, max_length=200)


class LinkBody(BaseModel):
    password: str | None = Field(default=None, max_length=200)
    next: str = Field(default="", max_length=300)          # where the browser lands afterwards (a relative path)


class CodeBody(BaseModel):
    code: str = Field(max_length=20)


class DisableBody(BaseModel):
    password: str | None = Field(default=None, max_length=200)
    code: str = Field(default="", max_length=20)
    recoveryCode: str = Field(default="", max_length=40)


@router.get("/me/two-step")
async def two_step_status(user: dict = Depends(current_user)):
    return two_step.status(await _account(user))


@router.post("/me/two-step/setup")
async def two_step_setup(body: PasswordBody, request: Request, user: dict = Depends(current_user)):
    """Step 1 of turning it on: a new secret for the authenticator app. Nothing changes until step 2."""
    doc = await _account(user)
    if two_step.enabled(doc):
        raise HTTPException(409, "Two-step sign-in is already on.")
    await _confirm(doc, body.password, request)
    secret = two_step.new_secret()
    lifetime = two_step.SETUP_MINUTES * 60
    await db.update_user(doc["email"], {"totp_pending": {
        "secret": two_step.seal(secret), "expires_at": time.time() + lifetime, "attempts": 0}})
    return {"secret": two_step.grouped(secret), "otpauthUri": two_step.otpauth_uri(secret, doc["email"]),
            "issuer": two_step.ISSUER, "digits": two_step.DIGITS, "period": two_step.PERIOD,
            "expiresInSeconds": lifetime}


@router.post("/me/two-step/enable")
async def two_step_enable(body: CodeBody, user: dict = Depends(current_user)):
    """Step 2: the first code from the app turns it on. The recovery codes are shown this once."""
    doc = await _account(user)
    if two_step.enabled(doc):
        raise HTTPException(409, "Two-step sign-in is already on.")
    pending = doc.get("totp_pending") or {}
    if not pending or pending.get("expires_at", 0) < time.time():
        raise HTTPException(410, "The setup expired. Start again.")
    if pending.get("attempts", 0) >= SETUP_ATTEMPTS:
        raise HTTPException(429, "Too many wrong codes. Start the setup again.")
    try:
        secret = two_step.unseal(pending.get("secret", ""))
    except two_step.SecretUnavailable:
        raise HTTPException(410, "The setup expired. Start again.") from None
    step = two_step.matching_step(secret, body.code)
    if step is None:
        await db.compare_and_update_user(doc["email"], doc["id"], "totp_pending", pending,
                                         {"totp_pending": {**pending, "attempts": pending.get("attempts", 0) + 1}})
        raise HTTPException(400, "That code isn't right. Check that your phone's clock is set automatically, "
                                 "then enter the newest code.")
    codes = two_step.new_recovery_codes()
    updated = await db.compare_and_update_user(doc["email"], doc["id"], "totp_pending", pending, {
        "totp_secret": pending["secret"], "totp_last_step": step,
        "totp_recovery": [two_step.recovery_hash(doc["id"], c) for c in codes], "two_step_enabled_at": _now_iso(),
    }, unset=("totp_pending",))
    if not updated:
        raise HTTPException(409, "The setup changed. Start again.")
    await refresh.revoke_all(doc["id"], "two_step_changed")        # native sign-ins start again, now with the code
    await repo.log_activity(doc["id"], "Security", "Two-step sign-in turned on")
    await _notify(updated, "Two-step sign-in was turned on. Signing in now also needs a code from your authenticator app.")
    return {"ok": True, "recoveryCodes": codes, **two_step.status(updated)}


@router.post("/me/two-step/disable")
async def two_step_disable(body: DisableBody, request: Request, user: dict = Depends(current_user)):
    doc = await _account(user)
    if not two_step.enabled(doc):
        raise HTTPException(409, "Two-step sign-in is already off.")
    await _confirm(doc, body.password, request)
    doc, _ = await two_step.consume(doc, body.code, body.recoveryCode)
    updated = await db.compare_and_update_user(doc["email"], doc["id"], "totp_secret", doc.get("totp_secret"), {},
                                               unset=two_step.FIELDS)
    if not updated:
        raise HTTPException(409, "Two-step sign-in just changed. Reload the page and try again.")
    await refresh.revoke_all(doc["id"], "two_step_changed")
    await repo.log_activity(doc["id"], "Security", "Two-step sign-in turned off")
    await _notify(updated, "Two-step sign-in was turned off. Signing in now needs only your password or linked account.")
    return {"ok": True, **two_step.status(updated)}


@router.post("/me/two-step/recovery-codes")
async def two_step_new_recovery_codes(body: CodeBody, user: dict = Depends(current_user)):
    """New recovery codes for a current app code. The old ones stop working."""
    doc = await _account(user)
    if not two_step.enabled(doc):
        raise HTTPException(409, "Turn on two-step sign-in first.")
    doc, _ = await two_step.consume(doc, body.code, "")
    codes = two_step.new_recovery_codes()
    updated = await db.compare_and_update_user(doc["email"], doc["id"], "totp_recovery", doc.get("totp_recovery"),
                                               {"totp_recovery": [two_step.recovery_hash(doc["id"], c) for c in codes]})
    if not updated:
        raise HTTPException(409, "Your recovery codes just changed. Reload the page and try again.")
    await refresh.revoke_all(doc["id"], "two_step_changed")
    await repo.log_activity(doc["id"], "Security", "New two-step recovery codes created")
    await _notify(updated, "New two-step recovery codes were created. The old ones no longer work.")
    return {"ok": True, "recoveryCodes": codes, **two_step.status(updated)}


# --------------------------------------------------------------------------------------------------------------
# Sign-in methods
# --------------------------------------------------------------------------------------------------------------
def _provider(provider: str) -> oauth.Provider:
    found = oauth.PROVIDERS.get(provider)
    if found is None:
        raise HTTPException(404, "Unknown sign-in provider.")
    return found


async def _methods_out(doc: dict) -> dict:
    identities = await db.list_identities(doc["email"])
    first: dict[str, dict] = {}
    for ident in identities:
        first.setdefault(ident.get("provider", ""), ident)
    has_password = bool(doc.get("password_hash"))
    providers = []
    for p in oauth.PROVIDERS.values():
        ident = first.get(p.id)
        others = (1 if has_password else 0) + sum(1 for i in identities if i.get("provider") != p.id)
        providers.append({
            "id": p.id, "name": p.name, "configured": oauth.configured(p.id), "linked": ident is not None,
            "email": (ident or {}).get("provider_email") or None,
            "linkedAt": (ident or {}).get("created_at") if ident else None,
            "canRemove": ident is not None and others > 0,
        })
    return {"password": {"set": has_password}, "providers": providers, "twoStep": two_step.status(doc)}


@router.get("/me/sign-in-methods")
async def sign_in_methods(user: dict = Depends(current_user)):
    return await _methods_out(await _account(user))


@router.post("/me/sign-in-methods/{provider}/link")
async def link_sign_in_method(provider: str, body: LinkBody, request: Request, response: Response,
                              user: dict = Depends(current_user)):
    """Returns the provider's sign-in URL; the page sends the browser there. The provider returns to /auth/callback,
    whose exchange links the account and answers {linked} instead of a session (see routers/auth.py)."""
    p = _provider(provider)
    if not oauth.configured(provider):
        raise HTTPException(409, f"{p.name} sign-in isn't set up on this server yet.")
    doc = await _account(user)
    if any(i.get("provider") == provider for i in await db.list_identities(doc["email"])):
        raise HTTPException(409, f"A {p.name} account is already linked. Remove it first, then link another one.")
    await _confirm(doc, body.password, request)
    from . import auth as auth_routes         # (imported here: routers.auth imports modules that import this one)
    return {"url": await auth_routes.begin_link(request, response, provider, doc, body.next)}


@router.delete("/me/sign-in-methods/{provider}")
async def unlink_sign_in_method(provider: str, user: dict = Depends(current_user)):
    p = _provider(provider)
    doc = await _account(user)
    identities = await db.list_identities(doc["email"])
    mine = [i for i in identities if i.get("provider") == provider]
    if not mine:
        raise HTTPException(404, f"No {p.name} account is linked.")
    others = (1 if doc.get("password_hash") else 0) + len(identities) - len(mine)
    if others == 0:
        raise HTTPException(409, "This is your only way to sign in. Set a password or link another sign-in "
                                 "method first.")
    for ident in mine:
        await db.unlink_identity(provider, ident["subject"], doc["email"])
    # Without this, the next sign-in with that account would link it again through the matching email address.
    removed = {f"{provider}:{i['subject']}" for i in mine}
    keep = [k for k in (doc.get("unlinked_identities") or []) if k not in removed]
    updated = await db.update_user(doc["email"], {"unlinked_identities": (keep + sorted(removed))[-20:]}) or doc
    await repo.log_activity(doc["id"], "Security", f"{p.name} sign-in removed")
    await _notify(updated, f"{p.name} sign-in was removed from your account.")
    return await _methods_out(updated)


# --------------------------------------------------------------------------------------------------------------
# Preferences
# --------------------------------------------------------------------------------------------------------------
class PreferencesBody(BaseModel):
    timeZone: str | None = Field(default=None, max_length=64)
    currency: str | None = Field(default=None, max_length=8)


@router.get("/me/preferences")
async def get_preferences(user: dict = Depends(current_user)):
    return preferences.out(await _account(user))


@router.patch("/me/preferences")
async def update_preferences(body: PreferencesBody, user: dict = Depends(current_user)):
    if body.timeZone is None and body.currency is None:
        raise HTTPException(422, "Nothing to change.")
    doc = await _account(user)
    chosen = preferences.of(doc)
    try:
        if body.timeZone is not None:
            chosen["timeZone"] = preferences.valid_time_zone(body.timeZone)
        if body.currency is not None:
            chosen["currency"] = preferences.valid_currency(body.currency)
    except preferences.PreferenceError as exc:
        raise HTTPException(422, str(exc)) from None
    updated = await db.update_user(doc["email"], {"preferences": chosen}) or doc
    await repo.log_activity(doc["id"], "Account", "Preferences updated")
    return preferences.out(updated)
