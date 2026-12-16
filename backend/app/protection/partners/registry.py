"""Partner registry and the single call path to any partner.

Partners are records (protection_partners), seeded from the simulated defaults on first use. A partner names its
adapter: "simulated" is the only one installed. Any other adapter fails closed: there is none, and even once one exists
it is refused until PROTECTION_LIVE_APPROVED=true AND the partner record's readiness checklist is complete (production
config refuses the flag for this release). Credentials are never stored in the database: a partner record names the
environment variable that would hold them.

`call()` is how every service talks to a partner. It records the call (operation, idempotency key, a hash of the
request summary, latency, outcome) in protection_partner_calls, returns the stored result when the same idempotency key
already succeeded, times out after CALL_TIMEOUT seconds, and maps a timeout, a crash or an unreadable reply to
PartnerUnavailable, so an outage can never look like a confirmation.
"""
import asyncio
import hashlib
import json
import time
from dataclasses import asdict, is_dataclass

from ... import records
from ...config import get_settings
from ..store import partner_calls, partners
from .base import CAPABILITIES, PartnerRefused, PartnerUnavailable
from .simulated import DEFAULT_PARTNERS, SimulatedPartner

CALL_TIMEOUT = 10.0
ADAPTERS = {"simulated": SimulatedPartner}
STATUSES = ("sandbox", "suspended", "live")
# What a partner must provide before it could go live (blueprint: partnership requirements).
READINESS = ("api_docs", "sandbox_access", "fee_schedule", "eligibility_rules", "enrollment_and_cancellation",
             "webhooks", "claims_procedure", "data_sharing_agreement", "sla", "compliance_documents",
             "production_approval", "counsel_signoff")

_overrides: dict[str, object] = {}


def use(slug: str, adapter) -> None:
    """Swap one partner's adapter (tests). None restores the configured one."""
    if adapter is None:
        _overrides.pop(slug, None)
    else:
        _overrides[slug] = adapter


async def ensure_seeded() -> None:
    for spec in DEFAULT_PARTNERS:
        if await partners.find_one({"slug": spec["slug"]}):
            continue
        try:
            await partners.insert({**spec, "adapter": "simulated", "status": "sandbox", "simulated": True,
                                   "readiness": {k: False for k in READINESS} | {"sandbox_access": True},
                                   "credentials_env": "", "notes": ""})
        except records.Conflict:
            pass


async def get(slug: str) -> dict:
    await ensure_seeded()
    partner = await partners.find_one({"slug": slug})
    if partner is None:
        raise PartnerRefused("Unknown partner.")
    return partner


async def listing(capability: str | None = None) -> list[dict]:
    await ensure_seeded()
    rows = await partners.find({}, limit=200, sort="slug", descending=False)
    return [p for p in rows if capability is None or capability in (p.get("capabilities") or [])]


def live_allowed(partner: dict) -> tuple[bool, list[str]]:
    missing = [k for k in READINESS if not (partner.get("readiness") or {}).get(k)]
    reasons = []
    if partner.get("adapter") not in ADAPTERS:
        reasons.append(f"No adapter named {partner.get('adapter')!r} is installed.")
    if not get_settings().protection_live_approved:
        reasons.append("PROTECTION_LIVE_APPROVED is false.")
    if missing:
        reasons.append("Readiness checklist incomplete: " + ", ".join(missing) + ".")
    return (not reasons, reasons)


def adapter(partner: dict):
    slug = partner["slug"]
    if slug in _overrides:
        return _overrides[slug]
    if partner.get("status") == "suspended":
        raise PartnerUnavailable("This partner is suspended.")
    name = partner.get("adapter") or "simulated"
    if name == "simulated":
        return SimulatedPartner(partner)
    ok, reasons = live_allowed(partner)
    if not ok:
        raise PartnerUnavailable("This partner can't be used yet: " + " ".join(reasons))
    return ADAPTERS[name](partner)  # pragma: no cover - no live adapter exists in this release


async def for_capability(slug: str, capability: str):
    if capability not in CAPABILITIES:
        raise ValueError(capability)
    partner = await get(slug)
    if capability not in (partner.get("capabilities") or []):
        raise PartnerRefused(f"{partner['name']} doesn't provide {capability}.")
    return partner, adapter(partner)


def _jsonable(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, tuple):
        return list(value)
    return value


async def call(partner: dict, operation: str, fn, *, idem: str | None = None, user_id: str | None = None,
               summary: dict | None = None):
    """Run `fn()` (a coroutine factory calling the adapter) and record it. Returns the adapter's result (a dict for
    dataclass results). PartnerRefused passes through; everything else that isn't a clean answer is PartnerUnavailable."""
    slug = partner["slug"]
    key = f"{operation}:{idem}" if idem else None
    if key:
        done = await partner_calls.find_one({"partner": slug, "idem": key, "status": "ok"})
        if done is not None:
            return done.get("result")
    digest = hashlib.sha256(json.dumps(summary or {}, sort_keys=True, default=str).encode()).hexdigest()
    started = time.monotonic()
    status, error, result = "ok", "", None
    try:
        raw = await asyncio.wait_for(fn(), timeout=CALL_TIMEOUT)
        result = _jsonable(raw)
        json.dumps(result, default=str)
    except PartnerRefused as exc:
        status, error = "refused", str(exc)[:300]
    except (PartnerUnavailable, asyncio.TimeoutError) as exc:
        status, error = "unavailable", (str(exc) or "timed out")[:300]
    except Exception as exc:  # noqa: BLE001 - any adapter crash is "unknown", never success
        status, error = "unavailable", f"{type(exc).__name__}"[:120]
    row = {"partner": slug, "operation": operation[:60], "idem": key if status == "ok" else None,
           "attempt_key": key, "user_id": user_id, "payload_hash": digest, "status": status, "error": error,
           "latency_ms": int((time.monotonic() - started) * 1000),
           "simulated": (partner.get("adapter") or "simulated") == "simulated",
           "result": result if status == "ok" else None}
    try:
        await partner_calls.insert(row)
    except records.Conflict:
        prior = await partner_calls.find_one({"partner": slug, "idem": key, "status": "ok"})
        if prior is not None:
            return prior.get("result")
    if status == "refused":
        raise PartnerRefused(error)
    if status != "ok":
        raise PartnerUnavailable(error or "The partner is unavailable.")
    return result


async def recent_calls(limit: int = 100, partner: str | None = None) -> list[dict]:
    return await partner_calls.find({"partner": partner} if partner else {}, limit=limit)
