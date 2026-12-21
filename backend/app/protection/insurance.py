"""Insurance marketplace. AutoGig distributes partners' products; it never underwrites, issues or decides.

Flow
  profile    country, region, occupation, age band, work setting, work vehicle, dependents: only what matching and
             quoting need (data minimisation: no date of birth, no address)
  browse     products from every insurance partner that are available in the member's country/region and whose
             requirements the profile meets, grouped by category, cheapest indicative premium first
  quote      needs the marketplace disclosure and data-sharing consent for that partner; idempotent per request key
  enroll     creates the enrollment as `submitted`, sends the application, and records `pending_provider` with the
             partner's application reference. It is NEVER active at this point
  activate   only `apply_policy_update` sets `active`, and only with the insurer's policy reference and effective date,
             from a provider poll or a signed partner event. A member action can never activate coverage, and a
             partner outage leaves the enrollment where it was
  coverage   "active" is computed: status active, a provider reference, effective date reached and not expired
  premiums   direct partners: the member pays the insurer; AutoGig records what the insurer reports. Agency-bill
             partners: premiums are collected into the premiums fund (held for the carrier) and remitted; they never
             touch any other fund
  commission expected on each premium at the partner's rate; received from the partner into the operations fund
  claims     handed to the insurer; its decision and payment are copied, never made here
"""
import logging
from datetime import date, datetime, timedelta

from .. import records, repo
from ..compliance import audit
from . import catalog, consents, fieldcrypt, ledger
from .partners import registry
from .partners.base import PartnerRefused, PartnerUnavailable
from .store import (OPEN_ENROLLMENT, claims, commissions, documents, enrollments, premiums, profiles, quotes)

log = logging.getLogger("autopilot.protection.insurance")

QUOTE_VALID_DAYS = 7
RENEWAL_NOTICE_DAYS = 30
CLAIM_KINDS = ("injury", "illness", "liability", "property", "cyber", "other")


class InsuranceError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _actor(user: dict) -> dict:
    return {"id": user["id"], "email": user.get("email", ""), "kind": "user"}


SYSTEM = {"id": "system", "email": "", "kind": "system"}


def today() -> date:
    return records.now().date()


def _day(text: str | None) -> date | None:
    try:
        return date.fromisoformat(str(text)[:10]) if text else None
    except ValueError:
        return None


async def _save(coll, rec: dict, fields: dict) -> dict:
    """Compare-and-set with a re-read retry, for updates whose fields don't conflict with a concurrent writer's."""
    for _ in range(8):
        updated = await coll.update(rec["id"], fields, expect_version=rec["version"])
        if updated is not None:
            return updated
        rec = await coll.get(rec["id"])
        if rec is None:
            raise InsuranceError("This record no longer exists.", 404)
    raise InsuranceError("This record is busy. Try again.", 409)


async def _tell(user_id: str, title: str, body: str, kind: str = "info") -> None:
    try:
        await repo.notify(user_id, title, body + " (Simulated.)", kind)
    except Exception:  # pragma: no cover - a notification must never undo a recorded step
        log.warning("protection notification failed: %s", title)


# ------------------------------------------------------------------------------------------------------- profile
PROFILE_DEFAULTS = {"country": "", "region": "", "occupation": "other", "age_band": "", "work_setting": "remote",
                    "work_vehicle": False, "dependents": 0, "monthly_expenses_cents": 0}
WORK_SETTINGS = ("remote", "onsite", "mixed")


async def get_profile(user_id: str) -> dict:
    row = await profiles.find_one({"user_id": user_id})
    return {**PROFILE_DEFAULTS, **(row or {})}


def validate_profile(fields: dict) -> dict:
    out = {}
    if "country" in fields:
        country = str(fields["country"] or "").strip().upper()
        if country and (len(country) != 2 or not country.isalpha()):
            raise InsuranceError("Country is a two-letter code, for example US or GB.")
        out["country"] = country
    if "region" in fields:
        region = str(fields["region"] or "").strip().upper()
        if region and (not 1 <= len(region) <= 3 or not region.isalnum()):
            raise InsuranceError("Region is a state or province code of up to three letters, for example CA.")
        out["region"] = region
    if "occupation" in fields:
        if fields["occupation"] not in catalog.OCCUPATIONS:
            raise InsuranceError("Choose an occupation from the list.")
        out["occupation"] = fields["occupation"]
    if "age_band" in fields:
        if fields["age_band"] not in ("", *catalog.AGE_BANDS):
            raise InsuranceError("Choose an age band from the list.")
        out["age_band"] = fields["age_band"]
    if "work_setting" in fields:
        if fields["work_setting"] not in WORK_SETTINGS:
            raise InsuranceError("Work setting is remote, onsite or mixed.")
        out["work_setting"] = fields["work_setting"]
    if "work_vehicle" in fields:
        out["work_vehicle"] = bool(fields["work_vehicle"])
    if "dependents" in fields:
        try:
            dependents = int(fields["dependents"])
        except (TypeError, ValueError):
            raise InsuranceError("Dependents is a number.")
        if not 0 <= dependents <= 12:
            raise InsuranceError("Dependents is between 0 and 12.")
        out["dependents"] = dependents
    if "monthly_expenses_cents" in fields:
        try:
            expenses = int(fields["monthly_expenses_cents"])
        except (TypeError, ValueError):
            raise InsuranceError("Monthly expenses is an amount in cents.")
        if not 0 <= expenses <= 100_000_00:
            raise InsuranceError("Monthly expenses must be between $0 and $100,000.")
        out["monthly_expenses_cents"] = expenses
    return out


