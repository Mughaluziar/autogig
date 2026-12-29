"""Authentication — password hashing, signed access tokens, request guards.

Every API route except the public ones (routers/public.py, /auth/login,
/auth/signup, /health) requires an `Authorization: Bearer <token>` header.
Tokens are HS256 JWTs signed with SECRET_KEY and carry the user's id, email
and role. Guards check the current account and session version in storage.

Roles
  admin       agency operator — the main dashboard
  freelancer  freelancer portal
  investor    investor portal (capital pool); investing also needs
              identity verification and accredited attestation
  client      retired: no new signups and no sign-in. Clients pay invoices
              through pay links without an account.

Email verification: tokens issued to a password signup that hasn't confirmed
its email carry `ev: false`, and such a session can only reach the
verification endpoints until it swaps in the token /auth/verify-email returns.
Platform owners (emails listed in OWNER_EMAILS) can also reach platform-wide
endpoints — credential vault, all users, audit log, demo reset — and pass
every role check.
"""
import asyncio
import re
import hashlib
import hmac
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request

from . import db, session as sessions, terms
from .config import get_settings

ROLES = ("admin", "freelancer", "client", "investor")
# Roles a new account can choose. "client" stays in ROLES only so existing
# documents still parse.
SIGNUP_ROLES = ("admin", "freelancer", "investor", "insurer")
RETIRED_ROLES = ("client",)
MIN_PASSWORD_LENGTH = 8
_ALGORITHM = "HS256"
# PyJWT refuses a token whose `iat` is even a second ahead of this machine's clock. Instances (and a clock that steps
# back, as WSL and VMs do after a sync) disagree by a little, which signed people out at random. Our own tokens are
# therefore decoded without the `iat` check: the signature and a strict `exp` are what make them valid, and PyJWT's
# `leeway` would loosen `exp` too. Third-party id tokens (Apple) get CLOCK_LEEWAY_SECONDS on every time claim.
OWN_TOKEN_OPTIONS = {"verify_iat": False}
CLOCK_LEEWAY_SECONDS = 30
_ph = PasswordHasher()


# --------------------------------------------------------------------------- #
# Passwords
# --------------------------------------------------------------------------- #
def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(user_doc: dict, password: str) -> bool:
    stored = user_doc.get("password_hash", "")
    if stored.startswith("$argon2"):
        try:
            return _ph.verify(stored, password)
        except (VerificationError, InvalidHashError):
            return False
    # Legacy salted SHA-256 from before argon2 — the login route upgrades the
    # hash after the first successful check.
    legacy = hashlib.sha256(f"{user_doc.get('salt', '')}.{password}".encode()).hexdigest()
    return hmac.compare_digest(stored, legacy)


def needs_rehash(user_doc: dict) -> bool:
    stored = user_doc.get("password_hash", "")
    return not stored.startswith("$argon2") or _ph.check_needs_rehash(stored)


# --------------------------------------------------------------------------- #
# Tokens
# --------------------------------------------------------------------------- #
def create_access_token(user: dict, *, email_verified: bool = True, session_version: int = 0,
                        method: str = "", auth_time: int | None = None, family: str = "") -> str:
    """`method` says how this session signed in ("password", "google", "password+totp", ...; shown in the sessions
    list). `auth_time` is when the person last proved who they are: a token re-issued inside a session (a refresh,
    "sign out other sessions") keeps the old value, so re-issuing never counts as signing in again."""
    settings = get_settings()
    now = int(time.time())
    claims = {
        "sub": user["id"],
        "email": user["email"],
        "role": user["role"],
        "jti": uuid.uuid4().hex,      # this session; revoked individually on logout
        "sv": session_version,        # account-wide revocation (password change/reset)
        "iat": now,
        "exp": now + settings.access_token_expire_minutes * 60,
        "auth_time": int(auth_time) if auth_time else now,
    }
    if method:
        claims["amr"] = method[:40]
    if family:
        claims["rf"] = family         # a native sign-in with a refresh token (app/refresh.py): its family id
    if not email_verified:
        claims["ev"] = False
    return jwt.encode(claims, settings.secret_key, algorithm=_ALGORITHM)


def carried(request: Request) -> dict:
    """The sign-in method and time of the session making this request, for a token re-issued inside it."""
    claims = getattr(request.state, "claims", None) or {}
    return {"method": str(claims.get("amr") or ""), "auth_time": claims.get("auth_time") or claims.get("iat"),
            "family": str(claims.get("rf") or "")}


# What a session that still has to confirm its email may call.
_TERMS_PENDING_PREFIXES = ("/auth/me", "/auth/logout", "/me/terms", "/me/export", "/me/deletion")
_DELETION_PENDING_PATHS = ("/auth/me", "/auth/logout", "/me/deletion", "/me/export", "/me/terms")
_UNVERIFIED_PATHS = ("/auth/me", "/auth/verify-email", "/auth/resend-verification")

