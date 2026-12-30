"""Security layer — headers, rate limiting, request IDs, optional API-key auth.

Cybersecurity posture for the in-memory phase:
- SecurityHeadersMiddleware: hardened HTTP response headers on every request.
- RateLimitMiddleware: per-IP sliding-window rate limit (abuse protection).
- ApiKeyMiddleware: personal API keys (routers/api_keys.py) authenticate a
  request as the key's owner. Separately, when API_KEY env is set, all other
  non-GET requests require that X-API-Key header. Disabled by default in
  local dev.
- Every request gets an X-Request-Id for traceability (audit correlation).
"""
import time
import uuid
from datetime import timedelta

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from . import auth, clientip, db, ratelimit, session as sessions
from .access import store as access_store
from .config import get_settings
from .routers.api_keys import KEY_PREFIX, hash_key, is_active

# Per-IP budgets live in ratelimit.py (MongoDB when configured, so every API instance shares them).
_RATE_WINDOW = ratelimit.WINDOW
_hits = ratelimit._hits
# Credential endpoints get a much tighter per-IP budget (brute force, signup
# and reset-email abuse) on top of the general limit.
_AUTH_RATE_MAX = 20
# While accounts are created without an emailed proof (EMAIL_VERIFICATION_REQUIRED=false), signup costs an abuser
# nothing, so it also gets its own, smaller budget per address.
_UNPROVEN_SIGNUP_MAX = 5
_AUTH_PATHS = ("/auth/login", "/auth/signup", "/auth/forgot-password", "/auth/reset-password",
               "/auth/verify-email", "/auth/resend-verification", "/auth/change-password", "/auth/login/two-step")
_auth_hits = ratelimit._auth_hits


def client_ip(request: Request) -> str:
    """The caller's address for per-IP limits and the sessions list (see clientip.py).

    Each proxy in front of us appends the address it saw to X-Forwarded-For, so only the entries from the right are
    trustworthy and everything left of them is whatever the caller chose to send. That is why uvicorn's own rewrite
    (--forwarded-allow-ips='*' trusts the LEFTMOST entry) must not be used for this. Our own infrastructure (Render's
    internal load balancer) is skipped, Cloudflare's only as far as TRUSTED_CLOUDFLARE_HOPS says (default 0), and
    TRUSTED_PROXY_HOPS counts the entries after that. With 0 hops, or a chain of an unexpected shape, the socket peer
    is used.
    """
    edge_ip = getattr(request.state, "edge_ip", None)
    if edge_ip:
        return edge_ip           # the website's proxy signed this address (edge.py): no hop counting needed
    peer = request.client.host if request.client else "unknown"
    chain = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",") if part.strip()]
    return clientip.pick(chain, get_settings().trusted_proxy_hops, peer, get_settings().trusted_cloudflare_hops)[:64]


