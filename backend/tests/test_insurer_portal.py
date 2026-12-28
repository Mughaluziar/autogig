"""Insurance partner portal: role isolation, provider/product lifecycle, versioning, entitlements, customer applications,
and the absence of any purchase or premium path."""
import base64

import pytest

from conftest import bearer, run, signup
from app.config import get_settings
from app.main import app
from app.insurer import store
from protection_helpers import member
from test_capital import owner  # noqa: F401  (fixture)

PDF = b"%PDF-1.4\n% licence\n"
PROFILE = {"legalName": "Acme Mutual Ltd", "country": "gb", "licenseNumber": "FCA-123456", "licenseAuthority": "FCA",
           "contactName": "Pat", "contactEmail": "pat@acme.example", "website": "https://acme.example"}
PRODUCT = {"name": "Accident Shield", "category": "accident", "description": "Cover for accidental injury.",
           "coverage": {"summary": "Per policy wording", "items": [{"label": "Medical", "limit": "as filed by provider"}]},
           "eligibility": {"countries": ["GB", "US"], "text": "Adults"}, "exclusions": ["Pre-existing conditions"],
           "pricing": {"model": "quote_based", "amount_cents": None}, "currency": "USD",
           "requiredFields": [{"key": "occupation", "label": "Occupation", "type": "text"}]}


@pytest.fixture(autouse=True)
def center_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "protection_center", "all")


def insurer(client, email="ins@example.com"):
    h = bearer(signup(client, email=email, role="insurer")["token"])
    assert client.put("/api/insurer/profile", headers=h, json=PROFILE).status_code == 200
    return h


def upload(client, h, kind="license"):
    return client.post(f"/api/insurer/documents?kind={kind}", headers=h,
                       json={"label": "Licence", "contentBase64": base64.b64encode(PDF).decode()})


def staff_h(client, owner):
    from test_compliance_core import staff
    return staff(client, owner, "benefits@example.com", ["benefits_admin"])


def approve_provider(client, h, admin):
    doc = upload(client, h).json()
    assert client.post(f"/api/insurer/admin/documents/{doc['id']}/review", headers=admin, json={"accept": True}).status_code == 200
    pid = client.get("/api/insurer/me", headers=h).json()["provider"]["id"]
    r = client.post(f"/api/insurer/admin/providers/{pid}/decision", headers=admin, json={"decision": "approve"})
    assert r.status_code == 200, r.text
    return pid


def live_product(client, h, admin, **over):
    pr = client.post("/api/insurer/products", headers=h, json={**PRODUCT, **over}).json()
    assert client.post(f"/api/insurer/products/{pr['id']}/submit", headers=h).status_code == 200
    assert client.post(f"/api/insurer/admin/products/{pr['id']}/decision", headers=admin, json={"decision": "approve"}).status_code == 200
    assert client.post(f"/api/insurer/products/{pr['id']}/publish", headers=h).status_code == 200
    return pr["id"]


def test_role_isolation(client, owner):
    ins = insurer(client)
    fl = member(client)
    assert client.get("/api/insurer/me", headers=fl).status_code == 403
    assert client.get("/api/insurer/me", headers=owner).status_code == 403
    assert client.get("/api/protection/partners/products", headers=ins).status_code == 403
    assert client.get("/api/protection/overview", headers=ins).status_code == 403
    assert client.get("/api/insurer/admin/queues", headers=ins).status_code == 403
    assert client.get("/api/insurer/admin/queues", headers=fl).status_code == 403
    assert client.get("/api/insurer/admin/queues", headers=owner).status_code == 200
    other = insurer(client, "other@example.com")
    doc = upload(client, ins).json()
    assert client.get(f"/api/insurer/documents/{doc['id']}/file", headers=ins).status_code == 200
    assert client.get(f"/api/insurer/documents/{doc['id']}/file", headers=other).status_code == 404


def test_unverified_provider_cannot_publish_or_read_customers(client, owner):
    ins = insurer(client)
    pr = client.post("/api/insurer/products", headers=ins, json=PRODUCT).json()
    assert client.post(f"/api/insurer/products/{pr['id']}/publish", headers=ins).status_code == 403
    assert client.get("/api/insurer/applications", headers=ins).status_code == 403
    assert client.get("/api/insurer/claims", headers=ins).status_code == 403
    assert client.get("/api/insurer/analytics", headers=ins).status_code == 403
    admin = staff_h(client, owner)
    pid = client.get("/api/insurer/me", headers=ins).json()["provider"]["id"]
    # No accepted licence document: approval refused.
    assert client.post(f"/api/insurer/admin/providers/{pid}/decision", headers=admin, json={"decision": "approve"}).status_code == 409
    # Even an approved product can't go live under a provider staff has not approved.
    client.post(f"/api/insurer/products/{pr['id']}/submit", headers=ins)
    client.post(f"/api/insurer/admin/products/{pr['id']}/decision", headers=admin, json={"decision": "approve"})
    assert client.post(f"/api/insurer/products/{pr['id']}/publish", headers=ins).status_code == 403
    # Providers cannot decide themselves.
    assert client.post(f"/api/insurer/admin/providers/{pid}/decision", headers=ins, json={"decision": "approve"}).status_code == 403


