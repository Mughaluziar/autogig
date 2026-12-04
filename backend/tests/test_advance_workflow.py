"""Cash advance (early payment) workflow: order verification evidence, risk-graded eligibility and terms, the
approval route (automatic, one approver, two approvers), repayment from the balance, repayment tracking, and the
ledger staying consistent with the advance records throughout."""
from datetime import timedelta

from conftest import bearer, run, signup
from app.capital import ledger, store as cstore
from app.compliance import approvals, risk
from test_capital import (_force, assert_books_balance, freelancer, investor, key, make_order, owner,  # noqa: F401
                          uid)
from test_compliance_core import staff
from test_marketplace import fund_wallet
from test_verification import consent, link_bank, verify_identity


def quote(client, headers, order, principal=None):
    body = {"orderId": order["id"]} | ({"principalCents": principal} if principal else {})
    res = client.post("/api/capital/advances/quote", headers=headers, json=body)
    assert res.status_code == 200, res.text
    return res.json()


def accept(client, headers, quoted):
    res = client.post(f"/api/capital/advances/{quoted['id']}/accept", headers=headers, json={"acceptTerms": True})
    assert res.status_code == 200, res.text
    return res.json()


def decide(client, headers, approval_id, approve=True, note=""):
    return client.post(f"/api/compliance/approvals/{approval_id}/decision", headers=headers,
                       json={"approve": approve, "note": note})


async def _flag(rule, user_id):
    return await risk.raise_flag(rule, user_id=user_id, subject_type="user", subject_id=user_id)


def pool(client, headers):
    return client.get("/api/capital/pool", headers=headers).json()


