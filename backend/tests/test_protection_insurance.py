"""Insurance marketplace: never "covered" because a plan was chosen (AT-1), outages never create cover (AT-2), signed and
ordered partner events (AT-3), idempotent quotes and enrollments (AT-4), consent before any partner call (AT-8),
jurisdictions, agency-bill premiums held apart from commissions, remittance, cancellation, claims and documents."""
import json
from concurrent.futures import ThreadPoolExecutor

from conftest import run
from app.protection import events, ledger as pledger
from app.protection.partners import simulated
from app.providers import webhooks
from protection_helpers import consent, key, member
from test_capital import owner  # noqa: F401  (fixture)

MARKET = "disclosure:insurance_marketplace"


def setup_member(client, email="fl@example.com", region="CA", partners=("sandbox_broker", "sandbox_carrier")):
    fl = member(client, email)
    assert client.put("/api/protection/profile", headers=fl, json={
        "country": "US", "region": region, "occupation": "developer", "ageBand": "30-39", "workSetting": "remote",
        "workVehicle": False, "dependents": 0}).status_code == 200
    consent(client, fl, MARKET, *(f"data_sharing:{p}" for p in partners))
    return fl


def quote(client, headers, product="sandbox_broker:accident", option="basic", idem=None):
    return client.post("/api/protection/insurance/quotes", headers=headers, json={
        "productId": product, "option": option, "answers": {}, "idempotencyKey": idem or key()})


def enroll(client, headers, quote_id, idem=None):
    return client.post("/api/protection/insurance/enrollments", headers=headers, json={
        "quoteId": quote_id, "idempotencyKey": idem or key(), "acceptTerms": True})


def records(client, headers):
    return client.get("/api/protection/insurance/records", headers=headers).json()


def signed(provider, event_type, data, event_id=None, *, secret=None, timestamp=None):
    body = json.dumps({"id": event_id or key(), "type": event_type, "data": data}).encode()
    return body, webhooks.sign(secret or events.sandbox_secret(provider), body, timestamp)


def post_event(client, provider, event_type, data, event_id=None, **kw):
    body, sig = signed(provider, event_type, data, event_id, **kw)
    return client.post(f"/api/providers/webhooks/{provider}", content=body,
                       headers={"X-Provider-Signature": sig, "Content-Type": "application/json"})


def test_choosing_a_plan_never_means_covered_only_the_insurer_does(client):
    fl = setup_member(client)
    q = quote(client, fl).json()
    assert q["status"] == "received" and q["premiumCents"] > 0
    enr = enroll(client, fl, q["id"]).json()
    assert enr["status"] == "pending_provider" and enr["applicationRef"].startswith("SIMAPP-")
    view = records(client, fl)["enrollments"][0]
    assert view["coverageState"]["covered"] is False and "not covered yet" in view["coverageState"]["label"]
    # The insurer confirms on the next status check: now, and only now, it is active, with the policy reference.
    out = client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl).json()
    assert out["status"] == "active" and out["providerRef"].startswith("SIMPOL-") and out["effectiveDate"]
    docs = records(client, fl)["documents"]
    assert {d["kind"] for d in docs} == {"summary", "certificate"}
    res = client.get(f"/api/protection/insurance/documents/{docs[0]['id']}", headers=fl)
    assert res.status_code == 200 and b"NOT A REAL INSURANCE DOCUMENT" in res.content
    assert res.headers["content-disposition"].startswith("attachment")


def test_manual_underwriting_stays_pending_until_the_insurer_event(client):
    fl = setup_member(client)
    q = quote(client, fl, "sandbox_broker:term_life", "250k").json()
    enr = enroll(client, fl, q["id"]).json()
    assert client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl).json()["status"] == "pending_provider"
    # A member or staff can never set coverage: the only activating sources are the insurer's poll and webhook.
    res = post_event(client, "sandbox_broker", "insurance.policy.issued", {"application_ref": enr["applicationRef"],
                                                                           "provider_ref": "POL-123", "effective_date": "2026-01-01"})
    assert res.status_code == 200, res.text
    assert records(client, fl)["enrollments"][0]["status"] == "active"


def test_partner_outages_never_create_cover(client):
    fl = setup_member(client)
    q = quote(client, fl).json()
    simulated.inject("sandbox_broker", "apply", "timeout")
    enr = enroll(client, fl, q["id"]).json()
    assert enr["status"] == "submitted" and enr["lastError"]
    simulated.inject("sandbox_broker", "policy_status", "garbled")
    retried = client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl).json()
    assert retried["status"] == "pending_provider"                   # resent with the same key; not active
    out = client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl).json()
    assert out["status"] == "pending_provider"                       # the garbled answer changed nothing
    assert client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl).json()["status"] == "active"
    simulated.inject("sandbox_broker", "quote", "timeout")
    assert quote(client, fl).status_code == 503


