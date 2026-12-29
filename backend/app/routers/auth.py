"""Accounts — signup, email verification, login, social sign-in and the session.

POST /api/auth/signup                 email a signup proof, then redeem it for a session in production
POST /api/auth/login                  verify credentials -> {token, user}
GET  /api/auth/me                     the signed-in user (validates a stored token)
POST /api/auth/verify-email {code}    confirm the emailed code -> fresh {token, user}
POST /api/auth/resend-verification    email a new code (once a minute, 5 an hour)
POST /api/auth/change-password        {currentPassword, newPassword}
GET  /api/auth/providers              which social sign-ins are configured
GET  /api/auth/oauth/{p}/start        -> 303 to Google / Apple / GitHub / Microsoft
GET  /api/auth/oauth/{p}/callback     provider returns here (Apple POSTs)
POST /api/auth/oauth/exchange {code}  one-time handoff code -> {token, user}

Signup, login, providers and the OAuth endpoints are public; the rest need a
bearer token. A password signup must confirm its email before its session can
reach anything but /me, /verify-email and /resend-verification (app/auth.py).
See docs/social-sign-in.md.
"""
import asyncio
import hashlib
import hmac
import logging
import re
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlparse

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator

from .. import db, email as mail, oauth, ratelimit, refresh, repo, session as sessions, terms
from ..account_settings import two_step
from ..modules_gate import allowed as simulated_allowed, protection_state
from ..compliance import permissions as compliance_permissions
from ..auth import (
    OWN_TOKEN_OPTIONS, MIN_PASSWORD_LENGTH, RETIRED_ROLES, SIGNUP_ROLES, check_login_allowed, clear_login_failures,
    _token_from, carried, create_access_token, current_user, hash_password, is_owner, needs_rehash,
    record_login_failure, verify_password,
)
from ..config import get_settings

log = logging.getLogger("autopilot.auth")

