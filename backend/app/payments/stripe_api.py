"""Minimal Stripe REST client: Checkout Sessions (one-off payments and plan
subscriptions), the billing portal, webhook signatures, and the read-only
account / webhook-endpoint lookups the owner's readiness check uses.

Calls the HTTP API with httpx (no SDK dependency). Debit and credit cards both
use the `card` payment method: Checkout can't restrict a card's funding type,
so the method the payer picks is a preference, and the webhook records the
real funding type from the charge when Stripe reports it. Crypto uses
Stripe's stablecoin payment method (`crypto`, USDC), which has to be enabled
on the Stripe account first.
"""
import hashlib
import hmac
import logging
import re
import time

import httpx

from ..config import Settings

log = logging.getLogger("autopilot.payments")

API_BASE = "https://api.stripe.com/v1"
_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
# Checkout Sessions must stay open at least 30 minutes; a little over avoids
# clock-skew rejections.
SESSION_TTL_SECONDS = 31 * 60
SIGNATURE_TOLERANCE_SECONDS = 300


class StripeError(Exception):
    """Stripe rejected the call or couldn't be reached. Nothing was charged.
    `status` is Stripe's HTTP status when it answered (None when unreachable)."""

    def __init__(self, message: str = "", status: int | None = None):
        super().__init__(message)
        self.status = status


def configured(settings: Settings) -> bool:
    return bool(settings.stripe_secret_key)


def crypto_enabled(settings: Settings) -> bool:
    return configured(settings) and settings.payments_crypto_enabled


API_VERSION = "2024-06-20"
# Checkout requests that repeat within this window (a double click, a retried request) reuse one session.
IDEMPOTENCY_WINDOW_SECONDS = 10 * 60


