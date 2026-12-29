"""Refresh tokens for the native mobile app.

Only a native sign-in gets one (`X-Session-Mode: native`; the web app's cookie login and plain bearer logins such as
scripts and tests do not). The access token stays a 60-minute JWT. A refresh token is a random opaque string; only a
keyed hash of it is stored, and it is never logged.

* A sign-in starts a *family* (one per device sign-in). Each use of a token retires it and issues the next one in the
  family, atomically: the retiring write only succeeds for a token that is still unused.
* A token expires 30 days after it was issued (so 30 days unused); the family ends 90 days after sign-in at the latest.
* A retired token that comes back is treated as theft: the whole family is revoked and the call answers 401.
* Lost response: the app may have sent a refresh whose answer never arrived. A used token is accepted once more only
  if (1) it is the latest one used, meaning the token that replaced it has never been used, and (2) less than
  RETRY_WINDOW_SECONDS passed since it was used. That call retires the unused replacement in the same atomic write
  that claims it, so the family never has two usable tokens. Any other use of a used token revokes the family.
  Used-token records are kept until the family itself can no longer be used, so late reuse is still detected.
* Every refresh re-reads the account: it must exist, keep the sign-in's session version (a password change or reset,
  "sign out other sessions", an email change or a scheduled deletion move it on), not be scheduled for deletion or
  suspended, and, if two-step sign-in is on, the family must have been created with it.
* Revoked on sign out, password change or reset, any two-step change, ending the session in the sessions list,
  and scheduled deletion. Expired records are removed by MongoDB's TTL index (`purge_at`).

Collections: `refresh_families` and `refresh_tokens` (MongoDB), plain dicts in memory mode.
"""
import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from . import clientip, db, records, session as sessions
from .auth import RETIRED_ROLES
from .config import get_settings

log = logging.getLogger("autopilot.refresh")

IDLE_SECONDS = 30 * 24 * 3600
ABSOLUTE_SECONDS = 90 * 24 * 3600
RETRY_WINDOW_SECONDS = 120
MAX_RETRY_CHAIN = 40               # retries are rate limited, so a chain inside the window is far shorter
SIGN_IN_LIMIT_PER_MINUTE = 10         # refresh calls per device sign-in (family)
IP_LIMIT_PER_MINUTE = 60              # refresh calls per client address, higher: a network can hold many phones
MAX_FAMILIES = 10                  # live device sign-ins per account; the least recently used one is ended first
PURGE_AFTER_END_SECONDS = 24 * 3600
TOKEN_PREFIX = "rt1_"
NATIVE_MODE = "native"
DEVICE_NAME_HEADER = "x-device-name"

_mem_families: dict[str, dict] = {}
_mem_tokens: dict[str, dict] = {}


