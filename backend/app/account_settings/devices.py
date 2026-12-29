"""Where you're signed in: one row per session, recorded as the session is used.

A session is one signed token (its `jti`). The first request it authenticates adds a row to `user_sessions`, keyed by
the jti, and later requests refresh `last_seen_at` at most every TOUCH_EVERY seconds per process. A row never holds
the token. It holds only when the session signed in and was last used, how it signed in, a short device label
("Chrome on Windows") and a shortened network address (203.0.113.x). The full address and user agent are not stored.

A row is listed while its session can still be used: not expired, not signed out (revoked jti), and not ended by a
password change or "sign out everywhere" (session_version). Dead rows are removed when the list is read, and MongoDB
also expires them at `expires_at` (TTL index).

Requests made with a personal API key are not sessions and are never recorded.

New sign-in alert (R8.2). When a session is first recorded, its device label and shortened address are compared with
those the account has signed in from before (`user_known_devices`: keyed hashes, never the label or address itself).
A device label or network never seen for the account notifies the member in the app, emails them when email is set
up and the address is verified, and adds a free fraud alert in the Protection & Benefits Center when that module is
on. The account's first-ever session is recorded silently. An account whose sessions predate this list has it seeded
from its other live sessions first, so existing devices aren't reported as new.
"""
import asyncio
import hashlib
import hmac
import ipaddress
import logging
import re
import time
from datetime import datetime, timezone

from fastapi import Request

from .. import db, records, session as sessions
from ..config import get_settings

log = logging.getLogger("autopilot.devices")

TOUCH_EVERY = 300
MAX_LISTED = 50
_touched: dict[str, float] = {}           # jti -> monotonic time of this process's last write

store = records.collection("user_sessions", indexes=[[("user_id", 1), ("last_seen_at", -1)]])
known = records.collection(
    "user_known_devices",
    uniques=[records.Unique(("user_id", "key"), "one_known_device_key", "This device is already known.")])
_mail_tasks: set = set()

METHOD_LABELS = {"password": "Password", "google": "Google", "apple": "Apple", "github": "GitHub",
                 "microsoft": "Microsoft", "signup": "New account"}


def reset_memory() -> None:
    _touched.clear()


async def ensure_indexes() -> None:
    if db.enabled():
        await db._get_db()[store.name].create_index("expires_at", expireAfterSeconds=0)


def public_id(jti: str) -> str:
    """The id the sessions list shows. Not the jti, so the page never holds a session's own identifier."""
    return hmac.new(get_settings().secret_key.encode(), f"session-id:{jti}".encode(), hashlib.sha256).hexdigest()[:24]


def ip_hint(raw: str) -> str:
    """A shortened address: enough to tell home from office, not enough to locate anyone."""
    try:
        addr = ipaddress.ip_address((raw or "").strip())
    except ValueError:
        return ""
    if isinstance(addr, ipaddress.IPv4Address):
        return ".".join(str(addr).split(".")[:3]) + ".x"
    network = ipaddress.ip_network(f"{addr}/48", strict=False)
    return f"{network.network_address}/48"