async def save_profile(user: dict, fields: dict) -> dict:
    clean = validate_profile(fields)
    row = await profiles.find_one({"user_id": user["id"]})
    if row is None:
        try:
            row = await profiles.insert({"user_id": user["id"], **PROFILE_DEFAULTS, **clean})
            return row
        except records.Conflict:
            row = await profiles.find_one({"user_id": user["id"]})
    return await _save(profiles, row, clean)


# ------------------------------------------------------------------------------------------------------- catalogue
def _indicative(product: dict) -> int:
    return min(o["base_premium_cents"] for o in product["options"])


async def all_products() -> list[dict]:
    out = []
    for partner in await registry.listing("insurance"):
        if partner.get("status") == "suspended":
            continue
        try:
            adapter = registry.adapter(partner)
        except PartnerUnavailable:
            continue
        from . import products as product_records
        for product in await product_records.for_partner(partner, adapter):
            out.append({**product, "partner_name": partner["name"], "commission_disclosed": partner.get("commission_bps", 0) > 0,
                        "premium_collection": partner.get("premium_collection", "direct"), "simulated": True})
    return out


def _eligible(product: dict, profile: dict) -> tuple[bool, str]:
    if not catalog.available_in(product["jurisdictions"], profile.get("country", ""), profile.get("region", "")):
        return False, "Not offered where you live."
    for key, needed in (product.get("requires") or {}).items():
        if bool(profile.get(key)) != bool(needed):
            return False, "Needs a vehicle used for work." if key == "work_vehicle" else "Requirements not met."
    return True, ""


async def browse(user_id: str, category: str | None = None) -> dict:
    profile = await get_profile(user_id)
    if category and category not in catalog.CATEGORIES:
        raise InsuranceError("Unknown category.")
    products = []
    if profile.get("country"):
        for product in await all_products():
            if category and product["category"] != category:
                continue
            ok, _ = _eligible(product, profile)
            if ok:
                products.append({**product, "indicative_premium_cents": _indicative(product),
                                 "category_label": catalog.CATEGORIES[product["category"]]["label"]})
    products.sort(key=lambda p: (p["category"], p["indicative_premium_cents"]))
    return {"profile": profile, "recommended": catalog.recommended_categories(profile),
            "categories": [{"id": k, **v} for k, v in catalog.CATEGORIES.items()], "products": products,
            "needsProfile": not profile.get("country"), "disclosure": _disclosure("insurance_marketplace")}


async def catalogue() -> dict:
    """Read-only view of the simulated partners' plans, for members while the Protection Center is closed. No profile,
    no quote, no enrolment: nothing here can cover anyone or take money."""
    simulated = {p["name"] for p in await registry.listing("insurance") if (p.get("adapter") or "simulated") == "simulated"}
    plans = [{"id": p["id"], "name": p["name"], "partner_name": p["partner_name"], "category": p["category"],
              "category_label": catalog.CATEGORIES[p["category"]]["label"], "from_monthly_cents": _indicative(p)}
             for p in await all_products() if p["partner_name"] in simulated]
    plans.sort(key=lambda p: (p["category_label"], p["from_monthly_cents"]))
    return {"simulated": True, "can_enroll": False, "plans": plans,
            "notice": "Simulated plans for preview only. AutoGig is not an insurer: nothing here can be bought, "
                      "no premium is collected and no cover exists."}


def _disclosure(doc_id: str) -> dict:
    d = catalog.DISCLOSURES[doc_id]
    return {"id": doc_id, "version": d["version"], "title": d["title"], "text": d["text"]}


async def _product(product_id: str) -> dict:
    product = next((p for p in await all_products() if p["id"] == product_id), None)
    if product is None:
        raise InsuranceError("This plan is no longer offered.", 404)
    return product


def _profile_for_partner(profile: dict) -> dict:
    """Only what pricing needs leaves AutoGig at quote time."""
    return {k: profile.get(k) for k in ("country", "region", "occupation", "age_band", "work_setting", "work_vehicle",
                                        "dependents")}


# --------------------------------------------------------------------------------------------------------- quotes
async def request_quote(user: dict, product_id: str, option: str, answers: dict, idem: str) -> dict:
    existing = await quotes.find_one({"user_id": user["id"], "idem": idem})
    if existing:
        if existing["product_id"] != product_id or existing["option"] != option:
            raise InsuranceError("This request key was already used for a different quote.", 409)
        return existing
    profile = await get_profile(user["id"])
    if not profile.get("country"):
        raise InsuranceError("Add your country and region to your protection profile first.")
    product = await _product(product_id)
    ok, reason = _eligible(product, profile)
    if not ok:
        raise InsuranceError(reason)
    partner = await registry.get(product["partner"])
    await consents.require(user["id"], "disclosure:insurance_marketplace", f"data_sharing:{partner['slug']}")
    clean_answers = {"prior_claims": max(0, min(10, int((answers or {}).get("prior_claims") or 0)))}
    adapter = registry.adapter(partner)
    try:
        result = await registry.call(partner, "quote", lambda: adapter.quote(
            product, _profile_for_partner(profile), option, clean_answers, f"{user['id']}:{idem}"),
            idem=f"{user['id']}:{idem}", user_id=user["id"], summary={"product": product_id, "option": option})
    except PartnerRefused as exc:
        raise InsuranceError(str(exc), 422)
    except PartnerUnavailable:
        raise InsuranceError("The insurer didn't answer. Nothing was requested; try again in a moment.", 503)
    try:
        row = await quotes.insert({
            "user_id": user["id"], "idem": idem, "product_id": product_id, "product_name": product["name"],
            "category": product["category"], "partner": partner["slug"], "partner_name": partner["name"],
            "option": option, "coverage": result["coverage"], "premium_cents": int(result["premium_cents"]),
            "period": result.get("period", "month"), "partner_quote_ref": result["reference"],
            "expires_at": records.now() + timedelta(days=int(result.get("expires_in_days") or QUOTE_VALID_DAYS)),
            "status": "received", "waiting_days": product.get("waiting_days", 0), "simulated": True})
    except records.Conflict:
        return await quotes.find_one({"user_id": user["id"], "idem": idem})
    await audit.record(_actor(user), "insurance.quote_received", "insurance_quote", row["id"], user_id=user["id"],
                       detail={"partner": partner["slug"], "category": product["category"],
                               "premium_cents": row["premium_cents"]})
    return row


