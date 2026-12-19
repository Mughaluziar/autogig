"""Safety Net advances: eligibility from verified earnings, the Reliability Ranking, fraud signals, limits, the approval
workflow, repayment, extension, default, and strict separation from insurance and from Project Credit."""
import pytest

from conftest import run
from app.capital import ledger as capital_ledger
from app.compliance import risk
from app.credit import service as credit
from app.protection import funding, ledger as pledger
from protection_helpers import (approve, consent, fund_facility, give_income, key, member, officer, steady_then_quiet,
                                uid)
from test_capital import owner  # noqa: F401  (fixture)
from test_credit import top_up

DISCLOSURE = "disclosure:income_bridge"


def advances(client, headers):
    return client.get("/api/protection/advances", headers=headers).json()


def apply(client, headers, cents=1_000_00, installments=3, first_due=30, **extra):
    return client.post("/api/protection/advances", headers=headers, json={
        "amountCents": cents, "installments": installments, "firstDueDays": first_due, "reason": "No sales for two months",
        "idempotencyKey": key(), **extra})


def ready(client, owner, monkeypatch, *, plan=None, email="fl@example.com"):
    """A level-2 freelancer with a good record and two quiet months, and a funded facility."""
    give_income(monkeypatch, plan or steady_then_quiet())
    fl = member(client, email, level=2)
    consent(client, fl, DISCLOSURE)
    fund_facility(client, owner)
    return fl


def test_good_record_with_two_months_without_sales_can_get_an_advance(client, owner, monkeypatch):
    fl = ready(client, owner, monkeypatch)
    a = advances(client, fl)["assessment"]
    assert a["eligible"], a["reasons"]
    assert a["earnings"]["summary"]["monthsSinceLastIncome"] == 2
    assert a["ranking"]["tier"] in ("A", "B") and len(a["ranking"]["components"]) == 7
    assert all(c["reason"] and 0 <= c["points"] <= c["max"] for c in a["ranking"]["components"])
    # $2,000 average over 12 months (10 of them inside the window), capped by 30% of yearly income and the facility cap.
    basis = a["limitBasis"]
    assert a["limitCents"] == min(basis["byIncomeCents"], basis["byAffordabilityCents"], 5_000_00, basis["facilityCapCents"]) // 5_000 * 5_000
    assert a["separateFromInsurance"]

    quote = client.post("/api/protection/advances/quote", headers=fl, json={"amountCents": 1_000_00, "installments": 3,
                                                                           "firstDueDays": 45}).json()["quote"]
    assert quote["feeCents"] == 1_000_00 * a["feeBps"] // 10_000 and sum(quote["installmentCents"]) == quote["totalCents"]
    assert quote["lateFeeCents"] == 0 and quote["earlyRepaymentCostCents"] == 0 and quote["extensionsAllowed"] == 1


def test_application_needs_the_disclosure_verification_and_history(client, owner, monkeypatch):
    give_income(monkeypatch, steady_then_quiet())
    fund_facility(client, owner)
    unverified = member(client, "new@example.com", level=1)
    consent(client, unverified, DISCLOSURE)
    res = apply(client, unverified)
    assert res.status_code == 403 and "bank account" in res.json()["detail"]

    fl = member(client, "fl@example.com", level=2)
    assert apply(client, fl).status_code == 428                       # disclosure not accepted yet
    consent(client, fl, DISCLOSURE)
    give_income(monkeypatch, {2: 2_000_00, 3: 2_000_00})            # too little history
    res = apply(client, fl)
    assert res.status_code == 403 and "6 of the last 12 months" in res.json()["detail"]
    give_income(monkeypatch, steady_then_quiet(quiet=6, active=6))   # gap too long for a repayable advance
    a = advances(client, fl)["assessment"]
    assert not a["eligible"] and any("assistance and career support" in r for r in a["reasons"])


