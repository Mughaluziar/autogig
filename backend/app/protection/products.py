"""Insurance product records: the catalogue staff manage (spec §4.2, GET/POST/PATCH /admin/products).

Each insurance partner's adapter describes the products it offers. The first time a partner's catalogue is read, its
products are copied into `protection_products` (source "seed"); from then on the records decide what members see:
  * status "active" is listed, "hidden" is not (an existing policy is never touched: hiding stops new quotes only);
  * staff may edit the wording (name, description, exclusions), the waiting period, the manual-underwriting flag and
    the jurisdictions. Prices are the insurer's: options and indicative premiums of a seeded product only come from the
    partner, so staff can't change what a member is told a plan costs;
  * staff may add a product (source "staff") for a partner whose sandbox lists it but whose adapter doesn't yet. It is
    still quoted, issued and decided by that partner's adapter; AutoGig never prices or issues cover.
"""
from .. import records
from ..compliance import audit
from . import catalog, store
from .partners import registry
from .partners.base import PartnerUnavailable

STATUSES = ("active", "hidden")
EDITABLE = ("name", "description", "exclusions", "waiting_days", "manual", "jurisdictions", "status")


class ProductError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _record(product: dict, source: str) -> dict:
    return {"product_id": product["id"], "partner": product["partner"], "code": product["code"],
            "category": product["category"], "name": product["name"], "description": product.get("description", ""),
            "options": product["options"], "manual": bool(product.get("manual")), "requires": product.get("requires") or {},
            "jurisdictions": product.get("jurisdictions"), "waiting_days": int(product.get("waiting_days") or 0),
            "exclusions": product.get("exclusions", ""), "status": "active", "source": source}


async def _seed(partner: dict, offered: list[dict]) -> list[dict]:
    rows = await store.products.find({"partner": partner["slug"]}, limit=500)
    known = {r["product_id"] for r in rows}
    for product in offered:
        if product["id"] in known:
            continue
        try:
            rows.append(await store.products.insert(_record(product, "seed")))
        except records.Conflict:
            rows.append(await store.products.find_one({"product_id": product["id"]}))
    return [r for r in rows if r]


def _as_product(row: dict, base: dict | None) -> dict:
    product = dict(base) if base else {"id": row["product_id"], "partner": row["partner"], "code": row["code"],
                                       "category": row["category"], "options": row["options"],
                                       "requires": row.get("requires") or {}}
    for key in ("name", "description", "exclusions", "waiting_days", "manual"):
        product[key] = row.get(key, product.get(key))
    if row.get("jurisdictions"):
        product["jurisdictions"] = row["jurisdictions"]
    product["record_id"] = row["id"]
    return product


async def for_partner(partner: dict, adapter) -> list[dict]:
    """What members may be offered from this partner: its adapter's products, as edited and filtered by the records."""
    offered = {p["id"]: p for p in adapter.products()}
    rows = await _seed(partner, list(offered.values()))
    out = []
    for row in rows:
        if row.get("status") != "active":
            continue
        base = offered.get(row["product_id"])
        if base is None and row.get("source") != "staff":
            continue                       # the partner withdrew it: nothing to quote against
        product = _as_product(row, base)
        if not product.get("jurisdictions"):
            product["jurisdictions"] = partner.get("jurisdictions") or []
        out.append(product)
    return out


async def listing() -> list[dict]:
    for partner in await registry.listing("insurance"):
        try:
            await _seed(partner, registry.adapter(partner).products())
        except PartnerUnavailable:
            continue
    return await store.products.find({}, limit=1000, sort="product_id", descending=False)


def _options(raw) -> list[dict]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= 6:
        raise ProductError("Give one to six coverage options.")
    out = []
    for o in raw:
        try:
            out.append({"key": str(o["key"])[:20], "label": str(o["label"])[:80],
                        "limit_cents": max(0, int(o.get("limit_cents", 0))),
                        "base_premium_cents": int(o["base_premium_cents"]),
                        "deductible_cents": max(0, int(o.get("deductible_cents", 0)))})
        except (KeyError, TypeError, ValueError):
            raise ProductError("Each option needs a key, a label and an indicative premium in cents.")
        if out[-1]["base_premium_cents"] <= 0 or not out[-1]["key"]:
            raise ProductError("Each option needs a key and a positive indicative premium.")
    if len({o["key"] for o in out}) != len(out):
        raise ProductError("Option keys must be different.")
    return out


