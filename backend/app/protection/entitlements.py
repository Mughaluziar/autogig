"""What each membership tier unlocks in the Protection & Benefits Center.

Tiers are the existing subscription plans (billing: free = Basic, plus = Plus $9.99, pro = Pro $19.99): there is no second
subscription. Three rules shape the table:
  * essential safety is never paywalled: the scam and link checkers, incident recovery, contract templates, fraud and
    new sign-in alerts, income-gap alerts and the insurance marketplace are on every tier, including Basic (AT-9);
  * a plan never buys insurance or a discount on it: insurance is priced by the carrier, and benefit credits are never
    applied to premiums (that would be an inducement to buy insurance, which most states forbid as rebating);
  * a plan never changes who gets an advance or a grant, or on what terms: those follow the published eligibility rules,
    so funding doesn't depend on paying AutoGig.
"""
from .. import repo

TIERS = {"free": "Basic", "plus": "Plus", "pro": "Pro"}
ORDER = ("free", "plus", "pro")

BENEFITS = {
    "safety_tools": {"label": "Scam, link and client checks, incident recovery, contract templates", "min": "free"},
    "fraud_alerts": {"label": "Fraud and security alerts, including new sign-in alerts", "min": "free"},
    "income_alerts": {"label": "Income-gap alerts when verified income stops or drops sharply", "min": "free"},
    "insurance_marketplace": {"label": "Compare and enroll in insurance from licensed partners", "min": "free"},
    "emergency_assistance": {"label": "Apply for emergency assistance grants (eligibility rules apply)", "min": "free"},
    "safety_net_advance": {"label": "Apply for a Safety Net advance (eligibility rules apply)", "min": "free"},
    "savings_automation": {"label": "Automatic savings pockets at a bank partner", "min": "free"},
    "retirement_linking": {"label": "Link a retirement account and plan contributions", "min": "free"},
    "career_support": {"label": "Income-gap playbook, skills plan and profile review checklist", "min": "free"},
    "legal_member_pricing": {"label": "Member pricing at the legal network", "min": "plus"},
    "identity_monitoring": {"label": "Identity monitoring from a protection partner", "min": "plus"},
    "safety_score_history": {"label": "Safety Score history", "min": "plus"},
    "legal_consults": {"label": "Included legal consultations each year", "min": "plus"},
}
LEGAL_CONSULTS_PER_YEAR = {"free": 0, "plus": 1, "pro": 3}


def _at_least(plan: str, minimum: str) -> bool:
    return ORDER.index(plan if plan in ORDER else "free") >= ORDER.index(minimum)


async def plan_of(user_id: str) -> str:
    plan = (await repo.get_billing(user_id)).get("plan") or "free"
    return plan if plan in ORDER else "free"


def table() -> list[dict]:
    """The published comparison, so the pricing page and the API never disagree."""
    return [{"key": k, "label": v["label"], "tiers": {p: _at_least(p, v["min"]) for p in ORDER},
             **({"perYear": LEGAL_CONSULTS_PER_YEAR} if k == "legal_consults" else {})} for k, v in BENEFITS.items()]


async def for_user(user_id: str) -> dict:
    plan = await plan_of(user_id)
    return {"plan": plan, "tier": TIERS[plan], "benefits": {k: _at_least(plan, v["min"]) for k, v in BENEFITS.items()},
            "legalConsultsPerYear": LEGAL_CONSULTS_PER_YEAR[plan], "table": table()}


async def has(user_id: str, benefit: str) -> bool:
    return _at_least(await plan_of(user_id), BENEFITS[benefit]["min"])
