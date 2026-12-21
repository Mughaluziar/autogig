"""Insurance partner portal logic. SIMULATED/INERT: no purchase, premium, policy or payout exists here.

Every figure (coverage, limits, prices) is entered by a provider and approved by staff, or entered by staff for a plan;
nothing is defaulted. Unverified (not approved) providers cannot publish products and never see customer information.
"""
import hashlib
import json
import re

from .. import db, records
from ..compliance import audit
from ..protection import catalog, entitlements as plan_ent, fieldcrypt
from ..protection.assistance import AssistanceError, check_file
from . import store

MAX_DOCS = 10
MAX_PRODUCTS = 50
MAX_TEXT = 4000
NOTICE = ("Simulated: AutoGig is not an insurer. Nothing here is active coverage, a quote, a premium or a guaranteed "
          "payout. Applications and expressions of interest are passed to the provider, who decides under its licence.")
MODE = {"simulated": True, "mode": "simulated", "notice": NOTICE}
_PROMISE = re.compile(r"guarante|risk[- ]free|100\s*%\s*(payout|covered|approval)|always paid|instant(ly)? covered", re.I)


class InsurerError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _txt(value, label: str, *, required=True, limit=MAX_TEXT) -> str:
    value = " ".join(str(value or "").split()) if limit <= 300 else str(value or "").strip()
    if required and not value:
        raise InsurerError(f"{label} is required.")
    if len(value) > limit:
        raise InsurerError(f"{label} is too long (max {limit} characters).")
    if _PROMISE.search(value):
        raise InsurerError(f"{label}: wording that promises guaranteed payouts or coverage isn't allowed.")
    return value


def _actor(user: dict) -> dict:
    return {"id": user["id"], "email": user.get("email", ""), "kind": "staff" if user.get("permissions") else "user"}


# ------------------------------------------------------------------------------------------------ provider
def provider_view(p: dict | None) -> dict | None:
    return None if p is None else {k: v for k, v in p.items() if k != "user_id"}


async def my_provider(user: dict) -> dict | None:
    return await store.providers.find_one({"user_id": user["id"]})


async def approved_provider(user: dict) -> dict:
    """The caller's provider, only when staff approved it. Everything that touches products' publication or customer
    information goes through here."""
    p = await my_provider(user)
    if not p:
        raise InsurerError("Submit your company profile first.", 409)
    if p["status"] != "approved":
        raise InsurerError(f"Your provider account is {p['status']}; this needs an approved provider.", 403)
    return p


_MATERIAL = ("legal_name", "country", "license_number", "license_authority")


async def save_profile(user: dict, body: dict) -> dict:
    fields = {"legal_name": _txt(body.get("legal_name"), "Legal name", limit=200),
              "country": _txt(body.get("country"), "Country", limit=2).upper(),
              "license_number": _txt(body.get("license_number"), "Licence number", limit=80),
              "license_authority": _txt(body.get("license_authority"), "Licensing authority", limit=160),
              "contact_name": _txt(body.get("contact_name"), "Contact name", limit=120),
              "contact_email": _txt(body.get("contact_email"), "Contact email", limit=200),
              "website": _txt(body.get("website"), "Website", required=False, limit=200),
              "description": _txt(body.get("description"), "Company description", required=False, limit=1500)}
    if len(fields["country"]) != 2 or "@" not in fields["contact_email"]:
        raise InsurerError("Use a two-letter country code and a valid contact email.")
    if fields["website"] and not fields["website"].startswith(("https://", "http://")):
        raise InsurerError("The website must start with https://")
    p = await my_provider(user)
    if p is None:
        p = await store.providers.insert({"user_id": user["id"], **fields, "status": "pending", "status_reason": "",
                                          "decided_by": None, "decided_at": None})
        await audit.record(_actor(user), "insurer.registered", "insurer_provider", p["id"], user_id=user["id"],
                           detail={"country": fields["country"]})
        return p
    update = dict(fields)
    if p["status"] in ("approved", "suspended") and any(fields[k] != p[k] for k in _MATERIAL):
        # Changing who the company is or its licence ends the verification: back to review (products stop being listed).
        update.update(status="pending", status_reason="Company or licence details changed; re-verification required.")
    if p["status"] == "rejected":
        update.update(status="pending", status_reason="Resubmitted after rejection.")
    new = await store.providers.update(p["id"], update, expect_version=p["version"])
    if new is None:
        raise InsurerError("Your profile changed in another tab; reload and retry.", 409)
    if new["status"] != p["status"]:
        await audit.record(_actor(user), "insurer.resubmitted", "insurer_provider", p["id"], user_id=user["id"],
                           detail={"from": p["status"]})
    return new


