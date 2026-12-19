"""Two-step sign-in: an authenticator-app code (TOTP, RFC 6238) after the password or social sign-in.

Turning it on:
  1. setup   a new random secret is kept on the account as `totp_pending` for SETUP_MINUTES, and returned once, as text
             and as an otpauth:// URI for a QR code.
  2. enable  the first code from the app proves the app holds the secret. The secret moves to `totp_secret`, and
             RECOVERY_CODES single-use recovery codes are returned once.

Signing in: when it is on, the password step (and the social sign-in exchange) return a challenge instead of a
session. The challenge is a signed token valid for CHALLENGE_MINUTES. It is signed with a key derived for this purpose
only, so it can never pass as a session. The second step trades the challenge and a code for the session.

Rules:
  * A code is accepted for the current 30-second step and one step either side (clock drift), and each step only once:
    `totp_last_step` moves forward with a compare-and-set, so a code seen over someone's shoulder can't be used again.
  * Secrets are encrypted at rest: with TOKEN_ENCRYPTION_KEY when it is set, otherwise with a key derived from
    SECRET_KEY. The prefix says which ("f1:" or "s1:").
  * Recovery codes are stored as SHA-256 hashes salted with the account id. They don't depend on server keys, so they
    still work if SECRET_KEY changes. Each one works once.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
import uuid
from urllib.parse import quote, urlencode

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from .. import auth, crypto, db
from ..config import get_settings

ISSUER = "AutoGig"
DIGITS = 6
PERIOD = 30
DRIFT_STEPS = 1
SETUP_MINUTES = 10
CHALLENGE_MINUTES = 5
RECOVERY_CODES = 10
_RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"      # no 0/o, 1/l/i
_ALGORITHM = "HS256"
PURPOSE = "two-step"

# Account fields this feature owns. All but two_step_enabled_at stay on the server (datarights.NEVER_EXPORT).
FIELDS = ("totp_secret", "totp_pending", "totp_recovery", "totp_last_step", "two_step_enabled_at")


# --------------------------------------------------------------------------- codes
def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret_b32: str) -> bytes:
    padded = secret_b32.upper() + "=" * (-len(secret_b32) % 8)
    return base64.b32decode(padded)


def code_at(secret_b32: str, step: int) -> str:
    digest = hmac.new(_key(secret_b32), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 10 ** DIGITS:0{DIGITS}d}"


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // PERIOD)


def matching_step(secret_b32: str, code: str, *, after: int = -1, now: float | None = None) -> int | None:
    """The time step this code belongs to, if it is valid now and newer than `after` (the last step used)."""
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    base = current_step(now)
    found = None
    for step in range(base - DRIFT_STEPS, base + DRIFT_STEPS + 1):
        if step > after and hmac.compare_digest(code_at(secret_b32, step), code):
            found = step
    return found


def otpauth_uri(secret_b32: str, account_email: str) -> str:
    label = f"{quote(ISSUER, safe='')}:{quote(account_email, safe='')}"
    query = urlencode({"secret": secret_b32, "issuer": ISSUER, "algorithm": "SHA1", "digits": DIGITS, "period": PERIOD})
    return f"otpauth://totp/{label}?{query}"


def grouped(secret_b32: str) -> str:
    return " ".join(secret_b32[i:i + 4] for i in range(0, len(secret_b32), 4))


# --------------------------------------------------------------------------- secrets at rest
def _derived() -> Fernet:
    digest = hashlib.sha256(f"two-step-secret:{get_settings().secret_key}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def seal(secret_b32: str) -> str:
    if crypto.configured():
        return "f1:" + crypto.encrypt(secret_b32)
    return "s1:" + _derived().encrypt(secret_b32.encode()).decode()


class SecretUnavailable(Exception):
    """The stored secret can't be read (the key it was sealed with is gone)."""


def unseal(stored: str) -> str:
    kind, _, body = (stored or "").partition(":")
    try:
        if kind == "f1":
            return crypto.decrypt(body)
        if kind == "s1":
            return _derived().decrypt(body.encode()).decode()
    except (crypto.DecryptError, InvalidToken, RuntimeError, ValueError) as exc:
        raise SecretUnavailable() from exc
    raise SecretUnavailable()


# --------------------------------------------------------------------------- recovery codes
def new_recovery_codes() -> list[str]:
    def one() -> str:
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
        return f"{raw[:5]}-{raw[5:]}"
    return [one() for _ in range(RECOVERY_CODES)]


def normalize_recovery(code: str) -> str:
    return "".join(ch for ch in (code or "").lower() if ch.isalnum())[:20]