def test_webhooks_are_signed_fresh_deduplicated_and_ordered(client):
    fl = setup_member(client)
    enr = enroll(client, fl, quote(client, fl, "sandbox_broker:term_life", "250k").json()["id"]).json()
    data = {"application_ref": enr["applicationRef"], "provider_ref": "POL-9", "effective_date": "2026-01-01",
            "expires_on": "2027-01-01", "occurred_at": "2026-12-01T10:00:00Z"}
    assert post_event(client, "sandbox_broker", "insurance.policy.issued", data, secret="wrong-secret").status_code == 401
    assert post_event(client, "sandbox_broker", "insurance.policy.issued", data, timestamp=1).status_code == 401
    # Another sandbox partner's valid signature can't touch this partner's enrollment.
    other = post_event(client, "sandbox_carrier", "insurance.policy.issued", data)
    assert other.status_code == 200 and records(client, fl)["enrollments"][0]["status"] == "pending_provider"
    first = post_event(client, "sandbox_broker", "insurance.policy.issued", data, event_id="evt-1")
    again = post_event(client, "sandbox_broker", "insurance.policy.issued", data, event_id="evt-1")
    assert first.status_code == 200 and again.json()["status"] == "duplicate"
    # A cancellation that happened earlier but arrived later is ignored.
    stale = post_event(client, "sandbox_broker", "insurance.policy.cancelled", {"provider_ref": "POL-9",
                                                                                "occurred_at": "2026-11-01T00:00:00Z"})
    assert stale.status_code == 200 and records(client, fl)["enrollments"][0]["status"] == "active"
    lapse = post_event(client, "sandbox_broker", "insurance.policy.lapsed", {"provider_ref": "POL-9",
                                                                             "occurred_at": "2026-12-05T00:00:00Z"})
    assert lapse.status_code == 200 and records(client, fl)["enrollments"][0]["status"] == "lapsed"


def test_quote_and_enroll_are_idempotent_under_concurrency(client):
    fl = setup_member(client)
    idem = key()
    with ThreadPoolExecutor(8) as pool:
        quotes = list(pool.map(lambda _: quote(client, fl, idem=idem), range(12)))
    assert {r.status_code for r in quotes} == {200} and len({r.json()["id"] for r in quotes}) == 1
    eidem = key()
    with ThreadPoolExecutor(8) as pool:
        enrolls = list(pool.map(lambda _: enroll(client, fl, quotes[0].json()["id"], idem=eidem), range(12)))
    ok = [r for r in enrolls if r.status_code == 200]
    assert ok and len({r.json()["id"] for r in ok}) == 1
    assert len(records(client, fl)["enrollments"]) == 1


def test_no_partner_call_without_live_consent_and_revoking_blocks(client):
    fl = member(client)
    client.put("/api/protection/profile", headers=fl, json={"country": "US", "region": "CA"})
    res = quote(client, fl)
    assert res.status_code == 428 and res.json()["consent"] == MARKET
    consent(client, fl, MARKET)
    res = quote(client, fl)
    assert res.status_code == 428 and res.json()["consent"] == "data_sharing:sandbox_broker"
    consent(client, fl, "data_sharing:sandbox_broker")
    assert quote(client, fl).status_code == 200
    assert client.delete("/api/protection/consents/data_sharing:sandbox_broker", headers=fl).json()["revoked"]
    assert quote(client, fl).status_code == 428
    assert client.post("/api/protection/consents", headers=fl, json={"kind": "data_sharing:not_a_partner",
                                                                      "version": "2026-12-15"}).status_code == 422
    exported = client.get("/api/protection/export", headers=fl).json()
    assert {c["kind"] for c in exported["consents"]} >= {MARKET, "data_sharing:sandbox_broker"}


def test_products_follow_where_the_member_lives(client):
    fl = setup_member(client, region="TX")
    ids = {p["id"] for p in client.get("/api/protection/insurance/products", headers=fl).json()["products"]}
    assert "sandbox_broker:pfl" not in ids and "sandbox_carrier:eo" in ids
    client.put("/api/protection/profile", headers=fl, json={"country": "US", "region": "CA"})
    ids = {p["id"] for p in client.get("/api/protection/insurance/products", headers=fl).json()["products"]}
    assert "sandbox_broker:pfl" in ids and "sandbox_carrier:auto" not in ids     # no work vehicle
    client.put("/api/protection/profile", headers=fl, json={"country": "PH"})
    ids = {p["id"] for p in client.get("/api/protection/insurance/products", headers=fl).json()["products"]}
    assert ids and all(i.startswith("sandbox_global:") for i in ids)