# ---------------------------------------------------------------------------------------------------- enrollment
async def enroll(user: dict, quote_id: str, idem: str, accept_terms: bool) -> dict:
    existing = await enrollments.find_one({"user_id": user["id"], "idem": idem})
    if existing:
        return existing
    if not accept_terms:
        raise InsuranceError("Confirm you have read the plan details and the marketplace disclosure.")
    quote = await quotes.get(quote_id, user_id=user["id"])
    if quote is None:
        raise InsuranceError("Quote not found.", 404)
    if quote["status"] != "received":
        raise InsuranceError("This quote was already used. Request a new one.", 409)
    if records.aware(quote["expires_at"]) <= records.now():
        await _save(quotes, quote, {"status": "expired"})
        raise InsuranceError("This quote has expired. Request a new one.", 409)
    partner = await registry.get(quote["partner"])
    await consents.require(user["id"], "disclosure:insurance_marketplace", f"data_sharing:{partner['slug']}")
    product = await _product(quote["product_id"])
    try:
        enr = await enrollments.insert({
            "user_id": user["id"], "idem": idem, "kind": "personal", "product_id": quote["product_id"],
            "product_name": quote["product_name"], "category": quote["category"], "partner": partner["slug"],
            "partner_name": partner["name"], "quote_id": quote["id"], "partner_quote_ref": quote["partner_quote_ref"],
            "premium_cents": quote["premium_cents"], "period": quote["period"], "coverage": quote["coverage"],
            "premium_collection": partner.get("premium_collection", "direct"), "manual": bool(product.get("manual")),
            "status": "submitted", "open": True, "application_ref": None, "provider_ref": None,
            "effective_date": None, "expires_on": None, "renewal_date": None, "status_source": "member",
            "last_event_at": None, "last_error": "", "attempts": 0, "renewal_noticed": None, "simulated": True,
            "history": [{"status": "submitted", "at": records.now(), "source": "member"}]})
    except records.Conflict as exc:
        again = await enrollments.find_one({"user_id": user["id"], "idem": idem})
        if again:
            return again
        raise InsuranceError(str(exc), 409)
    await _save(quotes, quote, {"status": "used"})
    await audit.record(_actor(user), "insurance.enrollment_submitted", "insurance_enrollment", enr["id"],
                       user_id=user["id"], detail={"partner": partner["slug"], "product": quote["product_id"]})
    return await submit(enr)


def _member(user_id: str, enr: dict) -> dict:
    return {"member_ref": user_id[:8], "manual": enr.get("manual", False)}


async def submit(enr: dict) -> dict:
    """Send (or resend, same idempotency key) a `submitted` application. An outage leaves it `submitted` for the job."""
    if enr["status"] != "submitted":
        return enr
    partner = await registry.get(enr["partner"])
    adapter = registry.adapter(partner)
    try:
        result = await registry.call(partner, "apply", lambda: adapter.apply(
            enr["partner_quote_ref"], _member(enr["user_id"], enr), f"enroll:{enr['id']}"),
            idem=f"enroll:{enr['id']}", user_id=enr["user_id"], summary={"enrollment": enr["id"]})
    except PartnerUnavailable as exc:
        return await _save(enrollments, enr, {"last_error": str(exc)[:200], "attempts": enr.get("attempts", 0) + 1})
    except PartnerRefused as exc:
        return await _transition(enr, "rejected", source="provider_answer", extra={"open": False, "reason": str(exc)[:300]})
    if result["status"] == "rejected":
        return await _transition(enr, "rejected", source="provider_answer",
                                 extra={"open": False, "reason": result.get("reason", "")[:300]})
    out = await _transition(enr, "pending_provider", source="provider_answer",
                            extra={"application_ref": result["application_ref"], "last_error": ""})
    await _tell(enr["user_id"], "Application sent to the insurer",
                f"{enr['product_name']} from {enr['partner_name']}: waiting for the insurer. You are not covered until "
                "the insurer issues the policy.")
    return out


async def _transition(enr: dict, status: str, *, source: str, extra: dict | None = None) -> dict:
    history = (enr.get("history") or [])[-30:] + [{"status": status, "at": records.now(), "source": source}]
    fields = {"status": status, "status_source": source, "history": history, **(extra or {})}
    if status not in OPEN_ENROLLMENT:
        fields["open"] = False
    out = await _save(enrollments, enr, fields)
    await audit.record(SYSTEM if source != "member" else {"id": enr["user_id"], "kind": "user"},
                       f"insurance.enrollment_{status}", "insurance_enrollment", enr["id"], user_id=enr["user_id"],
                       detail={"source": source, "partner": enr["partner"]})
    return out


ACTIVATING_SOURCES = ("provider_poll", "provider_webhook")