async def add_document(user: dict, kind: str, label: str, data: bytes) -> dict:
    p = await my_provider(user)
    if not p:
        raise InsurerError("Submit your company profile first.", 409)
    if kind not in store.DOC_KINDS:
        raise InsurerError(f"Document kind must be one of {', '.join(store.DOC_KINDS)}.")
    try:
        label, mime, ext = check_file(label, data)
    except AssistanceError as exc:
        raise InsurerError(str(exc), exc.status) from exc
    if await store.documents.count({"provider_id": p["id"]}) >= MAX_DOCS:
        raise InsurerError(f"At most {MAX_DOCS} documents.", 409)
    doc = await store.documents.insert({
        "provider_id": p["id"], "user_id": user["id"], "kind": kind, "label": label, "mime": mime, "ext": ext,
        "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "data": fieldcrypt.seal_bytes(data),
        "encrypted": fieldcrypt.available(), "status": "pending", "review_note": ""})
    await audit.record(_actor(user), "insurer.document_added", "insurer_document", doc["id"], user_id=user["id"],
                       detail={"kind": kind, "size": len(data)})
    return {k: v for k, v in doc.items() if k != "data"}


async def list_documents(provider_id: str) -> list[dict]:
    return [{k: v for k, v in d.items() if k != "data"}
            for d in await store.documents.find({"provider_id": provider_id}, limit=50)]


async def get_document_file(doc_id: str, *, user: dict | None, staff: bool) -> tuple[bytes, str, str]:
    d = await store.documents.get(doc_id)
    if not d or (not staff and (user is None or d["user_id"] != user["id"])):
        raise InsurerError("Document not found.", 404)
    return fieldcrypt.open_bytes(d["data"]), d["mime"], f"{d['id']}.{d['ext']}"


# ------------------------------------------------------------------------------------------------ admin: providers
async def decide_provider(staff: dict, provider_id: str, decision: str, reason: str) -> dict:
    p = await store.providers.get(provider_id)
    if not p:
        raise InsurerError("Provider not found.", 404)
    allowed = {"approve": ("pending", "suspended"), "reject": ("pending",), "suspend": ("approved",)}
    if decision not in allowed:
        raise InsurerError("Decision must be approve, reject or suspend.")
    if p["status"] not in allowed[decision]:
        raise InsurerError(f"A {p['status']} provider can't be {decision}d.", 409)
    reason = _txt(reason, "Reason", required=decision != "approve", limit=500)
    if decision == "approve":
        docs = await store.documents.find({"provider_id": p["id"]}, limit=50)
        if not any(d["kind"] == "license" and d["status"] == "accepted" for d in docs):
            raise InsurerError("Accept at least one licence document before approving the provider.", 409)
    status = {"approve": "approved", "reject": "rejected", "suspend": "suspended"}[decision]
    new = await store.providers.update(p["id"], {"status": status, "status_reason": reason,
                                                 "decided_by": staff["id"], "decided_at": records.now()},
                                       expect_version=p["version"])
    if new is None:
        raise InsurerError("This provider changed; reload and retry.", 409)
    if status != "approved":
        for prod in await store.products.find({"provider_id": p["id"], "published": True}, limit=500):
            await store.products.update(prod["id"], {"published": False}, expect_version=prod["version"])
    await audit.record(_actor(staff), f"insurer.provider_{status}", "insurer_provider", p["id"], user_id=p["user_id"],
                       detail={"from": p["status"], "reason": reason})
    return new


