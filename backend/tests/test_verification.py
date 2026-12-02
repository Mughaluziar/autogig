"""Verification system: identity, background, credit, bank account and income checks with the simulated provider,
consent, risk flags, staff review, verification levels and the webhook path for asynchronous providers."""
import json

from conftest import bearer, run, signup
from app.config import get_settings
from app.orders import store as order_store
from app.providers import webhooks
from app.verification import providers as vproviders, service as vservice
from test_capital import make_order, owner, uid  # noqa: F401  (owner is a fixture)
from test_compliance_core import staff
from test_marketplace import ROUTING

IDENTITY = {"legalName": "Test Person", "dateOfBirth": "1990-04-02", "country": "US", "idType": "passport",
            "idNumber": "X12345678"}


def member(client, email="fl@example.com"):
    return bearer(signup(client, email=email)["token"])


def verify_identity(client, headers, **overrides):
    res = client.post("/api/verification/identity", headers=headers, json={**IDENTITY, **overrides})
    assert res.status_code == 200, res.text
    return res.json()


def consent(client, headers, check_type):
    version = client.get(f"/api/verification/disclosures/{check_type}", headers=headers).json()["version"]
    res = client.post("/api/verification/consents", headers=headers,
                      json={"type": check_type, "version": version, "accepted": True})
    assert res.status_code == 200, res.text


def flags_for(client, owner, email):
    return {f["rule"]: f for f in client.get(f"/api/compliance/flags?userId={uid(client, email)}", headers=owner).json()}


def link_bank(client, headers, holder="Test Person", account="000123456789"):
    res = client.post("/api/banking/accounts", headers=headers, json={
        "holder": holder, "routing": ROUTING, "accountNumber": account, "kind": "checking"})
    assert res.status_code == 200, res.text
    return res.json()


# --------------------------------------------------------------------------------------------------------- identity
def test_identity_check_verifies_without_storing_the_document_number(client, owner):
    fl = member(client)
    check = verify_identity(client, fl)
    assert check["status"] == "passed" and check["expiresAt"]
    assert check["input"] == {"legal_name": "Test Person", "country": "US", "id_type": "passport", "id_last4": "5678",
                              "birth_year": 1990}
    body = json.dumps(client.get("/api/verification", headers=fl).json())
    assert "X12345678" not in body and "1990-04-02" not in body and "fingerprint" not in body
    view = client.get("/api/verification", headers=fl).json()
    assert view["level"] == 1 and view["identityOk"]
    # It counts as verified identity everywhere in the capital program.
    assert client.get("/api/capital/overview", headers=fl).json()["profile"]["kyc"]["status"] == "verified"
    assert client.post("/api/verification/identity", headers=fl, json=IDENTITY).status_code == 409


def test_identity_failures_reviews_and_underage_applicants(client, owner):
    fl = member(client)
    failed = verify_identity(client, fl, idNumber="AB120000")
    assert failed["status"] == "failed" and "kyc.failed" in flags_for(client, owner, "fl@example.com")
    review = verify_identity(client, fl, idNumber="AB121111")
    assert review["status"] == "in_review"
    assert client.post("/api/verification/identity", headers=fl, json=IDENTITY).status_code == 409  # one in flight
    young = member(client, "young@example.com")
    minor = verify_identity(client, young, dateOfBirth="2015-01-01")
    assert minor["status"] == "failed" and "kyc.underage" in flags_for(client, owner, "young@example.com")
    assert client.post("/api/verification/identity", headers=fl, json={**IDENTITY, "dateOfBirth": "02/04/1990"}).status_code == 422


def test_staff_review_decides_checks_waiting_for_a_person(client, owner):
    fl = member(client)
    analyst = staff(client, owner, "analyst@example.com", ["compliance_analyst"])
    check = verify_identity(client, fl, idNumber="AB121111")
    queue = client.get("/api/compliance/verifications", headers=analyst).json()
    assert [c["id"] for c in queue] == [check["id"]] and "fingerprint" not in queue[0]
    url = f"/api/compliance/verifications/{check['id']}/review"
    assert client.post(url, headers=analyst, json={"decision": "pass", "note": ""}).status_code == 422  # note needed
    assert client.post(url, headers=fl, json={"decision": "pass", "note": "self"}).status_code == 403
    done = client.post(url, headers=analyst, json={"decision": "pass", "note": "Selfie re-checked by hand: match."})
    assert done.json()["status"] == "passed" and done.json()["review"]["by"] == "analyst@example.com"
    assert client.get("/api/verification", headers=fl).json()["level"] == 1
    actions = [e["action"] for e in client.get(f"/api/compliance/audit?userId={uid(client, 'fl@example.com')}",
                                               headers=owner).json()["entries"]]
    assert "verification.identity.in_review" in actions and "verification.identity.passed" in actions