def _clean(fields: dict) -> dict:
    out = {}
    if "name" in fields:
        name = " ".join(str(fields["name"] or "").split())[:120]
        if len(name) < 3:
            raise ProductError("Give the product a name.")
        out["name"] = name
    for key, limit in (("description", 600), ("exclusions", 600)):
        if key in fields:
            out[key] = " ".join(str(fields[key] or "").split())[:limit]
    if "waiting_days" in fields:
        try:
            out["waiting_days"] = int(fields["waiting_days"])
        except (TypeError, ValueError):
            raise ProductError("Waiting period is a number of days.")
        if not 0 <= out["waiting_days"] <= 365:
            raise ProductError("Waiting period is 0 to 365 days.")
    if "manual" in fields:
        out["manual"] = bool(fields["manual"])
    if "jurisdictions" in fields:
        value = fields["jurisdictions"]
        if value is not None and (not isinstance(value, list) or not all(isinstance(j, str) and 2 <= len(j) <= 6 for j in value)):
            raise ProductError("Jurisdictions are codes such as US-CA, US-* or GB.")
        out["jurisdictions"] = [j.upper() for j in value][:80] if value else None
    if "status" in fields:
        if fields["status"] not in STATUSES:
            raise ProductError("A product is active or hidden.")
        out["status"] = fields["status"]
    return out


async def create(actor: dict, fields: dict) -> dict:
    partner = await registry.get(str(fields.get("partner") or "")[:40])
    if "insurance" not in (partner.get("capabilities") or []):
        raise ProductError("Products belong to an insurance partner.")
    code = str(fields.get("code") or "").strip().lower()[:40]
    if not code or not all(c.isalnum() or c == "_" for c in code):
        raise ProductError("The product code is letters, digits and underscores.")
    if fields.get("category") not in catalog.CATEGORIES:
        raise ProductError("Choose a category.")
    clean = _clean({"name": fields.get("name"), **{k: fields[k] for k in EDITABLE if k in fields and k != "name"}})
    row = {"product_id": f"{partner['slug']}:{code}", "partner": partner["slug"], "code": code,
           "category": fields["category"], "options": _options(fields.get("options")), "requires": {},
           "description": "", "exclusions": "", "waiting_days": 0, "manual": False, "jurisdictions": None,
           "status": "active", "source": "staff", **clean}
    try:
        out = await store.products.insert(row)
    except records.Conflict:
        raise ProductError("A product with this code already exists for this partner.", 409)
    await audit.record(actor, "protection.product_created", "protection_product", out["id"],
                       detail={"product": out["product_id"], "category": out["category"]})
    return out


async def update(actor: dict, record_id: str, fields: dict) -> dict:
    row = await store.products.get(record_id) or await store.products.find_one({"product_id": record_id})
    if row is None:
        raise ProductError("Product not found.", 404)
    unknown = set(fields) - set(EDITABLE) - ({"options"} if row.get("source") == "staff" else set())
    if unknown:
        raise ProductError("These can't be changed here: " + ", ".join(sorted(unknown))
                           + ". Prices of a partner's own product come from the partner.")
    clean = _clean(fields)
    if "options" in fields:
        clean["options"] = _options(fields["options"])
    if not clean:
        return row
    out = await store.products.update(row["id"], clean, expect_version=row["version"])
    if out is None:
        raise ProductError("The product changed meanwhile. Reload it.", 409)
    await audit.record(actor, "protection.product_updated", "protection_product", row["id"],
                       detail={"product": row["product_id"], "fields": sorted(clean)})
    return out


__all__ = ["for_partner", "listing", "create", "update", "ProductError"]
