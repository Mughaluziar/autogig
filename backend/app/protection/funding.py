"""Safety Net advances: repayable funding through a gap in sales. SIMULATED: no real money moves, and this is not a loan
offer. Real lending stays off until a licensed lending partner and regulatory approval are in place
(settings.protection_live_approved, refused in production).

The example it is built for: a freelancer with a good record has had no sales for two months. Their verified earnings
history and repayment record let them draw a limited amount now, for a small flat fee, and repay it in installments once
work picks up.

What it is not. It is never insurance: insurance pays a covered loss and is never repaid; an advance is always repaid.
It never touches the protection ledger (premiums, assistance, savings): its money lives in the capital ledger on its own
`bridge:*` book (app/credit/service.py BOOKS), funded only by the liquidity facility (liquidity.py).

Steps
  profile      verified earnings history (earnings.py), verification level, repayment record, open risk flags
  ranking      Reliability Ranking A-D from seven explainable components (points out of 100, each with its reason)
  signals      fraud and affordability signals (income spike, one client dominating, income from new or related
               accounts, repeated applications, open risk flags); critical ones block, the rest send it to a person
  limit        average verified monthly income x the tier multiplier, capped by 30% of the last 12 months' income, the
               product maximum and the liquidity facility's per-member cap
  narrative    an optional model-written explanation for the reviewer, from aggregates only (no names, emails or
               free text); the decision never depends on it, and a template is used when no model is configured
  application  stored with a snapshot of the assessment, then a compliance approval (two approvers at or above
               TWO_APPROVERS_FROM or with any signal). The approver's decision makes the offer through the credit
               machinery: money is reserved in the ledger, the member accepts after the disclosure, and installments
               follow with an optional deferral, one free extension, and late/default handling (credit run_jobs)
"""
import logging

from .. import db, llm, repo
from ..capital import store as capital_store
from ..compliance import approvals, audit, risk
from ..compliance.permissions import SYSTEM
from ..credit import service as credit
from ..verification import service as verification
from . import catalog, consents, earnings, store

log = logging.getLogger("autopilot.protection.funding")

PRODUCT = "income_bridge"
DISCLOSURE = "disclosure:income_bridge"
BPS = 10_000
MIN_ADVANCE, MAX_ADVANCE = 100_00, 5_000_00
MIN_LEVEL = 2                       # identity and payout bank verified
MIN_INCOME_MONTHS = 6               # months with verified income among the last 12
MIN_INCOME_12 = 3_600_00            # verified income over the last 12 months
MAX_GAP_MONTHS = 4                  # past this, a repayable advance isn't the right help: assistance and career support are
AFFORDABILITY_BPS = 3_000           # never more than 30% of the last 12 months' verified income
TWO_APPROVERS_FROM = 2_500_00
DEFERRALS = (30, 45, 60)            # days until the first installment; a later start costs nothing extra
VELOCITY_WINDOW_DAYS, VELOCITY_LIMIT = 90, 3
STEP = 50_00                        # limits are rounded down to $50

TIERS = {
    "A": {"label": "Strong", "min_points": 75, "multiplier_bps": 15_000, "fee_bps": 200, "max_installments": 6},
    "B": {"label": "Good", "min_points": 60, "multiplier_bps": 12_000, "fee_bps": 350, "max_installments": 6},
    "C": {"label": "Fair", "min_points": 45, "multiplier_bps": 8_000, "fee_bps": 500, "max_installments": 4},
    "D": {"label": "Building", "min_points": 0, "multiplier_bps": 0, "fee_bps": 0, "max_installments": 0},
}


class FundingError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _usd(cents: int) -> str:
    return f"${cents / 100:,.2f}"