async def apply_policy_update(enr: dict, *, state: str, source: str, provider_ref: str = "", effective_date: str = "",
                              expires_on: str = "", renewal_date: str = "", reason: str = "",
                              docs: list | None = None, occurred_at: str | None = None) -> dict:
    """The only path to `active`. Requires an insurer source, the insurer's policy reference and a valid effective date.
    Events older than the last one applied are ignored (partners may deliver out of order)."""
    if source not in ACTIVATING_SOURCES:
        raise InsuranceError("Coverage status can only come from the insurer.", 403)
    if occurred_at and enr.get("last_event_at") and str(occurred_at) < str(enr["last_event_at"]):
        return enr
    stamp = {"last_event_at": occurred_at} if occurred_at else {}
    if state == "issued":
        effective, expires = _day(effective_date), _day(expires_on)
        if not provider_ref or effective is None or (expires is not None and expires <= effective):
            log.warning("ignored an issue event without a policy reference or valid dates (%s)", enr["id"])
            return enr
        if enr["status"] == "active" and enr.get("provider_ref") == provider_ref:
            if expires and str(expires) > str(enr.get("expires_on") or ""):
                out = await _save(enrollments, enr, {"expires_on": expires.isoformat(),
                                                     "renewal_date": renewal_date or expires.isoformat(),
                                                     "renewal_noticed": None, **stamp})
                await _tell(enr["user_id"], "Policy renewed", f"{enr['product_name']} renewed until {expires:%b %d, %Y}.")
                return out
            return enr
        if enr["status"] not in ("submitted", "pending_provider"):
            return enr
        out = await _transition(enr, "active", source=source, extra={
            "provider_ref": provider_ref[:80], "effective_date": effective.isoformat(),
            "expires_on": expires.isoformat() if expires else None,
            "renewal_date": (renewal_date or (expires.isoformat() if expires else None)), **stamp})
        for doc in docs or []:
            await _store_document(out, doc)
        starts = "today" if effective <= today() else f"on {effective:%b %d, %Y}"
        await _tell(enr["user_id"], "Policy issued", f"{enr['partner_name']} issued {enr['product_name']} "
                    f"(policy {provider_ref[:24]}). Coverage starts {starts}.", "success")
        return out
    if state == "rejected" and enr["status"] in ("submitted", "pending_provider"):
        out = await _transition(enr, "rejected", source=source, extra={"reason": reason[:300], **stamp})
        await _tell(enr["user_id"], "Application not accepted",
                    f"{enr['partner_name']} did not accept the application for {enr['product_name']}."
                    + (f" Reason: {reason[:160]}" if reason else ""), "warning")
        return out
    if state == "cancelled" and enr["status"] in ("active", "cancel_requested", "pending_provider", "submitted"):
        out = await _transition(enr, "cancelled", source=source, extra={"ends_on": effective_date or today().isoformat(),
                                                                       **stamp})
        await _tell(enr["user_id"], "Policy cancelled", f"{enr['product_name']} is cancelled"
                    + (f" from {effective_date}." if effective_date else "."), "warning")
        return out
    if state == "lapsed" and enr["status"] in ("active", "cancel_requested"):
        out = await _transition(enr, "lapsed", source=source, extra={"reason": reason[:300], **stamp})
        await _tell(enr["user_id"], "Policy lapsed", f"{enr['product_name']} has lapsed. You are no longer covered.",
                    "warning")
        return out
    return enr


async def refresh(enr: dict) -> dict:
    """Ask the partner for news on one enrollment (the job does this; members can press "Check status")."""
    if enr["status"] == "submitted":
        return await submit(enr)
    ref = enr.get("application_ref")
    if not ref or enr["status"] not in ("pending_provider", "active"):
        return enr
    if enr["status"] == "active":
        renewal = _day(enr.get("renewal_date") or enr.get("expires_on"))
        if renewal is None or renewal > today():
            return enr
    partner = await registry.get(enr["partner"])
    adapter = registry.adapter(partner)
    try:
        status = await registry.call(partner, "policy_status", lambda: adapter.policy_status(ref), user_id=enr["user_id"],
                                     summary={"enrollment": enr["id"]})
    except (PartnerUnavailable, PartnerRefused) as exc:
        return await _save(enrollments, enr, {"last_error": str(exc)[:200], "last_checked_at": records.now()})
    if enr["status"] == "active":
        expires = _day(status.get("expires_on"))
        if status["state"] == "issued" and expires and str(expires) > str(enr.get("expires_on") or ""):
            return await apply_policy_update(enr, state="issued", source="provider_poll", **_policy_fields(status))
        if status["state"] in ("lapsed", "cancelled") or (_day(enr.get("expires_on")) or date.max) <= today():
            return await apply_policy_update(enr, state="lapsed", source="provider_poll",
                                             reason=status.get("reason") or "Not renewed by the insurer.")
        return enr
    if status["state"] == "pending":
        return await _save(enrollments, enr, {"last_checked_at": records.now(), "last_error": ""})
    return await apply_policy_update(enr, state=status["state"], source="provider_poll", reason=status.get("reason", ""),
                                     **_policy_fields(status))


def _policy_fields(status: dict) -> dict:
    return {"provider_ref": status.get("provider_ref", ""), "effective_date": status.get("effective_date", ""),
            "expires_on": status.get("expires_on", ""), "renewal_date": status.get("renewal_date", ""),
            "docs": status.get("documents") or []}


