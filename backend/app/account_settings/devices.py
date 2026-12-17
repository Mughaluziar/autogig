"""Where you're signed in: one row per session, recorded as the session is used.

A session is one signed token (its `jti`). The first request it authenticates adds a row to `user_sessions`, keyed by
the jti, and later requests refresh `last_seen_at` at most every TOUCH_EVERY seconds per process. A row never holds
the token. It holds only when the session signed in and was last used, how it signed in, a short device label
("Chrome on Windows") and a shortened network address (203.0.113.x). The full address and user agent are not stored.

A row is listed while its session can still be used: not expired, not signed out (revoked jti), and not ended by a
password change or "sign out everywhere" (session_version). Dead rows are removed when the list is read, and MongoDB
also expires them at `expires_at` (TTL index).

Requests made with a personal API key are not sessions and are never recorded.
"""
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
                "signed_in_at": _when(claims.get("auth_time") or claims.get("iat")), "expires_at": _when(claims.get("exp")),
                **seen,
            }, record_id=jti)
        elif row.get("user_id") == claims["sub"]:
            await store.update(jti, seen, expect_version=row["version"])
    except records.Conflict:
        pass                                   # another request of the same session wrote it first
    except Exception as exc:
        _touched.pop(jti, None)
        log.warning("Couldn't record a session (%s)", type(exc).__name__)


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
    rows = await _rows(account)
    out = [row_out(r, current_jti) for r in rows]
    out.sort(key=lambda r: not r["current"])            # this session first, then by last use
    return out


async def find(account: dict, session_id: str) -> dict | None:
    if not re.fullmatch(r"[0-9a-f]{24}", session_id or ""):
        return None
    return next((r for r in await _rows(account) if hmac.compare_digest(public_id(r["id"]), session_id)), None)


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