async def review_document(staff: dict, doc_id: str, accept: bool, note: str) -> dict:
    d = await store.documents.get(doc_id)
    if not d:
        raise InsurerError("Document not found.", 404)
    note = _txt(note, "Note", required=not accept, limit=500)
    new = await store.documents.update(d["id"], {"status": "accepted" if accept else "rejected", "review_note": note},
                                       expect_version=d["version"])
    if new is None:
        raise InsurerError("This document changed; reload and retry.", 409)
    await audit.record(_actor(staff), "insurer.document_reviewed", "insurer_document", d["id"], user_id=d["user_id"],
                       detail={"accepted": accept, "note": note})
    return {k: v for k, v in new.items() if k != "data"}


# ------------------------------------------------------------------------------------------------ products
FIELD_TYPES = ("text", "number", "date", "yes_no", "choice")
_CONTENT = ("name", "category", "description", "coverage", "eligibility", "exclusions", "pricing", "currency",
            "required_fields")


def _clean_product(body: dict) -> dict:
    cat = body.get("category")
    if cat not in catalog.CATEGORIES:
        raise InsurerError(f"Category must be one of {', '.join(catalog.CATEGORIES)}.")
    cov = body.get("coverage") or {}
    items = []
    for it in (cov.get("items") or [])[:30]:
        items.append({"label": _txt(it.get("label"), "Coverage item label", limit=120),
                      "detail": _txt(it.get("detail"), "Coverage item detail", required=False, limit=500),
                      "limit": _txt(it.get("limit"), "Coverage item limit", required=False, limit=120)})
    elig = body.get("eligibility") or {}
    for k in ("min_age", "max_age"):
        if elig.get(k) is not None and not (isinstance(elig[k], int) and 0 <= elig[k] <= 120):
            raise InsurerError("Ages must be whole numbers between 0 and 120.")
    pr = body.get("pricing") or {}
    amount = pr.get("amount_cents")
    if amount is not None and (isinstance(amount, bool) or not isinstance(amount, int) or amount < 0):
        raise InsurerError("Pricing amount must be a non-negative whole number of cents, or null.")
    model = pr.get("model") or "quote_based"
    if model not in ("flat", "per_period", "percentage", "quote_based"):
        raise InsurerError("Pricing model must be flat, per_period, percentage or quote_based.")
    fields = []
    for f in (body.get("required_fields") or [])[:20]:
        key = str(f.get("key") or "")
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,39}", key) or f.get("type", "text") not in FIELD_TYPES:
            raise InsurerError("Each application field needs a key (a-z, 0-9, _) and a valid type.")
        fields.append({"key": key, "label": _txt(f.get("label"), "Field label", limit=120), "type": f.get("type", "text"),
                       "required": bool(f.get("required", True)),
                       "choices": [str(c)[:60] for c in (f.get("choices") or [])[:20]]})
    return {"name": _txt(body.get("name"), "Product name", limit=120), "category": cat,
            "description": _txt(body.get("description"), "Description", limit=2000),
            "coverage": {"summary": _txt(cov.get("summary"), "Coverage summary", required=False, limit=2000),
                         "items": items},
            "eligibility": {"min_age": elig.get("min_age"), "max_age": elig.get("max_age"),
                            "countries": [str(c).upper()[:2] for c in (elig.get("countries") or [])[:60]],
                            "roles": [r for r in (elig.get("roles") or []) if r in ("admin", "freelancer")],
                            "text": _txt(elig.get("text"), "Eligibility text", required=False, limit=1500)},
            "exclusions": [_txt(e, "Exclusion", limit=500) for e in (body.get("exclusions") or [])[:40]],
            "pricing": {"model": model, "amount_cents": amount,
                        "period": pr.get("period") if pr.get("period") in (None, "month", "year", "one_time") else None,
                        "note": _txt(pr.get("note"), "Pricing note", required=False, limit=500)},
            "currency": _txt(body.get("currency") or "USD", "Currency", limit=3).upper(),
            "required_fields": fields}


