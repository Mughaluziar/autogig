"""Provider webhooks: signature check, replay protection, de-duplication, routing.

Signature: header `X-Provider-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<raw body>">` with the
provider's secret from PROVIDER_WEBHOOK_SECRETS. Calls more than five minutes old (or ahead) are refused, so a
captured call can't be replayed later; the comparison is constant-time. Partners with their own scheme get a
`verify_<provider>` function here; the rest of the flow is shared.

Body: {"id": "<partner event id>", "type": "<event type>", "data": {...}}. Each (provider, id) is stored once; a
repeat answers `duplicate` with 200 so the partner stops retrying, and is never processed twice.

Event types routed today
  operation.settled | operation.failed | operation.returned   -> outbox.apply_event(data.reference)
  verification.completed                                      -> verification.complete_from_provider(data.reference)
  card.authorization.request                                  -> capital/cards.authorize; the decision is the response
  card.transaction.cleared | card.transaction.reversed        -> capital/cards.clear / cards.reverse

Per-provider table (PROVIDERS). A partner whose signature scheme or payload differs registers a WebhookSpec: the header
that carries its signature, `verify_<provider>` and a mapper from its payload to (event id, internal event type, data).
Anything not in the table uses the generic HMAC scheme and body above.
  stripe_identity   Stripe-Signature (t=..,v1=.. HMAC-SHA256 of "<t>.<body>", several v1 allowed); identity
                    .verification_session.verified | requires_input | canceled -> verification.completed
                    (passed | review | failed). Other Stripe events are acknowledged and ignored.
"""
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Callable

from .. import records
from ..compliance import risk
from ..records import Unique
from . import outbox, registry

TOLERANCE_SECONDS = 300
MAX_BODY = 64 * 1024

events = records.collection(
    "provider_events",
    uniques=[Unique(("provider", "event_id"), "one_event_per_id", "This event was already received.")],
    indexes=[[("created_at", -1)], [("status", 1), ("created_at", -1)]],
)


class WebhookError(Exception):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


def sign(secret: str, body: bytes, timestamp: int | None = None) -> str:
    t = int(time.time()) if timestamp is None else timestamp
    digest = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={t},v1={digest}"


def verify(provider: str, header: str | None, body: bytes, *, now: float | None = None) -> None:
    secret = registry.webhook_secret(provider)
    if not secret:
        raise WebhookError("Webhooks from this provider aren't enabled.", 503)
    parts = dict(p.strip().partition("=")[::2] for p in (header or "").split(",") if "=" in p)
    try:
        t = int(parts.get("t", ""))
    except ValueError:
        raise WebhookError("Missing or malformed signature.", 401)
    if abs((time.time() if now is None else now) - t) > TOLERANCE_SECONDS:
        raise WebhookError("Signature timestamp outside the allowed window.", 401)
    expected = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, parts.get("v1", "")):
        raise WebhookError("Signature doesn't match.", 401)


def _parts(header: str | None) -> tuple[int, list[str]]:
    t, v1 = None, []
    for item in (header or "").split(","):
        key, _, value = item.strip().partition("=")
        if key == "t":
            try:
                t = int(value)
            except ValueError:
                pass
        elif key == "v1" and value:
            v1.append(value)
    if t is None or not v1:
        raise WebhookError("Missing or malformed signature.", 401)
    return t, v1


def verify_stripe(provider: str, header: str | None, body: bytes, *, now: float | None = None) -> None:
    """Stripe's scheme: `Stripe-Signature: t=<unix>,v1=<hex>[,v1=<hex>...]`, HMAC-SHA256 of "<t>.<body>" with the
    endpoint's signing secret (whsec_...), five-minute tolerance. Any v1 may match (Stripe sends one per active secret
    while rolling)."""
    secret = registry.webhook_secret(provider)
    if not secret:
        raise WebhookError("Webhooks from this provider aren't enabled.", 503)
    t, candidates = _parts(header)
    if abs((time.time() if now is None else now) - t) > TOLERANCE_SECONDS:
        raise WebhookError("Signature timestamp outside the allowed window.", 401)
    expected = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, c) for c in candidates):
        raise WebhookError("Signature doesn't match.", 401)


