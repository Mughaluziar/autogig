"""Partner events for the Protection & Benefits Center.

Authentication, the five-minute timestamp window and de-duplication by event id happen in providers/webhooks.py before
anything here runs (POST /api/providers/webhooks/{partner}). This module only applies an already-verified event, and:
  * a partner can only touch its own records: every lookup is scoped to the partner the signature belongs to;
  * events are applied in the order they happened, not the order they arrived: each record keeps the `occurred_at` of
    the last event applied and ignores older ones;
  * unknown references are answered `matched: false` (200), so the partner stops retrying, and nothing changes.

Event types
  insurance.policy.issued     {application_ref, provider_ref, effective_date, expires_on?, renewal_date?, documents?}
  insurance.policy.rejected   {application_ref, reason?}
  insurance.policy.renewed    {provider_ref, expires_on, renewal_date?}
  insurance.policy.cancelled  {provider_ref, effective_date?}
  insurance.policy.lapsed     {provider_ref, reason?}
  insurance.premium.paid      {provider_ref, period, amount_cents}          direct-bill partners only
  insurance.commission.paid   {reference, amount_cents}
  insurance.claim.updated     {claim_ref, status, decision?, insurer_paid_cents?, note?}
  legal.request.updated       {reference, status}
  identity.alert              {reference, severity, summary}
  payout.settled | payout.failed  {reference}                               assistance grant payouts
  bank.transfer.settled | bank.transfer.returned  {reference, reason?}      savings transfers at a bank that settles
                                                                            later (savings.py)
Every event may carry `occurred_at` (ISO 8601); without one, arrival order is used.
"""
import hmac
import hashlib

from ..config import get_settings
from . import insurance
from .store import claims, enrollments, legal_requests, monitoring

PREFIXES = ("insurance.", "legal.", "identity.", "payout.", "bank.")


def sandbox_secret(provider: str) -> str | None:
    """Outside production, sandbox partners get a webhook secret derived from SECRET_KEY, so the simulated partner
    console can send properly signed events through the real receiver. Production never derives one."""
    from .partners.simulated import DEFAULT_PARTNERS
    settings = get_settings()
    if settings.environment == "production" or provider not in {p["slug"] for p in DEFAULT_PARTNERS}:
        return None
    return hmac.new(settings.secret_key.encode(), f"sandbox-webhook|{provider}".encode(), hashlib.sha256).hexdigest()


def _str(data: dict, key: str, n: int = 120) -> str:
    return str(data.get(key) or "")[:n]


async def apply(provider: str, event_type: str, data: dict) -> dict:
    occurred = _str(data, "occurred_at", 40) or None
    if event_type.startswith("insurance.policy."):
        state = event_type.rsplit(".", 1)[1]
        if state in ("issued", "rejected"):
            enr = await enrollments.find_one({"partner": provider, "application_ref": _str(data, "application_ref")})
        else:
            enr = await enrollments.find_one({"partner": provider, "provider_ref": _str(data, "provider_ref")})
        if enr is None:
            return {"matched": False}
        if state == "renewed":
            state = "issued"
            data = {**data, "provider_ref": enr.get("provider_ref"), "effective_date": enr.get("effective_date")}
        if state not in ("issued", "rejected", "cancelled", "lapsed"):
            return {"matched": True, "ignored": True}
        docs = [d for d in (data.get("documents") or []) if isinstance(d, dict)][:10]
        out = await insurance.apply_policy_update(
            enr, state=state, source="provider_webhook", provider_ref=_str(data, "provider_ref", 80),
            effective_date=_str(data, "effective_date", 10), expires_on=_str(data, "expires_on", 10),
            renewal_date=_str(data, "renewal_date", 10), reason=_str(data, "reason", 300), docs=docs, occurred_at=occurred)
        return {"matched": True, "status": out["status"]}
    if event_type == "insurance.premium.paid":
        enr = await enrollments.find_one({"partner": provider, "provider_ref": _str(data, "provider_ref")})
        if enr is None or enr.get("premium_collection") != "direct":
            return {"matched": False}
        try:
            amount = int(data.get("amount_cents") or 0)
        except (TypeError, ValueError):
            amount = 0
        period = _str(data, "period", 7)
        if amount <= 0 or not insurance._period_ok(period):
            return {"matched": True, "ignored": True}
        row = await insurance.record_direct_premium(enr, period, amount)
        return {"matched": True, "premium": row["id"]}
    if event_type == "insurance.commission.paid":
        try:
            amount = int(data.get("amount_cents") or 0)
        except (TypeError, ValueError):
            amount = 0
        row = await insurance.receive_commission(provider, _str(data, "reference"), amount)
        return {"matched": row is not None, "status": (row or {}).get("status")}
    if event_type == "insurance.claim.updated":
        claim = await claims.find_one({"partner": provider, "partner_claim_ref": _str(data, "claim_ref")})
        if claim is None:
            return {"matched": False}
        try:
            paid = int(data.get("insurer_paid_cents") or 0)
        except (TypeError, ValueError):
            paid = 0
        out = await insurance.apply_claim_update(claim, status=_str(data, "status", 20), decision=_str(data, "decision", 30),
                                                 insurer_paid_cents=paid, note=_str(data, "note", 300),
                                                 occurred_at=occurred)
        return {"matched": True, "status": out["status"]}
    if event_type == "legal.request.updated":
        row = await legal_requests.find_one({"partner": provider, "reference": _str(data, "reference")})
        if row is None:
            return {"matched": False}
        status = _str(data, "status", 20)
        if status in ("scheduled", "completed", "cancelled"):
            await legal_requests.update(row["id"], {"status": status}, expect_version=row["version"])
        return {"matched": True, "status": status}
    if event_type == "identity.alert":
        row = await monitoring.find_one({"partner": provider, "reference": _str(data, "reference"), "live": True})
        if row is None:
            return {"matched": False}
        from . import cyber
        alert = await cyber.partner_alert(row, severity=_str(data, "severity", 10), summary=_str(data, "summary", 200),
                                          event_key=_str(data, "id", 120) or occurred or "")
        return {"matched": True, "alert": alert is not None}
    if event_type in ("payout.settled", "payout.failed"):
        from . import assistance
        out = await assistance.payout_event(provider, _str(data, "reference"), settled=event_type == "payout.settled")
        return {"matched": out is not None}
    if event_type in ("bank.transfer.settled", "bank.transfer.returned"):
        from . import savings
        return await savings.bank_event(provider, _str(data, "reference"), settled=event_type == "bank.transfer.settled",
                                        reason=_str(data, "reason", 300))
    return {"ignored": True}
