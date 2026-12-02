"""Versioned financial configuration: protection tiers and fees, advance terms by risk grade, approval thresholds.

PROVISIONAL TERMS. These are placeholders until the partner's approved financial terms arrive. HARD_BOUNDS holds the
agreed ranges (Basic 1-2%, Full 2.5-4%, High-risk 4-6% for protection); nothing configured here can leave them, and
changing a bound is a code change with review, not a setting.

Changing the configuration is maker-checker: someone with finance.configure proposes a complete new configuration
with a reason; a different person with finance.configure approves it (compliance/approvals.py, kind "fee_config"),
and only then does it become the active version. Every version is kept. Covers and early payments record the version
and the exact rate they were sold at, so a change never reprices anything already agreed.
"""
from copy import deepcopy

from .. import records
from ..records import Unique
from . import approvals, audit

PERILS = ("cancelled", "refunded")
TIERS = ("basic", "full", "high_risk")
GRADES = ("A", "B", "C", "D")

HARD_BOUNDS = {
    "tier_bps": {"basic": (100, 200), "full": (250, 400), "high_risk": (400, 600)},
    "max_cover_bps": (1_000, 9_000),
    "max_cover_cents": (100_00, 10_000_00),
    "term_days": (30, 365),
    "waiting_days": (0, 30),
    "high_risk_score": (20, 90),
    "advance_rate_bps": (1_000, 8_000),
    "advance_fee_bps": (100, 1_000),
    "threshold_cents": (1_00, 100_000_00),
    "ttl_hours": (1, 336),
}

DEFAULT_CONFIG = {
    "protection": {
        "high_risk_score": 50,
        "tiers": {
            "basic": {"label": "Basic", "min_bps": 100, "max_bps": 200, "max_cover_bps": 5_000,
                      "max_cover_cents": 1_000_00, "term_days": 180, "waiting_days": 0, "perils": ["cancelled"]},
            "full": {"label": "Full", "min_bps": 250, "max_bps": 400, "max_cover_bps": 8_000,
                     "max_cover_cents": 2_000_00, "term_days": 180, "waiting_days": 0, "perils": ["cancelled", "refunded"]},
            "high_risk": {"label": "High-risk", "min_bps": 400, "max_bps": 600, "max_cover_bps": 7_000,
                          "max_cover_cents": 1_500_00, "term_days": 180, "waiting_days": 3,
                          "perils": ["cancelled", "refunded"]},
        },
    },
    "advance": {
        "grades": {
            "A": {"advance_rate_bps": 8_000, "fee_bps": 250},
            "B": {"advance_rate_bps": 7_000, "fee_bps": 300},
            "C": {"advance_rate_bps": 6_000, "fee_bps": 350},
            "D": {"advance_rate_bps": 5_000, "fee_bps": 450},
        },
    },
    "approvals": {
        # Early payments at or under this, graded A or B, with no high/critical flags, are approved automatically.
        "advance_auto_max_cents": 1_000_00,
        # Over these, two different approvers are needed.
        "advance_dual_over_cents": 2_000_00,
        "claim_dual_over_cents": 1_500_00,
        "ttl_hours": 72,
    },
}

versions = records.collection(
    "finance_config_versions",
    uniques=[Unique(("number",), "one_number_per_version", "That version number is taken.",
                    partial={"number": {"$type": "int"}}),
             Unique(("slot",), "one_open_proposal", "A configuration change is already waiting for approval.",
                    partial={"slot": "proposal"})],
    indexes=[[("status", 1), ("created_at", -1)]],
)


class ConfigError(Exception):
    def __init__(self, message: str, status: int = 422, problems: list[str] | None = None):
        super().__init__(message)
        self.status = status
        self.problems = problems or []


def _int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _within(problems: list[str], label: str, value, bounds: tuple[int, int]) -> None:
    lo, hi = bounds
    if not _int(value) or not lo <= value <= hi:
        problems.append(f"{label} must be a whole number from {lo:,} to {hi:,}.")