async def create_product(user: dict, body: dict) -> dict:
    p = await my_provider(user)
    if not p:
        raise InsurerError("Submit your company profile first.", 409)
    if await store.products.count({"provider_id": p["id"]}) >= MAX_PRODUCTS:
        raise InsurerError("Product limit reached.", 409)
    prod = await store.products.insert({**_clean_product(body), "provider_id": p["id"], "user_id": user["id"],
                                        "status": "draft", "published": False, "revision": 1, "review_note": "",
                                        "approved_revision": None})
    await audit.record(_actor(user), "insurer.product_created", "insurer_product", prod["id"], user_id=user["id"])
    return prod


async def own_product(user: dict, product_id: str) -> dict:
    prod = await store.products.get(product_id)
    if not prod or prod["user_id"] != user["id"]:
        raise InsurerError("Product not found.", 404)
    return prod


async def edit_product(user: dict, product_id: str, body: dict) -> dict:
    prod = await own_product(user, product_id)
    if prod["status"] == "in_review":
        raise InsurerError("This product is in review; wait for the decision.", 409)
    update = {**_clean_product({**{k: prod[k] for k in _CONTENT}, **body}), "revision": prod["revision"] + 1}
    if prod["status"] in ("approved", "rejected", "suspended"):
        # An edit voids the approval: back to draft, unpublished, and it must be submitted and approved again.
        update.update(status="draft", published=False)
    new = await store.products.update(prod["id"], update, expect_version=prod["version"])
    if new is None:
        raise InsurerError("This product changed; reload and retry.", 409)
    await audit.record(_actor(user), "insurer.product_edited", "insurer_product", prod["id"], user_id=user["id"],
                       detail={"revision": new["revision"], "was": prod["status"]})
    return new


async def submit_product(user: dict, product_id: str) -> dict:
    prod = await own_product(user, product_id)
    if prod["status"] != "draft":
        raise InsurerError(f"A {prod['status']} product can't be submitted.", 409)
    if not (await my_provider(user)):
        raise InsurerError("Submit your company profile first.", 409)
    new = await store.products.update(prod["id"], {"status": "in_review", "review_note": ""}, expect_version=prod["version"])
    if new is None:
        raise InsurerError("This product changed; reload and retry.", 409)
    await audit.record(_actor(user), "insurer.product_submitted", "insurer_product", prod["id"], user_id=user["id"],
                       detail={"revision": prod["revision"]})
    return new


async def set_published(user: dict, product_id: str, publish: bool) -> dict:
    prod = await own_product(user, product_id)
    if publish:
        await approved_provider(user)
        if prod["status"] != "approved":
            raise InsurerError("Only an approved product can be published.", 409)
    new = await store.products.update(prod["id"], {"published": publish}, expect_version=prod["version"])
    if new is None:
        raise InsurerError("This product changed; reload and retry.", 409)
    await audit.record(_actor(user), "insurer.product_published" if publish else "insurer.product_unpublished",
                       "insurer_product", prod["id"], user_id=user["id"])
    return new