def test_provider_lifecycle_audit_and_suspension(client, owner):
    ins, admin = insurer(client), staff_h(client, owner)
    pid = approve_provider(client, ins, admin)
    prod = live_product(client, ins, admin)
    fl = member(client)
    assert [p["id"] for p in client.get("/api/protection/partners/products", headers=fl).json()["products"]] == [prod]
    r = client.post(f"/api/insurer/admin/providers/{pid}/decision", headers=admin, json={"decision": "suspend"})
    assert r.status_code == 422  # reason required
    assert client.post(f"/api/insurer/admin/providers/{pid}/decision", headers=admin,
                       json={"decision": "suspend", "reason": "licence lapsed"}).status_code == 200
    assert client.get("/api/protection/partners/products", headers=fl).json()["products"] == []
    assert client.get("/api/insurer/applications", headers=ins).status_code == 403
    actions = [e["action"] for e in client.get("/api/compliance/audit", headers=owner).json().get("entries", [])] \
        if client.get("/api/compliance/audit", headers=owner).status_code == 200 else None
    from app.compliance import audit as a
    log = [e["action"] for e in a._mem] if not a.db.enabled() else actions
    assert "insurer.provider_approved" in log and "insurer.provider_suspended" in log


def test_material_profile_change_returns_to_review(client, owner):
    ins, admin = insurer(client), staff_h(client, owner)
    approve_provider(client, ins, admin)
    assert client.put("/api/insurer/profile", headers=ins, json={**PROFILE, "licenseNumber": "NEW-1"}).json()["provider"]["status"] == "pending"


def test_product_versioning_requires_re_review(client, owner):
    ins, admin = insurer(client), staff_h(client, owner)
    approve_provider(client, ins, admin)
    prod = live_product(client, ins, admin)
    r = client.patch(f"/api/insurer/products/{prod}", headers=ins, json={"description": "Changed wording"})
    assert r.status_code == 200 and r.json()["status"] == "draft" and r.json()["published"] is False and r.json()["revision"] == 2
    fl = member(client)
    assert client.get("/api/protection/partners/products", headers=fl).json()["products"] == []
    assert client.post(f"/api/insurer/products/{prod}/publish", headers=ins).status_code == 409
    client.post(f"/api/insurer/products/{prod}/submit", headers=ins)
    assert client.patch(f"/api/insurer/products/{prod}", headers=ins, json={"name": "x"}).status_code == 409  # in review
    client.post(f"/api/insurer/admin/products/{prod}/decision", headers=admin, json={"decision": "approve"})
    assert client.post(f"/api/insurer/products/{prod}/publish", headers=ins).status_code == 200


def test_guaranteed_payout_wording_refused(client):
    ins = insurer(client)
    assert client.post("/api/insurer/products", headers=ins, json={**PRODUCT, "description": "Guaranteed payout in 24h"}).status_code == 422