class RefreshError(Exception):
    """The refresh token can't be used. Whatever the reason, the caller answers the same 401."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def reset_memory() -> None:
    _mem_families.clear()
    _mem_tokens.clear()


async def ensure_indexes() -> None:
    if not db.enabled():
        return
    d = db._get_db()
    await d.refresh_families.create_index("purge_at", expireAfterSeconds=0)
    await d.refresh_families.create_index([("user_id", 1), ("revoked_at", 1)])
    await d.refresh_tokens.create_index("purge_at", expireAfterSeconds=0)
    await d.refresh_tokens.create_index("family")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value):
    return records.aware(value)


def wants(request) -> bool:
    """A native app asked for a refresh token. Cookie logins never do."""
    return request.headers.get(sessions.MODE_HEADER, "").strip().lower() == NATIVE_MODE


def digest(token: str) -> str:
    return hmac.new(get_settings().secret_key.encode(), f"refresh|{token}".encode(), hashlib.sha256).hexdigest()


def _mint() -> tuple[str, str]:
    token = TOKEN_PREFIX + secrets.token_urlsafe(48)
    return token, digest(token)


def new_family_id() -> str:
    return uuid.uuid4().hex


# --------------------------------------------------------------------------- #
# Storage (MongoDB, or dicts in memory mode)
# --------------------------------------------------------------------------- #
async def _family(fid: str) -> dict | None:
    if not fid:
        return None
    if not db.enabled():
        return _mem_families.get(fid)
    return await db._get_db().refresh_families.find_one({"_id": fid})


async def _token(h: str) -> dict | None:
    if not db.enabled():
        return _mem_tokens.get(h)
    return await db._get_db().refresh_tokens.find_one({"_id": h})


async def _put_family(doc: dict) -> None:
    if not db.enabled():
        _mem_families[doc["_id"]] = doc
        return
    await db._get_db().refresh_families.insert_one(doc)


async def _put_token(doc: dict) -> None:
    if not db.enabled():
        _mem_tokens[doc["_id"]] = doc
        return
    await db._get_db().refresh_tokens.insert_one(doc)


async def _drop_token(h: str) -> None:
    if not db.enabled():
        _mem_tokens.pop(h, None)
        return
    await db._get_db().refresh_tokens.delete_one({"_id": h})


async def _claim(h: str, successor: str, at: datetime, *, by_retry: bool = False) -> bool:
    """Retire a token that is still unused. True only for the one caller that retired it. `by_retry` marks a token that
    a retry took out of use: nobody may ever present it (its reply was lost or it is the thief's), so it is never
    accepted again."""
    if not db.enabled():
        doc = _mem_tokens.get(h)
        if doc is None or doc["used_at"] is not None:
            return False
        doc["used_at"], doc["replaced_by"], doc["retry_retired"] = at, successor, by_retry   # no await between: atomic
        return True
    res = await db._get_db().refresh_tokens.update_one({"_id": h, "used_at": None},
                                                       {"$set": {"used_at": at, "replaced_by": successor,
                                                                 "retry_retired": by_retry}})
    return res.modified_count == 1


async def _update_family(fid: str, fields: dict, *, only_live: bool = False) -> bool:
    if not db.enabled():
        doc = _mem_families.get(fid)
        if doc is None or (only_live and doc.get("revoked_at") is not None):
            return False
        doc.update(fields)
        return True
    query = {"_id": fid, **({"revoked_at": None} if only_live else {})}
    return (await db._get_db().refresh_families.update_one(query, {"$set": fields})).modified_count == 1


async def _families_of(user_id: str) -> list[dict]:
    if not db.enabled():
        return [dict(f) for f in _mem_families.values() if f["user_id"] == user_id]
    return [f async for f in db._get_db().refresh_families.find({"user_id": user_id}).limit(200)]


# --------------------------------------------------------------------------- #
# Starting a family and rotating
# --------------------------------------------------------------------------- #
def _token_doc(token_hash: str, fam: dict, at: datetime) -> dict:
    expires = min(at + timedelta(seconds=IDLE_SECONDS), _aware(fam["abs_expires_at"]))
    return {"_id": token_hash, "family": fam["_id"], "user_id": fam["user_id"], "created_at": at,
            "expires_at": expires, "used_at": None, "replaced_by": None, "retry_retired": False,
            "purge_at": _aware(fam["abs_expires_at"]) + timedelta(seconds=PURGE_AFTER_END_SECONDS)}


def _live(fam: dict, at: datetime) -> bool:
    return fam.get("revoked_at") is None and _aware(fam["abs_expires_at"]) > at and _aware(fam["expires_at"]) > at


async def _purge_memory(at: datetime) -> None:
    if db.enabled():
        return
    for key, fam in list(_mem_families.items()):
        if _aware(fam["purge_at"]) <= at:
            _mem_families.pop(key, None)
    for key, tok in list(_mem_tokens.items()):
        if _aware(tok["purge_at"]) <= at:
            _mem_tokens.pop(key, None)


async def start(account: dict, family_id: str, claims: dict, *, method: str, device: str, ip_hint: str) -> dict:
    """A native sign-in just succeeded (two-step included): open its family and return the first refresh token.
    `claims` are the claims of the access token issued with it."""
    at = _now()
    await _purge_memory(at)
    live = [f for f in await _families_of(account["id"]) if _live(f, at)]
    while len(live) >= MAX_FAMILIES:
        oldest = min(live, key=lambda f: _aware(f["last_used_at"]))
        live.remove(oldest)
        await revoke_family(oldest["_id"], "too_many_devices")
    absolute = at + timedelta(seconds=ABSOLUTE_SECONDS)
    fam = {"_id": family_id, "user_id": account["id"], "sv": account.get("session_version", 0), "created_at": at,
           "last_used_at": at, "abs_expires_at": absolute, "expires_at": min(at + timedelta(seconds=IDLE_SECONDS), absolute),
           "purge_at": absolute + timedelta(seconds=PURGE_AFTER_END_SECONDS), "revoked_at": None, "reason": "",
           "method": method[:40], "auth_time": int(claims.get("auth_time") or claims.get("iat") or at.timestamp()),
           "mfa": "+" in method,          # True when the second step was completed for this sign-in
           "device": device[:80], "ip_hint": ip_hint,
           "jti": claims.get("jti", ""), "jti_exp": int(claims.get("exp", 0))}
    token, token_hash = _mint()
    await _put_family(fam)
    await _put_token(_token_doc(token_hash, fam, at))
    return {"refreshToken": token, "refreshExpiresIn": IDLE_SECONDS,
            "refreshAbsoluteExpiresAt": absolute.strftime("%Y-%m-%dT%H:%M:%SZ")}


def _account_problem(account: dict | None, fam: dict) -> str:
    """Why this family may not refresh any more ("" when it may). Re-read on every refresh."""
    from .account_settings import two_step                         # (imported here: avoids an import cycle)
    if account is None or account.get("id") != fam["user_id"]:
        return "account_gone"
    if account.get("role") in RETIRED_ROLES:
        return "role_retired"
    if account.get("session_version", 0) != fam.get("sv", 0):
        return "credentials_changed"
    if account.get("deletion_scheduled_for"):
        return "deletion_scheduled"
    if account.get("suspended") or account.get("suspended_at") or account.get("status") == "suspended":
        return "suspended"
    if two_step.enabled(account) and not fam.get("mfa"):
        return "two_step_required"
    return ""


async def family_id_of(token: str) -> str:
    """The sign-in a refresh token belongs to ("" if unknown). Only for rate limiting: it grants nothing."""
    if not isinstance(token, str) or not token.startswith(TOKEN_PREFIX) or len(token) > 200:
        return ""
    tok = await _token(digest(token))
    return tok["family"] if tok else ""


async def rotate(token: str) -> tuple[dict, dict, str]:
    """Exchange a refresh token for the family's next one. Returns (family, account, new refresh token) or raises
    RefreshError. The caller issues the access token."""
    if not isinstance(token, str) or not token.startswith(TOKEN_PREFIX) or len(token) > 200:
        raise RefreshError("malformed")
    at = _now()
    presented = digest(token)
    for _ in range(2):                  # the second pass handles losing a race to a simultaneous refresh
        tok = await _token(presented)
        if tok is None:
            raise RefreshError("unknown")
        fam = await _family(tok["family"])
        if fam is None or fam.get("revoked_at") is not None:
            raise RefreshError("family_revoked")
        target = tok
        if tok.get("used_at") is not None:
            target = await _retry_target(tok, at)
            if target is None:                                         # any other reuse of a used token is theft
                await _revoke_for_reuse(fam)
                raise RefreshError("reuse")
        elif _aware(tok["expires_at"]) <= at:
            raise RefreshError("expired")
        if not _live(fam, at):
            raise RefreshError("expired")
        try:
            account = await db.find_user_by_id(fam["user_id"])
        except Exception:
            raise RefreshError("unavailable") from None
        problem = _account_problem(account, fam)
        if problem:
            await revoke_family(fam["_id"], problem)
            raise RefreshError(problem)
        new_token, new_hash = _mint()
        new_doc = _token_doc(new_hash, fam, at)
        await _put_token(new_doc)
        if await _claim(target["_id"], new_hash, at, by_retry=target is not tok):                  # retires `target`: the one atomic step
            await _update_family(fam["_id"], {"last_used_at": at, "expires_at": new_doc["expires_at"]}, only_live=True)
            return fam, account, new_token
        await _drop_token(new_hash)
    await _revoke_for_reuse(fam)
    raise RefreshError("reuse")


async def _retry_target(tok: dict, at: datetime) -> dict | None:
    """For a token that was used: the one unused token a retry may now take out of use, or None, which means this is
    reuse. A retry is allowed only for a token a client really used, within RETRY_WINDOW_SECONDS of that first use (a
    retry never moves the window), and only while nothing after it was used for real. Tokens that earlier retries took
    out of use sit between them and are never accepted themselves."""
    if tok.get("retry_retired"):
        return None                                                    # a replacement a retry retired: nobody holds it
    if (at - _aware(tok["used_at"])).total_seconds() >= RETRY_WINDOW_SECONDS:
        return None
    cur = tok
    for _ in range(MAX_RETRY_CHAIN):
        nxt = await _token(cur.get("replaced_by") or "")
        if nxt is None:
            return None
        if nxt.get("used_at") is None:
            return nxt
        if not nxt.get("retry_retired"):
            return None                                                # the replacement was used for real: this is theft
        cur = nxt
    return None


async def _revoke_for_reuse(fam: dict) -> None:
    if await revoke_family(fam["_id"], "token_reuse"):
        log.warning("A retired refresh token was presented again; its sign-in (family %s) was revoked", fam["_id"][:8])
        try:
            from . import repo
            await repo.log_activity(fam["user_id"], "Security", "A mobile sign-in was ended because an old refresh token "
                                                                "was used again")
        except Exception:                                              # bookkeeping never changes the answer
            pass


# --------------------------------------------------------------------------- #
# Revocation
# --------------------------------------------------------------------------- #
async def revoke_family(fid: str, reason: str) -> bool:
    """End one sign-in: no refresh works any more and its current access token is revoked. True if it was live."""
    fam = await _family(fid)
    if fam is None or not await _update_family(fid, {"revoked_at": _now(), "reason": reason[:40]}, only_live=True):
        return False
    if fam.get("jti"):
        await sessions.revoke_jti(fam["jti"], int(fam.get("jti_exp") or _now().timestamp() + 3600))
    return True


async def revoke_all(user_id: str, reason: str, *, keep: str = "") -> int:
    """End every live native sign-in of an account (except `keep`). Returns how many were live."""
    ended = 0
    for fam in await _families_of(user_id):
        if fam["_id"] != keep and fam.get("revoked_at") is None and await revoke_family(fam["_id"], reason):
            ended += 1
    return ended


async def revoke_own(user_id: str, fid: str, reason: str) -> bool:
    fam = await _family(fid)
    return bool(fam and fam["user_id"] == user_id and await revoke_family(fid, reason))


async def revoke_by_token(token: str) -> str:
    """Sign out with the refresh token alone (the access token already expired). Returns the user id, or ""."""
    tok = await _token(digest(token)) if isinstance(token, str) and token.startswith(TOKEN_PREFIX) else None
    if tok is None:
        return ""
    await revoke_family(tok["family"], "logout")
    return tok["user_id"]


async def rebind(fid: str, account: dict, claims: dict) -> None:
    """The caller's own sign-in survives "sign out other sessions": it follows the account's new session version."""
    await _update_family(fid, {"sv": account.get("session_version", 0), "jti": claims.get("jti", ""),
                               "jti_exp": int(claims.get("exp", 0))}, only_live=True)


async def note_access_token(fid: str, claims: dict) -> None:
    await _update_family(fid, {"jti": claims.get("jti", ""), "jti_exp": int(claims.get("exp", 0))}, only_live=True)


# --------------------------------------------------------------------------- #
# The sessions list
# --------------------------------------------------------------------------- #
def _iso(value) -> str | None:
    value = _aware(value)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if isinstance(value, datetime) else None


async def live_families(account: dict) -> list[dict]:
    at = _now()
    return [f for f in await _families_of(account["id"])
            if _live(f, at) and f.get("sv", 0) == account.get("session_version", 0)]


def row_out(fam: dict, current_family: str) -> dict:
    from .account_settings import devices
    return {
        "id": devices.public_id(fam["_id"]), "kind": "mobile", "current": fam["_id"] == current_family,
        "device": fam.get("device") or "Unknown device", "ipHint": clientip.display_hint(fam.get("ip_hint") or ""),
        "method": fam.get("method") or "", "methodLabel": devices.method_label(fam.get("method") or ""),
        "signedInAt": _iso(fam.get("created_at")), "lastSeenAt": _iso(fam.get("last_used_at")),
        "expiresAt": _iso(fam.get("expires_at")),
    }


async def rows_for(account: dict, current_family: str) -> list[dict]:
    rows = sorted(await live_families(account), key=lambda f: _aware(f["last_used_at"]), reverse=True)
    return [row_out(f, current_family) for f in rows]


async def find_by_public_id(account: dict, session_id: str) -> dict | None:
    from .account_settings import devices
    return next((f for f in await live_families(account)
                 if hmac.compare_digest(devices.public_id(f["_id"]), session_id or "")), None)
