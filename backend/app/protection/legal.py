"""Legal protection: referrals to an independent legal network, and plain contract templates. SIMULATED partner.

AutoGig is not a law firm and gives no legal advice. Requests are referrals: the network's lawyers decide what they can
help with. Included consultations per year depend on the membership tier (entitlements.LEGAL_CONSULTS_PER_YEAR); beyond
them the member sees the network's member price before asking. The network updates a request through its signed webhook
(legal.request.updated: scheduled, completed, cancelled).
"""
from datetime import timedelta

from .. import records
from ..compliance import audit
from . import consents, entitlements, store
from .partners import registry
from .partners.base import PartnerRefused, PartnerUnavailable

NETWORK = "sandbox_legal"
DISCLOSURE = "disclosure:legal_referral"

TEMPLATES = (
    {"id": "service_agreement", "label": "Freelance service agreement",
     "body": "Parties: [Client] and [Freelancer].\nScope: [what will be delivered, and what is not included].\n"
             "Milestones and payment: [amounts, due dates, payment method]. Late payments accrue [x]% a month after "
             "[n] days.\nRevisions: [number] rounds included; more at [rate].\nOwnership: rights in the deliverables "
             "pass to the Client when paid in full.\nTermination: either party may end this with [n] days' written "
             "notice; work done to that date is paid.\nSigned: ____________  ____________  Date: ______"},
    {"id": "nda", "label": "Mutual non-disclosure agreement",
     "body": "Each party will keep the other's confidential information private, use it only for [purpose], and return or "
             "delete it on request. This lasts [n] years. Information that is public or independently developed isn't "
             "covered.\nSigned: ____________  ____________  Date: ______"},
    {"id": "late_payment", "label": "Late payment reminder",
     "body": "Hello [Client],\nInvoice [number] for [amount], due [date], is now [n] days overdue. Please pay by [date] using "
             "[method]. Under our agreement, late payments accrue [x]% a month. If something is holding this up, reply and "
             "we'll find a way.\nThank you, [Freelancer]"},
    {"id": "change_order", "label": "Change order",
     "body": "Project: [name]. Requested change: [description]. Effect on price: [+/- amount]. Effect on timeline: "
             "[+/- days]. Approved by: ____________ (Client)  ____________ (Freelancer)  Date: ______"},
)
NOTICE = ("Templates are a starting point, not legal advice. Laws differ by place; a lawyer from the network can review "
          "yours.")


class LegalError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


async def services(user_id: str) -> dict:
    partner, adapter = await registry.for_capability(NETWORK, "legal")
    rights = await entitlements.for_user(user_id)
    used = await used_this_year(user_id)
    return {"partner": {"slug": partner["slug"], "name": partner["name"]}, "services": adapter.services(),
            "includedPerYear": rights["legalConsultsPerYear"], "usedThisYear": used,
            "memberPricing": rights["benefits"]["legal_member_pricing"], "templates": [
                {"id": t["id"], "label": t["label"]} for t in TEMPLATES], "notice": NOTICE, "settlement": "simulated"}


async def used_this_year(user_id: str) -> int:
    since = records.now() - timedelta(days=365)
    rows = await store.legal_requests.find({"user_id": user_id}, limit=200)
    return sum(1 for r in rows if r.get("included") and r["status"] != "cancelled" and records.aware(r["created_at"]) >= since)


def template(template_id: str) -> dict:
    found = next((t for t in TEMPLATES if t["id"] == template_id), None)
    if found is None:
        raise LegalError("Template not found.", 404)
    return {**found, "notice": NOTICE}


async def request(user: dict, *, service: str, summary: str, idem: str) -> dict:
    await consents.require(user["id"], DISCLOSURE, f"data_sharing:{NETWORK}")
    prior = await store.legal_requests.find_one({"user_id": user["id"], "idem": idem})
    if prior:
        return prior
    partner, adapter = await registry.for_capability(NETWORK, "legal")
    offered = {s["id"]: s for s in adapter.services()}
    if service not in offered:
        raise LegalError("Choose one of the network's services.", 422)
    text = " ".join((summary or "").split())[:600]
    if len(text) < 10:
        raise LegalError("Describe what you need help with in a sentence.", 422)
    included_left = (await entitlements.for_user(user["id"]))["legalConsultsPerYear"] - await used_this_year(user["id"])
    price = offered[service]["list_price_cents"]
    included = included_left > 0 and price > 0
    try:
        result = await registry.call(partner, "request", lambda: adapter.request(service, {"user_id": user["id"]}, text, idem),
                                     idem=f"{user['id']}:{idem}", user_id=user["id"], summary={"service": service})
    except (PartnerRefused, PartnerUnavailable) as exc:
        raise LegalError(f"The legal network couldn't take the request: {exc}", 503)
    try:
        row = await store.legal_requests.insert({
            "user_id": user["id"], "idem": idem, "partner": partner["slug"], "service": service,
            "service_label": offered[service]["label"], "summary": text, "reference": result["reference"],
            "status": result.get("status", "scheduling"), "next_step": result.get("next_step"), "included": included,
            "member_price_cents": 0 if included else price, "settlement": "simulated"})
    except records.Conflict:
        return await store.legal_requests.find_one({"user_id": user["id"], "idem": idem})
    await audit.record(user, "legal.requested", "legal_request", row["id"], user_id=user["id"],
                       detail={"service": service, "included": included})
    return row


async def mine(user_id: str) -> list[dict]:
    return await store.legal_requests.find({"user_id": user_id}, limit=100)
