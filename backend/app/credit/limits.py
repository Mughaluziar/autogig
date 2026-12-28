"""Per-member Project Credit limits, computed from data and explained factor by factor.

    limit = (level base) + (credit band adjustment) + (repayment history) , capped at MAX_REQUEST, rounded down to $50
            0 when a previous agreement defaulted or identity isn't verified

  verification level   service level 0-3 (verification/service.py LEVELS): $0, $2,000, $3,500, $5,000
  credit band          from a current soft-pull credit check, as a share of the level base: excellent +20%, good 0,
                       fair -20%, poor -50%; no check on file: no adjustment
  repayment history    +$250 for each agreement repaid in full (at most +$1,000); any default sets the limit to $0
  in use               principal still owed on open agreements is shown next to the limit (`inUseCents`)

The snapshot is stored in `credit_limits` (one record per member) whenever it is computed, and recomputed on every
status read, after a repayment that finishes an agreement and when an agreement defaults, so the limit an applicant
sees, the one an owner sees when deciding, and the stored history agree. Every change is written to the credit audit.
SIMULATED: no bureau is contacted; the band comes from the simulated provider.
"""
from ..capital import store
from ..verification import service as verification

LEVEL_BASE_CENTS = {0: 0, 1: 2_000_00, 2: 3_500_00, 3: 5_000_00}
BAND_ADJUST_BPS = {"excellent": 2_000, "good": 0, "fair": -2_000, "poor": -5_000}
REPAID_STEP_CENTS, REPAID_MAX_CENTS = 250_00, 1_000_00
ROUND_CENTS = 50_00
BPS = 10_000


def _round_down(cents: int) -> int:
    return max(0, cents // ROUND_CENTS * ROUND_CENTS)


async def compute(user_id: str) -> dict:
    """The limit and the factors that produced it (pure read; `refresh` stores it)."""
    from . import service
    state = await verification.state(user_id, with_bank_checks=False)
    level = state["level"]
    credit_check = state["checks"].get("credit")
    band = ((credit_check or {}).get("result") or {}).get("band") if verification.is_current_pass(credit_check) else None
    agreements = await store.find("credit_agreements", {"user_id": user_id}, limit=500)
    repaid = sum(a["status"] == "repaid" for a in agreements)
    defaulted = sum(a["status"] == "defaulted" for a in agreements)
    in_use = sum(service.principal_open(a["schedule"]) for a in agreements if a["status"] in service.OPEN_AGREEMENT)

    base = LEVEL_BASE_CENTS[level]
    factors = [{"factor": "verification_level", "label": f"Verification level {level}",
                "effectCents": base, "value": level,
                "detail": ("Identity isn't verified, so no credit is available." if level == 0 else
                           "Verify more (payout bank account, income and background) to raise the base."
                           if level < 3 else "Highest verification level.")}]
    band_effect = base * BAND_ADJUST_BPS.get(band, 0) // BPS if band else 0
    factors.append({"factor": "credit_band", "label": f"Credit band: {band}" if band else "No credit check on file",
                    "effectCents": band_effect, "value": band,
                    "detail": ("From your soft-pull credit check (only the band is kept)." if band else
                               "A soft-pull credit check (no score impact) can raise or lower the limit.")})
    history_effect = min(REPAID_MAX_CENTS, repaid * REPAID_STEP_CENTS) if base else 0
    factors.append({"factor": "repayment_history", "label": f"{repaid} agreement{'s' if repaid != 1 else ''} repaid in full",
                    "effectCents": history_effect, "value": repaid,
                    "detail": f"+${REPAID_STEP_CENTS // 100} for each agreement repaid in full, up to "
                              f"+${REPAID_MAX_CENTS // 100:,}."})
    limit = _round_down(min(service.MAX_REQUEST, base + band_effect + history_effect))
    blocked = None
    if defaulted:
        factors.append({"factor": "prior_default", "label": f"{defaulted} agreement{'s' if defaulted != 1 else ''} in default",
                        "effectCents": -limit, "value": defaulted,
                        "detail": "A previous agreement went into default, so no new credit is available."})
        limit, blocked = 0, "prior_default"
    elif level == 0:
        blocked = "verification_incomplete"
    return {"limitCents": limit, "inUseCents": in_use, "availableCents": max(0, limit - in_use),
            "maxCents": service.MAX_REQUEST, "minRequestCents": service.MIN_REQUEST, "level": level, "band": band,
            "agreementsRepaid": repaid, "agreementsDefaulted": defaulted, "blockedBy": blocked, "factors": factors,
            "formula": "level base + credit band adjustment + repayment history, capped at the product maximum and "
                       "rounded down to $50; $0 after a default",
            "settlement": "simulated"}


async def refresh(user_id: str, *, trigger: str) -> dict:
    """Compute, store the snapshot (one record per member) and audit a change. Returns the computed limit plus
    `computedAt` and `previousLimitCents`."""
    from . import service
    out = await compute(user_id)
    rows = await store.find("credit_limits", {"user_id": user_id}, limit=1)
    fields = {"limit_cents": out["limitCents"], "factors": out["factors"], "level": out["level"], "band": out["band"],
              "trigger": trigger, "computed_at": store.now()}
    previous = rows[0]["limit_cents"] if rows else None
    if not rows:
        try:
            await store.insert("credit_limits", user_id, fields)
        except store.Conflict:
            rows = await store.find("credit_limits", {"user_id": user_id}, limit=1)
    if rows:
        for _ in range(4):
            current = (await store.find("credit_limits", {"user_id": user_id}, limit=1))[0]
            if await store.update("credit_limits", current["id"], fields, expect_version=current["version"]):
                break
    if previous != out["limitCents"]:
        await service.audit({"id": "system", "role": "system"}, "limit_changed", "credit_limit", user_id,
                            {"from_cents": previous, "to_cents": out["limitCents"], "trigger": trigger,
                             "factors": [{"factor": f["factor"], "effectCents": f["effectCents"]} for f in out["factors"]]})
    return {**out, "computedAt": fields["computed_at"], "previousLimitCents": previous, "trigger": trigger}