def test_no_facility_capital_means_no_advance_and_says_why(client, owner, monkeypatch):
    give_income(monkeypatch, steady_then_quiet())
    fl = member(client, level=2)
    a = advances(client, fl)["assessment"]
    assert not a["eligible"] and a["limitCents"] == 0
    assert any("capital isn't available" in r for r in a["reasons"])


def test_full_lifecycle_approval_offer_accept_repay_on_the_bridge_book(client, owner, monkeypatch):
    fl = ready(client, owner, monkeypatch)
    res = apply(client, fl, cents=1_000_00, installments=2, first_due=45)
    assert res.status_code == 200, res.text
    app = res.json()
    assert app["status"] == "submitted" and app["product"] == "income_bridge" and app["approvalId"]
    # Owners can't use the Project Credit decision path for it.
    assert client.post(f"/api/credit/admin/applications/{app['id']}/decision", headers=owner,
                       json={"approve": True, "grade": "A", "feeBps": 200, "installments": 2, "principalCents": 1_000_00}).status_code == 409
    approve(client, owner, app["approvalId"])
    mine = advances(client, fl)
    offered = next(a for a in mine["applications"] if a["id"] == app["id"])
    assert offered["status"] == "offered" and offered["offer"]["firstDueDays"] == 45
    # Accepting from the Project Credit screen is refused; the protection route works.
    assert client.post(f"/api/credit/applications/{app['id']}/accept", headers=fl, json={"acceptTerms": True}).status_code == 409
    res = client.post(f"/api/protection/advances/{app['id']}/accept", headers=fl, json={"acceptTerms": True})
    assert res.status_code == 200, res.text
    agr = res.json()
    assert agr["product"] == "income_bridge" and agr["principalCents"] == 1_000_00
    first_due = agr["schedule"][0]["dueAt"]
    assert first_due > agr["acceptedAt"]

    bal = run(client, capital_ledger.balances)
    assert capital_ledger.usd(bal, "bridge:receivable") == 1_000_00 and capital_ledger.usd(bal, "credit:receivable") == 0
    stored = run(client, lambda: credit.store.get("credit_agreements", agr["id"]))
    total = credit.total_open(stored["schedule"])
    # The advance was paid into the member's AutoGig balance; repayments come from it, so add the fee first.
    assert capital_ledger.usd(bal, f"wallet:{stored['user_id']}") == 1_000_00
    top_up(client, stored["user_id"], total - 1_000_00)
    res = client.post(f"/api/protection/advances/agreements/{agr['id']}/repay", headers=fl,
                      json={"amountCents": total, "idempotencyKey": key()})
    assert res.status_code == 200 and res.json()["status"] == "repaid"
    bal = run(client, capital_ledger.balances)
    assert capital_ledger.usd(bal, "bridge:receivable") == 0 and -capital_ledger.usd(bal, "bridge:income") == total - 1_000_00
    # The protection ledger (premiums, assistance, savings, operations) never saw any of it.
    assert run(client, pledger.balances) == {}


def test_extension_moves_unpaid_installments_once_without_a_fee(client, owner, monkeypatch):
    fl = ready(client, owner, monkeypatch)
    app = apply(client, fl, cents=600_00, installments=2).json()
    approve(client, owner, app["approvalId"])
    agr = client.post(f"/api/protection/advances/{app['id']}/accept", headers=fl, json={"acceptTerms": True}).json()
    res = client.post(f"/api/protection/advances/agreements/{agr['id']}/extend", headers=fl, json={"reason": "Client paid late"})
    assert res.status_code == 200
    moved = res.json()
    assert moved["schedule"][0]["dueAt"] > agr["schedule"][0]["dueAt"]
    assert sum(i["feeCents"] for i in moved["schedule"]) == sum(i["feeCents"] for i in agr["schedule"])
    assert client.post(f"/api/protection/advances/agreements/{agr['id']}/extend", headers=fl, json={}).status_code == 409