def test_entitlements_and_customer_application_flow(client, owner):
    ins, admin = insurer(client), staff_h(client, owner)
    approve_provider(client, ins, admin)
    prod = live_product(client, ins, admin)
    fl = member(client)
    ent = client.get("/api/protection/partners/entitlements", headers=fl).json()
    assert ent["simulated"] is True and ent["entitlement"]["enabled"] is False
    assert all(v is None or isinstance(v, int) for v in ent["entitlement"].get("coverageLimits", {}).values())
    detail = client.get(f"/api/protection/partners/products/{prod}", headers=fl).json()
    assert detail["simulated"] is True and detail["provider"]["verified"] and detail["eligibilityCheck"]["eligibleToApply"] is False
    body = {"productId": prod, "kind": "application", "answers": {"occupation": "dev"}, "consentShare": True}
    assert client.post("/api/protection/partners/applications", headers=fl, json=body).status_code == 403  # plan not entitled
    # Expression of interest is allowed.
    assert client.post("/api/protection/partners/applications", headers=fl, json={**body, "kind": "interest"}).status_code == 200
    # Staff entitle the free plan; withdraw the interest, then apply.
    r = client.put("/api/insurer/admin/entitlements/free", headers=admin, json={
        "enabled": True, "eligibleCategories": ["accident"], "coverageLimits": {"annual_max": None}, "applicationRequirements": ["ID"]})
    assert r.status_code == 200, r.text
    assert client.put("/api/insurer/admin/entitlements/gold", headers=admin, json={}).status_code == 404
    apps = client.get("/api/protection/partners/applications", headers=fl).json()["applications"]
    client.post(f"/api/protection/partners/applications/{apps[0]['id']}/withdraw", headers=fl)
    assert client.post("/api/protection/partners/applications", headers=fl, json={**body, "consentShare": False}).status_code == 428
    assert client.post("/api/protection/partners/applications", headers=fl, json={**body, "answers": {}}).status_code == 422
    r = client.post("/api/protection/partners/applications", headers=fl, json=body)
    assert r.status_code == 200 and r.json()["simulated"] is True and r.json()["answers"] == {"occupation": "dev"}
    aid = r.json()["id"]
    assert client.post("/api/protection/partners/applications", headers=fl, json=body).status_code == 409  # duplicate
    # Provider sees it, can message, status flows; another customer can't see it.
    lst = client.get("/api/insurer/applications", headers=ins).json()["applications"]
    mine = next(a for a in lst if a["id"] == aid)
    assert len(lst) == 2 and "email" not in str(mine["applicant"])
    assert client.post(f"/api/insurer/applications/{aid}/messages", headers=ins, json={"body": "Need docs"}).status_code == 200
    assert client.post(f"/api/insurer/applications/{aid}/status", headers=ins, json={"status": "info_requested"}).json()["status"] == "info_requested"
    assert client.post(f"/api/protection/partners/applications/{aid}/messages", headers=fl, json={"body": "Sent"}).status_code == 200
    msgs = client.get(f"/api/protection/partners/applications/{aid}/messages", headers=fl).json()["messages"]
    assert [m["sender"] for m in msgs] == ["provider", "customer"]
    other = member(client, "fl2@example.com")
    assert client.get(f"/api/protection/partners/applications/{aid}", headers=other).status_code == 404
    other_ins = insurer(client, "o2@example.com")
    assert client.get(f"/api/insurer/applications/{aid}/messages", headers=other_ins).status_code == 403
    # Analytics are real counts.
    an = client.get("/api/insurer/analytics", headers=ins).json()
    assert an["totals"]["applications"] == 1 and an["totals"]["interests"] == 1 and an["totals"]["views"] == 1 and an["totals"]["claims"] == 0
    assert client.get("/api/insurer/admin/applications", headers=admin).json()["applications"][0].get("answers") is None
    client.post(f"/api/protection/partners/applications/{aid}/withdraw", headers=fl)
    assert client.post(f"/api/protection/partners/applications/{aid}/messages", headers=fl, json={"body": "x"}).status_code == 409


def test_agency_account_can_use_partner_products(client, owner):
    ins, admin = insurer(client), staff_h(client, owner)
    approve_provider(client, ins, admin)
    live_product(client, ins, admin)
    ag = bearer(signup(client, email="agency2@example.com", role="admin")["token"])
    assert len(client.get("/api/protection/partners/products", headers=ag).json()["products"]) == 1


def test_center_off_hides_customer_routes(client, monkeypatch):
    fl = member(client)
    monkeypatch.setattr(get_settings(), "protection_center", "off")
    assert client.get("/api/protection/partners/products", headers=fl).status_code == 404
    assert client.get("/api/protection/partners/entitlements", headers=fl).status_code == 404


def test_no_purchase_or_premium_path_exists():
    banned = ("purchase", "buy", "premium", "checkout", "payment", "pay", "payout", "bind", "issue")
    for path in app.openapi()["paths"]:
        if path.startswith(("/api/insurer", "/api/protection/partners")):
            assert not any(w in path.lower() for w in banned), path
    assert not hasattr(store, "premiums") and not hasattr(store, "policies")


def test_center_off_closes_partner_signup_portal_and_review(client, owner, monkeypatch):
    h = insurer(client)
    admin = staff_h(client, owner)
    monkeypatch.setattr(get_settings(), "protection_center", "off")
    assert client.get("/api/insurer/me", headers=h).status_code == 404
    assert client.get("/api/insurer/products", headers=h).status_code == 404
    assert client.get("/api/insurer/admin/providers", headers=admin).status_code == 404
    r = client.post("/api/auth/signup", json={"name": "P", "email": "new-ins@example.com", "password": "Passw0rd!long", "role": "insurer"})
    assert r.status_code == 422 and "not open yet" in r.text