def validate(config: dict) -> list[str]:
    """Every problem with a proposed configuration (empty when it is acceptable)."""
    problems: list[str] = []
    try:
        prot, adv, appr = config["protection"], config["advance"], config["approvals"]
        tiers = prot["tiers"]
    except (KeyError, TypeError):
        return ["The configuration needs protection (with tiers), advance and approvals sections."]
    if set(tiers) != set(TIERS):
        problems.append("Protection needs exactly the basic, full and high_risk tiers.")
    for name in TIERS:
        tier = tiers.get(name) or {}
        lo, hi = HARD_BOUNDS["tier_bps"][name]
        label = name.replace("_", "-").title()
        _within(problems, f"{label} minimum fee (bps)", tier.get("min_bps"), (lo, hi))
        _within(problems, f"{label} maximum fee (bps)", tier.get("max_bps"), (lo, hi))
        if _int(tier.get("min_bps")) and _int(tier.get("max_bps")) and tier["min_bps"] > tier["max_bps"]:
            problems.append(f"{label} minimum fee is above its maximum.")
        _within(problems, f"{label} maximum cover share (bps)", tier.get("max_cover_bps"), HARD_BOUNDS["max_cover_bps"])
        _within(problems, f"{label} maximum cover (cents)", tier.get("max_cover_cents"), HARD_BOUNDS["max_cover_cents"])
        _within(problems, f"{label} term (days)", tier.get("term_days"), HARD_BOUNDS["term_days"])
        _within(problems, f"{label} waiting period (days)", tier.get("waiting_days"), HARD_BOUNDS["waiting_days"])
        perils = tier.get("perils")
        if not isinstance(perils, list) or not perils or not set(perils) <= set(PERILS):
            problems.append(f"{label} must cover at least one of: {', '.join(PERILS)}.")
        if not isinstance(tier.get("label"), str) or not 1 <= len(tier["label"]) <= 40:
            problems.append(f"{label} needs a display label of up to 40 characters.")
    _within(problems, "High-risk score threshold", prot.get("high_risk_score"), HARD_BOUNDS["high_risk_score"])
    grades = (adv or {}).get("grades") or {}
    if set(grades) != set(GRADES):
        problems.append("Advance terms need exactly grades A, B, C and D (E is never eligible).")
    else:
        for g in GRADES:
            _within(problems, f"Grade {g} advance rate (bps)", grades[g].get("advance_rate_bps"), HARD_BOUNDS["advance_rate_bps"])
            _within(problems, f"Grade {g} fee (bps)", grades[g].get("fee_bps"), HARD_BOUNDS["advance_fee_bps"])
        if not problems:
            rates = [grades[g]["advance_rate_bps"] for g in GRADES]
            fees = [grades[g]["fee_bps"] for g in GRADES]
            if rates != sorted(rates, reverse=True):
                problems.append("A riskier grade can't get a higher advance rate than a safer one.")
            if fees != sorted(fees):
                problems.append("A riskier grade can't pay a lower fee than a safer one.")
    for key in ("advance_auto_max_cents", "advance_dual_over_cents", "claim_dual_over_cents"):
        _within(problems, key.replace("_", " "), appr.get(key), HARD_BOUNDS["threshold_cents"])
    if _int(appr.get("advance_auto_max_cents")) and _int(appr.get("advance_dual_over_cents")) and \
            appr["advance_auto_max_cents"] > appr["advance_dual_over_cents"]:
        problems.append("The automatic-approval limit can't be above the two-approver threshold.")
    _within(problems, "Approval expiry (hours)", appr.get("ttl_hours"), HARD_BOUNDS["ttl_hours"])
    return problems


async def current() -> dict:
    """{"number": n, "config": {...}}; number 0 is the built-in default."""
    active = await versions.find_one({"status": "active"})
    if active is None:
        return {"number": 0, "config": deepcopy(DEFAULT_CONFIG), "activated_at": None, "reason": "Built-in default"}
    return {"number": active["number"], "config": active["config"], "activated_at": active.get("activated_at"),
            "reason": active.get("reason", "")}


async def history(limit: int = 50) -> list[dict]:
    return await versions.find({}, limit=limit)


def diff(before: dict, after: dict, prefix: str = "") -> list[dict]:
    out = []
    for key in sorted(set(before) | set(after)):
        path = f"{prefix}{key}"
        a, b = before.get(key), after.get(key)
        if isinstance(a, dict) and isinstance(b, dict):
            out += diff(a, b, path + ".")
        elif a != b:
            out.append({"path": path, "before": a, "after": b})
    return out