_client_ip = client_ip   # old name


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex[:12]
        response = await call_next(request)
        response.headers["X-Request-Id"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["X-XSS-Protection"] = "0"
        return response


class OriginMiddleware(BaseHTTPMiddleware):
    """Cookie sessions only: an unsafe browser request that carries our session
    cookie (or asks for one, like a login) must come from one of our own origins.
    Requests with neither (API keys, webhooks, scripts) are not affected."""

    async def dispatch(self, request: Request, call_next):
        if request.method in sessions.UNSAFE and (
                request.cookies.get(sessions.SESSION_COOKIE) or sessions.cookie_mode(request)):
            origin = request.headers.get("origin")
            if origin and origin.rstrip("/").lower() not in sessions.allowed_origins():
                return JSONResponse({"detail": "Request blocked: unexpected origin."}, status_code=403)
        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        ip = _client_ip(request)
        if request.method == "POST" and request.url.path.endswith(_AUTH_PATHS):
            ok, wait = await ratelimit.allow("auth", ip, _AUTH_RATE_MAX)
            if not ok:
                return JSONResponse(
                    {"detail": "Too many attempts. Wait a minute and try again."}, status_code=429,
                    headers={"Retry-After": str(wait or int(_RATE_WINDOW))},
                )
        if (request.method == "POST" and request.url.path.endswith("/auth/signup")
                and not get_settings().email_verification_required):
            ok, wait = await ratelimit.allow("auth", f"signup:{ip}", _UNPROVEN_SIGNUP_MAX)
            if not ok:
                return JSONResponse(
                    {"detail": "Too many new accounts from this network. Wait a minute and try again."}, status_code=429,
                    headers={"Retry-After": str(wait or int(_RATE_WINDOW))},
                )
        ok, wait = await ratelimit.allow("general", ip, get_settings().rate_limit_per_minute)
        if not ok:
            return JSONResponse(
                {"detail": "Rate limit exceeded"}, status_code=429,
                headers={"Retry-After": str(wait or int(_RATE_WINDOW))},
            )
        return await call_next(request)


# Paths a personal API key may never call, relative to the API prefix: a
# leaked key must not mint more keys, change sign-in details or move the team.
_KEY_BLOCKED = ("/api-keys", "/auth/", "/team", "/me/", "/admin/deletions")
_READ_METHODS = ("GET", "HEAD", "OPTIONS")
_TOUCH_EVERY = timedelta(seconds=60)


def _personal_key(request: Request) -> str | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token.strip().startswith(KEY_PREFIX):
        return token.strip()
    header = request.headers.get("x-api-key", "").strip()
    return header if header.startswith(KEY_PREFIX) else None


async def _authenticate_personal_key(request: Request, raw: str) -> JSONResponse | None:
    """Swap a valid personal key for a short-lived session token on this
    request, so every route's normal session guard applies unchanged.
    Returns an error response when the key can't be used."""
    try:
        key = await access_store.find_key_by_hash(hash_key(raw))
        account = await db.find_user(key["email"]) if key else None
    except Exception:
        return JSONResponse({"detail": "Account service is temporarily unavailable."}, status_code=503)
    if (not key or not is_active(key) or not account or account["id"] != key["user_id"]
            or account.get("role") in getattr(auth, "RETIRED_ROLES", ())):
        return JSONResponse({"detail": "Invalid, expired or revoked API key."}, status_code=401,
                            headers={"WWW-Authenticate": "Bearer"})
    prefix = get_settings().api_prefix
    path = request.url.path
    relative = path[len(prefix):] if prefix and path.startswith(prefix) else path
    if relative.startswith(_KEY_BLOCKED):
        return JSONResponse({"detail": "API keys can't manage keys, sign-in details or your team. Sign in instead."},
                            status_code=403)
    if request.method not in _READ_METHODS and "write" not in key.get("scopes", []):
        return JSONResponse({"detail": "This API key is read-only."}, status_code=403)
    token = auth.create_access_token(db._public_user(account), session_version=account.get("session_version", 0))
    headers = [(k, v) for k, v in request.scope["headers"] if k not in (b"authorization", b"x-api-key")]
    headers.append((b"authorization", f"Bearer {token}".encode()))
    request.scope["headers"] = headers
    request.state.api_key_id = key["id"]
    stamp = access_store.now()
    last = key.get("last_used_at")
    if not last or stamp - last >= _TOUCH_EVERY:
        try:
            await access_store.touch_key(key["id"], stamp)
        except Exception:
            pass  # bookkeeping only — never fail the request over it
    return None


class ApiKeyMiddleware(BaseHTTPMiddleware):
    """API-key authentication.

    Personal keys (apk_…) sent as a Bearer token or X-API-Key act as their
    owner — see _authenticate_personal_key. A request with a valid personal
    key is a known caller, so the global gate below doesn't apply to it.

    Global gate: set API_KEY in backend/.env to require X-API-Key on
    POST/PATCH/DELETE. Health + GETs stay open (dashboard read paths).
    Disabled when unset.
    """

    _SAFE_PREFIXES = ("/health", "/docs", "/openapi.json", "/api/meta")

    async def dispatch(self, request: Request, call_next):
        raw = _personal_key(request)
        if raw:
            error = await _authenticate_personal_key(request, raw)
            return error or await call_next(request)
        api_key = getattr(get_settings(), "api_key", None) or None
        if not api_key:
            return await call_next(request)
        # The inbound webhook has its own constant-time Bearer secret check.
        # Exempt it from the general browser/API key so mail providers can post.
        # Same for provider webhooks, which verify an HMAC signature, and Sign
        # in with Apple's form post (its single-use state authenticates it).
        if request.url.path.endswith(("/inbox/inbound", "/orders/webhooks/nango", "/payments/stripe/webhook",
                                      "/auth/oauth/apple/callback")):
            return await call_next(request)
        # Invoice pay links: clients pay from a public page with no API key.
        # The link token authorises checkout, and the amount comes from the
        # stored invoice, never the request.
        if "/pay/" in request.url.path and request.url.path.endswith("/checkout"):
            return await call_next(request)
        if request.method in ("GET", "HEAD", "OPTIONS") or request.url.path.startswith(self._SAFE_PREFIXES):
            return await call_next(request)
        if request.headers.get("x-api-key") != api_key:
            return JSONResponse({"detail": "Invalid or missing API key"}, status_code=401)
        return await call_next(request)