def _headers(settings: Settings, idem_key: str | None = None, account: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {settings.stripe_secret_key}", "Stripe-Version": API_VERSION}
    if idem_key:
        headers["Idempotency-Key"] = idem_key[:255]
    if account:
        headers["Stripe-Account"] = account
    return headers


def form_idempotency_key(scope: str, form: dict, *, now: float | None = None) -> str:
    """A key that is the same for the same request inside one short window. Stripe refuses a reused key whose
    parameters differ, so the parameters are part of the key; the window keeps an expired session from being
    handed out again (Stripe keeps keys for 24 hours, a Checkout session lives 31 minutes)."""
    stable = {k: v for k, v in form.items() if k != "expires_at"}
    digest = hashlib.sha256(repr(sorted(stable.items())).encode()).hexdigest()[:24]
    bucket = int((time.time() if now is None else now) // IDEMPOTENCY_WINDOW_SECONDS)
    return f"autogig:{scope}:{bucket}:{digest}"


# Webhook payloads use the API version of the webhook *endpoint*, not the version this client sends. Newer versions
# moved some fields, so the readers below accept both shapes.

def invoice_subscription_id(invoice: dict) -> str:
    """invoice.subscription (until 2025-03) or invoice.parent.subscription_details.subscription (later)."""
    direct = invoice.get("subscription")
    if isinstance(direct, dict):
        direct = direct.get("id")
    if direct:
        return str(direct)
    parent = invoice.get("parent") or {}
    details = parent.get("subscription_details") if isinstance(parent, dict) else None
    sub = (details or {}).get("subscription") if isinstance(details, dict) else None
    if isinstance(sub, dict):
        sub = sub.get("id")
    return str(sub or "")


def invoice_subscription_metadata(invoice: dict) -> dict:
    for holder in (invoice.get("subscription_details"), ((invoice.get("parent") or {}).get("subscription_details"))):
        if isinstance(holder, dict) and isinstance(holder.get("metadata"), dict) and holder["metadata"]:
            return holder["metadata"]
    return {}


def subscription_period_end(sub: dict):
    """subscription.current_period_end (until 2025-03) or the latest item's current_period_end (later)."""
    if sub.get("current_period_end"):
        return sub["current_period_end"]
    items = ((sub.get("items") or {}).get("data") or []) if isinstance(sub.get("items"), dict) else []
    ends = [i.get("current_period_end") for i in items if isinstance(i, dict) and isinstance(i.get("current_period_end"), int)]
    return max(ends) if ends else None


async def create_checkout_session(
    settings: Settings, *, amount_cents: int, name: str, method: str, metadata: dict,
    success_url: str, cancel_url: str, client_reference_id: str,
    transfer_destination: str | None = None, application_fee_cents: int | None = None,
) -> dict:
    """Create a one-off Checkout Session for a fixed USD amount. Returns
    {"id", "url"}.

    transfer_destination (a Connect account id, acct_...) makes it a destination charge: Stripe moves the payment,
    less application_fee_cents, to that connected account. Not used by default: AutoGig collects and pays out later
    through the payout outbox (providers/outbox.py)."""
    pm_type = "crypto" if method == "crypto" else "card"
    form = {
        "mode": "payment",
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": "usd",
        "line_items[0][price_data][unit_amount]": str(amount_cents),
        "line_items[0][price_data][product_data][name]": name[:250],
        "payment_method_types[0]": pm_type,
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": client_reference_id,
        "expires_at": str(int(time.time()) + SESSION_TTL_SECONDS),
    }
    for k, v in metadata.items():
        form[f"metadata[{k}]"] = str(v)
        form[f"payment_intent_data[metadata][{k}]"] = str(v)
    if transfer_destination:
        if not transfer_destination.startswith("acct_"):
            raise StripeError("A destination charge needs a connected account id (acct_...).")
        form["payment_intent_data[transfer_data][destination]"] = transfer_destination
        if application_fee_cents:
            if not isinstance(application_fee_cents, int) or not 0 < application_fee_cents < amount_cents:
                raise StripeError("The application fee must be a positive amount below the charge.")
            form["payment_intent_data[application_fee_amount]"] = str(application_fee_cents)
    headers = _headers(settings, form_idempotency_key("checkout", form))
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            res = await client.post(f"{API_BASE}/checkout/sessions", data=form, headers=headers)
    except httpx.HTTPError as exc:
        log.warning("stripe checkout create failed: %s", exc)
        raise StripeError("The payment provider couldn't be reached.") from exc
    if res.status_code >= 400:
        try:
            message = res.json().get("error", {}).get("message", "")
        except ValueError:
            message = ""
        log.warning("stripe checkout create rejected (%s): %s", res.status_code, message)
        raise StripeError(message or "The payment provider rejected the request.")
    body = res.json()
    if not body.get("url"):
        raise StripeError("The payment provider returned no checkout page.")
    return {"id": body.get("id", ""), "url": body["url"]}


async def _post(settings: Settings, path: str, form: dict, what: str, *, idem_key: str | None = None,
                account: str | None = None) -> dict:
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            res = await client.post(f"{API_BASE}{path}", data=form, headers=_headers(settings, idem_key, account))
    except httpx.HTTPError as exc:
        log.warning("stripe %s failed: %s", what, exc)
        raise StripeError("The payment provider couldn't be reached.") from exc
    if res.status_code >= 400:
        try:
            message = res.json().get("error", {}).get("message", "")
        except ValueError:
            message = ""
        log.warning("stripe %s rejected (%s): %s", what, res.status_code, message)
        raise StripeError(message or "The payment provider rejected the request.", status=res.status_code)
    try:
        return res.json()
    except ValueError as exc:
        raise StripeError("The payment provider sent an unreadable reply.") from exc


async def _get(settings: Settings, path: str, params, what: str, *, account: str | None = None) -> dict:
    """Read-only call. Stripe's error text isn't passed on (it can echo part of the key), only the status.
    `params` is a dict or a list of (key, value) pairs (repeated keys such as types[])."""
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            res = await client.get(f"{API_BASE}{path}", params=params, headers=_headers(settings, account=account))
    except httpx.HTTPError as exc:
        log.warning("stripe %s failed: %s", what, type(exc).__name__)
        raise StripeError("The payment provider couldn't be reached.") from exc
    if res.status_code >= 400:
        log.warning("stripe %s rejected (%s)", what, res.status_code)
        raise StripeError(f"The payment provider answered {res.status_code}.", status=res.status_code)
    try:
        body = res.json()
    except ValueError as exc:
        raise StripeError("The payment provider sent an unreadable reply.") from exc
    if not isinstance(body, dict):
        raise StripeError("The payment provider sent an unreadable reply.")
    return body


async def retrieve_account(settings: Settings) -> dict:
    """The Stripe account the secret key belongs to (activation and payout flags)."""
    return await _get(settings, "/account", {}, "account")


async def list_webhook_endpoints(settings: Settings) -> list[dict]:
    """Webhook endpoints registered in the key's mode (test and live endpoints are separate)."""
    body = await _get(settings, "/webhook_endpoints", {"limit": "100"}, "webhook endpoints")
    data = body.get("data")
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


async def create_subscription_session(
    settings: Settings, *, amount_cents: int, name: str, interval: str, trial_days: int, metadata: dict,
    success_url: str, cancel_url: str, client_reference_id: str, customer_id: str | None = None,
    customer_email: str | None = None,
) -> dict:
    """Checkout Session for a recurring plan, with an optional free trial.
    Card wallets (Apple Pay, Google Pay) show up on Stripe's page when they're
    enabled on the account. Returns {"id", "url"}."""
    form = {
        "mode": "subscription",
        "expires_at": str(int(time.time()) + SESSION_TTL_SECONDS),
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": "usd",
        "line_items[0][price_data][unit_amount]": str(amount_cents),
        "line_items[0][price_data][recurring][interval]": interval,
        "line_items[0][price_data][product_data][name]": name[:250],
        "payment_method_types[0]": "card",
        "allow_promotion_codes": "true",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": client_reference_id,
    }
    if trial_days > 0:
        form["subscription_data[trial_period_days]"] = str(trial_days)
        # No card on file when the trial ends: cancel instead of billing nothing.
        form["subscription_data[trial_settings][end_behavior][missing_payment_method]"] = "cancel"
    if customer_id:
        form["customer"] = customer_id
    elif customer_email:
        form["customer_email"] = customer_email
    for k, v in metadata.items():
        form[f"metadata[{k}]"] = str(v)
        form[f"subscription_data[metadata][{k}]"] = str(v)
    body = await _post(settings, "/checkout/sessions", form, "subscription checkout",
                       idem_key=form_idempotency_key("subscription", form))
    if not body.get("url"):
        raise StripeError("The payment provider returned no checkout page.")
    return {"id": body.get("id", ""), "url": body["url"]}


async def create_portal_session(settings: Settings, *, customer_id: str, return_url: str) -> str:
    """Stripe's hosted billing portal: change card, see invoices, cancel."""
    body = await _post(settings, "/billing_portal/sessions",
                       {"customer": customer_id, "return_url": return_url}, "billing portal")
    if not body.get("url"):
        raise StripeError("The payment provider returned no billing page.")
    return body["url"]


async def set_cancel_at_period_end(settings: Settings, subscription_id: str, cancel: bool) -> dict:
    """Cancel (or resume) a subscription at the end of the current period."""
    return await _post(settings, f"/subscriptions/{subscription_id}",
                       {"cancel_at_period_end": "true" if cancel else "false"}, "subscription update")


async def payment_method_kind(settings: Settings, payment_intent_id: str) -> str | None:
    """Best effort: "credit", "debit" or "crypto" from the charge, else None."""
    if not payment_intent_id:
        return None
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=4.0)) as client:
            res = await client.get(
                f"{API_BASE}/payment_intents/{payment_intent_id}",
                params={"expand[]": "latest_charge"}, headers=_headers(settings),
            )
        if res.status_code >= 400:
            return None
        details = ((res.json().get("latest_charge") or {}).get("payment_method_details") or {})
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    if details.get("type") == "crypto":
        return "crypto"
    funding = (details.get("card") or {}).get("funding")
    return funding if funding in ("credit", "debit") else None