# ------------------------------------------------------------------------------------------------- financial profile
async def _repayment_record(user_id: str) -> dict:
    agreements = await capital_store.find("credit_agreements", {"user_id": user_id}, limit=200)
    advances = await capital_store.find("capital_advances", {"user_id": user_id}, limit=200)
    return {
        "repaid": sum(a["status"] == "repaid" for a in agreements) + sum(a["status"] == "repaid" for a in advances),
        "defaulted": sum(a["status"] == "defaulted" for a in agreements) + sum(a["status"] == "defaulted" for a in advances),
        "late_now": sum(a["status"] == "late" for a in agreements) + sum(a["status"] == "overdue" for a in advances),
        "extended": sum(bool(a.get("extensions")) for a in agreements),
    }


async def profile(user_id: str) -> dict:
    """Everything the ranking reads, in one place, so the member and the reviewer see the same facts."""
    history = await earnings.history(user_id, months=24)
    flags = await risk.open_flags(user_id)
    return {"earnings": history, "verificationLevel": await verification.level_for(user_id),
            "repayment": await _repayment_record(user_id), "riskFlags": risk.flag_summary(flags),
            "openFunding": await credit.open_funding(user_id)}


# ------------------------------------------------------------------------------------------------ reliability ranking
def _component(code: str, label: str, points: int, max_points: int, reason: str) -> dict:
    return {"code": code, "label": label, "points": max(0, min(points, max_points)), "max": max_points, "reason": reason}


def _months_between(first: str | None, last_key: str) -> int:
    if not first:
        return 0
    fy, fm = map(int, first.split("-"))
    ly, lm = map(int, last_key.split("-"))
    return (ly - fy) * 12 + (lm - fm) + 1


def rank(prof: dict) -> dict:
    """Reliability Ranking: seven components, each with the fact behind it. Separate from the Safety Score, which is about
    coverage; this one is only about repayable funding."""
    s = prof["earnings"]["summary"]
    months = prof["earnings"]["months"]
    rep = prof["repayment"]
    level = prof["verificationLevel"]
    avg = s["avgMonthly12Cents"]
    tenure = _months_between(s.get("firstIncomeMonth"), months[-1]["month"]) if months else 0
    vol = s["volatilityPermille"]
    parts = [
        _component("consistency", "Income consistency", s["monthsWithIncome12"] * 30 // 12, 30,
                   f"Verified income in {s['monthsWithIncome12']} of the last 12 months."),
        _component("level", "Earnings level", 15 if avg >= 3_000_00 else 11 if avg >= 1_500_00 else 7 if avg >= 750_00
                   else 4 if avg >= 300_00 else 0, 15, f"Average verified income of {_usd(avg)} a month over 12 months."),
        _component("tenure", "Earning history", 10 if tenure >= 18 else 7 if tenure >= 12 else 4 if tenure >= 6 else 0, 10,
                   f"First verified income {tenure} month{'s' if tenure != 1 else ''} ago (24 months are read)."),
        _component("stability", "Income stability", 10 if vol <= 400 else 6 if vol <= 800 else 3 if vol <= 1_200 else 0, 10,
                   "Month-to-month variation is " + ("low." if vol <= 400 else "moderate." if vol <= 800 else "high.")),
        _component("delivery", "Delivery record", 15 if s.get("items12", 0) >= 12 else 10 if s.get("items12", 0) >= 6
                   else 5 if s.get("items12", 0) >= 3 else 0, 15,
                   f"{s.get('items12', 0)} verified orders, payments or milestones in the last 12 months."),
        _component("repayment", "Repayment record", 0 if rep["defaulted"] else min(15, 8 + rep["repaid"] * 4) - 5 * rep["late_now"],
                   15, "A default on record." if rep["defaulted"] else
                   f"{rep['repaid']} repaid; {rep['late_now']} late now." if rep["repaid"] or rep["late_now"] else
                   "No funding taken before (a neutral start)."),
        _component("verification", "Verification", 5 if level >= 3 else 3 if level >= 2 else 0, 5,
                   verification.LEVELS[level]["label"] + "."),
    ]
    points = sum(p["points"] for p in parts)
    tier = next(t for t, spec in TIERS.items() if points >= spec["min_points"])
    return {"tier": tier, "label": TIERS[tier]["label"], "points": points, "components": parts}