def test_one_document_on_two_accounts_is_held_for_review_with_a_critical_flag(client, owner):
    verify_identity(client, member(client, "first@example.com"))
    second = verify_identity(client, member(client, "second@example.com"), legalName="Someone Else")
    assert second["status"] == "in_review"
    flag = flags_for(client, owner, "second@example.com")["kyc.duplicate_identity"]
    assert flag["severity"] == "critical"


# --------------------------------------------------------------------------------------------- background and credit
def test_background_and_credit_checks_need_identity_and_single_use_consent(client, owner):
    fl = member(client)
    assert client.post("/api/verification/background", headers=fl).status_code == 409   # identity first
    verify_identity(client, fl)
    assert client.post("/api/verification/background", headers=fl).status_code == 428   # consent first
    old = client.post("/api/verification/consents", headers=fl, json={"type": "background", "version": "2020-01-01",
                                                                       "accepted": True})
    assert old.status_code == 409                                                       # stale disclosure
    consent(client, fl, "background")
    clear = client.post("/api/verification/background", headers=fl).json()
    assert clear["status"] == "passed" and clear["result"]["result"] == "clear"
    assert client.post("/api/verification/credit", headers=fl).status_code == 428       # consent is per check type
    consent(client, fl, "credit")
    credit = client.post("/api/verification/credit", headers=fl).json()
    assert credit["status"] == "passed" and credit["result"]["band"] in ("excellent", "good", "fair")
    assert client.post("/api/verification/credit", headers=fl).status_code == 428       # used up


def test_sanctions_matches_and_poor_credit_raise_flags(client, owner):
    fl = member(client)
    verify_identity(client, fl, idNumber="ZZ339999")
    consent(client, fl, "background")
    hit = client.post("/api/verification/background", headers=fl).json()
    assert hit["status"] == "in_review" and hit["result"]["matches"] == ["sanctions"]
    assert flags_for(client, owner, "fl@example.com")["background.sanctions_hit"]["severity"] == "critical"
    poor = member(client, "poor@example.com")
    verify_identity(client, poor, idNumber="PP443333", legalName="Poor Credit")
    consent(client, poor, "credit")
    assert client.post("/api/verification/credit", headers=poor).json()["result"]["band"] == "poor"
    assert "credit.low_band" in flags_for(client, owner, "poor@example.com")
    gb = member(client, "gb@example.com")
    verify_identity(client, gb, country="GB", idNumber="GB998877", legalName="British Person")
    consent(client, gb, "credit")
    assert client.post("/api/verification/credit", headers=gb).status_code == 422       # US only


# ------------------------------------------------------------------------------------------------------ bank account
def test_bank_accounts_verify_instantly_or_by_micro_deposits_and_raise_level(client, owner):
    fl = member(client)
    verify_identity(client, fl)
    acct = link_bank(client, fl)
    check = client.post(f"/api/verification/bank-accounts/{acct['id']}", headers=fl, json={"method": "instant"}).json()
    assert check["status"] == "passed"
    view = client.get("/api/verification", headers=fl).json()
    assert view["level"] == 2 and view["bankAccounts"][0]["status"] == "verified"
    second = link_bank(client, fl, account="000999888777")
    wrong = client.post(f"/api/verification/bank-accounts/{second['id']}", headers=fl,
                        json={"method": "micro_deposits", "amounts": [1, 2]})
    assert wrong.status_code == 422
    ok = client.post(f"/api/verification/bank-accounts/{second['id']}", headers=fl,
                     json={"method": "micro_deposits", "amounts": second["simulatedDeposits"]})
    assert ok.json()["status"] == "passed" and ok.json()["method"] == "micro_deposits"


def test_bank_holder_mismatch_and_shared_accounts_are_held_for_review(client, owner):
    fl = member(client)
    verify_identity(client, fl)
    acct = link_bank(client, fl, holder="Someone Else Entirely")
    check = client.post(f"/api/verification/bank-accounts/{acct['id']}", headers=fl, json={"method": "instant"}).json()
    assert check["status"] == "in_review" and "bank.name_mismatch" in flags_for(client, owner, "fl@example.com")
    assert client.get("/api/verification", headers=fl).json()["level"] == 1
    other = member(client, "other@example.com")
    verify_identity(client, other, legalName="Other Person", idNumber="OT556677")
    shared = link_bank(client, other, holder="Other Person")                # same routing + account number as fl's
    held = client.post(f"/api/verification/bank-accounts/{shared['id']}", headers=other, json={"method": "instant"}).json()
    assert held["status"] == "in_review" and "bank.shared_account" in flags_for(client, owner, "other@example.com")
    assert "fingerprint" not in client.get("/api/banking/accounts", headers=other).text