async def propose(actor: dict, config: dict, reason: str) -> dict:
    reason = (reason or "").strip()
    if len(reason) < 10:
        raise ConfigError("Explain the change in at least a sentence; approvers and auditors read it.")
    problems = validate(config)
    if problems:
        raise ConfigError("The configuration isn't valid.", 422, problems)
    active = await current()
    changes = diff(active["config"], config)
    if not changes:
        raise ConfigError("That's the same as the active configuration.")
    try:
        proposal = await versions.insert({"status": "proposed", "slot": "proposal", "number": None,
                                          "config": deepcopy(config), "reason": reason[:500], "base": active["number"],
                                          "changes": changes, "proposed_by": {"id": actor["id"], "email": actor.get("email")}})
    except records.Conflict as exc:
        raise ConfigError(str(exc), 409)
    try:
        await approvals.request("fee_config", subject_type="finance_config", subject_id=proposal["id"],
                                subject_user_id=None, summary=f"Configuration change: {reason[:200]}", amount_cents=None,
                                required=1, requested_by=actor, context={"changes": changes[:40], "base": active["number"]},
                                ttl_hours=active["config"]["approvals"]["ttl_hours"])
    except approvals.ApprovalError:
        await _close(proposal, "withdrawn")
        raise
    await audit.record(actor, "config.proposed", "finance_config", proposal["id"],
                       detail={"reason": reason, "changes": changes[:40], "base": active["number"]})
    return proposal


async def _close(proposal: dict, status: str, **extra) -> dict | None:
    return await versions.update(proposal["id"], {"status": status, "slot": None, **extra},
                                 expect_version=proposal["version"])


async def _activate(approval: dict, actor: dict) -> None:
    proposal = await versions.get(approval["subject"]["id"])
    if proposal is None or proposal["status"] == "active":
        return  # already done (an interrupted execution being finished)
    if proposal["status"] != "proposed":
        raise approvals.ExecutionRefused(f"This proposal is {proposal['status']}.")
    active = await versions.find_one({"status": "active"})
    if (active["number"] if active else 0) != proposal["base"]:
        await _close(proposal, "superseded")
        raise approvals.ExecutionRefused("The active configuration changed since this was proposed; propose it again.")
    number = (active["number"] if active else 0) + 1
    if active:
        await versions.update(active["id"], {"status": "superseded", "superseded_at": records.now()},
                              expect_version=active["version"])
    await versions.update(proposal["id"], {"status": "active", "slot": None, "number": number,
                                           "activated_at": records.now(),
                                           "approved_by": {"id": actor["id"], "email": actor.get("email")}},
                          expect_version=proposal["version"])
    await audit.record(actor, "config.activated", "finance_config", proposal["id"],
                       detail={"number": number, "changes": proposal.get("changes", [])[:40]})


async def _reject(approval: dict, actor: dict) -> None:
    proposal = await versions.get(approval["subject"]["id"])
    if proposal and proposal["status"] == "proposed":
        await _close(proposal, "rejected")


async def _expired(approval: dict) -> None:
    proposal = await versions.get(approval["subject"]["id"])
    if proposal and proposal["status"] == "proposed":
        await _close(proposal, "expired")


async def withdraw(actor: dict, proposal_id: str) -> dict:
    proposal = await versions.get(proposal_id)
    if proposal is None or proposal["status"] != "proposed":
        raise ConfigError("There's no open proposal with that id.", 404)
    if proposal["proposed_by"]["id"] != actor["id"]:
        raise ConfigError("Only the person who proposed a change can withdraw it.", 403)
    pending = await approvals.live_for("fee_config", proposal_id)
    if pending:
        await approvals.cancel(pending, actor, "Withdrawn by the proposer")
    closed = await _close(proposal, "withdrawn")
    await audit.record(actor, "config.withdrawn", "finance_config", proposal_id, detail={})
    return closed


approvals.register("fee_config", approvals.Handler(permission="finance.configure", on_approved=_activate,
                                                   on_rejected=_reject, on_expired=_expired))


def tier(config: dict, name: str) -> dict:
    return config["protection"]["tiers"][name]