# ---------------------------------------------------------------------------------------------------- fraud signals
def _signal(code: str, label: str, severity: str, detail: str) -> dict:
    return {"code": code, "label": label, "severity": severity, "detail": detail}


async def signals(user_id: str, prof: dict) -> list[dict]:
    s = prof["earnings"]["summary"]
    ex = prof["earnings"]["excluded"]
    out = []
    if s["currentVsPriorAvgBps"] >= 30_000 and s["currentMonthCents"] >= 500_00:
        out.append(_signal("income_spike", "Sudden income jump", "medium",
                           f"This month's verified income is {s['currentVsPriorAvgBps'] / 100:.0f}% of the usual month."))
    if s["poolCounterparties"] and s["topCounterpartyShareBps"] >= 8_000 and s["total12Cents"]:
        out.append(_signal("concentration", "One client dominates", "low",
                           f"One agency paid {s['topCounterpartyShareBps'] / 100:.0f}% of pool income."))
    if ex["poolRelatedCounterpartyCents"] or ex["poolNewCounterpartyCents"]:
        out.append(_signal("related_income", "Income from new or related accounts", "medium",
                           f"{_usd(ex['poolRelatedCounterpartyCents'] + ex['poolNewCounterpartyCents'])} was left out of the "
                           "history because the paying account is new or shares a private email domain."))
    if prof["repayment"]["late_now"]:
        out.append(_signal("late_now", "Funding repayment late now", "high", "Another repayment is overdue."))
    since = capital_store.now().timestamp() - VELOCITY_WINDOW_DAYS * 86400
    recent = [a for a in await capital_store.find("credit_applications", {"user_id": user_id}, limit=100)
              if credit.product_of(a) == PRODUCT and capital_store.aware(a["created_at"]).timestamp() >= since]
    if len(recent) >= VELOCITY_LIMIT:
        out.append(_signal("velocity", "Repeated applications", "medium",
                           f"{len(recent)} Safety Net applications in {VELOCITY_WINDOW_DAYS} days."))
    for f in prof["riskFlags"]:
        out.append(_signal(f"risk:{f['rule']}", f["title"], f["severity"], "An open risk flag on the account."))
    return out


# ------------------------------------------------------------------------------------------------------- eligibility
async def _facility_cap() -> int:
    from . import liquidity
    return await liquidity.member_cap_cents()