def test_default_after_sixty_days_writes_off_on_the_bridge_book_and_flags(client, owner, monkeypatch):
    from datetime import timedelta
    fl = ready(client, owner, monkeypatch)
    app = apply(client, fl, cents=500_00, installments=1).json()
    approve(client, owner, app["approvalId"])
    agr = client.post(f"/api/protection/advances/{app['id']}/accept", headers=fl, json={"acceptTerms": True}).json()
    later = credit.now() + timedelta(days=30 + credit.DEFAULT_AFTER_DAYS + 1)
    run(client, lambda: credit.run_jobs(at=later))
    done = run(client, lambda: credit.store.get("credit_agreements", agr["id"]))
    assert done["status"] == "defaulted" and done["written_off_cents"] == 500_00
    bal = run(client, capital_ledger.balances)
    assert capital_ledger.usd(bal, "bridge:losses") == 500_00 and capital_ledger.usd(bal, "credit:losses") == 0
    member_id = uid(client, "fl@example.com")
    flags = run(client, lambda: risk.open_flags(member_id))
    assert any(f["rule"] == "safety_net.default" for f in flags)
    assert not advances(client, fl)["assessment"]["eligible"]          # a default blocks a new advance


def test_never_stacked_with_project_credit(client, owner, monkeypatch):
    fl = ready(client, owner, monkeypatch)
    app = apply(client, fl).json()
    assert app["status"] == "submitted"
    assert apply(client, fl).status_code in (403, 409)
    assert any("never stacked" in r for r in advances(client, fl)["assessment"]["reasons"])
    # The same account can't open Project Credit meanwhile either (identity verification also verified capital KYC).
    res = client.post("/api/credit/applications", headers=fl, json={"title": "Website build",
                                                                    "description": "A real project for a returning client",
                                                                    "requestedCents": 1_000_00, "installments": 2})
    assert res.status_code == 409 and "never stacked" in res.json()["detail"]


def test_fraud_signals_send_it_to_two_people_and_explain(client, owner, monkeypatch):
    plan = steady_then_quiet(quiet=1, active=11)
    plan[0] = 9_000_00                                                  # sudden spike this month
    fl = ready(client, owner, monkeypatch, plan=plan)
    a = advances(client, fl)["assessment"]
    assert any(s["code"] == "income_spike" for s in a["signals"]) and a["manualReview"]
    res = apply(client, fl, cents=500_00)
    assert res.status_code == 200, res.text
    approval = client.get(f"/api/compliance/approvals/{res.json()['approvalId']}", headers=owner).json()
    assert approval["required"] == 2
    assert any(f["rule"] == "income_spike" for f in approval["risk"]["flags"])
    assert approval["context"]["narrative"]["source"] == "template"   # no model configured in tests
    # One approver isn't enough; the second must be a different person.
    approve(client, owner, approval["id"])
    second = officer(client, owner)
    out = approve(client, second, approval["id"])
    assert out["status"] == "executed"


def test_ranking_rules_are_pure_and_explainable():
    months = [{"month": f"2026-{m:02d}", "total": 2_000_00} for m in range(1, 13)]
    prof = {"earnings": {"months": months, "summary": {
        "monthsWithIncome12": 12, "avgMonthly12Cents": 2_000_00, "firstIncomeMonth": "2025-01", "volatilityPermille": 100,
        "items12": 14}}, "verificationLevel": 3, "repayment": {"repaid": 2, "defaulted": 0, "late_now": 0, "extended": 0},
        "riskFlags": [], "openFunding": {"application": None, "agreement": None}}
    r = funding.rank(prof)
    assert r["tier"] == "A" and r["points"] == sum(c["points"] for c in r["components"])
    prof["repayment"]["defaulted"] = 1
    assert funding.rank(prof)["points"] < r["points"]


@pytest.mark.parametrize("plan,expect", [({2: 2_000_00}, False), (steady_then_quiet(), True)])
def test_eligibility_tracks_history(client, owner, monkeypatch, plan, expect):
    give_income(monkeypatch, plan)
    fund_facility(client, owner)
    fl = member(client, level=2)
    assert advances(client, fl)["assessment"]["eligible"] is expect