def parse_generic(body: bytes) -> tuple[str, str, dict]:
    try:
        payload = json.loads(body)
        event_id, event_type = str(payload["id"])[:120], str(payload["type"])[:80]
        data = payload.get("data") or {}
        if not isinstance(data, dict):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise WebhookError("Malformed event.", 400)
    return event_id, event_type, data


STRIPE_IDENTITY_STATUS = {"identity.verification_session.verified": "passed",
                          "identity.verification_session.requires_input": "review",
                          "identity.verification_session.canceled": "failed"}


def parse_stripe_identity(body: bytes) -> tuple[str, str, dict]:
    """Stripe event -> verification.completed. Keeps only non-sensitive results: never the verified outputs (name,
    date of birth, document number) even if the session was expanded."""
    event_id, event_type, data = parse_generic(body)
    status = STRIPE_IDENTITY_STATUS.get(event_type)
    session = data.get("object") if isinstance(data.get("object"), dict) else {}
    if status is None or not str(session.get("id") or "").startswith("vs_"):
        return event_id, f"stripe.{event_type}"[:80], {}
    error = session.get("last_error") if isinstance(session.get("last_error"), dict) else {}
    reasons = [str(error.get("reason") or error.get("code") or "")[:200]] if error else []
    if status == "failed" and not reasons:
        reasons = ["The verification session was canceled."]
    result = {"session_status": str(session.get("status") or "")[:40], "type": str(session.get("type") or "")[:20]}
    if error.get("code"):
        result["error_code"] = str(error["code"])[:60]
    return event_id, "verification.completed", {"reference": session["id"], "status": status,
                                                "reasons": [r for r in reasons if r], "result": result}


@dataclass(frozen=True)
class WebhookSpec:
    header: str                                              # request header carrying the signature
    verify: Callable[..., None]                              # (provider, header value, body) -> raises WebhookError
    parse: Callable[[bytes], tuple[str, str, dict]]          # body -> (event id, internal event type, data)


GENERIC = WebhookSpec("x-provider-signature", verify, parse_generic)
PROVIDERS: dict[str, WebhookSpec] = {
    "stripe_identity": WebhookSpec("stripe-signature", verify_stripe, parse_stripe_identity),
}


def spec_for(provider: str) -> WebhookSpec:
    return PROVIDERS.get(provider.strip().lower(), GENERIC)


async def _bad_signature(provider: str, reason: str) -> None:
    day = records.now().strftime("%Y-%m-%d")
    try:
        await risk.raise_flag("provider.bad_signature", user_id=None, subject_type="provider", subject_id=provider,
                              detail={"reason": reason}, dedupe=f"provider.bad_signature:{provider}:{day}")
    except Exception:  # pragma: no cover - flagging must never turn a 401 into a 500
        pass


async def _route(provider: str, event_type: str, data: dict) -> dict:
    if event_type in ("operation.settled", "operation.failed", "operation.returned"):
        op = await outbox.apply_event(event_type, str(data.get("reference") or ""), data, provider=provider)
        return {"matched": op is not None, "status": (op or {}).get("status")}
    if event_type == "verification.completed":
        from ..verification import service as verification
        from ..verification.providers import ProviderOutcome
        try:
            outcome = ProviderOutcome(str(data.get("status")), str(data.get("reference") or ""),
                                      [str(r)[:200] for r in data.get("reasons") or []][:10],
                                      data.get("result") if isinstance(data.get("result"), dict) else {})
        except ValueError:
            raise WebhookError("Unknown verification status.", 422)
        check = await verification.complete_from_provider(outcome.reference, outcome)
        return {"matched": check is not None, "status": (check or {}).get("status")}
    if event_type == "card.authorization.request":
        return await _authorize_card(data)
    if event_type in ("card.transaction.cleared", "card.transaction.reversed"):
        return await _card_transaction(event_type, data)
    from ..protection import events as protection_events
    if event_type.startswith(protection_events.PREFIXES):
        # Protection & Benefits Center partners (insurance, legal, identity, payouts). Scoped to this provider's records.
        return await protection_events.apply(provider, event_type, data)
    return {"ignored": True}


