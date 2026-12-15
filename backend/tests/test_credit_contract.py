"""Project credit against a contract: only the contract's own freelancer, only while it is active, never above its value."""
from datetime import date, timedelta

from conftest import bearer, signup
from test_credit import APP, owner, pool, verify  # noqa: F401  (owner is a fixture)

FUTURE = (date.today() + timedelta(days=30)).isoformat()


def freelancer(client, owner, email):
    headers = bearer(signup(client, email=email, role="freelancer", name=email.split("@")[0].title())["token"])
    verify(client, owner, headers, email)
    return headers


def awarded_contract(client, freelancer_email, name):
    agency = bearer(signup(client, email=f"ag-{name}@example.com", role="admin")["token"])
    spec = client.post("/api/pool/admin/specs", headers=agency, json={"title": "Build a dashboard", "summary": "React", "stack": ["React"],
                                                                      "estHours": 80, "deadline": FUTURE}).json()
    return agency, spec


def test_credit_request_can_carry_the_contract_it_is_against(client, owner):
    pool(client, owner)
    ann = freelancer(client, owner, "ann@example.com")
    bob = freelancer(client, owner, "bob@example.com")
    agency, spec = awarded_contract(client, "ann@example.com", "a")
    bid = client.post(f"/api/pool/specs/{spec['id']}/bid", headers=ann, json={"hours": 50, "rate": 30}).json()  # worth $1,500
    contract = client.post(f"/api/pool/admin/specs/{spec['id']}/award", headers=agency, json={"bidId": bid["id"]}).json()

    # Another freelancer cannot name it, and a made-up id is indistinguishable from it.
    for who, cid in ((bob, contract["id"]), (ann, "does-not-exist")):
        res = client.post("/api/credit/applications", headers=who, json={**APP, "contractId": cid})
        assert res.status_code == 404, res.text
    # The agency is not the contract's freelancer either.
    assert client.post("/api/credit/applications", headers=agency, json={**APP, "contractId": contract["id"]}).status_code in (403, 404)
    # Not more than the contract is worth.
    assert client.post("/api/credit/applications", headers=ann, json={**APP, "requestedCents": 200_000, "contractId": contract["id"]}).status_code == 422
    # The owner's own contract, within its value: accepted, and the application remembers which contract.
    ok = client.post("/api/credit/applications", headers=ann, json={**APP, "contractId": contract["id"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["contractId"] == contract["id"] and ok.json()["contractTitle"] == "Build a dashboard"
    # Without a contract it still works the old way.
    assert client.post("/api/credit/applications", headers=bob, json=APP).json().get("contractId") is None
