"""Platform-sponsored coverage: AutoGig pays for a basic policy for members whose verified work qualifies them.
SIMULATED: sandbox partners, no money moves.

Guardrails
  * only categories marked sponsorable (accident, occupational accident, liability, cyber, equipment). Never health,
    dental, vision, dependent or family-leave cover: an employer-like arrangement offering those to many unrelated
    workers could be a multiple-employer welfare arrangement (MEWA) under US law. Refused when a program is created and
    again when a member opts in;
  * the member opts in (disclosure + data-sharing consent). Coverage is never switched on for someone silently;
  * a program needs two approvers, and has a monthly budget. Premiums come only from the operations fund of the protection
    ledger (operations:cash -> operations:sponsored_premiums), never from member premiums, assistance or savings;
  * coverage starts only when the insurer confirms the policy, exactly like personal cover (insurance.apply_policy_update);
  * AutoGig takes no commission on premiums it pays itself.
"""
from .. import records
from ..compliance import approvals, audit
from ..compliance.permissions import SYSTEM
from . import catalog, consents, earnings, insurance, ledger, store
from .partners import registry
from .partners.base import PartnerRefused, PartnerUnavailable

KIND = "sponsored_program"
DISCLOSURE = "disclosure:sponsored_coverage"
STATUSES = ("pending_approval", "active", "paused", "rejected", "ended")


class SponsoredError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def sponsorable(category: str) -> bool:
    spec = catalog.CATEGORIES.get(category) or {}
    return bool(spec.get("sponsorable")) and category not in catalog.HEALTH_TYPE


async def create_program(actor: dict, *, name: str, product_id: str, option: str, min_verified_cents_90d: int,
                         monthly_budget_cents: int, description: str = "") -> dict:
    try:
        product = await insurance._product(product_id)
    except insurance.InsuranceError as exc:
        raise SponsoredError(str(exc), exc.status)
    if not sponsorable(product["category"]):
        raise SponsoredError("This category can't be platform-sponsored. Health-type cover (health, dental, vision, "
                             "dependents, family leave) offered to many unrelated workers could create a MEWA.", 422)
    if option not in {o["key"] for o in product["options"]}:
        raise SponsoredError("Choose one of the plan's coverage options.", 422)
    if not 0 <= min_verified_cents_90d <= 100_000_00 or not 1_00 <= monthly_budget_cents <= 1_000_000_00:
        raise SponsoredError("Check the qualifying income and the monthly budget.", 422)
    program = await store.sponsored_programs.insert({
        "name": " ".join(name.split())[:80] or product["name"], "description": " ".join(description.split())[:400],
        "product_id": product_id, "product_name": product["name"], "category": product["category"],
        "partner": product["partner"], "option": option, "rule": {"min_verified_cents_90d": min_verified_cents_90d},
        "monthly_budget_cents": monthly_budget_cents, "status": "pending_approval", "created_by": actor.get("id"),
        "settlement": "simulated"})
    try:
        approval = await approvals.request(
            KIND, subject_type="sponsored_program", subject_id=program["id"], subject_user_id=None,
            summary=f"Sponsored {product['name']} for members with ${min_verified_cents_90d / 100:,.0f}+ verified in 90 days",
            amount_cents=monthly_budget_cents, required=2, requested_by={**actor, "kind": "staff"},
            context={"category": product["category"], "partner": product["partner"]}, ttl_hours=168)
    except approvals.ApprovalError as exc:
        raise SponsoredError(str(exc), 409)
    program = await store.sponsored_programs.update(program["id"], {"approval_id": approval["id"]},
                                                    expect_version=program["version"]) or program
    await audit.record(actor, "sponsored.program_proposed", "sponsored_program", program["id"],
                       detail={"product": product_id, "budget_cents": monthly_budget_cents})
    return program


async def _set(program_id: str, status: str, expect: tuple[str, ...]) -> dict | None:
    row = await store.sponsored_programs.get(program_id)
    if not row or row["status"] not in expect:
        return row
    return await store.sponsored_programs.update(row["id"], {"status": status}, expect_version=row["version"])


async def _approve(approval: dict, actor: dict) -> None:
    await _set(approval["subject"]["id"], "active", ("pending_approval",))
    await audit.record(actor, "sponsored.program_activated", "sponsored_program", approval["subject"]["id"])