def coverage_state(enr: dict, on: date | None = None) -> dict:
    on = on or today()
    effective, expires = _day(enr.get("effective_date")), _day(enr.get("expires_on"))
    insurer_confirmed = enr["status"] in ("active", "cancel_requested") and bool(enr.get("provider_ref")) and effective
    if insurer_confirmed and effective <= on and (expires is None or on < expires):
        return {"state": "active", "label": "Covered (insurer confirmed)", "covered": True}
    if insurer_confirmed and effective > on:
        return {"state": "scheduled", "label": f"Starts {effective:%b %d, %Y}", "covered": False}
    labels = {"submitted": "Sending to the insurer", "pending_provider": "Waiting for the insurer: not covered yet",
              "rejected": "Not accepted by the insurer", "cancelled": "Cancelled", "lapsed": "Lapsed",
              "expired": "Expired", "active": "Ended", "cancel_requested": "Cancellation requested"}
    return {"state": "pending" if enr["status"] in ("submitted", "pending_provider") else "not_covered",
            "label": labels.get(enr["status"], enr["status"]), "covered": False}


async def _store_document(enr: dict, doc: dict) -> None:
    try:
        await documents.insert({"user_id": enr["user_id"], "enrollment_id": enr["id"], "partner": enr["partner"],
                                "partner_doc_ref": str(doc.get("ref"))[:120], "name": str(doc.get("name"))[:120],
                                "kind": str(doc.get("kind") or "document")[:40], "issued_at": records.now()})
    except records.Conflict:
        pass


# ---------------------------------------------------------------------------------------------------- cancellation
async def cancel(user: dict, enrollment_id: str) -> dict:
    enr = await enrollments.get(enrollment_id, user_id=user["id"])
    if enr is None:
        raise InsuranceError("Plan not found.", 404)
    if enr["status"] not in ("submitted", "pending_provider", "active"):
        raise InsuranceError(f"This plan is {enr['status'].replace('_', ' ')}.", 409)
    partner = await registry.get(enr["partner"])
    adapter = registry.adapter(partner)
    ref = enr.get("provider_ref") or enr.get("application_ref")
    if enr["status"] == "submitted" or not ref:
        out = await _transition(enr, "cancelled", source="member", extra={"ends_on": today().isoformat()})
        await audit.record(_actor(user), "insurance.application_withdrawn", "insurance_enrollment", enr["id"],
                           user_id=user["id"], detail={})
        return out
    enr = await _transition(enr, "cancel_requested", source="member") if enr["status"] == "active" else enr
    try:
        result = await registry.call(partner, "cancel", lambda: adapter.cancel(ref, f"cancel:{enr['id']}"),
                                     idem=f"cancel:{enr['id']}", user_id=user["id"], summary={"enrollment": enr["id"]})
    except PartnerUnavailable:
        if enr["status"] == "pending_provider":
            raise InsuranceError("The insurer didn't answer. Nothing changed; try again.", 503)
        return enr          # stays cancel_requested; the job retries with the same key
    except PartnerRefused as exc:
        raise InsuranceError(str(exc))
    if result.get("status") == "cancelled":
        return await apply_policy_update(enr, state="cancelled", source="provider_poll",
                                         effective_date=result.get("effective_date", ""))
    return enr


# -------------------------------------------------------------------------------------------- premiums & commission
def _period_ok(period: str) -> bool:
    try:
        datetime.strptime(period, "%Y-%m")
        return True
    except ValueError:
        return False


async def pay_premium(user: dict, enrollment_id: str, period: str) -> dict:
    """Agency-bill partners only: record a premium collected for the carrier. SIMULATED: no card is charged."""
    enr = await enrollments.get(enrollment_id, user_id=user["id"])
    if enr is None:
        raise InsuranceError("Plan not found.", 404)
    if not _period_ok(period):
        raise InsuranceError("Period is a month, for example 2026-12.")
    if enr.get("premium_collection") != "agency_bill":
        raise InsuranceError("You pay this insurer directly. Your payment status comes from the insurer.", 409)
    if not coverage_state(enr)["covered"] and coverage_state(enr)["state"] != "scheduled":
        raise InsuranceError("Premiums are collected only for an issued policy.", 409)
    amount = int(enr["premium_cents"])
    try:
        row = await premiums.insert({"user_id": user["id"], "enrollment_id": enr["id"], "partner": enr["partner"],
                                     "period": period, "amount_cents": amount, "collected_by": "autogig_agency_bill",
                                     "ledger_seq": None, "remitted": False, "simulated": True})
    except records.Conflict:
        row = await premiums.find_one({"enrollment_id": enr["id"], "period": period})
        if row.get("ledger_seq"):
            return row
    entry = await ledger.post("premiums", "premium_collected",
                              [ledger.line("premiums:trust_cash", amount),
                               ledger.line(f"premiums:payable:{enr['partner']}", -amount)],
                              memo=f"Premium {period} for {enr['product_name']} held for {enr['partner_name']}",
                              refs={"user_id": user["id"], "enrollment_id": enr["id"], "period": period},
                              idem=f"premium:{enr['id']}:{period}")
    row = await _save(premiums, row, {"ledger_seq": entry["seq"]})
    await expect_commission(enr, period, amount)
    await audit.record(_actor(user), "insurance.premium_collected", "insurance_premium", row["id"], user_id=user["id"],
                       detail={"amount_cents": amount, "period": period, "partner": enr["partner"]})
    return row