async def assess(user: dict, *, reviewing: str | None = None) -> dict:
    """Eligibility, ranking, signals, limit and fee for one member. Pure reading: nothing is stored here. `reviewing` is the
    application being decided, which doesn't count as other open funding."""
    prof = await profile(user["id"])
    ranking = rank(prof)
    sigs = await signals(user["id"], prof)
    s = prof["earnings"]["summary"]
    reasons = []
    from .. import auth
    if user.get("role") not in ("freelancer", "admin") or auth.is_owner(user):
        reasons.append("Safety Net advances are for freelancer and agency accounts.")
    if prof["verificationLevel"] < MIN_LEVEL:
        reasons.append("Verify your identity and your payout bank account first (Verification, level 2).")
    if s["monthsWithIncome12"] < MIN_INCOME_MONTHS:
        reasons.append(f"Verified income in at least {MIN_INCOME_MONTHS} of the last 12 months is needed "
                       f"(you have {s['monthsWithIncome12']}).")
    if s["total12Cents"] < MIN_INCOME_12:
        reasons.append(f"At least {_usd(MIN_INCOME_12)} of verified income over the last 12 months is needed.")
    if s["monthsSinceLastIncome"] is not None and s["monthsSinceLastIncome"] > MAX_GAP_MONTHS:
        reasons.append(f"Your last verified income was {s['monthsSinceLastIncome']} months ago. A repayable advance isn't the "
                       "right help after a gap this long: see emergency assistance and career support.")
    if prof["repayment"]["defaulted"]:
        reasons.append("A previous funding agreement is in default.")
    if any(x["severity"] == "critical" for x in sigs):
        reasons.append("An open account review has to be cleared first.")
    open_app = prof["openFunding"]["application"]
    if (open_app and open_app["id"] != reviewing) or prof["openFunding"]["agreement"]:
        reasons.append("You already have open repayable funding. Finish it first: funding is never stacked.")
    tier = TIERS[ranking["tier"]]
    if ranking["tier"] == "D":
        reasons.append(f"Your Reliability Ranking ({ranking['points']} of 100) is still building. The components below show "
                       "what raises it.")
    by_income = s["avgMonthly12Cents"] * tier["multiplier_bps"] // BPS
    by_affordability = s["total12Cents"] * AFFORDABILITY_BPS // BPS
    cap = await _facility_cap()
    limit = max(0, min(by_income, by_affordability, MAX_ADVANCE, cap) // STEP * STEP)
    if not reasons and cap < MIN_ADVANCE:
        reasons.append("Safety Net capital isn't available right now, so no advance can be offered. Nothing about your "
                       "record caused this.")
    elif not reasons and limit < MIN_ADVANCE:
        reasons.append(f"Your limit works out below the {_usd(MIN_ADVANCE)} minimum.")
    eligible = not reasons
    return {
        "product": PRODUCT, "eligible": eligible, "reasons": reasons, "ranking": ranking, "signals": sigs,
        "manualReview": any(x["severity"] in ("medium", "high", "critical") for x in sigs),
        "limitCents": limit if eligible else 0,
        "limitBasis": {"byIncomeCents": by_income, "byAffordabilityCents": by_affordability, "productMaxCents": MAX_ADVANCE,
                       "facilityCapCents": cap, "multiplierBps": tier["multiplier_bps"]},
        "feeBps": tier["fee_bps"], "maxInstallments": tier["max_installments"], "deferralDays": list(DEFERRALS),
        "earnings": prof["earnings"], "verificationLevel": prof["verificationLevel"],
        "repayment": prof["repayment"], "settlement": "simulated", "notice": catalog.SIMULATED,
        "separateFromInsurance": "An advance is repaid. It is not insurance and never draws on premiums or assistance funds.",
    }


def quote(assessment: dict, amount_cents: int, installments: int, first_due_days: int) -> dict:
    """Every number the member sees before applying. The fee is flat: it never grows with time."""
    fee = amount_cents * assessment["feeBps"] // BPS
    parts = credit.split_evenly(amount_cents + fee, max(1, installments))
    return {"amountCents": amount_cents, "feeBps": assessment["feeBps"], "feeCents": fee, "totalCents": amount_cents + fee,
            "installments": installments, "installmentCents": parts, "firstDueDays": first_due_days,
            "everyDays": credit.INSTALLMENT_DAYS, "extensionDays": credit.EXTENSION_DAYS, "extensionsAllowed": 1,
            "lateFeeCents": 0, "earlyRepaymentCostCents": 0,
            "defaultAfterDays": credit.DEFAULT_AFTER_DAYS}


# ------------------------------------------------------------------------------------------------------- narrative
def _template(assessment: dict) -> str:
    r = assessment["ranking"]
    s = assessment["earnings"]["summary"]
    strong = sorted(r["components"], key=lambda c: c["points"] / c["max"], reverse=True)[:2]
    weak = sorted(r["components"], key=lambda c: c["points"] / c["max"])[:1]
    sig = assessment["signals"]
    text = (f"Reliability Ranking {r['tier']} ({r['points']}/100). Verified income in {s['monthsWithIncome12']} of 12 months, "
            f"averaging {_usd(s['avgMonthly12Cents'])} a month; last income {s['monthsSinceLastIncome']} month(s) ago. "
            f"Strongest: {', '.join(c['label'].lower() for c in strong)}. Weakest: {weak[0]['label'].lower()}.")
    if sig:
        text += " Signals to check: " + "; ".join(x["label"].lower() for x in sig) + "."
    return text


async def narrative(assessment: dict) -> dict:
    """A short explanation for the reviewer. Only aggregates are sent; the rules above decide, the text only explains."""
    fallback = {"text": _template(assessment), "source": "template"}
    if not llm.enabled():
        return fallback
    facts = {"tier": assessment["ranking"]["tier"], "points": assessment["ranking"]["points"],
             "components": [{k: c[k] for k in ("label", "points", "max", "reason")} for c in assessment["ranking"]["components"]],
             "signals": [{k: x[k] for k in ("label", "severity")} for x in assessment["signals"]],
             "limit_usd": assessment["limitCents"] / 100}
    try:
        text = await llm.achat([
            {"role": "system", "content": "You explain a rules-based funding assessment to a human reviewer in 3 short sentences. "
                                          "Use only the facts given. Do not recommend approval or rejection, do not invent facts, "
                                          "and do not mention a person's identity."},
            {"role": "user", "content": repr(facts)}], max_tokens=180, temperature=0.2)
    except Exception:  # pragma: no cover - the model is optional
        text = None
    text = " ".join((text or "").split())[:800]
    if not text or catalog.lint(text):
        return fallback
    return {"text": text, "source": "model", "template": fallback["text"]}


# ----------------------------------------------------------------------------------------------------- applications
def _flags_for_approval(assessment: dict) -> list[dict]:
    """In the shape approvals expect (risk.flag_summary): high/critical ones force a note on approval."""
    return [{"id": x["code"], "rule": x["code"], "severity": x["severity"], "title": x["label"]} for x in assessment["signals"]]


async def apply(user: dict, *, amount_cents: int, installments: int, first_due_days: int, reason: str = "",
                idem: str = "") -> dict:
    await consents.require(user["id"], DISCLOSURE)
    if idem:
        prior = [a for a in await capital_store.find("credit_applications", {"user_id": user["id"]}, limit=50)
                 if a.get("idem") == idem and credit.product_of(a) == PRODUCT]
        if prior:
            return prior[0]
    a = await assess(user)
    if not a["eligible"]:
        raise FundingError(" ".join(a["reasons"]), 403)
    if not MIN_ADVANCE <= amount_cents <= a["limitCents"]:
        raise FundingError(f"Choose an amount between {_usd(MIN_ADVANCE)} and your limit of {_usd(a['limitCents'])}.", 422)
    if not 1 <= installments <= a["maxInstallments"]:
        raise FundingError(f"Choose 1 to {a['maxInstallments']} installments.", 422)
    if first_due_days not in DEFERRALS:
        raise FundingError("The first installment can be 30, 45 or 60 days after you accept.", 422)
    terms = quote(a, amount_cents, installments, first_due_days)
    told = await narrative(a)
    snapshot = await store.assessments.insert({
        "user_id": user["id"], "product": PRODUCT, "tier": a["ranking"]["tier"], "points": a["ranking"]["points"],
        "components": a["ranking"]["components"], "signals": a["signals"], "limit_cents": a["limitCents"],
        "limit_basis": a["limitBasis"], "fee_bps": a["feeBps"], "summary": a["earnings"]["summary"],
        "excluded": a["earnings"]["excluded"], "verification_level": a["verificationLevel"], "narrative": told})
    await credit.ensure_nothing_open(user["id"])
    try:
        app = await credit._insert_application(user, amount_cents, {
            "title": "Safety Net advance", "description": " ".join(reason.split())[:500] or "Income gap",
            "installments": installments}, product=PRODUCT, extra={
            "assessment_id": snapshot["id"], "terms_requested": terms, "idem": idem or None,
            "assessment": {"tier": a["ranking"]["tier"], "points": a["ranking"]["points"], "limit_cents": a["limitCents"],
                           "fee_bps": a["feeBps"], "signals": [x["code"] for x in a["signals"]]}})
    except capital_store.Conflict:
        raise FundingError(credit.STACKING, 409)
    required = 2 if amount_cents >= TWO_APPROVERS_FROM or a["manualReview"] else 1
    try:
        approval = await approvals.request(
            PRODUCT, subject_type="credit_application", subject_id=app["id"], subject_user_id=user["id"],
            summary=f"Safety Net advance {_usd(amount_cents)} (ranking {a['ranking']['tier']}, limit {_usd(a['limitCents'])})",
            amount_cents=amount_cents, required=required, requested_by={"id": user["id"], "email": "", "kind": "user"},
            risk={"score": a["ranking"]["points"], "grade": a["ranking"]["tier"], "factors": a["ranking"]["components"],
                  "flags": _flags_for_approval(a)},
            context={"terms": terms, "assessment_id": snapshot["id"], "narrative": told, "limit_basis": a["limitBasis"]},
            ttl_hours=72)
    except approvals.ApprovalError:
        await credit._mark("credit_applications", app["id"], {"status": "withdrawn", "open": False})
        raise FundingError("This application is already waiting for review.", 409)
    app = await credit._mark("credit_applications", app["id"], {"approval_id": approval["id"]})
    if any(x["code"] == "velocity" for x in a["signals"]):
        await risk.raise_flag("safety_net.velocity", user_id=user["id"], subject_type="user", subject_id=user["id"],
                              detail={"window_days": VELOCITY_WINDOW_DAYS}, dedupe=f"safety_net.velocity:{user['id']}")
    await audit.record(user, "safety_net.applied", "credit_application", app["id"], user_id=user["id"],
                       detail={"amount_cents": amount_cents, "tier": a["ranking"]["tier"], "required": approval["required"],
                               "signals": [x["code"] for x in a["signals"]]})
    await credit._tell_operators("Safety Net advance to review",
                                 f"{_usd(amount_cents)}, ranking {a['ranking']['tier']}"
                                 f"{' (two approvers)' if approval['required'] == 2 else ''}.")
    await repo.notify(user["id"], "Safety Net application received",
                      "A reviewer will look at it shortly; you'll be notified of the decision. (Simulated.)", "info")
    return app


async def _application(approval: dict) -> dict | None:
    return await capital_store.get("credit_applications", approval["subject"]["id"])


async def _approve(approval: dict, actor: dict) -> None:
    app = await _application(approval)
    if app is None:
        raise approvals.ExecutionRefused("The application no longer exists.")
    if app["status"] in ("offered", "accepted"):
        return                                              # finishing an interrupted execution
    if app["status"] != "submitted":
        raise approvals.ExecutionRefused(f"The application is {app['status']}.")
    user = await db.find_user_by_id(app["user_id"]) or {"id": app["user_id"], "role": "freelancer"}
    # Facts can change while an application waits: the offer uses today's assessment, never more than was asked for.
    fresh = await assess(user, reviewing=app["id"])
    blockers = fresh["reasons"]
    terms = app["terms_requested"]
    amount = min(app["requested_cents"], fresh["limitCents"]) if not blockers else 0
    if blockers or amount < MIN_ADVANCE:
        await _close(app, "declined", "The application no longer qualifies: " + (" ".join(blockers) or "the limit fell below the minimum."))
        raise approvals.ExecutionRefused("The applicant no longer qualifies.")
    try:
        await credit.make_offer(actor, app, grade=fresh["ranking"]["tier"], fee_bps=fresh["feeBps"],
                                installments=min(terms["installments"], fresh["maxInstallments"]), principal_cents=amount,
                                note=f"Approval {approval['id']}", first_due_days=terms["firstDueDays"],
                                extra={"product": PRODUCT, "approval_id": approval["id"]})
    except credit.CreditError as exc:
        await _close(app, "declined", "There isn't enough Safety Net capital available right now. You can apply again later.")
        raise approvals.ExecutionRefused(str(exc))
    await audit.record(actor, "safety_net.offered", "credit_application", app["id"], user_id=app["user_id"],
                       detail={"amount_cents": amount, "fee_bps": fresh["feeBps"]})


async def _close(app: dict, status: str, note: str) -> None:
    current = await capital_store.get("credit_applications", app["id"])
    if not current or current["status"] != "submitted":
        return
    await credit._mark("credit_applications", app["id"], {"status": status, "open": False,
                                                          "decision": {"by": "approvals", "note": note[:500], "at": capital_store.now()}})
    await repo.notify(app["user_id"], "Safety Net application closed", note + " (Simulated.)", "warning")


async def _reject(approval: dict, actor: dict) -> None:
    app = await _application(approval)
    if app:
        note = next((d["note"] for d in reversed(approval.get("decisions") or []) if d["decision"] == "reject"), "")
        await _close(app, "declined", "Your Safety Net application wasn't approved." + (f" Reviewer's note: {note}" if note else ""))


async def _expire(approval: dict) -> None:
    app = await _application(approval)
    if app:
        await _close(app, "expired", "The review window closed before a decision. You can apply again.")


approvals.register(PRODUCT, approvals.Handler(permission="compliance.approve", on_approved=_approve,
                                              on_rejected=_reject, on_expired=_expire))


async def withdraw(user: dict, app_id: str) -> dict:
    app = await capital_store.get("credit_applications", app_id, user_id=user["id"])
    if not app or credit.product_of(app) != PRODUCT:
        raise FundingError("Application not found.", 404)
    pending = await approvals.live_for(PRODUCT, app_id)
    if pending and pending["status"] == "approved":
        raise FundingError("It was just approved and the offer is being prepared.", 409)
    try:
        out = await credit.withdraw(user, app_id)
    except credit.CreditError as exc:
        raise FundingError(str(exc), exc.status)
    if pending:
        await approvals.cancel(pending, {"id": user["id"], "kind": "user"}, "Withdrawn by the applicant")
    return out


async def accept(user: dict, app_id: str, accept_terms: bool) -> dict:
    await consents.require(user["id"], DISCLOSURE)
    try:
        agr = await credit.accept_offer(user, app_id, accept_terms, product=PRODUCT)
    except credit.CreditError as exc:
        raise FundingError(str(exc), exc.status)
    await audit.record(user, "safety_net.accepted", "credit_agreement", agr["id"], user_id=user["id"],
                       detail={"principal_cents": agr["principal_cents"]})
    return agr


async def decline_offer(user: dict, app_id: str) -> dict:
    app = await capital_store.get("credit_applications", app_id, user_id=user["id"])
    if not app or credit.product_of(app) != PRODUCT:
        raise FundingError("Offer not found.", 404)
    try:
        return await credit.reject_offer(user, app_id)
    except credit.CreditError as exc:
        raise FundingError(str(exc), exc.status)


async def _agreement(user: dict, agreement_id: str) -> dict:
    agr = await capital_store.get("credit_agreements", agreement_id, user_id=user["id"])
    if not agr or credit.product_of(agr) != PRODUCT:
        raise FundingError("Agreement not found.", 404)
    return agr


async def repay(user: dict, agreement_id: str, amount_cents: int, idem: str) -> dict:
    await _agreement(user, agreement_id)
    try:
        return await credit.repay(user, agreement_id, amount_cents, idem)
    except credit.CreditError as exc:
        raise FundingError(str(exc), exc.status)


async def extend(user: dict, agreement_id: str, reason: str = "") -> dict:
    await _agreement(user, agreement_id)
    try:
        out = await credit.extend(user, agreement_id, reason)
    except credit.CreditError as exc:
        raise FundingError(str(exc), exc.status)
    await audit.record(user, "safety_net.extended", "credit_agreement", agreement_id, user_id=user["id"],
                       detail={"days": credit.EXTENSION_DAYS})
    return out


async def mine(user_id: str) -> dict:
    apps = [a for a in await capital_store.find("credit_applications", {"user_id": user_id}, limit=50)
            if credit.product_of(a) == PRODUCT]
    agreements = [a for a in await capital_store.find("credit_agreements", {"user_id": user_id}, limit=50)
                  if credit.product_of(a) == PRODUCT]
    return {"applications": apps, "agreements": agreements}


async def assessment_for_reviewer(assessment_id: str) -> dict | None:
    return await store.assessments.get(assessment_id)


__all__ = ["assess", "quote", "apply", "accept", "withdraw", "decline_offer", "repay", "extend", "mine", "FundingError",
           "rank", "signals", "profile", "narrative", "SYSTEM"]