def verify_signature(payload: bytes, header: str, secret: str, *,
                     tolerance: int = SIGNATURE_TOLERANCE_SECONDS, now: float | None = None) -> bool:
    """Check a Stripe-Signature header: `t=<unix>,v1=<hex>[,v1=...]`, where
    v1 is HMAC-SHA256 of "<t>.<raw body>" with the endpoint's signing secret.
    Rejects timestamps outside the tolerance in either direction."""
    if not header or not secret:
        return False
    timestamp, signatures = None, []
    for part in header.split(","):
        key, _, value = part.strip().partition("=")
        if key == "t":
            timestamp = value
        elif key == "v1" and value:
            signatures.append(value)
    if not timestamp or not signatures:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    current = time.time() if now is None else now
    if abs(current - ts) > tolerance:
        return False
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in signatures)


# --------------------------------------------------------------------------- #
# Reads used by recovery (missed webhooks, checkout return page)
# --------------------------------------------------------------------------- #
_OBJ_ID = re.compile(r"^[A-Za-z0-9_]{3,255}$")


def _safe_id(value: str, what: str) -> str:
    if not isinstance(value, str) or not _OBJ_ID.match(value):
        raise StripeError(f"Invalid {what} id.", status=400)
    return value


async def retrieve_checkout_session(settings: Settings, session_id: str) -> dict:
    return await _get(settings, f"/checkout/sessions/{_safe_id(session_id, 'checkout session')}", {}, "checkout session")


async def list_events(settings: Settings, *, created_gte: int, types: list[str] | tuple[str, ...],
                      starting_after: str | None = None, limit: int = 100) -> dict:
    """One page of GET /v1/events (newest first). Stripe keeps events for 30 days and accepts up to 20 types."""
    params: list[tuple[str, str]] = [("created[gte]", str(int(created_gte))), ("limit", str(min(max(limit, 1), 100)))]
    params += [("types[]", t) for t in list(types)[:20]]
    if starting_after:
        params.append(("starting_after", _safe_id(starting_after, "event")))
    return await _get(settings, "/events", params, "events")