async def record_direct_premium(enr: dict, period: str, amount_cents: int) -> dict:
    """A direct-bill partner reports that the member paid. Nothing enters AutoGig's ledger: AutoGig never held it."""
    try:
        row = await premiums.insert({"user_id": enr["user_id"], "enrollment_id": enr["id"], "partner": enr["partner"],
                                     "period": period, "amount_cents": amount_cents, "collected_by": "partner_direct",
                                     "ledger_seq": None, "remitted": True, "simulated": True})
    except records.Conflict:
        return await premiums.find_one({"enrollment_id": enr["id"], "period": period})
    await expect_commission(enr, period, amount_cents)
    return row


async def expect_commission(enr: dict, period: str, premium_cents: int) -> None:
    partner = await registry.get(enr["partner"])
    rate = int(partner.get("commission_bps") or 0)
    if rate <= 0:
        return
    try:
        await commissions.insert({"partner": enr["partner"], "reference": f"{enr['id']}:{period}",
                                  "enrollment_id": enr["id"], "user_id": enr["user_id"], "period": period,
                                  "premium_cents": premium_cents, "rate_bps": rate,
                                  "expected_cents": premium_cents * rate // 10_000, "received_cents": 0,
                                  "status": "expected", "simulated": True})
    except records.Conflict:
        pass


async def receive_commission(partner_slug: str, reference: str, amount_cents: int) -> dict | None:
    """The carrier paid a commission (signed event). Booked to the operations fund, never to premiums."""
    row = await commissions.find_one({"partner": partner_slug, "reference": reference})
    if row is None or amount_cents <= 0:
        return None
    if row["status"] in ("received", "reconciled"):
        return row
    entry = await ledger.post("operations", "commission_received",
                              [ledger.line("operations:cash", amount_cents),
                               ledger.line("operations:commission_income", -amount_cents)],
                              memo=f"Commission from {partner_slug} for {reference}",
                              refs={"partner": partner_slug, "reference": reference},
                              idem=f"commission:{partner_slug}:{reference}")
    status = "reconciled" if amount_cents == row["expected_cents"] else "variance"
    return await _save(commissions, row, {"received_cents": amount_cents, "status": status,
                                          "ledger_seq": entry["seq"], "received_at": records.now()})


async def remit(partner_slug: str, actor: dict) -> dict:
    """Pay every collected, unremitted premium of one agency-bill partner to the carrier (simulated transfer)."""
    rows = await premiums.find({"partner": partner_slug, "remitted": False, "collected_by": "autogig_agency_bill"},
                               limit=5000)
    rows = [r for r in rows if r.get("ledger_seq")]
    total = sum(r["amount_cents"] for r in rows)
    if total <= 0:
        return {"partner": partner_slug, "remittedCents": 0, "premiums": 0}
    batch = f"{partner_slug}:{records.now():%Y%m%d%H%M%S}:{len(rows)}"
    await ledger.post("premiums", "premium_remitted",
                      [ledger.line(f"premiums:payable:{partner_slug}", total), ledger.line("premiums:trust_cash", -total)],
                      memo=f"Premiums remitted to {partner_slug} ({len(rows)} periods)",
                      refs={"partner": partner_slug, "batch": batch}, idem=f"remit:{batch}",
                      check=ledger.require_non_negative("premiums:trust_cash"))
    for r in rows:
        await _save(premiums, r, {"remitted": True, "remitted_at": records.now(), "batch": batch})
    await audit.record(actor, "insurance.premiums_remitted", "protection_partner", partner_slug,
                       detail={"amount_cents": total, "premiums": len(rows)})
    return {"partner": partner_slug, "remittedCents": total, "premiums": len(rows), "batch": batch}


# ---------------------------------------------------------------------------------------------------------- claims
MAX_CLAIM_DOCS = 5


async def file_claim(user: dict, enrollment_id: str, *, kind: str, incident_date: str, description: str,
                     amount_cents: int, idem: str, documents: list[tuple[str, bytes]] | None = None) -> dict:
    """Hand a claim to the insurer. The description and any supporting files are stored encrypted (fieldcrypt); the
    files are checked (type from their own bytes, size) before anything is recorded."""
    existing = await claims.find_one({"user_id": user["id"], "idem": idem})
    if existing:
        return fieldcrypt.open_fields(existing, "description")
    enr = await enrollments.get(enrollment_id, user_id=user["id"])
    if enr is None:
        raise InsuranceError("Plan not found.", 404)
    if kind not in CLAIM_KINDS:
        raise InsuranceError("Choose what happened from the list.")
    incident = _day(incident_date)
    if incident is None or incident > today():
        raise InsuranceError("Enter the date it happened (not in the future).")
    if not coverage_state(enr, incident)["covered"]:
        raise InsuranceError("The insurer's records don't show this policy active on that date, so a claim can't be "
                             "sent through AutoGig. Contact the insurer directly if you disagree.", 409)
    description = " ".join((description or "").split())[:1000]
    if len(description) < 20:
        raise InsuranceError("Describe what happened in at least 20 characters.")
    if not 0 <= amount_cents <= 10_000_000_00:
        raise InsuranceError("Enter the amount you are claiming, or 0 if you don't know yet.")
    if len(documents or []) > MAX_CLAIM_DOCS:
        raise InsuranceError(f"At most {MAX_CLAIM_DOCS} documents per claim.", 422)
    files = [_check_claim_file(label, data) for label, data in (documents or [])]
    try:
        claim = await claims.insert({"user_id": user["id"], "idem": idem, "enrollment_id": enr["id"],
                                     "partner": enr["partner"], "partner_name": enr["partner_name"],
                                     "product_name": enr["product_name"], "kind": kind,
                                     "incident_date": incident.isoformat(), "description": fieldcrypt.seal_text(description),
                                     "amount_cents": amount_cents, "status": "unavailable", "partner_claim_ref": None,
                                     "decision": "", "insurer_paid_cents": 0, "last_event_at": None, "documents": 0,
                                     "simulated": True})
    except records.Conflict:
        return fieldcrypt.open_fields(await claims.find_one({"user_id": user["id"], "idem": idem}), "description")
    for (label, data), (clean, mime, ext) in zip(documents or [], files):
        claim = await _attach(user, claim, clean, data, mime, ext)
    await audit.record(_actor(user), "insurance.claim_filed", "insurance_claim", claim["id"], user_id=user["id"],
                       detail={"partner": enr["partner"], "kind": kind, "amount_cents": amount_cents,
                               "documents": len(files)})
    return fieldcrypt.open_fields(await send_claim(claim, enr), "description")


