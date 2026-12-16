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
"""
import hashlib
import hmac
import json
import time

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


async def receive(provider: str, signature: str | None, body: bytes) -> dict:
    provider = provider.strip().lower()[:40]
    if len(body) > MAX_BODY:
        raise WebhookError("Event too large.", 413)
    try:
        verify(provider, signature, body)
    except WebhookError as exc:
        if exc.status == 401:
            await _bad_signature(provider, str(exc))
        raise
    try:
        payload = json.loads(body)
        event_id, event_type = str(payload["id"])[:120], str(payload["type"])[:80]
        data = payload.get("data") or {}
        if not isinstance(data, dict):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise WebhookError("Malformed event.", 400)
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