# ------------------------------------------------------------------------------------------------------------ income
def test_income_from_platform_verified_orders_and_overstatement_flag(client, owner):
    fl = member(client)
    verify_identity(client, fl)
    none = client.post("/api/verification/income", headers=fl, json={
        "declaredAnnualCents": 60_000_00, "source": "platform_earnings", "method": "platform_earnings"}).json()
    assert none["status"] == "failed"
    for amount in (12_000.0, 8_000.0):
        make_order(client, "fl@example.com", status="completed", amount=amount)
    make_order(client, "fl@example.com", status="completed", amount=50_000.0, verification_status="unverifiable")
    check = client.post("/api/verification/income", headers=fl, json={
        "declaredAnnualCents": 60_000_00, "source": "platform_earnings", "method": "platform_earnings"}).json()
    assert check["status"] == "passed" and check["result"]["verified_annual_cents"] == 20_000_00
    assert flags_for(client, owner, "fl@example.com")["income.overstated"]["severity"] == "medium"
    doc = client.post("/api/verification/income", headers=fl, json={
        "declaredAnnualCents": 20_000_00, "source": "employment", "method": "document"}).json()
    assert doc["status"] == "in_review"


def test_full_verification_reaches_level_three(client, owner):
    fl = member(client)
    verify_identity(client, fl)
    acct = link_bank(client, fl)
    client.post(f"/api/verification/bank-accounts/{acct['id']}", headers=fl, json={"method": "instant"})
    consent(client, fl, "background")
    client.post("/api/verification/background", headers=fl)
    client.post("/api/verification/income", headers=fl, json={
        "declaredAnnualCents": 40_000_00, "source": "employment", "method": "payroll"})
    view = client.get("/api/verification", headers=fl).json()
    assert view["level"] == 3 and view["incomeOk"] and view["backgroundOk"]


def test_check_attempts_are_rate_limited_per_day(client, owner):
    fl = member(client)
    for _ in range(5):
        assert verify_identity(client, fl, idNumber="RL000000")["status"] == "failed"
    assert client.post("/api/verification/identity", headers=fl, json={**IDENTITY, "idNumber": "RL000000"}).status_code == 429


# ------------------------------------------------------------------------------------------------ async provider path
def _signed(client, payload, secret="whsec_simulated_test_secret_123"):
    body = json.dumps(payload).encode()
    return client.post("/api/providers/webhooks/simulated", content=body,
                       headers={"X-Provider-Signature": webhooks.sign(secret, body), "Content-Type": "application/json"})


def test_asynchronous_provider_results_arrive_through_the_signed_webhook(client, owner, monkeypatch):
    monkeypatch.setattr(get_settings(), "provider_webhook_secrets", "simulated:whsec_simulated_test_secret_123")
    vproviders.use(vproviders.SimulatedVerificationProvider(async_mode=True))
    fl = member(client)
    pending = verify_identity(client, fl)
    assert pending["status"] == "pending" and client.get("/api/verification", headers=fl).json()["level"] == 0
    check = run(client, vservice.checks.get, pending["id"])
    result = vproviders.pending_result(check["provider_ref"])
    event = {"id": "evt_1", "type": "verification.completed",
             "data": {"reference": check["provider_ref"], "status": result.status, "reasons": result.reasons,
                      "result": result.data}}
    assert _signed(client, event).json()["result"] == {"matched": True, "status": "passed"}
    assert _signed(client, event).json()["status"] == "duplicate"
    assert client.get("/api/verification", headers=fl).json()["level"] == 1


def test_verification_routes_need_the_simulated_module_invite_in_invited_mode(client, owner, monkeypatch):
    monkeypatch.setattr(get_settings(), "simulated_modules", "invited")
    fl = member(client)
    assert client.get("/api/verification", headers=fl).status_code == 403
    assert client.get("/api/verification", headers=owner).status_code == 200


def test_orders_store_is_untouched_by_income_checks(client, owner):
    """Income verification reads orders; it never changes them."""
    fl = member(client)
    verify_identity(client, fl)
    order = make_order(client, "fl@example.com", status="completed", amount=5_000.0)
    client.post("/api/verification/income", headers=fl, json={
        "declaredAnnualCents": 5_000_00, "source": "platform_earnings", "method": "platform_earnings"})
    after = run(client, order_store.get_order, uid(client, "fl@example.com"), order["id"])
    assert after["version"] == order["version"]