async def decide_product(staff: dict, product_id: str, decision: str, note: str) -> dict:
    prod = await store.products.get(product_id)
    if not prod:
        raise InsurerError("Product not found.", 404)
    if decision not in ("approve", "reject", "suspend"):
        raise InsurerError("Decision must be approve, reject or suspend.")
    if decision == "suspend":
        if prod["status"] != "approved":
            raise InsurerError("Only an approved product can be suspended.", 409)
    elif prod["status"] != "in_review":
        raise InsurerError("Only a product in review can be decided.", 409)
    note = _txt(note, "Reason", required=decision != "approve", limit=500)
    status = {"approve": "approved", "reject": "rejected", "suspend": "suspended"}[decision]
    upd = {"status": status, "review_note": note, "published": False,
           "approved_revision": prod["revision"] if status == "approved" else prod.get("approved_revision")}
    new = await store.products.update(prod["id"], upd, expect_version=prod["version"])
    if new is None:
        raise InsurerError("This product changed; reload and retry.", 409)
    await audit.record(_actor(staff), f"insurer.product_{status}", "insurer_product", prod["id"], user_id=prod["user_id"],
                       detail={"revision": prod["revision"], "note": note})
    return new


# ------------------------------------------------------------------------------------------------ entitlements
ENT_FIELDS = ("enabled", "eligible_categories", "eligible_product_ids", "addon_product_ids", "coverage_limits",
              "application_requirements", "notes")


def _ent_clean(body: dict) -> dict:
    cats = [c for c in body.get("eligible_categories") or []]
    if any(c not in catalog.CATEGORIES for c in cats):
        raise InsurerError("Unknown category in eligible_categories.")
    limits = {}
    for k, v in (body.get("coverage_limits") or {}).items():
        if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 0):
            raise InsurerError("Coverage limits are whole cents (admin-entered) or null.")
        limits[_txt(k, "Limit name", limit=60)] = v
    return {"enabled": bool(body.get("enabled", False)), "eligible_categories": cats,
            "eligible_product_ids": [str(i)[:64] for i in body.get("eligible_product_ids") or []][:200],
            "addon_product_ids": [str(i)[:64] for i in body.get("addon_product_ids") or []][:50],
            "coverage_limits": limits,
            "application_requirements": [_txt(r, "Requirement", limit=300) for r in body.get("application_requirements") or []][:30],
            "notes": _txt(body.get("notes"), "Notes", required=False, limit=1000)}


async def set_entitlement(staff: dict, plan: str, body: dict) -> dict:
    if plan not in plan_ent.ORDER:
        raise InsurerError("Unknown plan.", 404)
    fields = _ent_clean(body) | {"updated_by": staff["id"]}
    row = await store.entitlements.find_one({"plan": plan})
    row = (await store.entitlements.update(row["id"], fields, expect_version=row["version"])) if row \
        else await store.entitlements.insert({"plan": plan, **fields})
    if row is None:
        raise InsurerError("Changed by someone else; reload and retry.", 409)
    await audit.record(_actor(staff), "insurer.entitlement_set", "insurer_entitlement", row["id"],
                       detail={"plan": plan, "enabled": row["enabled"]})
    return row


async def all_entitlements() -> list[dict]:
    rows = {r["plan"]: r for r in await store.entitlements.find({}, limit=10)}
    return [rows.get(p) or {"plan": p, "enabled": False, "eligible_categories": [], "eligible_product_ids": [],
                            "addon_product_ids": [], "coverage_limits": {}, "application_requirements": [], "notes": "",
                            "configured": False} for p in plan_ent.ORDER]


def _eligible(ent: dict, prod: dict) -> bool:
    return bool(ent.get("enabled")) and (prod["id"] in ent["eligible_product_ids"] or prod["category"] in ent["eligible_categories"])


# ------------------------------------------------------------------------------------------------ customers
async def _listed(prod: dict) -> dict | None:
    """The product with a plain provider profile, or None unless it is approved, published and its provider approved."""
    if prod["status"] != "approved" or not prod["published"]:
        return None
    p = await store.providers.get(prod["provider_id"])
    if not p or p["status"] != "approved":
        return None
    return {**{k: v for k, v in prod.items() if k not in ("user_id", "version", "review_note")},
            "provider": {"id": p["id"], "name": p["legal_name"], "country": p["country"], "website": p["website"],
                         "description": p["description"], "licenseAuthority": p["license_authority"],
                         "licenseNumber": p["license_number"], "verified": True}}