# --------------------------------------------------------------------------- #
# Prices by lookup key, and plan changes with proration
# --------------------------------------------------------------------------- #
def plan_lookup_key(plan_id: str, interval: str, amount_cents: int) -> str:
    """The amount is part of the key: a new price in app/pricing.py gets a new Stripe Price instead of silently
    re-pointing the old key at a different amount."""
    return f"autogig_{plan_id}_{interval}_{int(amount_cents)}_usd"


async def find_price(settings: Settings, lookup_key: str) -> dict | None:
    body = await _get(settings, "/prices", [("lookup_keys[]", lookup_key), ("active", "true"), ("limit", "1")], "prices")
    data = body.get("data")
    return data[0] if isinstance(data, list) and data and isinstance(data[0], dict) else None


async def ensure_price(settings: Settings, *, lookup_key: str, amount_cents: int, name: str, interval: str) -> str:
    """The id of the active recurring USD Price with this lookup key, creating the Product and Price once.
    Idempotency keys make two concurrent first calls create one of each."""
    found = await find_price(settings, lookup_key)
    if found and found.get("id"):
        if found.get("unit_amount") != amount_cents or found.get("currency") != "usd":
            raise StripeError(f"The Stripe price {lookup_key} doesn't match the plan's amount.", status=409)
        return str(found["id"])
    product = await _post(settings, "/products", {"name": name[:250], "metadata[lookup_key]": lookup_key},
                          "product create", idem_key=f"autogig:product:{lookup_key}")
    price = await _post(settings, "/prices", {
        "product": str(product.get("id") or ""), "currency": "usd", "unit_amount": str(amount_cents),
        "recurring[interval]": interval, "lookup_key": lookup_key, "metadata[lookup_key]": lookup_key,
    }, "price create", idem_key=f"autogig:price:{lookup_key}")
    if not price.get("id"):
        raise StripeError("The payment provider returned no price.")
    return str(price["id"])


async def retrieve_subscription(settings: Settings, subscription_id: str) -> dict:
    return await _get(settings, f"/subscriptions/{_safe_id(subscription_id, 'subscription')}", {}, "subscription")


async def change_subscription_price(settings: Settings, *, subscription_id: str, item_id: str, price_id: str,
                                    metadata: dict, idem_key: str) -> dict:
    """Swap the subscription's one item to another price, prorating the rest of the period."""
    form = {"items[0][id]": _safe_id(item_id, "subscription item"), "items[0][price]": _safe_id(price_id, "price"),
            "proration_behavior": "create_prorations", "cancel_at_period_end": "false"}
    for k, v in metadata.items():
        form[f"metadata[{k}]"] = str(v)
    return await _post(settings, f"/subscriptions/{_safe_id(subscription_id, 'subscription')}", form,
                       "subscription change", idem_key=idem_key)


# --------------------------------------------------------------------------- #
# Connect (Express accounts for freelancer payouts)
# --------------------------------------------------------------------------- #
async def create_express_account(settings: Settings, *, user_id: str, email: str | None, country: str | None,
                                 generation: int = 0) -> dict:
    form = {"type": "express", "capabilities[transfers][requested]": "true", "metadata[user_id]": user_id}
    if email:
        form["email"] = email
    if country and re.fullmatch(r"[A-Z]{2}", country):
        form["country"] = country
    return await _post(settings, "/accounts", form, "connect account create", idem_key=f"autogig:connect:account:{user_id}:{generation}")


async def retrieve_connected_account(settings: Settings, account_id: str) -> dict:
    return await _get(settings, f"/accounts/{_safe_id(account_id, 'account')}", {}, "connected account")


async def create_account_link(settings: Settings, *, account_id: str, refresh_url: str, return_url: str) -> str:
    body = await _post(settings, "/account_links", {
        "account": _safe_id(account_id, "account"), "refresh_url": refresh_url, "return_url": return_url,
        "type": "account_onboarding", "collection_options[fields]": "eventually_due",
    }, "account link")
    if not body.get("url"):
        raise StripeError("The payment provider returned no onboarding page.")
    return body["url"]


async def create_login_link(settings: Settings, account_id: str) -> str:
    body = await _post(settings, f"/accounts/{_safe_id(account_id, 'account')}/login_links", {}, "login link")
    if not body.get("url"):
        raise StripeError("The payment provider returned no dashboard page.")
    return body["url"]


async def create_transfer(settings: Settings, *, amount_cents: int, destination: str, idem_key: str,
                          metadata: dict, transfer_group: str | None = None) -> dict:
    form = {"amount": str(amount_cents), "currency": "usd", "destination": _safe_id(destination, "account")}
    if transfer_group:
        form["transfer_group"] = transfer_group[:100]
    for k, v in metadata.items():
        form[f"metadata[{k}]"] = str(v)[:500]
    return await _post(settings, "/transfers", form, "transfer", idem_key=idem_key)