def recovery_hash(user_id: str, code: str) -> str:
    return hashlib.sha256(f"recovery:{user_id}:{normalize_recovery(code)}".encode()).hexdigest()


def remaining_after(doc: dict, code: str) -> list[str] | None:
    """The stored hashes without this code's, or None when the code isn't one of them."""
    stored = list(doc.get("totp_recovery") or [])
    wanted = recovery_hash(doc["id"], code)
    hit = next((h for h in stored if hmac.compare_digest(h, wanted)), None)
    if hit is None or len(normalize_recovery(code)) != 10:
        return None
    stored.remove(hit)
    return stored


# --------------------------------------------------------------------------- state
def enabled(doc: dict | None) -> bool:
    return bool(doc and doc.get("totp_secret"))


def status(doc: dict) -> dict:
    pending = doc.get("totp_pending") or {}
    return {
        "enabled": enabled(doc),
        "enabledAt": doc.get("two_step_enabled_at"),
        "recoveryCodesLeft": len(doc.get("totp_recovery") or []) if enabled(doc) else 0,
        "setupPending": bool(pending) and pending.get("expires_at", 0) > time.time() and not enabled(doc),
    }


# --------------------------------------------------------------------------- sign-in challenge
def _challenge_key() -> str:
    return hmac.new(get_settings().secret_key.encode(), b"two-step-challenge", hashlib.sha256).hexdigest()


def challenge_for(doc: dict, *, method: str, extra: dict | None = None) -> tuple[str, int]:
    """(token, lifetime in seconds). `extra` travels with it (where to go next, whether the account is new)."""
    now = int(time.time())
    lifetime = CHALLENGE_MINUTES * 60
    claims = {"purpose": PURPOSE, "sub": doc["id"], "email": doc["email"], "sv": doc.get("session_version", 0),
              "jti": uuid.uuid4().hex, "iat": now, "exp": now + lifetime, "amr": method[:30], **(extra or {})}
    return jwt.encode(claims, _challenge_key(), algorithm=_ALGORITHM), lifetime


class ChallengeExpired(Exception):
    pass


def read_challenge(token: str) -> dict:
    try:
        claims = jwt.decode(token or "", _challenge_key(), algorithms=[_ALGORITHM], leeway=auth.CLOCK_LEEWAY_SECONDS)
    except jwt.InvalidTokenError as exc:
        raise ChallengeExpired() from exc
    if claims.get("purpose") != PURPOSE or not claims.get("sub") or not claims.get("jti"):
        raise ChallengeExpired()
    return claims


# --------------------------------------------------------------------------- using a code
def failure_key(doc: dict) -> str:
    """Wrong codes count against this key (the sign-in lockout, separate from wrong passwords)."""
    return f"two-step:{doc['email']}"


async def consume(doc: dict, code: str, recovery_code: str) -> tuple[dict, str]:
    """Check an authenticator code or a recovery code and use it up. Returns (updated account, "totp" or "recovery").
    Wrong codes count toward the same 15-minute lockout as wrong passwords, under their own key."""
    code, recovery_code = (code or "").strip(), (recovery_code or "").strip()
    if bool(code) == bool(recovery_code):
        raise HTTPException(422, "Enter the code from your authenticator app, or one recovery code.")
    key = failure_key(doc)
    await auth.check_login_allowed(key)
    if code:
        try:
            secret = unseal(doc.get("totp_secret") or "")
        except SecretUnavailable:
            raise HTTPException(409, "Authenticator codes can't be checked right now. Use a recovery code.") from None
        last = doc.get("totp_last_step")
        step = matching_step(secret, code, after=last if isinstance(last, int) else -1)
        if step is None:
            await auth.record_login_failure(key)
            raise HTTPException(400, "That code isn't right, or it was already used. Wait for the next code.")
        updated = await db.compare_and_update_user(doc["email"], doc["id"], "totp_last_step", last,
                                                   {"totp_last_step": step})
        kind = "totp"
    else:
        remaining = remaining_after(doc, recovery_code)
        if remaining is None:
            await auth.record_login_failure(key)
            raise HTTPException(400, "That recovery code isn't right, or it was already used.")
        updated = await db.compare_and_update_user(doc["email"], doc["id"], "totp_recovery", doc.get("totp_recovery"),
                                                   {"totp_recovery": remaining})
        kind = "recovery"
    if not updated:
        raise HTTPException(409, "That code was just used. Wait for the next code and try again.")
    await auth.clear_login_failures(key)
    return updated, kind