# Insurance partner accounts are deny-by-default: they may call only these exact (method, route template) pairs, which
# are the partner portal and the few account routes it needs (sign-in state, email check, terms, data rights). Every
# other route answers 403, whatever its own guard says, so a new route is closed to insurers until it is listed here
# AND in tests/test_insurer_route_guard.py. The staff review routes (/insurer/admin/*) are not listed: staff accounts
# are not insurers, and they keep their own permission guards.
# Still to add before the portal opens (no insurer page uses them yet): change password, sessions, two-step sign-in.
INSURER_ROUTES = frozenset({
    ("GET", "/insurer/me"), ("PUT", "/insurer/profile"),
    ("POST", "/insurer/documents"), ("GET", "/insurer/documents/{doc_id}/file"),
    ("GET", "/insurer/products"), ("POST", "/insurer/products"), ("PATCH", "/insurer/products/{product_id}"),
    ("POST", "/insurer/products/{product_id}/submit"), ("POST", "/insurer/products/{product_id}/publish"),
    ("POST", "/insurer/products/{product_id}/unpublish"),
    ("GET", "/insurer/applications"), ("GET", "/insurer/applications/{app_id}/messages"),
    ("POST", "/insurer/applications/{app_id}/messages"), ("POST", "/insurer/applications/{app_id}/status"),
    ("GET", "/insurer/claims"), ("GET", "/insurer/analytics"),
    ("GET", "/auth/me"), ("POST", "/auth/verify-email"), ("POST", "/auth/resend-verification"),
    ("GET", "/me/terms"), ("POST", "/me/terms/accept"),
    ("GET", "/me/deletion"), ("GET", "/me/deletion/preview"), ("POST", "/me/deletion"), ("DELETE", "/me/deletion"),
    ("POST", "/me/export"),
})
INSURER_DENIED = "Insurance partner accounts can only use the partner portal."


def _insurer_may_call(request: Request) -> bool:
    """Exact method + route template (taken from the matched route, never from loose URL prefixes)."""
    route = request.scope.get("route")
    template = getattr(route, "path", None)
    if not template:
        return False                      # no matched route: refuse rather than guess
    prefix = get_settings().api_prefix
    relative = template[len(prefix):] if prefix and template.startswith(prefix) else template
    return (request.method.upper(), relative) in INSURER_ROUTES

# With EMAIL_VERIFICATION_REQUIRED=false, an unverified account may read these but never change anything under them.
MONEY_PATHS = ("/banking", "/capital", "/marketplace", "/treasury", "/credit", "/verification", "/token",
               "/crypto-pools", "/circle", "/compliance", "/billing", "/pay-links", "/invoices", "/payouts", "/addons",
               "/client/invoices", "/client/milestones", "/milestones", "/pool/admin", "/protection")
# Publishing and closing a freelancer pool spec move no money. Awarding and everything about payments stay refused.
_UNVERIFIED_MAY_POST = re.compile(r"/pool/admin/specs(/[^/]+/close)?")


def is_unproven(account: dict | None) -> bool:
    """Using the app without having proven the email address (only possible while verification is optional)."""
    return bool(account) and not get_settings().email_verification_required and not db.is_email_verified(account)