def test_agency_bill_premiums_and_commissions_live_in_separate_funds(client, owner):
    fl = setup_member(client)
    enr = enroll(client, fl, quote(client, fl, "sandbox_carrier:eo", "250k").json()["id"]).json()
    enr = client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl).json()
    assert enr["status"] == "active" and enr["premiumCollection"] == "agency_bill"
    res = client.post(f"/api/protection/insurance/enrollments/{enr['id']}/premiums", headers=fl, json={"period": "2026-12"})
    assert res.status_code == 200
    again = client.post(f"/api/protection/insurance/enrollments/{enr['id']}/premiums", headers=fl, json={"period": "2026-12"})
    assert again.json()["id"] == res.json()["id"]
    bal = run(client, pledger.balances)
    premium = enr["premiumCents"]
    assert bal["premiums:trust_cash"] == premium and bal["premiums:payable:sandbox_carrier"] == -premium
    assert "operations:cash" not in bal
    commission = premium * 1_250 // 10_000
    paid = post_event(client, "sandbox_carrier", "insurance.commission.paid",
                      {"reference": f"{enr['id']}:2026-12", "amount_cents": commission})
    assert paid.json()["result"]["status"] == "reconciled"
    bal = run(client, pledger.balances)
    assert bal["operations:cash"] == commission and bal["premiums:trust_cash"] == premium   # commission never touches premiums
    from protection_helpers import ops
    admin = ops(client, owner)
    out = client.post("/api/protection/admin/commissions/remit", headers=admin, json={"partner": "sandbox_carrier"}).json()
    assert out["remittedCents"] == premium
    bal = run(client, pledger.balances)
    assert bal["premiums:trust_cash"] == 0 and bal["premiums:payable:sandbox_carrier"] == 0
    assert run(client, pledger.verify)["ok"]


def test_direct_bill_members_pay_the_insurer_not_autogig(client):
    fl = setup_member(client)
    enr = enroll(client, fl, quote(client, fl).json()["id"]).json()
    client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl)
    res = client.post(f"/api/protection/insurance/enrollments/{enr['id']}/premiums", headers=fl, json={"period": "2026-12"})
    assert res.status_code == 409


def test_claims_need_insurer_confirmed_cover_and_decisions_come_from_the_insurer(client):
    fl = setup_member(client)
    enr = enroll(client, fl, quote(client, fl).json()["id"]).json()
    body = {"enrollmentId": enr["id"], "kind": "injury", "incidentDate": "2026-12-14", "description": "Fell off a ladder at a client site",
            "amountCents": 80_000, "idempotencyKey": key()}
    assert client.post("/api/protection/insurance/claims", headers=fl, json=body).status_code == 409   # not covered yet
    client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl)
    claim = client.post("/api/protection/insurance/claims", headers=fl, json={**body, "incidentDate": records(client, fl)["enrollments"][0]["effectiveDate"],
                                                                             "idempotencyKey": key()}).json()
    assert claim["status"] == "submitted" and claim["partnerClaimRef"].startswith("SIMCLM-")
    post_event(client, "sandbox_broker", "insurance.claim.updated", {"claim_ref": claim["partnerClaimRef"], "status": "decided",
                                                                    "decision": "approved", "insurer_paid_cents": 50_000})
    got = records(client, fl)["claims"][0]
    assert got["decision"] == "approved" and got["insurerPaidCents"] == 50_000
    assert run(client, pledger.balances) == {}            # the insurer pays claims; nothing passes through AutoGig


def test_cancel_goes_through_the_insurer(client):
    fl = setup_member(client)
    enr = enroll(client, fl, quote(client, fl).json()["id"]).json()
    client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl)
    out = client.post(f"/api/protection/insurance/enrollments/{enr['id']}/cancel", headers=fl).json()
    assert out["status"] == "cancelled" and out["statusSource"] == "provider_poll"


def test_members_cannot_see_each_others_insurance(client):
    a = setup_member(client, "a@example.com")
    b = setup_member(client, "b@example.com")
    enr = enroll(client, a, quote(client, a).json()["id"]).json()
    assert client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=b).status_code == 404
    assert client.post(f"/api/protection/insurance/enrollments/{enr['id']}/cancel", headers=b).status_code == 404
    assert records(client, b)["enrollments"] == []