async def _eligibility(user: dict, prod: dict, plan: str) -> dict:
    ent = next(e for e in await all_entitlements() if e["plan"] == plan)
    reasons = []
    el = prod["eligibility"]
    if el["roles"] and user["role"] not in el["roles"]:
        reasons.append("This product isn't offered to your account type.")
    if not _eligible(ent, prod):
        reasons.append("Your plan doesn't include this product (staff configure plan entitlements).")
    return {"plan": plan, "eligibleToApply": not reasons, "reasons": reasons,
            "canExpressInterest": not reasons or all("account type" not in r for r in reasons),
            "requirements": ent.get("application_requirements", [])}


async def list_products(user: dict, category: str | None) -> list[dict]:
    plan = await plan_ent.plan_of(user["id"])
    out = []
    q = {"status": "approved", "published": True} | ({"category": category} if category else {})
    for prod in await store.products.find(q, limit=200):
        item = await _listed(prod)
        if item:
            out.append({**item, "eligibility_check": await _eligibility(user, prod, plan), **MODE})
    return out


async def get_product(user: dict, product_id: str) -> dict:
    prod = await store.products.get(product_id)
    item = await _listed(prod) if prod else None
    if not item:
        raise InsurerError("Product not found.", 404)
    try:
        await store.views.insert({"product_id": product_id, "user_id": user["id"], "day": records.now().strftime("%Y-%m-%d"),
                                  "provider_id": prod["provider_id"]})
    except records.Conflict:
        pass
    return {**item, "eligibility_check": await _eligibility(user, prod, await plan_ent.plan_of(user["id"])), **MODE}


async def my_entitlements(user: dict) -> dict:
    plan = await plan_ent.plan_of(user["id"])
    return {"plan": plan, "tier": plan_ent.TIERS[plan], "entitlement": next(e for e in await all_entitlements() if e["plan"] == plan),
            "plans": [{"plan": e["plan"], "enabled": e["enabled"], "categories": e["eligible_categories"],
                       "addonProductIds": e["addon_product_ids"], "coverageLimits": e["coverage_limits"]}
                      for e in await all_entitlements()], **MODE}


def _answers_check(prod: dict, answers: dict) -> dict:
    clean = {}
    for f in prod["required_fields"]:
        v = answers.get(f["key"])
        if v in (None, "") and f["required"]:
            raise InsurerError(f"'{f['label']}' is required.")
        if v not in (None, ""):
            if f["type"] == "number" and (isinstance(v, bool) or not isinstance(v, (int, float))):
                raise InsurerError(f"'{f['label']}' must be a number.")
            if f["type"] == "yes_no" and not isinstance(v, bool):
                raise InsurerError(f"'{f['label']}' must be yes or no.")
            if f["type"] == "choice" and v not in f["choices"]:
                raise InsurerError(f"'{f['label']}' must be one of the listed choices.")
            clean[f["key"]] = v if not isinstance(v, str) else v[:500]
    return clean


def _app_out(a: dict, *, provider_side=False, answers=True) -> dict:
    out = {k: v for k, v in a.items() if k not in ("user_id", "open", "answers", "version")}
    if answers:
        out["answers"] = json.loads(fieldcrypt.open_text(a["answers"]) or "{}")
    return {**out, **MODE}


