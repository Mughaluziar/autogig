"""Verification and credit documents are purged after decision + VERIFICATION_RETENTION_YEARS; audit records stay."""
import base64
from datetime import timedelta

from conftest import bearer, run, signup
from app import records
from app.capital import store as cstore
from app.compliance import audit
from app.verification import retention, service as verification
from test_credit import APP, freelancer, owner, pool  # noqa: F401

PDF = b"%PDF-1.4 test document"
IDENTITY = {"legalName": "Test Person", "dateOfBirth": "1990-04-02", "country": "US", "idType": "passport"}


async def _backdate_check(check_id, days):
    check = await verification.checks.get(check_id)
    return await verification.checks.update(check_id, {"completed_at": records.now() - timedelta(days=days),
                                                       "expires_at": records.now() - timedelta(days=days - 10)},
                                            expect_version=check["version"])


async def _backdate_decision(app_id, days):
    app = await cstore.get("credit_applications", app_id)
    return await cstore.update("credit_applications", app_id, {"decision": {**app["decision"],
                                                                            "at": records.now() - timedelta(days=days)}},
                               expect_version=app["version"])


def test_old_checks_and_documents_are_purged_but_current_ones_and_audit_stay(client, owner):
    member = bearer(signup(client, email="old@example.com")["token"])
    failed = client.post("/api/verification/identity", headers=member, json={**IDENTITY, "idNumber": "X1230000"}).json()
    passed = client.post("/api/verification/identity", headers=member, json={**IDENTITY, "idNumber": "X1234567"}).json()
    assert failed["status"] == "failed" and passed["status"] == "passed"
    run(client, _backdate_check, failed["id"], 6 * 365)

    pool(client, owner)
    fl = freelancer(client, owner)
    app = client.post("/api/credit/applications", headers=fl, json=APP).json()
    doc = client.post(f"/api/credit/applications/{app['id']}/documents", headers=fl,
                      json={"label": "Contract", "contentBase64": base64.b64encode(PDF).decode()}).json()
    client.post(f"/api/credit/admin/applications/{app['id']}/decision", headers=owner,
                json={"approve": False, "reasonCodes": ["project_risk"]})

    first = run(client, retention.run_verification_retention)
    assert first["checksPurged"] == 1 and first["creditDocumentsPurged"] == 0          # the decision is recent
    old = run(client, verification.checks.get, failed["id"])
    assert old["input"] == {"purged": True} and old["fingerprint"] is None and old["status"] == "failed"
    assert run(client, verification.checks.get, passed["id"])["input"]["legal_name"] == "Test Person"   # still valid

    run(client, _backdate_decision, app["id"], 6 * 365)
    second = run(client, retention.run_verification_retention)
    assert second["creditDocumentsPurged"] == 1 and second["checksPurged"] == 0
    assert run(client, cstore.get, "credit_documents", doc["id"]) is None
    assert client.get(f"/api/credit/documents/{doc['id']}", headers=fl).status_code == 404
    assert run(client, retention.run_verification_retention) == {**second, "creditDocumentsPurged": 0}   # idempotent

    async def trail():
        return [e async for e in audit._iterate()]
    credit_audit = client.get("/api/credit/admin/audit", headers=owner).json()
    assert any(a["action"] == "document_purged" for a in credit_audit)
    assert any(a["action"] == "application_declined" for a in credit_audit)             # audit kept
    assert any(e.get("action") == "verification.data_purged" for e in run(client, trail))
    assert run(client, audit.verify_chain)["ok"]