def _limit_unverified(request: Request, account: dict) -> None:
    """What an unproven email address may not do while verification is optional."""
    settings = get_settings()
    relative = request.url.path.removeprefix(settings.api_prefix)
    if relative in _UNVERIFIED_PATHS:
        return
    if account["email"].lower() in settings.owner_email_set:
        raise HTTPException(403, "This address has owner rights and must be verified before it can be used.")
    if request.method == "POST" and _UNVERIFIED_MAY_POST.fullmatch(relative):
        return
    if request.method not in ("GET", "HEAD", "OPTIONS") and any(
            relative == p or relative.startswith(p + "/") for p in MONEY_PATHS):
        raise HTTPException(403, "Verify your email address to use money features. "
                                 "Verification isn't available yet, so these stay read-only for now.")


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def _token_from(request: Request) -> tuple[str, str]:
    """(token, source). A bearer header wins; otherwise the HttpOnly session cookie."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token:
        return token, "bearer"
    cookie = request.cookies.get(sessions.SESSION_COOKIE, "")
    return (cookie, "cookie") if cookie else ("", "")


async def current_user(request: Request) -> dict:
    token, source = _token_from(request)
    if not token:
        raise _unauthorized("Not signed in.")
    try:
        claims = jwt.decode(token, get_settings().secret_key, algorithms=[_ALGORITHM], options=OWN_TOKEN_OPTIONS)
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Session expired — please sign in again.")
    except jwt.InvalidTokenError:
        raise _unauthorized("Invalid session token.")
    if source == "cookie" and request.method in sessions.UNSAFE:
        sessions.check_csrf(request, claims.get("jti", ""))
    # Read both at once: each is a database round trip on every request. Both are still checked, revocation first.
    revoked, account = await asyncio.gather(sessions.is_revoked(claims.get("jti", "")), db.find_user(claims["email"]),
                                            return_exceptions=True)
    if isinstance(revoked, BaseException):
        raise revoked
    if revoked:
        raise _unauthorized("Session ended — please sign in again.")
    if isinstance(account, BaseException):
        raise HTTPException(503, "Account service is temporarily unavailable.")
    if account is None or account.get("id") != claims["sub"] or account.get("session_version", 0) != claims.get("sv", 0):
        raise _unauthorized("Session ended — please sign in again.")
    if account.get("role") == "insurer" and not _insurer_may_call(request):
        # Deny by default, owners included: an owner address on an insurer account gets no extra reach.
        raise HTTPException(403, INSURER_DENIED)
    if account.get("deletion_scheduled_for"):
        # Deletion is scheduled: the account is locked until the date; only cancelling, exporting and signing out work.
        prefix = get_settings().api_prefix
        if request.url.path not in {f"{prefix}{p}" for p in _DELETION_PENDING_PATHS}:
            raise HTTPException(403, "This account is scheduled for deletion. Cancel the deletion in Settings to continue.")
    if terms.needs_acceptance(account):
        # The Terms/Privacy Policy changed (or were never accepted): enforce it on the server, not only in the page.
        relative = request.url.path[len(get_settings().api_prefix):] if request.url.path.startswith(get_settings().api_prefix) else request.url.path
        if not relative.startswith(_TERMS_PENDING_PREFIXES):
            raise HTTPException(403, "Accept the current Terms of Service and Privacy Policy to continue.")
    if claims.get("ev") is False or (get_settings().verification_enforced and not db.is_email_verified(account)):
        prefix = get_settings().api_prefix
        if request.url.path not in {f"{prefix}{p}" for p in _UNVERIFIED_PATHS}:
            raise HTTPException(403, "Verify your email address to continue.")
    if not get_settings().email_verification_required and not db.is_email_verified(account):
        _limit_unverified(request, account)
    user = {"id": claims["sub"], "email": claims["email"], "role": account["role"]}
    request.state.account = account          # the stored account, for guards that need more than the token carries
    request.state.user = user
    request.state.claims = claims
    request.state.auth_source = source
    # A pending-verification token (ev: false) can outlive the pending state:
    # the code may be confirmed from another device. /auth/me swaps it.
    request.state.token_pending = claims.get("ev") is False
    if not getattr(request.state, "api_key_id", None):
        from .account_settings import devices      # (imported here: it imports modules that import this one)
        await devices.touch(request, claims)
    return user


def is_owner(user: dict) -> bool:
    settings = get_settings()
    # current_user already refuses an unverified owner address; this keeps session responses from claiming the rights.
    if not settings.email_verification_required and user.get("emailVerified") is False:
        return False
    return user["email"].lower() in settings.owner_email_set


def require_roles(*roles: str):
    def guard(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles and not is_owner(user):
            raise HTTPException(403, "Your account doesn't have access to this area.")
        return user
    return guard


def require_owner(user: dict = Depends(current_user)) -> dict:
    if not is_owner(user):
        raise HTTPException(403, "Platform owner access required.")
    return user


# --------------------------------------------------------------------------- #
# Login throttling — per email. Persisted in MongoDB (collection
# `login_failures`, TTL = the window) so it survives restarts and is shared by
# every API instance; in-process memory only when no database is configured.
# --------------------------------------------------------------------------- #
_LOGIN_WINDOW = 15 * 60.0
_LOGIN_MAX_FAILURES = 5
_failures: dict[str, deque] = defaultdict(deque)


def _lockout() -> HTTPException:
    return HTTPException(
        429, "Too many failed sign-in attempts. Try again in 15 minutes.",
        headers={"Retry-After": str(int(_LOGIN_WINDOW))},
    )


async def check_login_allowed(email: str) -> None:
    if db.enabled():
        since = datetime.now(timezone.utc) - timedelta(seconds=_LOGIN_WINDOW)
        count = await db._get_db().login_failures.count_documents({"key": email, "at": {"$gt": since}})
        if count >= _LOGIN_MAX_FAILURES:
            raise _lockout()
        return
    q = _failures[email]
    now = time.monotonic()
    while q and now - q[0] > _LOGIN_WINDOW:
        q.popleft()
    if len(q) >= _LOGIN_MAX_FAILURES:
        raise _lockout()


async def record_login_failure(email: str) -> None:
    if db.enabled():
        await db._get_db().login_failures.insert_one({"key": email, "at": datetime.now(timezone.utc)})
        return
    _failures[email].append(time.monotonic())


async def clear_login_failures(email: str) -> None:
    if db.enabled():
        await db._get_db().login_failures.delete_many({"key": email})
        return
    _failures.pop(email, None)
