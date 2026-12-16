"""Risk flags and risk scoring.

Flags
  A flag is a rule that fired about someone or something: a failed identity check, a bank account whose holder name
  doesn't match the verified identity, a claim right after cover started. One live flag per dedupe key (rule +
  subject by default); the same rule firing again bumps `occurrences` instead of piling up duplicates. Staff
  acknowledge, escalate, resolve or dismiss flags; resolving or dismissing needs a note and is audited.

  Open flags feed decisions:
    critical  blocks new early payments and cover for that person until resolved;
    high      sends early payments and claim payouts to manual approval, and the approver must write a note;
    medium    adds to the risk score.

Scoring (pure functions; every point is explained in `factors`, so a reviewer and the applicant see the same reasons)
  score_advance     0-100, higher is riskier; grade A-E (E is not eligible). Grades pick the advance rate and fee
                    from the configured grade table (finance_config.py).
  score_protection  0-100; at or above the configured threshold an order is high-risk and only the High-risk tier
                    is offered. The score also places the premium inside the tier's fee band.
"""
from .. import records
from ..records import Unique
from . import audit
from .permissions import SYSTEM

SEVERITIES = ("low", "medium", "high", "critical")
STATUSES = ("open", "acknowledged", "escalated", "resolved", "dismissed")
LIVE_STATUSES = ("open", "acknowledged", "escalated")

RULES: dict[str, dict] = {
    "kyc.failed": {"severity": "high", "title": "Identity verification failed"},
    "kyc.duplicate_identity": {"severity": "critical", "title": "Identity document already used by another account"},
    "kyc.underage": {"severity": "critical", "title": "Applicant is under 18"},
    "background.adverse": {"severity": "high", "title": "Background check needs review"},
    "background.sanctions_hit": {"severity": "critical", "title": "Possible sanctions or watch-list match"},
    "credit.low_band": {"severity": "medium", "title": "Low credit band"},
    "income.overstated": {"severity": "medium", "title": "Declared income well above verified income"},
    "bank.name_mismatch": {"severity": "high", "title": "Bank account holder doesn't match verified identity"},
    "bank.shared_account": {"severity": "high", "title": "Bank account linked to another user"},
    "advance.velocity": {"severity": "medium", "title": "Many early-payment requests in a short time"},
    "advance.overdue": {"severity": "medium", "title": "Early payment overdue"},
    "advance.default": {"severity": "high", "title": "Early payment in default"},
    "protection.early_claim": {"severity": "medium", "title": "Claim soon after cover started"},
    "protection.repeat_claims": {"severity": "high", "title": "Several claims in 90 days"},
    "provider.operation_failed": {"severity": "high", "title": "Provider operation failed after retries"},
    "provider.operation_returned": {"severity": "high", "title": "Payment returned by the bank"},
    "provider.bad_signature": {"severity": "medium", "title": "Webhook with an invalid signature"},
    "ledger.integrity": {"severity": "critical", "title": "Ledger integrity check failed"},
    "safety_net.velocity": {"severity": "medium", "title": "Repeated Safety Net applications"},
    "safety_net.default": {"severity": "high", "title": "Safety Net advance in default"},
    "assistance.repeat": {"severity": "medium", "title": "Several assistance requests in 12 months"},
    "assistance.duplicate_document": {"severity": "high", "title": "Assistance document already used in another request"},
    "insurance.early_claim": {"severity": "medium", "title": "Insurance claim soon after cover started"},
    "insurance.partner_mismatch": {"severity": "high", "title": "Insurance partner event doesn't match our records"},
    "identity.alert": {"severity": "high", "title": "Identity monitoring alert"},
    "protection.ledger_integrity": {"severity": "critical", "title": "Protection fund ledger integrity check failed"},
    "liquidity.limit": {"severity": "high", "title": "Liquidity facility limit or reserve breached"},
}

flags = records.collection(
    "compliance_flags",
    uniques=[Unique(("dedupe_key",), "one_live_flag_per_key", "This flag is already open.", partial={"live": True})],
    indexes=[[("status", 1), ("created_at", -1)], [("user_id", 1), ("live", 1)], [("severity", 1), ("live", 1)]],
)


class FlagError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