router = APIRouter(prefix="/auth", tags=["auth"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
RETIRED_DETAIL = ("Client accounts have been retired. To pay an invoice, use the pay link you were sent, "
                  "or create a freelancer or agency account.")

CODE_TTL_SECONDS = 15 * 60
CODE_MAX_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 60
RESENDS_PER_HOUR = 5


def _db_unavailable() -> HTTPException:
    return HTTPException(503, "Account service is temporarily unavailable. Please try again.")


# --------------------------------------------------------------------------- #
# Email verification
# --------------------------------------------------------------------------- #
def verification_enforced() -> bool:
    return get_settings().verification_enforced


def _needs_verification(doc: dict) -> bool:
    return not db.is_email_verified(doc) and verification_enforced()


def _code_hash(email: str, code: str) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, f"{email}:{code}".encode(), hashlib.sha256).hexdigest()


async def _issue_code(doc: dict, sent_at: list[float]) -> dict:
    """Store a fresh code (hash only) and email it. Returns what the client
    may know: whether it was sent, and the code itself only for local dev."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    stamp = time.time()
    updated = await db.compare_and_update_user(doc["email"], doc["id"], "verify", doc.get("verify"), {"verify": {
        "code_hash": _code_hash(doc["email"], code), "expires_at": stamp + CODE_TTL_SECONDS,
        "attempts": 0, "sent_at": [t for t in sent_at if stamp - t < 3600] + [stamp],
    }})
    if not updated:
        raise HTTPException(409, "Verification changed. Reload and try again.")
    out: dict = {"required": True, "sent": False, "expiresInSeconds": CODE_TTL_SECONDS,
                 "retryAfterSeconds": RESEND_COOLDOWN_SECONDS}
    if mail.enabled():
        subject, html = mail.verification_email(doc.get("name", ""), code, CODE_TTL_SECONDS // 60)
        out["sent"] = await mail.send_email(doc["email"], subject, html)
        if not out["sent"]:
            out["detail"] = "We couldn't send the email just now. Try resending the code."
    elif get_settings().environment != "production":
        # No email provider outside production: hand the code to the page,
        # which labels it development-only.
        out["devCode"] = code
    return out


def _send_welcome(doc: dict) -> None:
    # Fire-and-forget, never blocks or fails the request.
    if mail.enabled():
        subject, html = mail.welcome_email(doc.get("name", ""), doc["role"])
        asyncio.create_task(mail.send_email(doc["email"], subject, html))


async def _notify_password_changed(doc: dict) -> None:
    if mail.enabled() and db.is_email_verified(doc):
        await mail.send_email(doc["email"], *mail.password_changed_email(doc.get("name", "")))


def _session(doc: dict, *, method: str = "", auth_time: int | None = None, family: str = "", **extra) -> dict:
    """A new session for `doc`. `method` and `auth_time` say how and when the person signed in (auth.carried(request)
    keeps them for a token re-issued inside a session)."""
    user = db._public_user(doc)
    pending = _needs_verification(doc)
    return {
        "ok": True,
        "token": create_access_token(user, email_verified=not pending, session_version=doc.get("session_version", 0),
                                     method=method, auth_time=auth_time, family=family),
        "user": {**user, "owner": is_owner(user), "verificationRequired": pending,
                 "needsTermsAcceptance": terms.needs_acceptance(doc),
                 "modules": {"simulated": simulated_allowed(doc, user),
                             "protection": protection_state(doc, user) == "open"},
                 "permissions": sorted(compliance_permissions.permissions_for(user, doc)),
                 "staffRoles": compliance_permissions.staff_roles_of(doc)},
        **extra,
    }


async def _signed_in(request: Request, response: Response, doc: dict, *, method: str, **extra) -> dict:
    """The session a completed sign-in returns. A native app (`X-Session-Mode: native`) also gets a refresh token;
    the web app's cookie login and every other client get exactly what they always did. Two-step sign-in is already
    complete when this is called, so a refresh token is never issued before it."""
    if not refresh.wants(request):
        return sessions.issue(request, response, _session(doc, method=method, **extra))
    from ..account_settings import devices
    from ..security import client_ip
    family = refresh.new_family_id()
    payload = _session(doc, method=method, family=family, **extra)
    claims = jwt.decode(payload["token"], options={"verify_signature": False})
    label = " ".join(request.headers.get(refresh.DEVICE_NAME_HEADER, "").split())[:60]
    payload.update(await refresh.start(
        doc, family, claims, method=method, ip_hint=devices.ip_hint(client_ip(request)),
        device=label or devices.device_label(request.headers.get("user-agent", ""))))
    return payload


# --------------------------------------------------------------------------- #
# Signup
# --------------------------------------------------------------------------- #
LINK_PLATFORMS = {
    "upwork": "Upwork", "fiverr": "Fiverr", "freelancer": "Freelancer.com", "toptal": "Toptal",
    "peopleperhour": "PeoplePerHour", "guru": "Guru", "contra": "Contra", "linkedin": "LinkedIn",
    "github": "GitHub", "other": "Other",
}
# platform -> (accepted hosts, profile URL for a bare username, username pattern)
_LINK_RULES: dict[str, tuple[tuple[str, ...], str | None, str | None]] = {
    "upwork": (("upwork.com",), None, None),
    "fiverr": (("fiverr.com",), "https://www.fiverr.com/{}", r"[A-Za-z0-9_]{3,30}"),
    "freelancer": (("freelancer.com",), "https://www.freelancer.com/u/{}", r"[A-Za-z0-9_.-]{3,40}"),
    "toptal": (("toptal.com",), "https://www.toptal.com/resume/{}", r"[A-Za-z0-9-]{3,60}"),
    "peopleperhour": (("peopleperhour.com",), None, None),
    "guru": (("guru.com",), None, None),
    "contra": (("contra.com",), "https://contra.com/{}", r"[A-Za-z0-9_-]{2,40}"),
    "linkedin": (("linkedin.com",), "https://www.linkedin.com/in/{}", r"[A-Za-z0-9_-]{3,100}"),
    "github": (("github.com",), "https://github.com/{}", r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"),
    "other": ((), None, None),
}


def normalize_linked_account(platform: str, value: str) -> str:
    """The profile URL for `value` (a URL or a bare username) on `platform`.
    Raises ValueError with a message the user can act on."""
    platform, value = platform.strip().lower(), value.strip()
    if platform not in _LINK_RULES:
        raise ValueError("Choose a supported platform.")
    if not value:
        raise ValueError("Enter your profile link or username.")
    if len(value) > 300:
        raise ValueError("That profile link is too long.")
    hosts, template, pattern = _LINK_RULES[platform]
    label = f"{LINK_PLATFORMS[platform]} " if platform != "other" else ""
    username = value.lstrip("@")
    is_username = bool(pattern and re.fullmatch(pattern, username))
    if "/" not in value and not re.match(r"^https?:", value, re.I) and ("." not in value or is_username):
        if template and is_username:
            return template.format(username)
        raise ValueError(f"Paste the full link to your {label}profile.")
    url = value if re.match(r"^https?://", value, re.I) else f"https://{value}"
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme.lower() not in ("http", "https") or not host or "." not in host:
        raise ValueError(f"Enter a valid link to your {label}profile.")
    if hosts and not any(host == h or host.endswith(f".{h}") for h in hosts):
        raise ValueError(f"That isn't a {label}link.")
    if hosts and parsed.path.strip("/") == "":
        raise ValueError(f"Link to your {label}profile, not the home page.")
    return f"https://{host}{parsed.path.rstrip('/')}" + (f"?{parsed.query}" if parsed.query else "")


class LinkedAccount(BaseModel):
    platform: str = Field(max_length=20)
    url: str = Field(max_length=300)


class SignupProfile(BaseModel):
    country: str = Field(default="", max_length=64)
    hourlyRate: float | None = Field(default=None, ge=0, le=10_000)
    skills: list[str] = Field(default_factory=list, max_length=30)
    experience: str = Field(default="", max_length=20)
    availability: str = Field(default="", max_length=20)
    teamSize: str = Field(default="", max_length=20)
    bio: str = Field(default="", max_length=1000)
    linkedAccount: LinkedAccount | None = None

    @field_validator("skills")
    @classmethod
    def _skills(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for s in v:
            s = s.strip()[:40]
            if s and s.lower() not in {o.lower() for o in out}:
                out.append(s)
        return out


class SignupBody(BaseModel):
    name: str = Field(default="", max_length=120)
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)
    signupProof: str = Field(default="", max_length=200)
    role: str = "admin"
    company: str = Field(default="", max_length=120)
    profile: SignupProfile | None = None
    # The Terms and Privacy versions the person agreed to (from GET /api/legal/versions); required unless
    # REQUIRE_TERMS_ACCEPTANCE is off.
    acceptedTerms: dict | None = None


class LoginBody(BaseModel):
    email: str = ""
    password: str = ""
    role: str = ""


def _profile_doc(profile: SignupProfile | None) -> dict:
    if profile is None:
        return {}
    out = {k: v for k, v in profile.model_dump(exclude={"linkedAccount"}).items() if v not in ("", None, [])}
    for key in ("country", "experience", "availability", "teamSize", "bio"):
        if key in out:
            out[key] = out[key].strip()
    if profile.linkedAccount:
        try:
            url = normalize_linked_account(profile.linkedAccount.platform, profile.linkedAccount.url)
        except ValueError as e:
            raise HTTPException(422, str(e))
        platform = profile.linkedAccount.platform.strip().lower()
        out["linkedAccount"] = {"platform": platform, "label": LINK_PLATFORMS[platform], "url": url}
    return out


async def _email_signup_proof(email: str) -> None:
    try:
        email_key = _code_hash(email, "signup-proof")
        allowed, _ = await ratelimit.allow("auth", f"signup-email:{email_key}", 1)
        if not allowed:
            return
        code = await oauth.create_signup_proof(email_key)
        await mail.send_email(email, *mail.signup_proof_email(code, 15))
    except Exception as exc:
        log.error("Signup email failed (%s)", type(exc).__name__)


@router.post("/signup")
async def signup(body: SignupBody, request: Request, response: Response, background_tasks: BackgroundTasks):
    email = body.email.strip().lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(422, "Enter a valid email address.")
    if len(body.password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(422, f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if body.role in RETIRED_ROLES:
        raise HTTPException(422, "Client accounts are no longer offered. Choose another account type.")
    if body.role == "investor" and get_settings().environment == "production":
        raise HTTPException(422, "Investor registration is closed.")
    if body.role == "insurer" and get_settings().protection_center_mode == "off":
        raise HTTPException(422, "Insurance partner registration is not open yet.")
    if body.role not in SIGNUP_ROLES:
        raise HTTPException(422, "Choose a valid account type.")
    if terms.required():
        if not body.acceptedTerms:
            raise HTTPException(422, "Accept the Terms of Service and Privacy Policy to create an account.")
        if not terms.versions_match(body.acceptedTerms):
            raise HTTPException(409, "The Terms or Privacy Policy changed while this page was open. Reload and read the new version.")
    profile = _profile_doc(body.profile)
    settings = get_settings()
    production = settings.environment == "production"
    optional = not settings.email_verification_required
    if optional and email in settings.owner_email_set:
        # Owner rights come from the address, so it can't be claimed without proving it.
        raise HTTPException(403, "This address can't be registered until email verification is available.")
    # In production an account is normally created only after an emailed code proves the address.
    proven = production and not optional
    if proven:
        if not body.signupProof:
            if not mail.enabled():
                raise HTTPException(503, "Email verification is temporarily unavailable. Please try again.")
            background_tasks.add_task(_email_signup_proof, email)
            return {"verificationPending": True}
        if not await oauth.take_signup_proof(body.signupProof, _code_hash(email, "signup-proof")):
            raise HTTPException(400, "This signup code is invalid or expired. Request a new code.")
    try:
        password_hash = await asyncio.to_thread(hash_password, body.password)
        user = await db.create_user(body.name, email, password_hash, body.role, body.company or None,
                                    extra={"email_verified": proven, "profile": profile})
    except HTTPException:
        raise
    except Exception:
        raise _db_unavailable()
    sent_at: list[float] = []
    if not user:
        # A signup that never confirmed its email (a typo, or abandoned) must
        # not lock the address: a new signup replaces it. Only while
        # verification is enforced: otherwise unverified accounts are usable.
        existing = await db.find_user(email) if verification_enforced() else None
        if not existing or not db.is_pending_signup(existing) or await db.email_has_identity(email):
            raise HTTPException(409, "An account with this email already exists.")
        sent_at = [t for t in existing["verify"].get("sent_at", []) if time.time() - t < 3600]
        if not production and sent_at and time.time() - sent_at[-1] < RESEND_COOLDOWN_SECONDS:
            wait = int(RESEND_COOLDOWN_SECONDS - (time.time() - sent_at[-1])) + 1
            raise HTTPException(429, f"A code was just sent to this email. Wait {wait} seconds and try again.",
                                headers={"Retry-After": str(wait)})
        if not production and len(sent_at) >= RESENDS_PER_HOUR:
            raise HTTPException(429, "Too many codes were sent to this email. Try again in an hour.",
                                headers={"Retry-After": "3600"})
        user = await db.replace_pending_user(email, body.name, password_hash, body.role, body.company or None,
                                             extra={"profile": profile}, verified=proven)
        if not user:
            raise HTTPException(409, "An account with this email already exists.")
    await repo.log_activity(user["id"], "Operator", f"Account created ({body.role})")
    doc = await db.find_user(email) or {}
    if terms.required():
        await terms.record(doc, "signup", terms.current())
        doc = await db.find_user(email) or doc
    if _needs_verification(doc):
        verification = await _issue_code(doc, sent_at)
    else:
        verification = {"required": False}
        if db.is_email_verified(doc):
            _send_welcome(doc)
    return await _signed_in(request, response, doc, method="password", verification=verification)


@router.post("/login")
async def login(body: LoginBody, request: Request, response: Response):
    email = body.email.strip().lower()
    await check_login_allowed(email)
    try:
        doc = await db.find_user(email)
    except Exception:
        raise _db_unavailable()
    if doc is None or not verify_password(doc, body.password):
        await record_login_failure(email)
        raise HTTPException(401, "Invalid email or password.")
    if doc["role"] in RETIRED_ROLES:
        raise HTTPException(403, RETIRED_DETAIL)
    # Enforce the account's real role — a freelancer can't sign in as admin.
    if body.role and doc["role"] != body.role:
        raise HTTPException(
            403, f"This account is registered as '{doc['role']}' — select that role above to sign in.",
        )
    await clear_login_failures(email)
    if needs_rehash(doc):
        try:
            upgraded = await asyncio.to_thread(hash_password, body.password)
            await db.compare_and_update_user(email, doc["id"], "password_hash", doc.get("password_hash"),
                                             {"password_hash": upgraded}, unset=("salt",))
        except Exception:
            pass  # the old hash still works; the upgrade retries on the next login
    if two_step.enabled(doc):
        return _two_step_needed(doc, "password")
    await repo.log_activity(doc["id"], "Operator", f"Signed in as {doc['role']}")
    return await _signed_in(request, response, doc, method="password")


def _two_step_needed(doc: dict, method: str, **extra) -> dict:
    """The first step passed and two-step sign-in is on: a challenge for POST /auth/login/two-step, not a session."""
    challenge, lifetime = two_step.challenge_for(doc, method=method, extra={k: v for k, v in extra.items() if v})
    return {"ok": True, "twoStepRequired": True, "challenge": challenge, "expiresInSeconds": lifetime,
            "methods": ["app", "recovery"]}


class TwoStepLoginBody(BaseModel):
    challenge: str = Field(max_length=2000)
    code: str = Field(default="", max_length=20)
    recoveryCode: str = Field(default="", max_length=40)


@router.post("/login/two-step")
async def login_two_step(body: TwoStepLoginBody, request: Request, response: Response):
    """The second sign-in step: the challenge from /auth/login or /auth/oauth/exchange, and an authenticator code or a
    recovery code. Wrong codes count toward a 15-minute lockout. The challenge works once."""
    expired = HTTPException(400, "This sign-in step expired. Sign in again.")
    try:
        claims = two_step.read_challenge(body.challenge)
    except two_step.ChallengeExpired:
        raise expired from None
    if await sessions.is_revoked(claims["jti"]):
        raise expired
    try:
        doc = await db.find_user(str(claims.get("email") or ""))
    except Exception:
        raise _db_unavailable()
    if (doc is None or doc["id"] != claims["sub"] or doc.get("session_version", 0) != claims.get("sv", 0)
            or not two_step.enabled(doc) or doc["role"] in RETIRED_ROLES):
        raise expired
    doc, kind = await two_step.consume(doc, body.code, body.recoveryCode)
    await sessions.revoke_jti(claims["jti"], int(claims["exp"]))
    first = str(claims.get("amr") or "password")
    name = oauth.PROVIDERS[first].name if first in oauth.PROVIDERS else "password"
    await repo.log_activity(doc["id"], "Operator", f"Signed in with {name} and "
                                                    f"{'a recovery code' if kind == 'recovery' else 'an authenticator code'}")
    extra: dict = {}
    if claims.get("next"):
        extra["next"] = claims["next"]
    if claims.get("newAccount"):
        extra["newAccount"] = True
    if kind == "recovery":
        left = len(doc.get("totp_recovery") or [])
        extra["recoveryCodesLeft"] = left
        if mail.enabled() and db.is_email_verified(doc):
            await mail.send_email(doc["email"], *mail.security_change_email(
                doc.get("name", ""), f"A recovery code was used to sign in. {left} recovery codes are left."))
    return await _signed_in(request, response, doc, method=f"{first}+{kind}", **extra)


class RefreshBody(BaseModel):
    refreshToken: str = Field(max_length=200)


@router.post("/refresh")
async def refresh_session(body: RefreshBody, request: Request, response: Response):
    """Native app only: swap a refresh token for a new access token and the next refresh token (app/refresh.py).
    Every failure answers the same 401, whether the token is unknown, expired, already used or its sign-in was
    revoked; the app then asks the person to sign in again."""
    response.headers["Cache-Control"] = "no-store"
    # Its own limits, apart from login: a higher one per client address, and a low one per device sign-in. The address
    # comes from security.client_ip: the website proxy's signed address, else the entry our own proxy appended.
    from ..security import client_ip
    limits = [(f"refresh-ip:{client_ip(request)}", refresh.IP_LIMIT_PER_MINUTE)]
    family_id = await refresh.family_id_of(body.refreshToken)
    if family_id:
        limits.append((f"refresh-sign-in:{family_id}", refresh.SIGN_IN_LIMIT_PER_MINUTE))
    for key, limit in limits:
        allowed, wait = await ratelimit.allow("auth", key, limit)
        if not allowed:
            raise HTTPException(429, "Too many refresh attempts. Wait a minute and try again.",
                                headers={"Retry-After": str(wait or 60), "Cache-Control": "no-store"})
    try:
        family, doc, token = await refresh.rotate(body.refreshToken)
    except refresh.RefreshError as exc:
        if exc.reason == "unavailable":
            raise _db_unavailable() from None
        raise HTTPException(401, "Session expired — please sign in again.",
                            headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"}) from None
    payload = _session(doc, method=family.get("method", ""), auth_time=family.get("auth_time"), family=family["_id"])
    await refresh.note_access_token(family["_id"], jwt.decode(payload["token"], options={"verify_signature": False}))
    absolute = refresh._aware(family["abs_expires_at"])
    payload.update({"refreshToken": token, "refreshExpiresIn": refresh.IDLE_SECONDS,
                    "refreshAbsoluteExpiresAt": absolute.strftime("%Y-%m-%dT%H:%M:%SZ")})
    return payload


async def _session_doc(session: dict) -> dict:
    try:
        doc = await db.find_user(session["email"])
    except Exception:
        raise _db_unavailable()
    # The email was re-registered (a pending signup replaced): the old session
    # belongs to an account that no longer exists.
    if doc is None or doc["id"] != session["id"]:
        raise HTTPException(401, "This account no longer exists.")
    if doc["role"] in RETIRED_ROLES:
        raise HTTPException(401, RETIRED_DETAIL)
    return doc


@router.get("/me")
async def me(request: Request, response: Response, session: dict = Depends(current_user)):
    doc = await _session_doc(session)
    user = db._public_user(doc)
    pending = _needs_verification(doc)
    out: dict = {"user": {**user, "owner": is_owner(user), "verificationRequired": pending,
                          "needsTermsAcceptance": terms.needs_acceptance(doc),
                          "modules": {"simulated": simulated_allowed(doc, user),
                             "protection": protection_state(doc, user) == "open"},
                          "permissions": sorted(compliance_permissions.permissions_for(user, doc)),
                          "staffRoles": compliance_permissions.staff_roles_of(doc)}}
    if getattr(request.state, "token_pending", False) and not pending:
        # Verified since this token was issued (e.g. the code was entered on
        # another device): without a fresh token every other route would 403.
        out["token"] = create_access_token(user, email_verified=True, session_version=doc.get("session_version", 0),
                                           **carried(request))
    return sessions.issue(request, response, out)


class VerifyBody(BaseModel):
    code: str = Field(max_length=20)


@router.post("/verify-email")
async def verify_email(body: VerifyBody, request: Request, response: Response, session: dict = Depends(current_user)):
    doc = await _session_doc(session)
    if db.is_email_verified(doc):
        return sessions.issue(request, response, _session(doc, alreadyVerified=True, **carried(request)))
    pending = doc.get("verify") or {}
    code = re.sub(r"\D", "", body.code)
    if not pending.get("code_hash"):
        raise HTTPException(400, "Request a new code to continue.")
    if pending.get("expires_at", 0) < time.time():
        raise HTTPException(400, "This code has expired. Request a new one.")
    if pending.get("attempts", 0) >= CODE_MAX_ATTEMPTS:
        raise HTTPException(429, "Too many wrong attempts. Request a new code.")
    if len(code) != 6 or not hmac.compare_digest(pending["code_hash"], _code_hash(doc["email"], code)):
        attempts = pending.get("attempts", 0) + 1
        updated = await db.compare_and_update_user(doc["email"], doc["id"], "verify", pending,
                                                   {"verify": {**pending, "attempts": attempts}})
        if not updated:
            raise HTTPException(409, "Verification changed. Try again.")
        left = CODE_MAX_ATTEMPTS - attempts
        raise HTTPException(400, "That code isn't right." + (f" {left} attempt{'s' if left != 1 else ''} left."
                                                               if left > 0 else " Request a new code."))
    doc = await db.compare_and_update_user(doc["email"], doc["id"], "verify", pending,
                                           {"email_verified": True}, unset=("verify",))
    if not doc:
        raise HTTPException(409, "Verification changed. Try again.")
    await repo.log_activity(doc["id"], "Operator", "Email address verified")
    _send_welcome(doc)
    return sessions.issue(request, response, _session(doc, **carried(request)))


@router.post("/resend-verification")
async def resend_verification(session: dict = Depends(current_user)):
    doc = await _session_doc(session)
    if db.is_email_verified(doc):
        return {"ok": True, "alreadyVerified": True}
    # While verification is optional, anyone can still prove their address, as long as a code can be sent.
    settings = get_settings()
    if not settings.email_verification or (
            not verification_enforced() and not mail.enabled() and settings.environment == "production"):
        return {"ok": True, "required": False}
    if get_settings().environment == "production" and not mail.enabled():
        raise HTTPException(503, "Email verification is temporarily unavailable. Please try again.")
    sent_at = [t for t in (doc.get("verify") or {}).get("sent_at", []) if time.time() - t < 3600]
    if sent_at and time.time() - sent_at[-1] < RESEND_COOLDOWN_SECONDS:
        wait = int(RESEND_COOLDOWN_SECONDS - (time.time() - sent_at[-1])) + 1
        raise HTTPException(429, f"Wait {wait} seconds before requesting another code.",
                            headers={"Retry-After": str(wait)})
    if len(sent_at) >= RESENDS_PER_HOUR:
        raise HTTPException(429, "Too many codes requested. Try again in an hour.", headers={"Retry-After": "3600"})
    if "verify" not in doc:
        # Created while verification was optional, so it may hold real work: a new signup must not replace it.
        doc = await db.update_user(doc["email"], {"keep_account": True}) or doc
    return {"ok": True, **(await _issue_code(doc, sent_at))}


class ChangePasswordBody(BaseModel):
    currentPassword: str = Field(default="", max_length=200)
    newPassword: str = Field(max_length=200)


@router.post("/change-password")
async def change_password(body: ChangePasswordBody, request: Request, response: Response,
                          session: dict = Depends(current_user)):
    doc = await _session_doc(session)
    email = doc["email"]
    # Accounts made with social sign-in have no password until they set one.
    if doc.get("password_hash"):
        await check_login_allowed(email)
        if not verify_password(doc, body.currentPassword):
            await record_login_failure(email)
            raise HTTPException(400, "Your current password is incorrect.")
        if body.currentPassword == body.newPassword:
            raise HTTPException(422, "Choose a password different from your current one.")
    if len(body.newPassword) < MIN_PASSWORD_LENGTH:
        raise HTTPException(422, f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    password_hash = await asyncio.to_thread(hash_password, body.newPassword)
    doc = await db.compare_and_update_user(
        email, doc["id"], "password_hash", doc.get("password_hash"), {"password_hash": password_hash},
        unset=("salt", "reset"), bump_session=True,
    )
    if not doc:
        raise HTTPException(409, "Credentials changed. Sign in again and retry.")
    await clear_login_failures(email)
    await refresh.revoke_all(doc["id"], "password_changed")
    await repo.log_activity(doc["id"], "Operator", "Password changed")
    await _notify_password_changed(doc)
    fresh = create_access_token(db._public_user(doc), email_verified=not _needs_verification(doc),
                                session_version=doc.get("session_version", 0), method=carried(request)["method"])
    return sessions.issue(request, response, {"ok": True, "token": fresh})


class LogoutBody(BaseModel):
    refreshToken: str = Field(default="", max_length=200)


@router.post("/logout")
async def logout(request: Request, response: Response, body: LogoutBody | None = None):
    """End this session: revoke its id server-side and clear the cookies. Safe to
    call when already signed out. A cookie session needs its CSRF token."""
    token, source = _token_from(request)
    if token:
        try:
            claims = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"], options={"verify_exp": False, **OWN_TOKEN_OPTIONS})
        except jwt.InvalidTokenError:
            claims = None
        if claims:
            if source == "cookie":
                sessions.check_csrf(request, claims.get("jti", ""))
            await sessions.revoke_jti(claims.get("jti", ""), int(claims.get("exp", time.time() + 3600)))
            if claims.get("rf"):                                   # a native sign-in: its refresh token ends too
                await refresh.revoke_own(claims["sub"], str(claims["rf"]), "logout")
            await repo.log_activity(claims["sub"], "Operator", "Signed out")
    if body and body.refreshToken:                                 # the access token may be gone already
        await refresh.revoke_by_token(body.refreshToken)
    sessions.clear_session_cookies(request, response)
    return {"ok": True}


# --------------------------------------------------------------------------- #
# Password reset — emailed single-use link. The token is random, only its
# SHA-256 is stored, it expires in 30 minutes, and the response never says
# whether an account exists.
# --------------------------------------------------------------------------- #
RESET_TTL_SECONDS = 30 * 60
RESET_COOLDOWN_SECONDS = 60


class ForgotBody(BaseModel):
    email: str = Field(max_length=254)


class ResetBody(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(max_length=200)


async def _prepare_password_reset(email: str) -> str | None:
    doc = await db.find_user(email)
    if not doc or doc.get("role") in RETIRED_ROLES or not doc.get("password_hash"):
        return None
    pending = doc.get("reset")
    stamp = time.time()
    if stamp - (pending or {}).get("sent_at", 0) < RESET_COOLDOWN_SECONDS:
        return None
    token = secrets.token_urlsafe(32)
    updated = await db.compare_and_update_user(email, doc["id"], "reset", pending, {"reset": {
        "hash": hashlib.sha256(token.encode()).hexdigest(),
        "expires_at": stamp + RESET_TTL_SECONDS, "sent_at": stamp,
    }})
    if not updated:
        return None
    link = f"{get_settings().site_url}/reset-password?token={token}"
    if mail.enabled():
        subject, html = mail.reset_email(doc.get("name", ""), link, RESET_TTL_SECONDS // 60)
        await mail.send_email(email, subject, html)
    await repo.log_activity(doc["id"], "Operator", "Password reset requested")
    return link


async def _deliver_password_reset(email: str) -> None:
    try:
        await _prepare_password_reset(email)
    except Exception as exc:
        log.error("Password reset request failed (%s)", type(exc).__name__)


@router.post("/forgot-password")
async def forgot_password(body: ForgotBody, background_tasks: BackgroundTasks):
    email = body.email.strip().lower()
    generic = {"ok": True, "message": "If an account exists for that email, a reset link is on its way."}
    if not _EMAIL_RE.match(email):
        return generic
    if get_settings().environment == "production":
        if not mail.enabled():
            raise HTTPException(503, "Password reset isn't available yet: email delivery is not set up.")
        background_tasks.add_task(_deliver_password_reset, email)
        return generic
    try:
        link = await _prepare_password_reset(email)
    except Exception:
        raise _db_unavailable()
    if link and not mail.enabled():
        return {**generic, "devResetLink": link}
    return generic


@router.post("/reset-password")
async def reset_password(body: ResetBody):
    if len(body.password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(422, f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    try:
        doc = await db.find_user_by_reset_hash(hashlib.sha256(body.token.encode()).hexdigest())
    except Exception:
        raise _db_unavailable()
    reset = (doc or {}).get("reset") or {}
    if not doc or reset.get("expires_at", 0) < time.time():
        raise HTTPException(400, "This reset link is invalid or has expired. Request a new one.")
    email = doc["email"]
    password_hash = await asyncio.to_thread(hash_password, body.password)
    if reset["expires_at"] <= time.time() or not await db.compare_and_update_user(
        email, doc["id"], "reset", reset, {"password_hash": password_hash},
        unset=("reset", "salt"), bump_session=True,
    ):
        raise HTTPException(400, "This reset link is invalid or has expired. Request a new one.")
    await clear_login_failures(email)
    await refresh.revoke_all(doc["id"], "password_reset")
    await repo.log_activity(doc["id"], "Operator", "Password reset completed")
    await _notify_password_changed(doc)
    return {"ok": True}


# --------------------------------------------------------------------------- #
# Social sign-in
# --------------------------------------------------------------------------- #
@router.get("/providers")
async def providers():
    s = get_settings()
    # What the server can send, whether or not verification is required ("off": optional, and it can't).
    if not s.email_verification:
        delivery = "off"
    elif mail.enabled():
        delivery = "email"
    elif s.environment != "production":
        delivery = "dev"
    else:
        delivery = "unavailable" if verification_enforced() else "off"
    return {
        "providers": [{"id": p.id, "name": p.name, "configured": oauth.configured(p.id, s)}
                      for p in oauth.PROVIDERS.values()],
        # Outside production the sign-in pages list unconfigured providers,
        # disabled, so developers can see what's available.
        "showUnconfigured": s.environment != "production",
        "emailVerification": {"enforced": verification_enforced(), "delivery": delivery},
        "passwordReset": mail.enabled() or s.environment != "production",
    }


# Where to land after social sign-in: a same-origin relative path (query
# allowed), never "//", a backslash or a scheme. The frontend re-checks it.
_NEXT_RE = re.compile(r"^/(?![/\\])[A-Za-z0-9/_\-.~%?=&+]{0,300}$")


# Ties a sign-in to the browser that started it (see oauth.py). The whole flow starts and ends on the website's own
# origin, so SameSite=Lax is enough even though Apple returns with a cross-site POST in between.
OAUTH_COOKIE = "autopilot_oauth"
_OAUTH_COOKIE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")


def _to_app(path: str, params: dict) -> RedirectResponse:
    return RedirectResponse(f"{get_settings().site_url}{path}?{urlencode(params)}", status_code=303)


def _fail(reason: str) -> RedirectResponse:
    return _to_app("/login", {"oauth_error": reason})


@router.get("/oauth/{provider}/start")
async def oauth_start(request: Request, provider: str, role: str = "admin", next: str = "", intent: str = ""):
    """`intent=login` never creates an account: an unknown person returns to /login with oauth_error=no_account.
    Anything else (the registration page) signs in or creates the account with `role`."""
    if provider not in oauth.PROVIDERS:
        raise HTTPException(404, "Unknown sign-in provider.")
    if role == "investor" and intent != "login" and get_settings().environment == "production":
        raise HTTPException(422, "Investor registration is closed.")
    if not oauth.configured(provider):
        return _fail("not_configured")
    state = secrets.token_urlsafe(32)
    verifier, challenge = oauth.pkce_pair() if oauth.PROVIDERS[provider].pkce else (None, None)
    nonce = secrets.token_urlsafe(24) if provider == "apple" else None
    # Reuse the browser's value, so sign-ins started in two tabs can both finish.
    browser = request.cookies.get(OAUTH_COOKIE, "")
    if not _OAUTH_COOKIE_RE.match(browser):
        browser = secrets.token_urlsafe(32)
    await oauth.save_state(state, {
        "provider": provider, "role": role if role in SIGNUP_ROLES else "admin",
        "next": next if _NEXT_RE.match(next or "") else "", "verifier": verifier, "nonce": nonce,
        "login_only": intent == "login", "browser": oauth.browser_fingerprint(browser),
    })
    response = RedirectResponse(oauth.authorize_url(provider, state, challenge=challenge, nonce=nonce), status_code=303)
    response.set_cookie(OAUTH_COOKIE, browser, max_age=int((oauth.STATE_TTL + oauth.HANDOFF_TTL).total_seconds()),
                        httponly=True, secure=sessions._secure(request), samesite="lax",
                        path=f"{get_settings().api_prefix}/auth/oauth")
    return response


async def _account_for(ident: oauth.Identity, provider: str, role: str, login_only: bool = False) -> tuple[dict, bool]:
    """The account this provider identity signs in to, creating or linking it
    (`login_only`: never creating it). Returns (user document, created)."""
    linked = await db.find_identity(provider, ident.subject)
    doc = await db.find_user(linked["email"]) if linked else None
    if doc is None:
        doc = await db.find_user(ident.email)
        if doc is not None:
            # Removed in Settings: it must not link itself again through the matching email address.
            if f"{provider}:{ident.subject}" in (doc.get("unlinked_identities") or []):
                raise oauth.OAuthError("unlinked")
            # Only an email the provider vouches for may join an existing account.
            if not ident.email_verified:
                raise oauth.OAuthError("email_conflict")
            if doc["role"] in RETIRED_ROLES:
                raise oauth.OAuthError("retired")
            await db.link_identity(provider, ident.subject, doc["email"], provider_email=ident.email)
            if not db.is_email_verified(doc):
                # Whoever set this password never proved the address, the provider just did: drop the password, every
                # session, every other sign-in method and the two-step setup, so someone who registered another
                # person's address keeps no way in and can't lock the owner out.
                for other in await db.list_identities(doc["email"]):
                    if (other.get("provider"), other.get("subject")) != (provider, ident.subject):
                        await db.unlink_identity(other["provider"], other["subject"], doc["email"])
                doc = await db.update_user(
                    doc["email"], {"email_verified": True, "session_version": doc.get("session_version", 0) + 1},
                    unset=("verify", "password_hash", "salt", "unlinked_identities", *two_step.FIELDS)) or doc
            return doc, False
        if login_only:
            raise oauth.OAuthError("no_account")
        if role == "investor" and get_settings().environment == "production":
            raise oauth.OAuthError("investor_closed")
        name = ident.name or ident.email.split("@")[0].replace(".", " ").title()
        created = await db.create_user(name, ident.email, "", role, None, extra={
            "email_verified": ident.email_verified, "profile": {}, "auth_provider": provider,
        })
        if created is None:  # a concurrent signup took the email
            raise oauth.OAuthError("email_conflict")
        await db.link_identity(provider, ident.subject, ident.email, provider_email=ident.email)
        doc = await db.find_user(ident.email) or {}
        await repo.log_activity(doc["id"], "Operator", f"Account created with {oauth.PROVIDERS[provider].name} ({role})")
        return doc, True
    if doc["role"] in RETIRED_ROLES:
        raise oauth.OAuthError("retired")
    return doc, False


async def _finish(provider: str, state: str, code: str, error: str, apple_user: str = "") -> RedirectResponse:
    if provider not in oauth.PROVIDERS:
        return _fail("unknown_provider")
    pending = await oauth.take_state(state or "")
    if not pending or pending.get("provider") != provider:
        return _fail("expired")
    linking = bool(pending.get("link_user_id"))
    if linking:
        # Linking from Settings: a failure goes back to the page that asked, not to the sign-in page.
        def fail(reason: str) -> RedirectResponse:
            return _to_app(pending.get("next") or LINK_DONE, {"link_error": reason})
    else:
        fail = _fail
    if error:
        return fail("denied" if error in ("access_denied", "user_cancelled_authorize") else "provider_error")
    if not code or len(code) > 2000:
        return fail("provider_error")
    if not oauth.configured(provider):
        return fail("not_configured")
    try:
        ident = await oauth.identify(provider, code, verifier=pending.get("verifier"), nonce=pending.get("nonce"),
                                     apple_user=apple_user)
        if linking:
            # Nothing changes until the browser that started the link trades the code (exchange).
            handoff = await oauth.create_handoff({
                "link": True, "user_id": pending["link_user_id"], "sv": pending.get("link_sv", 0),
                "provider": provider, "subject": ident.subject, "provider_email": ident.email,
                "next": pending.get("next", ""), "browser": pending.get("browser", "")})
            return _to_app("/auth/callback", {"code": handoff})
        doc, created = await _account_for(ident, provider, pending["role"], bool(pending.get("login_only")))
    except oauth.OAuthError as e:
        return fail(e.reason)
    except Exception:
        log.exception("social sign-in failed", extra={"provider": provider})
        return fail("server_error")
    if created and _needs_verification(doc):
        await _issue_code(doc, [])
    elif created:
        _send_welcome(doc)
    if not created:
        await repo.log_activity(doc["id"], "Operator", f"Signed in with {oauth.PROVIDERS[provider].name}")
    handoff = await oauth.create_handoff({"email": doc["email"], "created": created, "next": pending.get("next", ""),
                                          "browser": pending.get("browser", ""), "provider": provider})
    return _to_app("/auth/callback", {"code": handoff})


@router.get("/oauth/{provider}/callback")
async def oauth_callback(provider: str, state: str = "", code: str = "", error: str = ""):
    return await _finish(provider, state, code, error)


@router.post("/oauth/{provider}/callback")
async def oauth_callback_post(provider: str, request: Request):
    # Sign in with Apple uses response_mode=form_post (urlencoded).
    raw = (await request.body())[:20_000].decode("utf-8", "replace")
    form = {k: v[0] for k, v in parse_qs(raw).items() if v}
    return await _finish(provider, form.get("state", ""), form.get("code", ""), form.get("error", ""),
                         apple_user=form.get("user", "")[:2000])


class ExchangeBody(BaseModel):
    code: str = Field(max_length=200)


@router.post("/oauth/exchange")
async def oauth_exchange(body: ExchangeBody, request: Request, response: Response):
    handoff = await oauth.take_handoff(body.code)
    browser = oauth.browser_fingerprint(request.cookies.get(OAUTH_COOKIE, ""))
    if not handoff or not browser or not hmac.compare_digest(str(handoff.get("browser") or ""), browser):
        raise HTTPException(400, "This sign-in link has expired. Sign in again.")
    if handoff.get("link"):
        return await _finish_link(handoff)
    doc = await db.find_user(handoff["email"])
    if doc is None:
        raise HTTPException(400, "This sign-in link has expired. Sign in again.")
    provider = str(handoff.get("provider") or "")
    if two_step.enabled(doc):
        return _two_step_needed(doc, provider, next=handoff.get("next") or "", newAccount=bool(handoff.get("created")))
    return sessions.issue(request, response, _session(doc, method=provider, newAccount=bool(handoff.get("created")),
                                                      next=handoff.get("next") or ""))


# --------------------------------------------------------------------------- #
# Linking a sign-in method from Settings (routers/account_settings.py starts it)
# --------------------------------------------------------------------------- #
LINK_DONE = "/dashboard/security"


async def begin_link(request: Request, response: Response, provider: str, doc: dict, next_path: str = "") -> str:
    """Start linking `provider` to the signed-in account `doc`: the same state, PKCE and browser binding as a sign-in,
    plus who asked. Returns the provider URL to send the browser to. The browser comes back to `next_path` (a relative
    path; LINK_DONE otherwise)."""
    state = secrets.token_urlsafe(32)
    verifier, challenge = oauth.pkce_pair() if oauth.PROVIDERS[provider].pkce else (None, None)
    nonce = secrets.token_urlsafe(24) if provider == "apple" else None
    browser = secrets.token_urlsafe(32)
    await oauth.save_state(state, {
        "provider": provider, "role": doc["role"], "next": next_path if _NEXT_RE.match(next_path or "") else LINK_DONE,
        "verifier": verifier, "nonce": nonce,
        "login_only": True, "browser": oauth.browser_fingerprint(browser),
        "link_user_id": doc["id"], "link_sv": doc.get("session_version", 0),
    })
    response.set_cookie(OAUTH_COOKIE, browser, max_age=int((oauth.STATE_TTL + oauth.HANDOFF_TTL).total_seconds()),
                        httponly=True, secure=sessions._secure(request), samesite="lax",
                        path=f"{get_settings().api_prefix}/auth/oauth")
    return oauth.authorize_url(provider, state, challenge=challenge, nonce=nonce)


async def _finish_link(handoff: dict) -> dict:
    """The exchange of a link started in Settings: link the identity, or say why not. Never a session."""
    provider = str(handoff.get("provider") or "")
    name = oauth.PROVIDERS[provider].name if provider in oauth.PROVIDERS else "That"
    doc = await db.find_user_by_id(str(handoff.get("user_id") or ""))
    if (doc is None or doc.get("session_version", 0) != handoff.get("sv", 0) or doc["role"] in RETIRED_ROLES
            or provider not in oauth.PROVIDERS):
        raise HTTPException(400, "This link request expired. Start again from Settings.")
    subject = str(handoff.get("subject") or "")
    linked = await db.find_identity(provider, subject)
    if linked and linked.get("email") != doc["email"]:
        raise HTTPException(409, f"This {name} account already signs in to another AutoGig account.")
    if not linked:
        if any(i.get("provider") == provider for i in await db.list_identities(doc["email"])):
            raise HTTPException(409, f"A {name} account is already linked. Remove it first, then link another one.")
        provider_email = str(handoff.get("provider_email") or "").strip().lower()
        other = await db.find_user(provider_email) if provider_email else None
        if other is not None and other["id"] != doc["id"]:
            raise HTTPException(409, f"This {name} account's email address belongs to another AutoGig account. "
                                     "Sign in to that account to use it.")
        await db.link_identity(provider, subject, doc["email"], provider_email=provider_email)
        key = f"{provider}:{subject}"
        if key in (doc.get("unlinked_identities") or []):
            await db.update_user(doc["email"], {"unlinked_identities": [
                k for k in doc["unlinked_identities"] if k != key]})
        await repo.log_activity(doc["id"], "Security", f"{name} sign-in linked")
        if mail.enabled() and db.is_email_verified(doc):
            await mail.send_email(doc["email"], *mail.security_change_email(
                doc.get("name", ""), f"{name} sign-in was added to your account."))
    return {"ok": True, "linked": provider, "next": handoff.get("next") or LINK_DONE}