def _check_claim_file(label: str, data: bytes) -> tuple[str, str, str]:
    from .assistance import AssistanceError, check_file
    try:
        return check_file(label, data)
    except AssistanceError as exc:
        raise InsuranceError(str(exc), exc.status)


async def _attach(user: dict, claim: dict, label: str, data: bytes, mime: str, ext: str) -> dict:
    from ..compliance import risk
    from .assistance import store_file
    doc, reused = await store_file(user["id"], label, data, mime, ext, claim_id=claim["id"])
    claim = await _save(claims, claim, {"documents": int(claim.get("documents") or 0) + 1})
    if reused:
        risk.RULES.setdefault("insurance.duplicate_document",
                              {"severity": "high", "title": "Claim document already used by another member"})
        await risk.raise_flag("insurance.duplicate_document", user_id=user["id"], subject_type="insurance_claim",
                              subject_id=claim["id"], detail={"other_uses": len(reused)},
                              dedupe=f"insurance.duplicate_document:{claim['id']}")
    await audit.record(_actor(user), "insurance.claim_document_added", "assistance_document", doc["id"],
                       user_id=user["id"], detail={"claim": claim["id"], "size": len(data), "mime": mime})
    return claim


async def add_claim_document(user: dict, claim_id: str, label: str, data: bytes) -> dict:
    """Add a supporting file to a claim while the insurer hasn't decided it."""
    claim = await claims.get(claim_id, user_id=user["id"])
    if claim is None:
        raise InsuranceError("Claim not found.", 404)
    if claim["status"] not in ("unavailable", "submitted", "under_review"):
        raise InsuranceError("The insurer has decided this claim. Send anything new to the insurer directly.", 409)
    if int(claim.get("documents") or 0) >= MAX_CLAIM_DOCS:
        raise InsuranceError(f"At most {MAX_CLAIM_DOCS} documents per claim.", 409)
    clean, mime, ext = _check_claim_file(label, data)
    await _attach(user, claim, clean, data, mime, ext)
    return {"claim": claim_id, "documents": await claim_documents(claim_id)}


async def claim_documents(claim_id: str) -> list[dict]:
    from .store import assistance_documents
    return [{k: v for k, v in d.items() if k != "data"}
            for d in await assistance_documents.find({"claim_id": claim_id}, limit=20)]


async def send_claim(claim: dict, enr: dict | None = None) -> dict:
    if claim["status"] != "unavailable":
        return claim
    enr = enr or await enrollments.get(claim["enrollment_id"])
    partner = await registry.get(claim["partner"])
    adapter = registry.adapter(partner)
    payload = {"kind": claim["kind"], "incident_date": claim["incident_date"], "amount_cents": claim["amount_cents"]}
    try:
        result = await registry.call(partner, "submit_claim", lambda: adapter.submit_claim(
            enr["provider_ref"], payload, f"claim:{claim['id']}"), idem=f"claim:{claim['id']}",
            user_id=claim["user_id"], summary={"claim": claim["id"]})
    except PartnerUnavailable:
        return claim      # the job resends with the same key
    except PartnerRefused as exc:
        return await _save(claims, claim, {"status": "closed", "decision": "not_accepted", "note": str(exc)[:300]})
    out = await _save(claims, claim, {"status": "submitted", "partner_claim_ref": result["reference"]})
    await _tell(claim["user_id"], "Claim sent to the insurer", f"{claim['partner_name']} received your claim "
                f"({result['reference']}). The insurer reviews it and decides.")
    return out


async def apply_claim_update(claim: dict, *, status: str, decision: str = "", insurer_paid_cents: int = 0,
                             note: str = "", occurred_at: str | None = None) -> dict:
    if occurred_at and claim.get("last_event_at") and str(occurred_at) < str(claim["last_event_at"]):
        return claim
    if status not in ("under_review", "decided", "closed"):
        return claim
    order = {"unavailable": 0, "submitted": 1, "under_review": 2, "decided": 3, "closed": 4}
    if order.get(status, 0) < order.get(claim["status"], 0):
        return claim
    fields = {"status": status, "note": note[:300], **({"last_event_at": occurred_at} if occurred_at else {})}
    if decision in ("approved", "partially_approved", "denied"):
        fields.update(decision=decision, insurer_paid_cents=max(0, int(insurer_paid_cents or 0)))
    out = await _save(claims, claim, fields)
    if status == "decided":
        await _tell(claim["user_id"], "The insurer decided your claim",
                    f"{claim['partner_name']}: {decision.replace('_', ' ') or 'decision recorded'}. The insurer pays any "
                    "approved amount directly.")
    return out


# ------------------------------------------------------------------------------------------- notices (scheduled pass)
PREMIUM_NOTICE_DAYS = 3