async def raise_flag(rule: str, *, user_id: str | None, subject_type: str, subject_id: str,
                     detail: dict | None = None, severity: str | None = None, dedupe: str | None = None) -> dict:
    """Open a flag, or count another occurrence of the live one with the same dedupe key."""
    spec = RULES[rule]
    severity = severity or spec["severity"]
    key = dedupe or f"{rule}:{subject_type}:{subject_id}"
    for _ in range(5):
        live = await flags.find_one({"dedupe_key": key, "live": True})
        if live:
            bumped = await flags.update(live["id"], {"occurrences": live.get("occurrences", 1) + 1,
                                                     "last_seen": records.now(),
                                                     "detail": audit.redact({**(live.get("detail") or {}), **(detail or {})})},
                                        expect_version=live["version"])
            if bumped:
                return bumped
            continue
        try:
            flag = await flags.insert({
                "rule": rule, "severity": severity, "title": spec["title"], "status": "open", "live": True,
                "user_id": user_id, "subject": {"type": subject_type, "id": subject_id},
                "detail": audit.redact(detail or {}), "dedupe_key": key, "occurrences": 1,
                "first_seen": records.now(), "last_seen": records.now(),
            })
        except records.Conflict:
            continue  # raised concurrently: bump that one
        await audit.record(SYSTEM, "flag.raised", "flag", flag["id"], user_id=user_id,
                           detail={"rule": rule, "severity": severity, "subject": f"{subject_type}:{subject_id}"})
        return flag
    raise FlagError("Couldn't record the risk flag; try again.", 409)


async def update_flag(actor: dict, flag_id: str, action: str, note: str = "") -> dict:
    flag = await flags.get(flag_id)
    if flag is None:
        raise FlagError("Flag not found.", 404)
    note = (note or "").strip()[:500]
    if flag.get("user_id") and flag["user_id"] == actor["id"]:
        raise FlagError("You can't triage a flag about yourself.", 403)
    transitions = {"acknowledge": "acknowledged", "escalate": "escalated", "resolve": "resolved", "dismiss": "dismissed",
                   "reopen": "open"}
    if action not in transitions:
        raise FlagError("Choose acknowledge, escalate, resolve, dismiss or reopen.")
    if action in ("escalate", "resolve", "dismiss") and not note:
        raise FlagError("Add a note: what you found and why.")
    if action == "reopen":
        if flag["status"] not in ("resolved", "dismissed"):
            raise FlagError("Only a closed flag can be reopened.", 409)
        if await flags.find_one({"dedupe_key": flag["dedupe_key"], "live": True}):
            raise FlagError("A newer flag for the same thing is already open.", 409)
    elif flag["status"] in ("resolved", "dismissed"):
        raise FlagError(f"This flag is already {flag['status']}.", 409)
    status = transitions[action]
    history = (flag.get("history") or []) + [{"by": actor.get("email") or actor["id"], "action": action, "note": note,
                                              "at": records.now()}]
    updated = await flags.update(flag_id, {"status": status, "live": status in LIVE_STATUSES, "history": history,
                                           **({"resolution": {"by": actor.get("email"), "at": records.now(), "note": note,
                                                              "outcome": status}}
                                              if status in ("resolved", "dismissed") else {})},
                                 expect_version=flag["version"])
    if updated is None:
        raise FlagError("This flag changed meanwhile. Refresh and try again.", 409)
    await audit.record(actor, f"flag.{status}", "flag", flag_id, user_id=flag.get("user_id"),
                       detail={"rule": flag["rule"], "note": note})
    return updated


async def open_flags(user_id: str) -> list[dict]:
    return await flags.find({"user_id": user_id, "live": True}, limit=200)


def flag_summary(rows: list[dict]) -> list[dict]:
    return [{"id": f["id"], "rule": f["rule"], "severity": f["severity"], "title": f["title"]} for f in rows]


def gate(rows: list[dict]) -> dict:
    """What a person's open flags mean for a new early payment, cover or payout."""
    critical = [f for f in rows if f["severity"] == "critical"]
    high = [f for f in rows if f["severity"] == "high"]
    return {"blocked": bool(critical), "manual_review": bool(critical or high),
            "reasons": [f"{f['title']} (a reviewer has to clear this first)." for f in critical]}


