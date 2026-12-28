"""Marketplace accounts: add, change, remove, verify, and the level each one has reached (see __init__.py)."""
import asyncio
import hashlib
import hmac
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from .. import ratelimit, records, repo
from ..config import get_settings
from ..orders import store as order_store
from . import email_proof, platforms, profile_proof, store
from .platforms import Platform

CHECKS_PER_MINUTE = 6


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, datetime):
        at = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def _parse(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def mask(address: str | None) -> str | None:
    if not address or "@" not in address:
        return None
    local, _, domain = address.partition("@")
    return f"{local[:1]}***@{domain}"


def _proof_key(*parts: str) -> str:
    return hmac.new(get_settings().secret_key.encode(), "|".join(parts).encode(), hashlib.sha256).hexdigest()


def _platform(acc: dict) -> Platform:
    return platforms.get(acc["platform"])


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
async def api_connections(user_id: str) -> dict[tuple[str, str], dict]:
    """Orders accounts connected through a platform API, by (platform id, handle in lower case). Includes connections
    that need reconnecting (see `level`), so the page can say so."""
    out = {}
    for row in await order_store.list_accounts(user_id):
        kind = (row.get("connection") or {}).get("kind", "email")
        platform = platforms.get(row.get("platform"))
        if kind != "email" and row.get("status") != "disabled" and platform and row.get("handle"):
            out[(platform.id, str(row["handle"]).lstrip("@").lower())] = row
    return out


def level(acc: dict, connection: dict | None) -> str:
    # A connection the platform stopped accepting proves nothing until the user reconnects it.
    if connection and order_store.connection_health(connection)["status"] != "needs_reauth":
        return "connected"
    return "verified" if acc.get("verification") else "self_declared"


def account_out(acc: dict, connections: dict[tuple[str, str], dict]) -> dict:
    platform = _platform(acc)
    connection = connections.get((acc["platform"], acc["handle_key"]))
    code = acc.get("code") or None
    if code and (_parse(code.get("expiresAt")) or _now()) <= _now():
        code = None
    return {
        "id": acc["id"], "platform": platform.id, "platformName": platform.name, "handle": acc["handle"],
        "profileUrl": acc.get("profile_url") or platform.profile_url(acc["handle"]),
        "level": level(acc, connection), "verification": acc.get("verification") or None,
        "code": {**code, "where": platform.code_where} if code else None,
        "connection": {"kind": "api", "ordersAccountId": connection["id"],
                       "label": connection.get("label") or platform.name,
                       "health": order_store.connection_health(connection)} if connection else None,
        "methods": {"profileCode": platform.profile_code is not None, "platformEmail": True},
        "createdAt": _iso(acc.get("created_at")), "updatedAt": _iso(acc.get("updated_at")),
    }


async def list_out(user_id: str) -> list[dict]:
    connections = await api_connections(user_id)
    return [account_out(a, connections) for a in await store.list_for(user_id)]


async def one_out(user_id: str, acc: dict) -> dict:
    return account_out(acc, await api_connections(user_id))


async def _own(user_id: str, account_id: str) -> dict:
    acc = await store.get(user_id, account_id)
    if acc is None:
        raise HTTPException(404, "Account not found")
    return acc


async def keeper_view(user_id: str) -> list[dict]:
    """What the Agent Fleet's Account Keeper reads: each marketplace profile (kind "profile"), then each API order
    connection (kind "connection") with its health, so a connection that needs reconnecting or keeps failing counts
    as an issue whether or not it is linked to a profile."""
    profiles = [{"kind": "profile", "platform": a["platformName"], "handle": a["handle"], "level": a["level"],
                 "status": "Unverified" if a["level"] == "self_declared" else a["level"].capitalize()}
                for a in await list_out(user_id)]
    connections = [{"kind": "connection", "platform": row.get("platform"), "label": row.get("label") or row.get("platform"),
                    "health": order_store.connection_health(row)}
                   for row in await order_store.list_accounts(user_id)
                   if (row.get("connection") or {}).get("kind", "email") in order_store.API_CONNECTION_KINDS
                   and row.get("status") != "disabled"]
    return profiles + connections


# --------------------------------------------------------------------------- #
# Changes
# --------------------------------------------------------------------------- #
def _checked(platform_key: str, handle: str, profile_url: str | None) -> tuple[Platform, str, str | None]:
    platform = platforms.get(platform_key)
    if platform is None:
        raise HTTPException(422, "AutoGig doesn't support that platform yet.")
    clean = platforms.clean_handle(handle)
    if clean is None:
        raise HTTPException(422, "Enter your username as it appears on the platform: letters, numbers, dots, "
                                 "dashes and underscores only.")
    url = (profile_url or "").strip() or None
    if url and (problem := platforms.profile_url_problem(platform, url)):
        raise HTTPException(422, problem)
    return platform, clean, url


async def add(user: dict, platform_key: str, handle: str, profile_url: str | None = None, *,
              log: bool = True) -> dict:
    platform, clean, url = _checked(platform_key, handle, profile_url)
    if len(await store.list_for(user["id"])) >= store.MAX_ACCOUNTS:
        raise HTTPException(409, f"You can add up to {store.MAX_ACCOUNTS} accounts.")
    try:
        acc = await store.accounts.insert({
            "user_id": user["id"], "platform": platform.id, "handle": clean, "handle_key": clean.lower(),
            "profile_url": url, "verification": None, "code": None,
        })
    except records.Conflict:
        raise HTTPException(409, f"You already added the {platform.name} profile {clean}.") from None
    if log:
        await repo.log_activity(user["id"], "Accounts", f"Added {platform.name} profile {clean} (not verified yet)")
    return acc


async def update(user: dict, account_id: str, handle: str | None, profile_url: str | None) -> dict:
    acc = await _own(user["id"], account_id)
    platform, clean, url = _checked(acc["platform"], handle if handle is not None else acc["handle"],
                                    profile_url if profile_url is not None else acc.get("profile_url"))
    fields = {"handle": clean, "handle_key": clean.lower(), "profile_url": url}
    if clean.lower() != acc["handle_key"]:
        # A different profile: what verified the old one says nothing about this one.
        fields.update(verification=None, code=None)
    try:
        updated = await store.accounts.update(acc["id"], fields, expect_version=acc["version"])
    except records.Conflict:
        raise HTTPException(409, f"You already added the {platform.name} profile {clean}.") from None
    if updated is None:
        raise HTTPException(409, "This account changed at the same moment. Try again.")
    if "verification" in fields:
        await store.drop_proofs(user["id"], acc["id"])
    return updated


async def remove(user: dict, account_id: str) -> None:
    acc = await _own(user["id"], account_id)
    await store.drop_proofs(user["id"], acc["id"])
    await store.accounts.delete(acc["id"], user_id=user["id"])
    await repo.log_activity(user["id"], "Accounts", f"Removed {_platform(acc).name} profile {acc['handle']}", "warning")


async def import_rows(user: dict, rows: list[dict]) -> dict:
    """One-time move of the browser's workspace accounts. They were never checked, so all are self-declared."""
    imported = skipped = 0
    for row in rows:
        try:
            await add(user, str(row.get("platform") or ""), str(row.get("handle") or ""),
                      row.get("profileUrl") if isinstance(row.get("profileUrl"), str) else None, log=False)
            imported += 1
        except HTTPException:
            skipped += 1
    if imported:
        await repo.log_activity(user["id"], "Accounts", f"Moved {imported} profile(s) from this browser (not verified yet)")
    return {"imported": imported, "skipped": skipped}


# --------------------------------------------------------------------------- #
# Verification
# --------------------------------------------------------------------------- #
async def _throttle(user_id: str) -> None:
    ok, wait = await ratelimit.allow("general", f"account-checks:{user_id}", CHECKS_PER_MINUTE)
    if not ok:
        raise HTTPException(429, "Too many checks. Wait a minute and try again.", headers={"Retry-After": str(wait)})


async def _claim(user_id: str, acc: dict, claims: list[tuple[str, str, str]]) -> None:
    """Record each (key, kind, refusal) proof for `acc`. A proof another account already used is refused with its
    message, and nothing is recorded."""
    for key, _, refusal in claims:
        used = await store.proofs.find_one({"key": key})
        if used and used["account_id"] != acc["id"]:
            raise HTTPException(409, refusal)
    added = []
    for key, kind, refusal in claims:
        try:
            added.append(await store.proofs.insert({"key": key, "kind": kind, "user_id": user_id,
                                                    "account_id": acc["id"]}))
        except records.Conflict:
            used = await store.proofs.find_one({"key": key})
            if used and used["account_id"] != acc["id"]:
                for row in added:
                    await store.proofs.delete(row["id"])
                raise HTTPException(409, refusal) from None


async def _verified(user: dict, acc: dict, method: str, evidence: dict) -> dict:
    verification = {"method": method, "verifiedAt": _iso(_now()), "evidence": evidence}
    updated = await store.accounts.update(acc["id"], {"verification": verification, "code": None},
                                          expect_version=acc["version"])
    if updated is None:
        raise HTTPException(409, "This account changed at the same moment. Try again.")
    how = "a code in the profile" if method == "profile_code" else "an email from the platform"
    await repo.log_activity(user["id"], "Accounts", f"Verified {_platform(acc).name} profile {acc['handle']} by {how}")
    return updated


async def issue_code(user: dict, account_id: str) -> dict:
    acc = await _own(user["id"], account_id)
    platform = _platform(acc)
    if platform.profile_code is None:
        raise HTTPException(422, f"{platform.name} profiles can't be checked for a code. Verify with an email "
                                 f"{platform.name} sent you instead.")
    code = acc.get("code")
    if code and (_parse(code.get("expiresAt")) or _now()) > _now() + timedelta(days=1):
        return acc
    code = {"value": profile_proof.new_code(), "issuedAt": _iso(_now()),
            "expiresAt": _iso(_now() + timedelta(days=profile_proof.CODE_DAYS))}
    updated = await store.accounts.update(acc["id"], {"code": code}, expect_version=acc["version"])
    if updated is None:
        raise HTTPException(409, "This account changed at the same moment. Try again.")
    return updated


async def check_profile(user: dict, account_id: str) -> dict:
    acc = await _own(user["id"], account_id)
    platform = _platform(acc)
    code = acc.get("code") or {}
    if platform.profile_code is None:
        raise HTTPException(422, f"{platform.name} profiles can't be checked for a code. Verify with an email "
                                 f"{platform.name} sent you instead.")
    if not code.get("value") or (_parse(code.get("expiresAt")) or _now()) <= _now():
        raise HTTPException(409, "Get a verification code first, and add it to your profile.")
    await _throttle(user["id"])
    try:
        text = await profile_proof.profile_text(platform, acc["handle"])
    except profile_proof.ProfileError as exc:
        raise HTTPException(exc.status, str(exc)) from None
    if not profile_proof.code_found(text, code["value"]):
        raise HTTPException(422, f"The code {code['value']} isn't on the profile yet. Add it to {platform.code_where}, "
                                 "save, and check again. A change can take a minute to show.")
    await _claim(user["id"], acc, [(
        _proof_key("profile", platform.id, acc["handle_key"]), "profile",
        f"This {platform.name} profile is already verified on another AutoGig account.")])
    source = "freelancer_api" if platform.profile_code == "freelancer_api" else "profile_page"
    return await _verified(user, acc, "profile_code", {"source": source,
                                                       "url": platform.profile_url(acc["handle"])})


async def check_email(user: dict, account_id: str, raw: bytes) -> dict:
    acc = await _own(user["id"], account_id)
    platform = _platform(acc)
    await _throttle(user["id"])
    try:
        proof = await asyncio.to_thread(email_proof.check, raw, platform, acc["handle"])
    except email_proof.ProofError as exc:
        raise HTTPException(422, str(exc)) from None
    # A platform-signed generic notification proves mailbox access, not ownership
    # of the particular marketplace handle entered above.
    if not proof.handle_seen:
        raise HTTPException(422, "The signed platform email must identify this profile handle.")
    if not proof.recipient or proof.recipient != user["email"].lower():
        raise HTTPException(422, "The platform email must be addressed to your AutoGig sign-in email and have a signed To header.")
    claims = [(_proof_key("email-signature", proof.signature_key), "email",
               "This email was already used to verify another account. Use a different email.")]
    if proof.recipient:
        claims.append((_proof_key("email-recipient", platform.id, proof.recipient), "mailbox",
                       f"Emails to this address already verified a different {platform.name} profile. One "
                       f"{platform.name} mailbox verifies one profile."))
    await _claim(user["id"], acc, claims)
    return await _verified(user, acc, "platform_email", {
        "signingDomain": proof.signing_domain, "sentAt": _iso(proof.sent_at), "recipient": mask(proof.recipient),
        "recipientIsYourEmail": bool(proof.recipient) and proof.recipient == user["email"].lower(),
        "handleSeen": proof.handle_seen,
    })