async def apply(user: dict, product_id: str, kind: str, answers: dict, consent: bool) -> dict:
    if user["role"] not in ("admin", "freelancer"):
        raise InsurerError("Only agency and freelancer accounts can apply.", 403)
    if kind not in ("application", "interest"):
        raise InsurerError("kind must be application or interest.")
    if not consent:
        raise InsurerError("Agree to share your answers with this provider to continue.", 428)
    prod = await store.products.get(product_id)
    if not prod or not await _listed(prod):
        raise InsurerError("Product not found.", 404)
    check = await _eligibility(user, prod, await plan_ent.plan_of(user["id"]))
    if kind == "application" and not check["eligibleToApply"]:
        raise InsurerError(" ".join(check["reasons"]), 403)
    if kind == "interest" and not check["canExpressInterest"]:
        raise InsurerError(" ".join(check["reasons"]), 403)
    clean = _answers_check(prod, answers or {}) if kind == "application" else {}
    try:
        a = await store.applications.insert({
            "user_id": user["id"], "user_role": user["role"], "applicant_name": (await db.find_user(user["email"]) or {}).get("name", ""),
            "provider_id": prod["provider_id"], "product_id": prod["id"], "product_name": prod["name"],
            "product_revision": prod["revision"], "kind": kind, "status": "submitted", "open": True,
            "answers": fieldcrypt.seal_text(json.dumps(clean)), "consent_share": True,
            "history": [{"status": "submitted", "at": records.now().isoformat(), "by": "customer"}], "simulated": True})
    except records.Conflict as exc:
        raise InsurerError(str(exc), 409) from exc
    await audit.record(user, "insurer.application_submitted", "insurer_application", a["id"], user_id=user["id"],
                       detail={"kind": kind, "product": prod["id"]})
    return _app_out(a)


async def my_applications(user: dict) -> list[dict]:
    return [_app_out(a) for a in await store.applications.find({"user_id": user["id"]}, limit=100)]


async def _my_app(user: dict, app_id: str) -> dict:
    a = await store.applications.get(app_id, user_id=user["id"])
    if not a:
        raise InsurerError("Application not found.", 404)
    return a


async def get_application(user: dict, app_id: str) -> dict:
    return _app_out(await _my_app(user, app_id))


async def _move(a: dict, status: str, by: str) -> dict:
    new = await store.applications.update(a["id"], {
        "status": status, "open": status in store.OPEN_APPLICATION,
        "history": a["history"] + [{"status": status, "at": records.now().isoformat(), "by": by}]}, expect_version=a["version"])
    if new is None:
        raise InsurerError("This application changed; reload and retry.", 409)
    return new


async def withdraw(user: dict, app_id: str) -> dict:
    a = await _my_app(user, app_id)
    if a["status"] in ("withdrawn", "declined"):
        raise InsurerError("This application is already closed.", 409)
    new = await _move(a, "withdrawn", "customer")
    await audit.record(user, "insurer.application_withdrawn", "insurer_application", a["id"], user_id=user["id"])
    return _app_out(new)


async def _thread_access(app: dict) -> None:
    if app["status"] in ("withdrawn", "declined"):
        raise InsurerError("This application is closed; messages are disabled.", 409)


async def post_message(app: dict, sender: str, body: str) -> dict:
    await _thread_access(app)
    text = _txt(body, "Message", limit=2000)
    if await store.messages.count({"application_id": app["id"]}) >= 200:
        raise InsurerError("Message limit reached for this application.", 409)
    m = await store.messages.insert({"application_id": app["id"], "user_id": app["user_id"], "provider_id": app["provider_id"],
                                     "sender": sender, "body": fieldcrypt.seal_text(text)})
    return {"id": m["id"], "sender": sender, "body": text, "createdAt": m["created_at"], **MODE}


async def list_messages(app: dict) -> list[dict]:
    rows = await store.messages.find({"application_id": app["id"]}, limit=200, descending=False)
    return [{"id": m["id"], "sender": m["sender"], "body": fieldcrypt.open_text(m["body"]), "createdAt": m["created_at"]}
            for m in rows]


async def customer_app(user: dict, app_id: str) -> dict:
    return await _my_app(user, app_id)


# ------------------------------------------------------------------------------------------------ provider side
async def provider_applications(user: dict, status: str | None) -> list[dict]:
    p = await approved_provider(user)
    q = {"provider_id": p["id"]} | ({"status": status} if status else {})
    return [_provider_app(a) for a in await store.applications.find(q, limit=200)]