async def _alert_once(user_id: str, dedupe: str, kind: str, severity: str, title: str, body: str) -> bool:
    from .store import alerts
    try:
        await alerts.insert({"user_id": user_id, "dedupe": dedupe, "kind": kind, "severity": severity, "title": title,
                             "body": body, "read": False})
    except records.Conflict:
        return False
    await _tell(user_id, title, body, "warning" if severity == "high" else "info")
    return True


async def renewal_notices(on: date | None = None) -> dict:
    """Tell a member once, RENEWAL_NOTICE_DAYS before their policy's renewal date. Whether it renews, and on what terms,
    is the insurer's: the notice never says the cover continues."""
    on = on or today()
    sent = 0
    for enr in await enrollments.find({"status": "active"}, limit=5000):
        renewal = _day(enr.get("renewal_date") or enr.get("expires_on"))
        if renewal is None or not on <= renewal <= on + timedelta(days=RENEWAL_NOTICE_DAYS):
            continue
        if enr.get("renewal_noticed") == renewal.isoformat():
            continue
        body = (f"{enr['product_name']} from {enr['partner_name']} is due to renew on {renewal:%b %d, %Y}. The insurer "
                "decides the renewal and its terms; you'll see it here once the insurer confirms. To stop it, cancel "
                "before that date.")
        if await _alert_once(enr["user_id"], f"renewal:{enr['id']}:{renewal.isoformat()}", "renewal", "medium",
                             "Policy renewal coming up", body):
            sent += 1
        await _save(enrollments, enr, {"renewal_noticed": renewal.isoformat()})
    return {"renewalNotices": sent}


def _premium_due(enr: dict, period: str) -> date:
    """An agency-billed premium for `period` is due on the policy's monthly anniversary day (capped at the 28th)."""
    effective = _day(enr.get("effective_date")) or today()
    year, month = map(int, period.split("-"))
    return date(year, month, min(effective.day, 28))


async def premium_reminders(on: date | None = None) -> dict:
    """Agency-billed policies (AutoGig collects the premium for the carrier): one reminder before this month's premium
    is due and one when it is overdue. What happens after that (grace period, lapse) is the insurer's rule."""
    on = on or today()
    period = f"{on.year:04d}-{on.month:02d}"
    counts = {"premiumDue": 0, "premiumOverdue": 0}
    for enr in await enrollments.find({"status": "active", "premium_collection": "agency_bill"}, limit=5000):
        if not coverage_state(enr, on)["covered"] or str(enr.get("effective_date") or "")[:7] > period:
            continue
        if await premiums.find_one({"enrollment_id": enr["id"], "period": period}):
            continue
        due = _premium_due(enr, period)
        amount = f"${int(enr['premium_cents']) / 100:,.2f}"
        if due - timedelta(days=PREMIUM_NOTICE_DAYS) <= on <= due:
            if await _alert_once(enr["user_id"], f"premium_due:{enr['id']}:{period}", "premium_due", "medium",
                                 "Premium due soon", f"{amount} for {enr['product_name']} ({period}) is due on "
                                 f"{due:%b %d}. Pay it in Protection & Benefits."):
                counts["premiumDue"] += 1
        elif on > due:
            if await _alert_once(enr["user_id"], f"premium_overdue:{enr['id']}:{period}", "premium_overdue", "high",
                                 "Premium overdue", f"{amount} for {enr['product_name']} ({period}) was due on "
                                 f"{due:%b %d}. {enr['partner_name']}'s terms decide any grace period and when an unpaid "
                                 "policy lapses."):
                counts["premiumOverdue"] += 1
    return counts


# --------------------------------------------------------------------------------------------------------- views
async def member_records(user_id: str) -> dict:
    enrs = await enrollments.find({"user_id": user_id}, limit=200)
    mine = fieldcrypt.open_rows(await claims.find({"user_id": user_id}, limit=200), "description")
    for claim in mine:
        claim["files"] = [{k: d.get(k) for k in ("id", "label", "mime", "size")} for d in await claim_documents(claim["id"])
                          if d["user_id"] == user_id] if claim.get("documents") else []
    return {
        "quotes": [q for q in await quotes.find({"user_id": user_id}, limit=100)],
        "enrollments": [{**e, "coverage_state": coverage_state(e)} for e in enrs],
        "claims": mine,
        "documents": await documents.find({"user_id": user_id}, limit=200),
        "premiums": await premiums.find({"user_id": user_id}, limit=500),
    }


async def download_claim_file(user_id: str, doc_id: str) -> tuple[str, str, bytes]:
    """A file the member attached to their own claim: (name, type, bytes). Anyone else's reads as not found."""
    from .store import assistance_documents
    doc = await assistance_documents.get(doc_id, user_id=user_id)
    if doc is None or not doc.get("claim_id"):
        raise InsuranceError("Document not found.", 404)
    return f"claim-document-{doc['id'][:8]}.{doc['ext']}", doc["mime"], fieldcrypt.open_bytes(doc.get("data"))


async def download(user_id: str, doc_id: str) -> tuple[str, bytes]:
    doc = await documents.get(doc_id, user_id=user_id)
    if doc is None:
        raise InsuranceError("Document not found.", 404)
    enr = await enrollments.get(doc["enrollment_id"])
    partner = await registry.get(doc["partner"])
    adapter = registry.adapter(partner)
    try:
        name, body = await adapter.document(enr["provider_ref"], doc["partner_doc_ref"])
    except PartnerUnavailable:
        raise InsuranceError("The insurer's document service didn't answer. Try again.", 503)
    except PartnerRefused as exc:
        raise InsuranceError(str(exc), 404)
    return name, body