async def _reject(approval: dict, actor: dict) -> None:
    await _set(approval["subject"]["id"], "rejected", ("pending_approval",))


async def _expire(approval: dict) -> None:
    await _set(approval["subject"]["id"], "rejected", ("pending_approval",))


approvals.register(KIND, approvals.Handler(permission="compliance.approve", on_approved=_approve,
                                           on_rejected=_reject, on_expired=_expire))


async def set_status(actor: dict, program_id: str, status: str) -> dict:
    if status not in ("active", "paused", "ended"):
        raise SponsoredError("A program can be active, paused or ended.", 422)
    row = await store.sponsored_programs.get(program_id)
    if not row or row["status"] not in ("active", "paused"):
        raise SponsoredError("Only an approved program can be paused, resumed or ended.", 409)
    out = await store.sponsored_programs.update(row["id"], {"status": status}, expect_version=row["version"])
    await audit.record(actor, f"sponsored.program_{status}", "sponsored_program", program_id)
    return out


async def _verified_90d(user_id: str) -> int:
    history = await earnings.history(user_id, months=3)
    return sum(m["total"] for m in history["months"])


async def _spent(program_id: str, period: str) -> int:
    rows = await store.premiums.find({"sponsored_program_id": program_id, "period": period}, limit=5000)
    return sum(r["amount_cents"] for r in rows)


async def for_member(user_id: str) -> list[dict]:
    """Active programs, whether this member qualifies, and their enrollment if any."""
    income = await _verified_90d(user_id)
    profile = await insurance.get_profile(user_id)
    out = []
    for program in await store.sponsored_programs.find({"status": "active"}, limit=100):
        try:
            product = await insurance._product(program["product_id"])
            offered = insurance._eligible(product, profile)[0] if profile.get("country") else False
        except insurance.InsuranceError:
            offered = False
        enr = await store.enrollments.find_one({"user_id": user_id, "sponsored_program_id": program["id"], "open": True})
        need = program["rule"]["min_verified_cents_90d"]
        out.append({"id": program["id"], "name": program["name"], "description": program["description"],
                    "category": program["category"], "productName": program["product_name"],
                    "qualifies": income >= need and offered, "neededCents": need, "verified90dCents": income,
                    "offeredWhereYouLive": offered, "enrollment": enr,
                    "disclosure": catalog.DISCLOSURES["sponsored_coverage"]["title"]})
    return out


async def opt_in(user: dict, program_id: str, idem: str) -> dict:
    program = await store.sponsored_programs.get(program_id)
    if not program or program["status"] != "active":
        raise SponsoredError("This program isn't open.", 404)
    if not sponsorable(program["category"]):
        raise SponsoredError("This program's category can't be sponsored.", 409)
    existing = await store.enrollments.find_one({"user_id": user["id"], "sponsored_program_id": program_id, "open": True})
    if existing:
        return existing
    await consents.require(user["id"], DISCLOSURE, f"data_sharing:{program['partner']}")
    if await _verified_90d(user["id"]) < program["rule"]["min_verified_cents_90d"]:
        raise SponsoredError("Your verified work in the last 90 days doesn't meet this program's rule yet.", 403)
    profile = await insurance.get_profile(user["id"])
    if not profile.get("country"):
        raise SponsoredError("Add your country and region to your protection profile first.", 422)
    try:
        product = await insurance._product(program["product_id"])
    except insurance.InsuranceError as exc:
        raise SponsoredError(str(exc), exc.status)
    ok, reason = insurance._eligible(product, profile)
    if not ok:
        raise SponsoredError(reason, 403)
    partner = await registry.get(program["partner"])
    adapter = registry.adapter(partner)
    try:
        quote = await registry.call(partner, "quote", lambda: adapter.quote(product, insurance._profile_for_partner(profile),
                                                                            program["option"], {}, f"sponsored:{user['id']}:{idem}"),
                                    idem=f"sponsored:{user['id']}:{idem}", user_id=user["id"])
    except (PartnerRefused, PartnerUnavailable) as exc:
        raise SponsoredError(f"The insurer couldn't quote: {exc}", 503)
    try:
        enr = await store.enrollments.insert({
            "user_id": user["id"], "idem": f"sponsored:{idem}", "kind": "sponsored", "sponsored_program_id": program_id,
            "product_id": product["id"], "product_name": product["name"], "category": product["category"],
            "partner": partner["slug"], "partner_name": partner["name"], "quote_id": None,
            "partner_quote_ref": quote["reference"], "premium_cents": int(quote["premium_cents"]), "period": "month",
            "coverage": quote["coverage"], "premium_collection": "sponsored", "manual": bool(product.get("manual")),
            "status": "submitted", "open": True, "application_ref": None, "provider_ref": None, "effective_date": None,
            "expires_on": None, "renewal_date": None, "status_source": "member", "last_event_at": None, "last_error": "",
            "attempts": 0, "renewal_noticed": None, "simulated": True,
            "history": [{"status": "submitted", "at": records.now(), "source": "member"}]})
    except records.Conflict:
        raise SponsoredError("You already have this cover.", 409)
    await audit.record({"id": user["id"], "kind": "user"}, "sponsored.opted_in", "insurance_enrollment", enr["id"],
                       user_id=user["id"], detail={"program": program_id})
    return await insurance.submit(enr)