def _provider_app(a: dict) -> dict:
    out = _app_out(a)
    out["applicant"] = {"name": a.get("applicant_name", ""), "role": "agency" if a["user_role"] == "admin" else "freelancer"}
    return {k: v for k, v in out.items() if k not in ("applicant_name", "user_role")}


async def provider_app(user: dict, app_id: str) -> dict:
    p = await approved_provider(user)
    a = await store.applications.get(app_id)
    if not a or a["provider_id"] != p["id"]:
        raise InsurerError("Application not found.", 404)
    return a


async def decide_application(user: dict, app_id: str, status: str, note: str) -> dict:
    a = await provider_app(user, app_id)
    if status not in ("under_review", "info_requested", "approved", "declined"):
        raise InsurerError("Status must be under_review, info_requested, approved or declined.")
    if a["status"] in ("withdrawn", "declined"):
        raise InsurerError("This application is closed.", 409)
    new = await _move(a, status, "provider")
    await audit.record(_actor(user), "insurer.application_decided", "insurer_application", a["id"], user_id=a["user_id"],
                       detail={"status": status})
    if note:
        await post_message(new, "provider", note)
    return _provider_app(new)


async def provider_claims(user: dict) -> list[dict]:
    """Claims that carry one of this provider's product ids (a claim filed on a simulated partner policy never does)."""
    p = await approved_provider(user)
    ids = [x["id"] for x in await store.products.find({"provider_id": p["id"]}, limit=100)]
    from ..protection.store import claims
    rows = [c for c in await claims.find({}, limit=500) if c.get("provider_product_id") in ids]
    return [{"id": c["id"], "productId": c["provider_product_id"], "status": c["status"], "createdAt": c["created_at"],
             "amountCents": c.get("amount_cents"), **MODE} for c in rows]


async def analytics(user: dict) -> dict:
    p = await approved_provider(user)
    prods = await store.products.find({"provider_id": p["id"]}, limit=100)
    claim_rows = await provider_claims(user)
    rows = []
    for prod in prods:
        apps = await store.applications.find({"product_id": prod["id"]}, limit=1000)
        rows.append({"productId": prod["id"], "name": prod["name"], "status": prod["status"], "published": prod["published"],
                     "views": await store.views.count({"product_id": prod["id"]}),
                     "applications": sum(1 for a in apps if a["kind"] == "application"),
                     "interests": sum(1 for a in apps if a["kind"] == "interest"),
                     "byStatus": {s: sum(1 for a in apps if a["status"] == s) for s in store.APPLICATION_STATUSES},
                     "claims": sum(1 for c in claim_rows if c["productId"] == prod["id"])})
    total = {k: sum(r[k] for r in rows) for k in ("views", "applications", "interests", "claims")}
    return {"products": rows, "totals": total, **MODE}


# ------------------------------------------------------------------------------------------------ admin overview
async def queues() -> dict:
    prov = await store.providers.find({}, limit=500)
    docs = await store.documents.find({"status": "pending"}, limit=200)
    prods = await store.products.find({"status": "in_review"}, limit=200)
    apps = await store.applications.find({}, limit=500)
    return {"providers": [provider_view(p) for p in prov if p["status"] == "pending"],
            "providerCounts": {s: sum(1 for p in prov if p["status"] == s) for s in store.PROVIDER_STATUSES},
            "documents": [{k: v for k, v in d.items() if k != "data"} for d in docs],
            "products": prods,
            "applications": {"total": len(apps), "byStatus": {s: sum(1 for a in apps if a["status"] == s)
                                                              for s in store.APPLICATION_STATUSES},
                             "recent": [{k: a[k] for k in ("id", "provider_id", "product_id", "product_name", "kind", "status", "created_at")}
                                        for a in apps[:50]]}, **MODE}
