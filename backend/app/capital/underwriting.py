"""Risk assessment for early payments and project protection.

Gathers the facts about a person and an order (verification level, open risk flags, early-payment and claim history,
how often they've worked with this client), scores them with compliance/risk.py and reads the terms that apply from
the active configuration (compliance/finance_config.py). The scores are explainable: every point is a factor the
applicant and the reviewer both see.

Context is gathered once per person (`advance_context`, `protection_context`) so a list of orders can be assessed
without repeating the per-person queries.
"""
from datetime import timedelta

from ..compliance import finance_config, risk
from ..orders import store as order_store
from ..verification import service as verification
from . import store
from .policy import bps_of


async def _repeat_client_orders(user_id: str, order: dict) -> int:
    client = order.get("client_id") or order.get("client_name")
    if not client:
        return 0
    rows = await order_store.list_orders(user_id, {"platform": order.get("platform"), "status": "completed"}, limit=500)
    return sum(1 for o in rows if o["id"] != order["id"] and (o.get("client_id") or o.get("client_name")) == client)


def _order_cents(order: dict) -> int:
    from .service import to_cents
    return to_cents(order.get("amount")) or 0


async def advance_context(user_id: str) -> dict:
    settled = await store.find("capital_advances", {"user_id": user_id, "status": {"$in": ["repaid", "covered"]}},
                               limit=1000)
    repaid = [a for a in settled if a["status"] == "repaid"]
    late = sum(1 for a in repaid if a.get("due_at") and a.get("closed_at")
               and store.aware(a["closed_at"]) > store.aware(a["due_at"]))
    recovered = sum(1 for a in repaid if a.get("defaulted_at"))
    return {"level": await verification.level_for(user_id), "flags": await risk.open_flags(user_id),
            "repaid": len(repaid), "late": late, "recovered_defaults": recovered,
            "config": await finance_config.current()}


async def assess_advance(user_id: str, order: dict, ctx: dict | None = None) -> dict:
    ctx = ctx or await advance_context(user_id)
    scored = risk.score_advance(
        order_cents=_order_cents(order), order_status=order.get("status") or "", verification_level=ctx["level"],
        repaid=ctx["repaid"], late=ctx["late"], recovered_defaults=ctx["recovered_defaults"],
        repeat_client_orders=await _repeat_client_orders(user_id, order), flags_open=ctx["flags"])
    terms = ctx["config"]["config"]["advance"]["grades"].get(scored["grade"])
    return {**scored, "level": ctx["level"], "terms": terms, "config_version": ctx["config"]["number"],
            "config": ctx["config"]["config"], "gate": risk.gate(ctx["flags"])}


def approval_route(assessment: dict, principal_cents: int, config: dict) -> dict:
    """auto (disburse on acceptance) or manual with 1 or 2 approvers, and why."""
    limits = config["approvals"]
    reasons = []
    if assessment["gate"]["manual_review"]:
        reasons.append("Open risk flags need a reviewer.")
    if assessment["grade"] not in ("A", "B"):
        reasons.append(f"Risk grade {assessment['grade']} is reviewed by a person.")
    if principal_cents > limits["advance_auto_max_cents"]:
        reasons.append(f"Early payments over ${limits['advance_auto_max_cents'] / 100:,.0f} are reviewed by a person.")
    critical = any(f["severity"] == "critical" for f in assessment.get("flags") or [])
    required = 2 if (principal_cents > limits["advance_dual_over_cents"] or assessment["grade"] == "D" or critical) else 1
    return {"route": "manual" if reasons else "auto", "required": required, "reasons": reasons}


async def protection_context(user_id: str) -> dict:
    since = store.now() - timedelta(days=365)
    claims = [c for c in await store.find("capital_claims", {"user_id": user_id}, limit=500)
              if c["status"] not in ("ineligible",) and store.aware(c["created_at"]) >= since]
    return {"level": await verification.level_for(user_id), "flags": await risk.open_flags(user_id),
            "recent_claims": len(claims), "config": await finance_config.current()}


def _tier_offer(name: str, tier: dict, order_cents: int, score: int, available: bool, reason: str) -> dict:
    premium_bps = risk.price_in_band(tier["min_bps"], tier["max_bps"], score)
    max_cover = min(bps_of(order_cents, tier["max_cover_bps"]), tier["max_cover_cents"])
    return {"tier": name, "label": tier["label"], "available": available and max_cover >= 1_00,
            "reason": reason if not available else ("" if max_cover >= 1_00 else "The order is too small to cover."),
            "premium_bps": premium_bps, "band": [tier["min_bps"], tier["max_bps"]],
            "max_cover_cents": max_cover, "premium_cents": max(1, bps_of(max_cover, premium_bps)) if max_cover else 0,
            "max_cover_bps": tier["max_cover_bps"], "perils": list(tier["perils"]), "term_days": tier["term_days"],
            "waiting_days": tier["waiting_days"]}


async def assess_protection(user_id: str, order: dict, ctx: dict | None = None) -> dict:
    ctx = ctx or await protection_context(user_id)
    order_cents = _order_cents(order)
    scored = risk.score_protection(
        order_cents=order_cents, order_status=order.get("status") or "", verification_level=ctx["level"],
        recent_claims=ctx["recent_claims"], repeat_client_orders=await _repeat_client_orders(user_id, order),
        flags_open=ctx["flags"])
    config = ctx["config"]["config"]
    high_risk = scored["score"] >= config["protection"]["high_risk_score"]
    tiers = []
    for name in finance_config.TIERS:
        if name == "high_risk":
            available, reason = high_risk, "Offered only for orders assessed as high-risk."
        else:
            available, reason = not high_risk, "This order is assessed as high-risk; only the High-risk tier is offered."
        tiers.append(_tier_offer(name, finance_config.tier(config, name), order_cents, scored["score"], available, reason))
    return {**scored, "high_risk": high_risk, "tiers": tiers, "level": ctx["level"],
            "config_version": ctx["config"]["number"], "gate": risk.gate(ctx["flags"])}
