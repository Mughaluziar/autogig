"""Compliance dashboard read models: the overview KPIs, one person's case, the audit log views and export."""
import csv
import io

from conftest import bearer, signup
from test_capital import _seed_fund, freelancer, investor, make_order, owner, platform_reports, run, uid  # noqa: F401
from test_compliance_core import staff
from test_verification import verify_identity


def test_overview_counts_every_queue_on_a_real_workflow(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    member = bearer(signup(client, email="kyc@example.com")["token"])
    verify_identity(client, member, idNumber="AB121111")                       # waits for review
    order = make_order(client, "fl@example.com", amount=2_000.0)
    quoted = client.post("/api/capital/advances/quote", headers=fl, json={"orderId": order["id"]}).json()
    client.post(f"/api/capital/advances/{quoted['id']}/accept", headers=fl, json={"acceptTerms": True})
    covered = make_order(client, "fl@example.com")
    client.post("/api/capital/coverages", headers=fl, json={"orderId": covered["id"], "acceptTerms": True, "tier": "basic"})
    view = client.get("/api/compliance/overview", headers=owner).json()
    assert view["verification"]["byType"]["identity"] == {"in_review": 1} and view["verification"]["inReview"] == 1
    assert view["verification"]["verifiedUsers"] == 2                         # the investor and freelancer (operator-reviewed)
    assert view["approvals"]["open"] == 1 and view["approvals"]["byKind"] == {"advance": 1}
    assert view["advances"]["byStatus"]["pending_approval"] == 1 and view["advances"]["outstandingCents"] == 0
    assert view["protection"]["byTier"] == {"basic": 1} and view["protection"]["activeCovers"] == 1
    assert view["providers"]["allSimulated"] and view["providers"]["operations"]["byStatus"]["settled"] == 1
    assert view["config"]["version"] == 0 and view["approvals"]["dualControl"] is True
    assert view["audit"]["last24h"] >= 4


def test_a_persons_case_gathers_everything_without_identifiers(client, owner):
    investor(client, owner)
    fl = freelancer(client, owner)
    client.post("/api/banking/accounts", headers=fl, json={"holder": "Test Person", "routing": "021000021",
                                                          "accountNumber": "000123456789", "kind": "checking"})
    order = make_order(client, "fl@example.com")
    quoted = client.post("/api/capital/advances/quote", headers=fl, json={"orderId": order["id"]}).json()
    client.post(f"/api/capital/advances/{quoted['id']}/accept", headers=fl, json={"acceptTerms": True})
    analyst = staff(client, owner, "analyst@example.com", ["compliance_analyst"])
    case = client.get(f"/api/compliance/users/{uid(client, 'fl@example.com')}", headers=analyst).json()
    assert case["account"]["email"] == "fl@example.com" and case["verification"]["level"] == 1
    assert case["verification"]["legacyIdentity"] and len(case["advances"]) == 1 and len(case["operations"]) == 1
    text = str(case)
    assert "000123456789" not in text and "021000021" not in text and "microDeposits" not in text
    assert "fingerprint" not in text
    assert any(e["action"] == "advance.auto_approved" for e in case["audit"])


def test_audit_log_pages_filters_exports_and_verifies(client, owner):
    fl = freelancer(client, owner)
    run(client, _seed_fund, 1_000_00)
    for _ in range(3):
        order = make_order(client, "fl@example.com")
        client.post("/api/capital/coverages", headers=fl, json={"orderId": order["id"], "acceptTerms": True})
    auditor = staff(client, owner, "auditor@example.com", ["auditor"])
    page = client.get("/api/compliance/audit?action=protection.&limit=2", headers=auditor).json()
    assert [e["action"] for e in page["entries"]] == ["protection.cover_bought"] * 2 and page["nextBefore"]
    rest = client.get(f"/api/compliance/audit?action=protection.&limit=2&before={page['nextBefore']}", headers=auditor).json()
    assert len(rest["entries"]) == 1 and rest["nextBefore"] is None
    exported = client.get("/api/compliance/audit/export.csv?action=protection.", headers=auditor)
    assert exported.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(exported.text)))
    assert rows[0][:5] == ["seq", "at", "actor_kind", "actor_email", "action"] and len(rows) == 4
    assert client.get("/api/compliance/audit/verify", headers=auditor).json()["ok"]
    actions = [e["action"] for e in client.get("/api/compliance/audit?action=audit.", headers=owner).json()["entries"]]
    assert actions == ["audit.verified", "audit.exported"]
    analyst = staff(client, owner, "analyst@example.com", ["compliance_analyst"])
    assert client.get("/api/compliance/audit/export.csv", headers=analyst).status_code == 403


def test_flag_triage_needs_notes_and_is_never_about_yourself(client, owner):
    fl = freelancer(client, owner)
    analyst = staff(client, owner, "analyst@example.com", ["compliance_analyst"])
    verify_identity(client, fl, idNumber="ZZ000000", legalName="Second Try")  # fails -> kyc.failed
    flag = client.get("/api/compliance/flags", headers=analyst).json()[0]
    url = f"/api/compliance/flags/{flag['id']}"
    assert client.post(url, headers=analyst, json={"action": "acknowledge"}).json()["status"] == "acknowledged"
    assert client.post(url, headers=analyst, json={"action": "resolve"}).status_code == 422
    done = client.post(url, headers=analyst, json={"action": "resolve", "note": "Re-verified on a video call."}).json()
    assert done["status"] == "resolved" and done["resolution"]["by"] == "analyst@example.com"
    assert client.get("/api/compliance/flags", headers=analyst).json() == []
    assert client.post(url, headers=analyst, json={"action": "reopen"}).json()["status"] == "open"
    own = staff(client, owner, "self@example.com", ["compliance_analyst"])
    verify_identity(client, own, idNumber="SS110000", legalName="Self Person")
    mine = next(f for f in client.get("/api/compliance/flags", headers=owner).json()
                if f["userId"] == uid(client, "self@example.com"))
    assert client.post(f"/api/compliance/flags/{mine['id']}", headers=own,
                       json={"action": "dismiss", "note": "Not me"}).status_code == 403