_BROWSERS = (("Edg/", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser/", "Samsung Internet"), ("Firefox/", "Firefox"),
             ("FxiOS/", "Firefox"), ("CriOS/", "Chrome"), ("Chrome/", "Chrome"), ("Version/", "Safari"),
             ("curl/", "curl"), ("python-", "Script"), ("PostmanRuntime/", "Postman"))
_SYSTEMS = (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("CrOS", "ChromeOS"),
            ("Windows", "Windows"), ("Mac OS X", "macOS"), ("Macintosh", "macOS"), ("Linux", "Linux"))


def device_label(user_agent: str) -> str:
    ua = (user_agent or "")[:500]
    browser = next((name for marker, name in _BROWSERS if marker in ua), "")
    system = next((name for marker, name in _SYSTEMS if marker in ua), "")
    if browser and system:
        return f"{browser} on {system}"
    return browser or system or "Unknown device"


def method_label(method: str) -> str:
    base, _, second = (method or "").partition("+")
    label = METHOD_LABELS.get(base, "")
    if second == "totp":
        label = f"{label} and authenticator code" if label else "Authenticator code"
    elif second == "recovery":
        label = f"{label} and recovery code" if label else "Recovery code"
    return label


def _when(stamp) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(stamp), timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


async def touch(request: Request, claims: dict, *, force: bool = False) -> None:
    """Record or refresh the session making this request. Bookkeeping only: it never fails the request."""
    jti = str(claims.get("jti") or "")
    if not jti or not claims.get("sub"):
        return
    clock = time.monotonic()
    last = _touched.get(jti)
    if not force and last is not None and clock - last < TOUCH_EVERY:
        return
    _touched[jti] = clock
    if len(_touched) > 20_000:
        for key, seen in list(_touched.items()):
            if clock - seen >= TOUCH_EVERY:
                _touched.pop(key, None)
    from ..security import client_ip          # (imported here: security imports auth, which imports this module)
    seen = {"last_seen_at": records.now(), "ip_hint": ip_hint(client_ip(request)),
            "device": device_label(request.headers.get("user-agent", ""))}
    try:
        row = await store.get(jti)
        if row is None:
            await store.insert({
                "user_id": claims["sub"], "sv": claims.get("sv", 0), "method": str(claims.get("amr") or "")[:40],
                "family": str(claims.get("rf") or ""),      # a native sign-in is listed once, as its refresh family
                "signed_in_at": _when(claims.get("auth_time") or claims.get("iat")), "expires_at": _when(claims.get("exp")),
                **seen,
            }, record_id=jti)
            await check_new_device(claims["sub"], jti, seen)
        elif row.get("user_id") == claims["sub"]:
            await store.update(jti, seen, expect_version=row["version"])
    except records.Conflict:
        pass                                   # another request of the same session wrote it first
    except Exception as exc:
        _touched.pop(jti, None)
        log.warning("Couldn't record a session (%s)", type(exc).__name__)


def _key(kind: str, value: str) -> str:
    return hmac.new(get_settings().secret_key.encode(), f"known-device|{kind}|{value}".encode(), hashlib.sha256).hexdigest()[:32]


def _keys_of(row: dict) -> set[str]:
    out = {_key("device", row.get("device") or "Unknown device")}
    if row.get("ip_hint"):
        out.add(_key("net", row["ip_hint"]))
    return out


async def _remember(user_id: str, keys: set[str]) -> None:
    for key in keys:
        try:
            await known.insert({"user_id": user_id, "key": key})
        except records.Conflict:
            pass


async def check_new_device(user_id: str, jti: str, seen: dict) -> dict | None:
    """Compare a new session with the devices and networks the account used before; alert on a new one. Never raises."""
    try:
        mine = _keys_of(seen)
        before = {r["key"] for r in await known.find({"user_id": user_id}, limit=1000)}
        if not before:
            others = [r for r in await store.find({"user_id": user_id}, limit=200) if r["id"] != jti]
            for row in others:
                before |= _keys_of(row)
            await _remember(user_id, before)
            if not others:                     # the first session this account ever had: nothing to compare with
                await _remember(user_id, mine)
                return None
        new = mine - before
        await _remember(user_id, mine)
        if not new:
            return None
        what = {"device": seen.get("device") or "Unknown device", "network": seen.get("ip_hint") or "",
                "new_device": _key("device", seen.get("device") or "Unknown device") in new,
                "session": public_id(jti)}
        await _alert(user_id, what)
        return what
    except Exception as exc:  # bookkeeping: a failed alert must never fail the request
        log.warning("Couldn't check a new sign-in (%s)", type(exc).__name__)
        return None


async def _alert(user_id: str, what: dict) -> None:
    from .. import repo
    where = f" from {what['network']}" if what["network"] else ""
    title = "New sign-in to your account"
    body = (f"{what['device']}{where} signed in{' for the first time' if what['new_device'] else ' from a new network'}. "
            "If this wasn't you, change your password and sign out the other sessions in Settings.")
    await repo.notify(user_id, title, body, "warning")
    if get_settings().protection_center_mode != "off":
        from ..protection import store as protection_store
        try:
            await protection_store.alerts.insert({
                "user_id": user_id, "dedupe": f"new_sign_in:{what['session']}", "kind": "security", "severity": "medium",
                "title": title, "body": body, "read": False, "source": "sign_in"})
        except records.Conflict:
            pass
    task = asyncio.create_task(_email(user_id, what))
    _mail_tasks.add(task)
    task.add_done_callback(_mail_tasks.discard)


async def _email(user_id: str, what: dict) -> None:
    from html import escape
    from .. import email as mail
    try:
        if not mail.enabled():
            return
        doc = await db.find_user_by_id(user_id)
        if not doc or not db.is_email_verified(doc):
            return
        where = f" from <strong>{escape(what['network'])}</strong>" if what["network"] else ""
        body = (f"<p><strong>{escape(what['device'])}</strong>{where} just signed in to your AutoGig account.</p>"
                "<p>If this was you, there is nothing to do. If it wasn't, change your password now and sign out the "
                "other sessions in Settings.</p>")
        html_body = mail._layout("New sign-in to your account", body, preheader="If this wasn't you, change your password.",
                                 button=("Review where you're signed in", f"{get_settings().site_url}/dashboard/settings"))
        await mail.send_email(doc["email"], "New sign-in to your AutoGig account", html_body)
    except Exception as exc:
        log.warning("Couldn't email a new sign-in notice (%s)", type(exc).__name__)


def _alive(row: dict, account: dict, revoked: set[str], stamp: datetime) -> bool:
    expires = records.aware(row.get("expires_at"))
    return (row["id"] not in revoked and row.get("sv", 0) == account.get("session_version", 0)
            and isinstance(expires, datetime) and expires > stamp)


async def _rows(account: dict) -> list[dict]:
    """The account's usable sessions, newest use first. Removes the rows of sessions that ended."""
    rows = await store.find({"user_id": account["id"]}, limit=MAX_LISTED * 4, sort="last_seen_at")
    revoked = await sessions.revoked_among([r["id"] for r in rows])
    stamp = records.now()
    alive = []
    for row in rows:
        if _alive(row, account, revoked, stamp):
            alive.append(row)
        else:
            try:
                await store.delete(row["id"], user_id=account["id"])
            except Exception:
                pass
    return alive[:MAX_LISTED]


def _iso(value) -> str | None:
    value = records.aware(value)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if isinstance(value, datetime) else None


def row_out(row: dict, current_jti: str) -> dict:
    return {
        "id": public_id(row["id"]), "current": row["id"] == current_jti,
        "device": row.get("device") or "Unknown device", "ipHint": row.get("ip_hint") or "",
        "method": row.get("method") or "", "methodLabel": method_label(row.get("method") or ""),
        "signedInAt": _iso(row.get("signed_in_at")), "lastSeenAt": _iso(row.get("last_seen_at")),
        "expiresAt": _iso(row.get("expires_at")),
    }


async def list_for(account: dict, current_jti: str) -> list[dict]:
    rows = [r for r in await _rows(account) if not r.get("family")]    # native sign-ins are listed by refresh.rows_for
    out = [row_out(r, current_jti) for r in rows]
    out.sort(key=lambda r: not r["current"])            # this session first, then by last use
    return out


async def find(account: dict, session_id: str) -> dict | None:
    if not re.fullmatch(r"[0-9a-f]{24}", session_id or ""):
        return None
    return next((r for r in await _rows(account) if not r.get("family")
                 and hmac.compare_digest(public_id(r["id"]), session_id)), None)


async def end(account: dict, row: dict) -> None:
    """Sign one session out: the same server-side revocation as signing out in that browser."""
    expires = records.aware(row.get("expires_at"))
    exp = int(expires.timestamp()) if isinstance(expires, datetime) else int(time.time()) + 24 * 3600
    await sessions.revoke_jti(row["id"], exp)
    await store.delete(row["id"], user_id=account["id"])
    _touched.pop(row["id"], None)


async def forget_all(user_id: str) -> None:
    """After every session was ended at once (session_version moved on): drop their rows."""
    for row in await store.find({"user_id": user_id}, limit=MAX_LISTED * 4):
        await store.delete(row["id"], user_id=user_id)