async def _authorize_card(data: dict) -> dict:
    """The issuer asks whether to approve a card purchase. Decided by the card's own controls and the ledger balance,
    exactly as a simulated purchase is; the authorization id is the idempotency key, so a retried request gets the
    same answer and can't spend twice."""
    from ..capital import cards, store
    from ..capital.service import CapitalError
    rows = await store.find("debit_cards", {"provider_ref": str(data.get("card_reference") or "")}, limit=1)
    if not rows:
        return {"approved": False, "decline_reason": "unknown_card"}
    card = rows[0]
    try:
        txn = await cards.authorize(card["user_id"], card["id"], merchant=str(data.get("merchant") or "Merchant")[:60],
                                    category=str(data.get("category") or "other"),
                                    channel=str(data.get("channel") or "online"),
                                    amount_cents=int(data.get("amount_cents") or 0),
                                    idem=f"issuer:{str(data.get('authorization_id') or '')[:64]}")
    except (CapitalError, ValueError, TypeError) as exc:
        return {"approved": False, "decline_reason": "invalid_request", "detail": str(exc)[:200]}
    return {"approved": txn["status"] == "approved", "decline_reason": txn.get("decline_reason"),
            "transaction_id": txn["id"]}


async def _card_transaction(event_type: str, data: dict) -> dict:
    """The issuer cleared (captured, possibly for a different amount) or reversed an authorization it asked us about."""
    from ..capital import cards, store
    from ..capital.service import CapitalError
    rows = await store.find("debit_cards", {"provider_ref": str(data.get("card_reference") or "")}, limit=1)
    if not rows:
        return {"matched": False}
    auth_id = str(data.get("authorization_id") or "")[:64]
    try:
        if event_type == "card.transaction.cleared":
            amount = data.get("amount_cents")
            txn = await cards.clear(rows[0]["user_id"], f"issuer:{auth_id}",
                                    int(amount) if amount is not None else None)
        else:
            txn = await cards.reverse(rows[0]["user_id"], f"issuer:{auth_id}")
    except (CapitalError, ValueError, TypeError) as exc:
        return {"matched": False, "detail": str(exc)[:200]}
    return {"matched": txn is not None, "status": (txn or {}).get("status")}


async def receive(provider: str, signature: str | None, body: bytes, *, headers=None) -> dict:
    """`headers` (the request's) lets a provider's own signature header be used; `signature` is the generic one."""
    provider = provider.strip().lower()[:40]
    spec = spec_for(provider)
    if headers is not None:
        signature = headers.get(spec.header)
    if len(body) > MAX_BODY:
        raise WebhookError("Event too large.", 413)
    try:
        spec.verify(provider, signature, body)
    except WebhookError as exc:
        if exc.status == 401:
            await _bad_signature(provider, str(exc))
        raise
    event_id, event_type, data = spec.parse(body)
    try:
        event = await events.insert({"provider": provider, "event_id": event_id, "type": event_type,
                                     "status": "received"})
    except records.Conflict:
        prior = await events.find_one({"provider": provider, "event_id": event_id})
        return {"status": "duplicate", "result": (prior or {}).get("result") or {}}
    try:
        result = await _route(provider, event_type, data)
    except WebhookError:
        await events.update(event["id"], {"status": "rejected"}, expect_version=event["version"])
        raise
    except Exception as exc:
        # Let the partner retry: drop our record of the event so the retry is processed.
        await events.update(event["id"], {"status": "error", "error": f"{type(exc).__name__}"[:120],
                                          "event_id": f"{event_id}#error#{event['id']}"},
                            expect_version=event["version"])
        raise WebhookError("The event couldn't be processed; retry later.", 500)
    await events.update(event["id"], {"status": "processed", "result": result}, expect_version=event["version"])
    return {"status": "processed", "result": result}


async def recent(limit: int = 50) -> list[dict]:
    return await events.find({}, limit=limit)
