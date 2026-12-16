"""Emergency assistance (AT-5): one open request per kind, a reviewer decides (two above the threshold, never the same
person twice), the grant is paid exactly once from the assistance fund, and the monthly budget holds under concurrent
approvals. Documents are typed by their bytes and a reused document raises a flag."""
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from conftest import run
from app import db, records
from app.compliance import risk
from app.protection import ledger as pledger
from app.protection.partners import simulated
from protection_helpers import approve, consent, give_income, key, member, officer, ops, steady_then_quiet, uid
from test_capital import owner  # noqa: F401  (fixture)

PDF = b"%PDF-1.4\n% simulated receipt\n"


def applicant(client, monkeypatch, email="fl@example.com"):
    give_income(monkeypatch, steady_then_quiet())
    fl = member(client, email, level=1)
    run(client, db.update_user, email, {"created_at": records.now() - timedelta(days=90)})
    consent(client, fl, "disclosure:assistance_program")
    return fl


def fund(client, owner, cents=5_000_00, budget=None):
    admin = ops(client, owner)
    assert client.post("/api/protection/admin/assistance/fund", headers=admin,
                       json={"amountCents": cents, "source": "platform", "idempotencyKey": key()}).status_code == 200
    if budget is not None:
        assert client.put("/api/protection/admin/assistance/budget", headers=admin,
                          json={"monthlyBudgetCents": budget}).status_code == 200
    return admin


def ask(client, headers, kind="medical", cents=400_00):
    return client.post("/api/protection/assistance", headers=headers, json={
        "kind": kind, "amountCents": cents, "description": "An urgent dental bill after an accident last week.",
        "idempotencyKey": key()})


def test_grant_is_reviewed_reserved_and_paid_once_from_the_assistance_fund(client, owner, monkeypatch):
    fund(client, owner)
    fl = applicant(client, monkeypatch)
    res = ask(client, fl)
    assert res.status_code == 200, res.text
    app = res.json()
    assert ask(client, fl).status_code == 409                       # one open request per kind
    assert ask(client, fl, kind="hardship", cents=200_00).status_code == 200
    doc = client.post(f"/api/protection/assistance/{app['id']}/documents", headers=fl,
                      json={"label": "Receipt", "contentBase64": base64.b64encode(PDF).decode()})
    assert doc.status_code == 200 and doc.json()["mime"] == "application/pdf"
    bad = client.post(f"/api/protection/assistance/{app['id']}/documents", headers=fl,
                      json={"label": "Script", "contentBase64": base64.b64encode(b"<script>").decode()})
    assert bad.status_code == 422

    out = approve(client, owner, app["approvalId"])
    assert out["status"] == "executed"
    mine = client.get("/api/protection/assistance", headers=fl).json()["requests"]
    paid = next(r for r in mine if r["id"] == app["id"])
    assert paid["status"] == "paid" and paid["payoutReference"].startswith("SIMPAY-")
    bal = run(client, pledger.balances)
    assert bal["assistance:grants_paid"] == 400_00 and bal["assistance:cash"] == 5_000_00 - 400_00
    assert bal.get("assistance:reserved", 0) == 0
    # Replays change nothing: the approval and the payout webhook are idempotent.
    from protection_helpers import officer as _o  # noqa: F401
    from test_protection_insurance import post_event
    post_event(client, "sandbox_payouts", "payout.settled", {"reference": paid["payoutReference"]})
    assert run(client, pledger.balances)["assistance:grants_paid"] == 400_00
    assert run(client, pledger.verify)["ok"]


def test_large_grants_need_two_different_reviewers(client, owner, monkeypatch):
    fund(client, owner)
    fl = applicant(client, monkeypatch)
    app = ask(client, fl, kind="equipment", cents=900_00).json()
    first = approve(client, owner, app["approvalId"])
    assert first["status"] == "pending"
    again = client.post(f"/api/compliance/approvals/{app['approvalId']}/decision", headers=owner, json={"approve": True})
    assert again.status_code == 409                                  # one person counts once
    done = approve(client, officer(client, owner), app["approvalId"])
    assert done["status"] == "executed"
    # The member can't decide their own case even with a staff role.
    assert client.post(f"/api/compliance/approvals/{app['approvalId']}/decision", headers=fl, json={"approve": True}).status_code == 403


def test_monthly_budget_holds_under_concurrent_approvals(client, owner, monkeypatch):
    fund(client, owner, cents=10_000_00, budget=1_000_00)
    apps = []
    for i in range(4):
        fl = applicant(client, monkeypatch, email=f"m{i}@example.com")
        apps.append(ask(client, fl, cents=400_00).json())
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda a: client.post(f"/api/compliance/approvals/{a['approvalId']}/decision",
                                                      headers=owner, json={"approve": True}).json(), apps))
    executed = [r for r in results if r.get("status") == "executed"]
    assert len(executed) == 2                                       # 2 x $400 fits a $1,000 budget; a third would not
    bal = run(client, pledger.balances)
    assert bal["assistance:grants_paid"] == 800_00


def test_payout_failure_returns_the_reservation(client, owner, monkeypatch):
    fund(client, owner)
    fl = applicant(client, monkeypatch)
    app = ask(client, fl).json()
    simulated.inject("sandbox_payouts", "pay", "timeout")
    approve(client, owner, app["approvalId"])
    row = next(r for r in client.get("/api/protection/assistance", headers=fl).json()["requests"] if r["id"] == app["id"])
    assert row["status"] == "payout_failed"
    bal = run(client, pledger.balances)
    assert bal["assistance:cash"] == 5_000_00 and bal.get("assistance:reserved", 0) == 0


def test_eligibility_rules_and_duplicate_documents(client, owner, monkeypatch):
    fund(client, owner)
    give_income(monkeypatch, steady_then_quiet())
    young = member(client, "young@example.com", level=1)
    consent(client, young, "disclosure:assistance_program")
    res = ask(client, young)
    assert res.status_code == 403 and "30 days" in res.json()["detail"]
    a = applicant(client, monkeypatch, "a@example.com")
    b = applicant(client, monkeypatch, "b@example.com")
    for headers in (a, b):
        app = ask(client, headers).json()
        client.post(f"/api/protection/assistance/{app['id']}/documents", headers=headers,
                    json={"label": "Receipt", "contentBase64": base64.b64encode(PDF).decode()})
    member_id = uid(client, "b@example.com")
    flags = run(client, lambda: risk.open_flags(member_id))
    assert any(f["rule"] == "assistance.duplicate_document" for f in flags)
    assert ask(client, a, cents=5_000_00).status_code == 422         # above the kind's maximum