# ------------------------------------------------------------------------------------------------ automatic route
def test_a_small_low_risk_advance_disburses_on_acceptance_with_its_evidence(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    order = make_order(client, "fl@example.com", client_name="Acme")
    rows = client.get("/api/capital/early-pay/orders", headers=fl).json()
    uw = rows[0]["underwriting"]
    assert uw["risk"]["grade"] == "B" and uw["advanceRateBps"] == 7_000 and uw["feeBps"] == 300
    assert {f["code"] for f in uw["risk"]["factors"]} == {"base", "verification", "no_history"}
    q = quote(client, fl, order)
    assert q["approvalRoute"] == {"route": "auto", "required": 1, "reasons": []}
    assert q["orderEvidence"]["status_source"] == "api_sync" and q["orderEvidence"]["client"] == "Acme"
    adv = accept(client, fl, q)
    assert adv["status"] == "active" and adv["principalCents"] == 700_00
    assert client.get("/api/compliance/approvals", headers=owner).json() == []
    actions = [e["action"] for e in client.get("/api/compliance/audit?subjectType=advance", headers=owner).json()["entries"]]
    assert actions == ["advance.disbursed", "advance.auto_approved"]
    assert_books_balance(client)


# ------------------------------------------------------------------------------------------------ manual routes
def test_a_larger_advance_waits_for_one_approver_and_moves_no_money_until_then(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    officer = staff(client, owner, "officer@example.com", ["compliance_officer"])
    order = make_order(client, "fl@example.com", amount=2_000.0)
    q = quote(client, fl, order)
    assert q["principalCents"] == 1_400_00 and q["approvalRoute"]["route"] == "manual"
    adv = accept(client, fl, q)
    assert adv["status"] == "pending_approval" and adv["approvalId"]
    assert pool(client, fl)["outstandingCents"] == 0
    # Waiting counts against the freelancer's limit and holds the order.
    assert client.post("/api/capital/advances/quote", headers=fl, json={"orderId": order["id"]}).status_code == 422
    assert client.get("/api/compliance/approvals", headers=fl).status_code == 403
    queue = client.get("/api/compliance/approvals", headers=officer).json()
    assert len(queue) == 1 and queue[0]["kind"] == "advance" and queue[0]["required"] == 1
    assert queue[0]["risk"]["grade"] == "B" and queue[0]["context"]["order_evidence"]["verification_status"] == "verified"
    done = decide(client, officer, adv["approvalId"]).json()
    assert done["status"] == "executed"
    detail = client.get(f"/api/capital/advances/{adv['id']}", headers=fl).json()
    assert detail["advance"]["status"] == "active" and detail["approval"]["approvals"] == 1
    assert pool(client, fl)["outstandingCents"] == 1_400_00
    assert_books_balance(client)


def test_over_the_threshold_two_different_approvers_are_needed(client, owner):
    investor(client, owner, deposit_cents=1_000_000)
    fl = freelancer(client, owner)
    one = staff(client, owner, "one@example.com", ["compliance_officer"])
    two = staff(client, owner, "two@example.com", ["compliance_officer"])
    order = make_order(client, "fl@example.com", amount=3_500.0)
    adv = accept(client, fl, quote(client, fl, order, principal=2_100_00))
    approval = client.get(f"/api/compliance/approvals/{adv['approvalId']}", headers=one).json()
    assert approval["required"] == 2
    assert decide(client, one, adv["approvalId"]).json()["awaitingSecond"]
    assert decide(client, one, adv["approvalId"]).status_code == 409
    assert pool(client, fl)["outstandingCents"] == 0
    assert decide(client, two, adv["approvalId"]).json()["status"] == "executed"
    assert pool(client, fl)["outstandingCents"] == 2_100_00


def test_nobody_approves_their_own_advance(client, owner):
    investor(client, owner)
    officer = staff(client, owner, "officer@example.com", ["compliance_officer"])
    officer_id = uid(client, "officer@example.com")
    client.post("/api/capital/verification", headers=officer, json={"legalName": "Officer Person", "country": "US",
                                                                    "roles": ["freelancer"]})
    client.post(f"/api/capital/admin/verifications/{officer_id}", headers=owner, json={"approve": True})
    order = make_order(client, "officer@example.com", amount=2_000.0)
    adv = accept(client, officer, quote(client, officer, order))
    assert decide(client, officer, adv["approvalId"]).status_code == 403
    assert decide(client, owner, adv["approvalId"]).json()["status"] == "executed"
    # The legacy identity review refuses a self-review too.
    assert client.post(f"/api/capital/admin/verifications/{uid(client, 'owner@example.com')}", headers=owner,
                       json={"approve": True}).status_code in (403, 404)


def test_rejected_expired_and_withdrawn_requests_free_the_order(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    order = make_order(client, "fl@example.com", amount=2_000.0)
    adv = accept(client, fl, quote(client, fl, order))
    assert decide(client, owner, adv["approvalId"], approve=False).status_code == 422
    assert decide(client, owner, adv["approvalId"], approve=False, note="Client has no history on the platform.").status_code == 200
    declined = client.get(f"/api/capital/advances/{adv['id']}", headers=fl).json()["advance"]
    assert declined["status"] == "declined" and declined["declineNote"] == "Client has no history on the platform."

    again = accept(client, fl, quote(client, fl, order))                      # the order is free again
    record = run(client, approvals.get, again["approvalId"])
    run(client, _force_approval, record["id"], {"expires_at": cstore.now() - timedelta(minutes=1)})
    assert client.post("/api/capital/admin/run-jobs", headers=owner).json()["approvalsExpired"] == 1
    assert client.get(f"/api/capital/advances/{again['id']}", headers=fl).json()["advance"]["status"] == "expired"

    third = accept(client, fl, quote(client, fl, order))
    assert client.post(f"/api/capital/advances/{third['id']}/withdraw", headers=fl).json()["status"] == "withdrawn"
    assert run(client, approvals.get, third["approvalId"])["status"] == "cancelled"
    assert client.post(f"/api/capital/advances/{third['id']}/withdraw", headers=fl).status_code == 409


async def _force_approval(approval_id, fields):
    current = await approvals.approvals.get(approval_id)
    return await approvals.approvals.update(approval_id, fields, expect_version=current["version"])


# ------------------------------------------------------------------------------------------------ risk drives route
def test_open_flags_route_small_advances_to_review_and_critical_ones_block(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    fl_id = uid(client, "fl@example.com")
    run(client, _flag, "bank.name_mismatch", fl_id)                           # high
    order = make_order(client, "fl@example.com")
    q = quote(client, fl, order, principal=300_00)
    assert q["approvalRoute"]["route"] == "manual" and "Open risk flags need a reviewer." in q["approvalRoute"]["reasons"]
    adv = accept(client, fl, q)
    assert decide(client, owner, adv["approvalId"]).status_code == 422       # over a high flag: needs a note
    assert decide(client, owner, adv["approvalId"], note="Holder name is the trading name; documents on file.").status_code == 200

    run(client, _flag, "background.sanctions_hit", fl_id)                     # critical
    res = client.post("/api/capital/advances/quote", headers=fl, json={"orderId": make_order(client, "fl@example.com")["id"]})
    assert res.status_code == 422 and any("reviewer has to clear" in r for r in res.json()["reasons"])


def test_better_verification_and_delivered_work_earn_grade_a_terms(client, owner):
    investor(client, owner)
    fl = bearer(signup(client, email="fl@example.com")["token"])
    verify_identity(client, fl)
    acct = link_bank(client, fl)
    client.post(f"/api/verification/bank-accounts/{acct['id']}", headers=fl, json={"method": "instant"})
    consent(client, fl, "background")
    client.post("/api/verification/background", headers=fl)
    client.post("/api/verification/income", headers=fl, json={"declaredAnnualCents": 50_000_00, "source": "employment",
                                                              "method": "payroll"})
    order = make_order(client, "fl@example.com", status="delivered")
    q = quote(client, fl, order)
    assert q["risk"]["grade"] == "A" and q["advanceRateBps"] == 8_000 and q["feeBps"] == 250
    assert q["principalCents"] == 800_00 and q["feeCents"] == 20_00


def test_many_advances_in_a_week_raise_a_velocity_flag(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    for _ in range(3):
        accept(client, fl, quote(client, fl, make_order(client, "fl@example.com"), principal=100_00))
    flags = client.get("/api/compliance/flags", headers=owner).json()
    assert [f["rule"] for f in flags] == ["advance.velocity"]


# ------------------------------------------------------------------------------------------------ repayment
def test_repaying_from_the_balance_is_checked_and_posted_atomically(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    adv = accept(client, fl, quote(client, fl, make_order(client, "fl@example.com"), principal=500_00))
    fund_wallet(client, fl, 100_00)
    url = f"/api/capital/advances/{adv['id']}/repay"
    short = client.post(url, headers=fl, json={"amountCents": 300_00, "source": "wallet"})
    assert short.status_code == 409 and "Autopilot balance" in short.json()["detail"]
    unchanged = client.get(f"/api/capital/advances/{adv['id']}", headers=fl).json()
    assert unchanged["advance"]["repayments"] == [] and unchanged["principalDueCents"] == 500_00
    paid = client.post(url, headers=fl, json={"amountCents": 100_00, "source": "wallet"}).json()
    assert paid["principalDueCents"] == 400_00 and paid["repayments"][0]["source"] == "wallet"
    assert client.get("/api/banking/overview", headers=fl).json()["balances"]["usdCents"] == 0
    entry = next(e for e in run(client, ledger.entries) if e["kind"] == "advance_repayment")
    assert {(l["account"], l["amount"]) for l in entry["lines"]} >= {
        (f"wallet:{uid(client, 'fl@example.com')}", -100_00), ("clearing:advance_repayments", 100_00)}
    assert client.post(url, headers=fl, json={"amountCents": 415_00}).json()["status"] == "repaid"
    assert_books_balance(client)


async def _record_unposted_wallet_repayment(advance_id, amount):
    adv = await cstore.get("capital_advances", advance_id)
    rep = {"id": "r-crash", "amount_cents": amount, "principal_cents": amount, "fee_cents": 0, "source": "wallet",
           "recovery": False, "prior_status": "active", "at": cstore.now(), "posted": False}
    return await cstore.update("capital_advances", advance_id, {
        "repayments": [rep], "principal_repaid_cents": amount}, expect_version=adv["version"])


def test_an_interrupted_wallet_repayment_the_balance_no_longer_covers_is_reverted(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    adv = accept(client, fl, quote(client, fl, make_order(client, "fl@example.com"), principal=500_00))
    run(client, _record_unposted_wallet_repayment, adv["id"], 200_00)        # crashed between intent and post
    client.post("/api/capital/admin/run-jobs", headers=owner)
    after = client.get(f"/api/capital/advances/{adv['id']}", headers=fl).json()
    assert after["advance"]["repayments"] == [] and after["principalDueCents"] == 500_00
    assert client.get("/api/compliance/ledger-integrity", headers=owner).json()["ok"]


def test_repayment_tracking_follows_due_date_grace_and_default(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    adv = accept(client, fl, quote(client, fl, make_order(client, "fl@example.com"), principal=500_00))
    detail = client.get(f"/api/capital/advances/{adv['id']}", headers=fl).json()
    assert detail["stage"] == "upcoming" and detail["daysToDue"] in (29, 30) and detail["totalCents"] == 515_00
    assert [t["action"] for t in detail["timeline"]] == ["advance.disbursed", "advance.auto_approved"]
    assert detail["ledger"][0]["kind"] == "advance_disbursed"
    run(client, _force, "capital_advances", adv["id"], {"due_at": cstore.now() - timedelta(days=2)})
    client.post("/api/capital/admin/run-jobs", headers=owner)
    grace = client.get(f"/api/capital/advances/{adv['id']}", headers=fl).json()
    assert grace["stage"] == "grace" and grace["advance"]["status"] == "overdue" and grace["daysOverdue"] == 2
    run(client, _force, "capital_advances", adv["id"], {"due_at": cstore.now() - timedelta(days=20)})
    client.post("/api/capital/admin/run-jobs", headers=owner)
    gone = client.get(f"/api/capital/advances/{adv['id']}", headers=fl).json()
    assert gone["stage"] == "defaulted"
    rules = {f["rule"] for f in client.get("/api/compliance/flags", headers=owner).json()}
    assert {"advance.overdue", "advance.default"} <= rules
    assert client.get("/api/compliance/ledger-integrity", headers=owner).json()["ok"]
    assert_books_balance(client)


# ------------------------------------------------------------------------------------------------ ledger integrity
def test_ledger_integrity_catches_records_that_disagree_with_the_ledger(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    adv = accept(client, fl, quote(client, fl, make_order(client, "fl@example.com"), principal=500_00))
    view = client.get("/api/compliance/ledger-integrity", headers=owner).json()
    assert view["ok"] and {c["key"] for c in view["checks"]} >= {"zero_sum", "advance_subledger", "payouts_recorded"}
    run(client, _force, "capital_advances", adv["id"], {"principal_repaid_cents": 100_00})  # a record edited behind the ledger
    broken = client.get("/api/compliance/ledger-integrity", headers=owner).json()
    assert not broken["ok"] and not next(c for c in broken["checks"] if c["key"] == "advance_subledger")["ok"]
    flag = client.get("/api/compliance/flags?severity=critical", headers=owner).json()
    assert [f["rule"] for f in flag] == ["ledger.integrity"]


def test_an_approval_honours_the_approved_terms_when_the_grade_drifts_but_not_a_critical_flag(client, owner):
    investor(client, owner, deposit_cents=1_000_000)
    fl = freelancer(client, owner)
    fl_id = uid(client, "fl@example.com")
    big = make_order(client, "fl@example.com", amount=2_400.0)
    adv = accept(client, fl, quote(client, fl, big))                       # grade B: 70% = $1,680, one approver
    assert adv["status"] == "pending_approval" and adv["principalCents"] == 1_680_00
    run(client, _flag, "advance.velocity", fl_id)                           # medium: now grade C (60% = $1,440)
    assert client.get("/api/capital/early-pay/orders", headers=fl).json()[0]["underwriting"]["risk"]["grade"] == "C"
    assert decide(client, owner, adv["approvalId"]).json()["status"] == "executed"
    sent = client.get(f"/api/capital/advances/{adv['id']}", headers=fl).json()["advance"]
    assert sent["status"] == "active" and sent["principalCents"] == 1_680_00 and sent["feeBps"] == 300

    other = accept(client, fl, quote(client, fl, make_order(client, "fl@example.com", amount=2_000.0)))
    run(client, _flag, "kyc.duplicate_identity", fl_id)                     # critical: blocks even an approved request
    failed = decide(client, owner, other["approvalId"]).json()
    assert failed["status"] == "failed" and "reviewer has to clear" in failed["executionError"]
    assert client.get(f"/api/capital/advances/{other['id']}", headers=fl).json()["advance"]["status"] == "cancelled"
    assert_books_balance(client)