# --------------------------------------------------------------------------------------------------------------- scores
GRADE_CEILINGS = (("A", 20), ("B", 35), ("C", 50), ("D", 65))
LEVEL_POINTS = {0: 40, 1: 10, 2: 5, 3: 0}
LEVEL_LABEL = {0: "Identity not verified", 1: "Identity verified only", 2: "Identity and payout bank verified",
               3: "Enhanced verification (income and background)"}


def _factor(code: str, label: str, points: int) -> dict:
    return {"code": code, "label": label, "points": points}


def _flag_factors(rows: list[dict]) -> list[dict]:
    out = []
    medium = [f for f in rows if f["severity"] == "medium"]
    high = [f for f in rows if f["severity"] in ("high", "critical")]
    if medium:
        out.append(_factor("open_flags_medium", f"{len(medium)} open medium risk flag(s)", min(20, 10 * len(medium))))
    if high:
        out.append(_factor("open_flags_high", f"{len(high)} open high risk flag(s)", 25))
    return out


def grade_for(score: int) -> str:
    return next((g for g, ceiling in GRADE_CEILINGS if score <= ceiling), "E")


def score_advance(*, order_cents: int, order_status: str, verification_level: int, repaid: int, late: int,
                  recovered_defaults: int, repeat_client_orders: int, flags_open: list[dict]) -> dict:
    factors = [_factor("base", "Starting point for every early payment", 20),
               _factor("verification", LEVEL_LABEL[verification_level], LEVEL_POINTS[verification_level])]
    if repaid == 0 and recovered_defaults == 0:
        factors.append(_factor("no_history", "No early-payment history yet", 5))
    elif repaid:
        factors.append(_factor("repaid", f"Repaid {repaid} early payment{'s' if repaid != 1 else ''}", -min(15, 5 * repaid)))
    if late:
        factors.append(_factor("late", f"{late} repayment{'s' if late != 1 else ''} made after the due date", min(20, 10 * late)))
    if recovered_defaults:
        factors.append(_factor("past_default", "A past early payment went into default", 20))
    if order_status == "delivered":
        factors.append(_factor("delivered", "Work already delivered; awaiting the client's payment", -5))
    if order_cents > 5_000_00:
        factors.append(_factor("large_order", "Order over $5,000", 10))
    if repeat_client_orders >= 2:
        factors.append(_factor("repeat_client", f"{repeat_client_orders} earlier orders with this client", -5))
    factors += _flag_factors(flags_open)
    score = max(0, min(100, sum(f["points"] for f in factors)))
    return {"score": score, "grade": grade_for(score), "factors": factors, "flags": flag_summary(flags_open)}


def score_protection(*, order_cents: int, order_status: str, verification_level: int, recent_claims: int,
                     repeat_client_orders: int, flags_open: list[dict]) -> dict:
    factors = [_factor("base", "Starting point for every order", 20),
               _factor("verification", LEVEL_LABEL[verification_level], LEVEL_POINTS[verification_level])]
    if recent_claims:
        factors.append(_factor("recent_claims", f"{recent_claims} claim(s) in the last year", min(30, 15 * recent_claims)))
    if order_cents > 10_000_00:
        factors.append(_factor("very_large_order", "Order over $10,000", 20))
    elif order_cents > 5_000_00:
        factors.append(_factor("large_order", "Order over $5,000", 10))
    if repeat_client_orders >= 2:
        factors.append(_factor("repeat_client", f"{repeat_client_orders} earlier orders with this client", -10))
    if order_status == "delivered":
        factors.append(_factor("delivered", "Work already delivered", -5))
    factors += _flag_factors(flags_open)
    score = max(0, min(100, sum(f["points"] for f in factors)))
    return {"score": score, "factors": factors, "flags": flag_summary(flags_open)}


def price_in_band(min_bps: int, max_bps: int, score: int) -> int:
    """Premium rate inside a tier's band: the band's floor plus the score's share of its width, rounded down to
    5 bps. Integer math only."""
    if max_bps <= min_bps:
        return min_bps
    raw = min_bps + (max_bps - min_bps) * max(0, min(100, score)) // 100
    return max(min_bps, raw - raw % 5)
