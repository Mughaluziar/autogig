"""Retirement: link an account at a retirement provider and plan contributions from verified income. SIMULATED partner.

AutoGig never holds, moves or invests retirement money and gives no investment or tax advice: contributions go from the
member to the provider. The planner only turns verified income into illustrative monthly amounts.
"""
from .. import records
from ..compliance import audit
from . import catalog, consents, earnings, store
from .partners import registry
from .partners.base import PartnerRefused, PartnerUnavailable

PROVIDER = "sandbox_retirement"
DISCLOSURE = "disclosure:retirement"
RATES_BPS = (500, 1_000, 1_500)
NOTICE = ("Illustration only, from your verified income. Contribution limits and tax treatment are set by law and change; "
          "a tax professional or the provider can tell you yours. This isn't investment or tax advice.")


class RetirementError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


async def overview(user_id: str) -> dict:
    partner, adapter = await registry.for_capability(PROVIDER, "retirement")
    history = await earnings.history(user_id, months=12)
    avg = history["summary"]["avgMonthly12Cents"]
    links = await store.retirement_links.find({"user_id": user_id, "live": True}, limit=20)
    return {"provider": {"slug": partner["slug"], "name": partner["name"]}, "accountTypes": adapter.account_types(),
            "links": links, "avgMonthlyIncomeCents": avg,
            "plan": [{"rateBps": r, "monthlyCents": avg * r // 10_000, "yearlyCents": avg * r // 10_000 * 12} for r in RATES_BPS],
            "notice": NOTICE, "simulated": catalog.SIMULATED}


async def link(user: dict, account_type: str, idem: str) -> dict:
    await consents.require(user["id"], DISCLOSURE, f"data_sharing:{PROVIDER}")
    partner, adapter = await registry.for_capability(PROVIDER, "retirement")
    if account_type not in {t["id"] for t in adapter.account_types()}:
        raise RetirementError("Choose one of the provider's account types.", 422)
    existing = await store.retirement_links.find_one({"user_id": user["id"], "partner": PROVIDER, "account_type": account_type,
                                                      "live": True})
    if existing:
        return existing
    try:
        result = await registry.call(partner, "link", lambda: adapter.link({"user_id": user["id"]}, account_type, idem),
                                     idem=f"{user['id']}:{idem}", user_id=user["id"])
    except (PartnerRefused, PartnerUnavailable) as exc:
        raise RetirementError(f"The provider couldn't link the account: {exc}", 503)
    try:
        row = await store.retirement_links.insert({"user_id": user["id"], "partner": PROVIDER, "account_type": account_type,
                                                   "reference": result["reference"], "live": True, "status": result.get("status"),
                                                   "settlement": "simulated"})
    except records.Conflict:
        return await store.retirement_links.find_one({"user_id": user["id"], "partner": PROVIDER,
                                                      "account_type": account_type, "live": True})
    await audit.record(user, "retirement.linked", "retirement_link", row["id"], user_id=user["id"],
                       detail={"account_type": account_type})
    return row


async def unlink(user: dict, link_id: str) -> dict:
    row = await store.retirement_links.get(link_id)
    if not row or row["user_id"] != user["id"] or not row["live"]:
        raise RetirementError("Linked account not found.", 404)
    out = await store.retirement_links.update(row["id"], {"live": False, "status": "unlinked"}, expect_version=row["version"])
    await audit.record(user, "retirement.unlinked", "retirement_link", row["id"], user_id=user["id"])
    return out