async def pay_premiums(period: str | None = None) -> dict:
    """Pay this month's premium for every sponsored policy the insurer has issued, within each program's budget."""
    period = period or records.now().strftime("%Y-%m")
    paid, skipped = 0, 0
    for enr in await store.enrollments.find({"kind": "sponsored", "status": "active"}, limit=5000):
        if not insurance.coverage_state(enr)["covered"]:
            continue
        program = await store.sponsored_programs.get(enr["sponsored_program_id"])
        if not program or program["status"] != "active":
            continue
        if await store.premiums.find_one({"enrollment_id": enr["id"], "period": period}):
            continue
        amount = int(enr["premium_cents"])
        spent = await _spent(program["id"], period)
        used = f"operations:month:{program['id']}:{period}"  # counted in the same entry as the cash, so overlapping runs see it

        def within(after: dict, spent=spent, amount=amount, used=used, budget=program["monthly_budget_cents"]) -> None:
            if ledger.balance(after, "operations:cash") < 0:
                raise ledger.LedgerRejected("Protection operations doesn't have the cash for this premium.")
            if max(ledger.balance(after, used), spent + amount) > budget:
                raise ledger.LedgerRejected("The program's monthly budget is used up.")

        try:
            entry = await ledger.post("operations", "sponsored_premium_paid",
                                      [ledger.line("operations:sponsored_premiums", amount), ledger.line("operations:cash", -amount),
                                       ledger.line(used, amount), ledger.line("operations:month_offset", -amount)],
                                      memo=f"Sponsored premium {period} for {enr['product_name']} ({program['name']})",
                                      refs={"user_id": enr["user_id"], "enrollment_id": enr["id"], "program": program["id"]},
                                      idem=f"sponsored:{enr['id']}:{period}", check=within)
        except ledger.LedgerRejected:
            skipped += 1
            continue
        try:
            await store.premiums.insert({"user_id": enr["user_id"], "enrollment_id": enr["id"], "partner": enr["partner"],
                                         "period": period, "amount_cents": amount, "collected_by": "platform_sponsored",
                                         "sponsored_program_id": program["id"], "ledger_seq": entry["seq"], "remitted": True,
                                         "simulated": True})
        except records.Conflict:
            pass
        paid += 1
    if paid:
        await audit.record(SYSTEM, "sponsored.premiums_paid", "sponsored_program", period, detail={"policies": paid})
    return {"sponsoredPremiumsPaid": paid, "sponsoredPremiumsSkipped": skipped}


async def fund_operations(actor: dict, cents: int, idem: str) -> dict:
    """Platform money into protection operations (simulated). Only operations:* accounts move."""
    if not 1_00 <= cents <= 1_000_000_00:
        raise SponsoredError("Enter an amount between $1 and $1,000,000.", 422)
    entry = await ledger.post("operations", "operations_funded",
                              [ledger.line("operations:cash", cents), ledger.line("operations:funding", -cents)],
                              memo=f"Protection operations funded ${cents / 100:,.2f}", idem=f"operations:fund:{idem}")
    await audit.record(actor, "protection.operations_funded", "protection_ledger", "operations", detail={"cents": cents})
    return entry


__all__ = ["create_program", "opt_in", "for_member", "pay_premiums", "set_status", "sponsorable", "fund_operations"]
