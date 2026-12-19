"""Protection & Benefits Center operations: field-level encryption (R10.11), claim documents, free and smarter income-gap
alerts (R2.3), renewal and premium notices, partner statement reconciliation (R10.9 / AT-10), the staff console
(products, enrollment and claim search, manual status with a reason, manual commissions) and asynchronous bank
transfers."""
import base64

from conftest import run
from app import records
from app.protection import fieldcrypt, store
from protection_helpers import consent, key, member, ops
from test_capital import owner  # noqa: F401  (fixture)
from test_protection_insurance import enroll, post_event, quote, records as insurance_records, setup_member

PDF = b"%PDF-1.4\n% simulated receipt\n"


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def active_policy(client, fl, product="sandbox_broker:accident", option="basic") -> dict:
    enr = enroll(client, fl, quote(client, fl, product, option).json()["id"]).json()
    out = client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl).json()
    assert out["status"] == "active", out
    return out


# ------------------------------------------------------------------------------------------------ encryption & documents
def test_claim_descriptions_and_documents_are_encrypted_at_rest_and_readable_to_their_owner(client, owner):
    fl = setup_member(client)
    enr = active_policy(client, fl)
    res = client.post("/api/protection/insurance/claims", headers=fl, json={
        "enrollmentId": enr["id"], "kind": "injury", "incidentDate": enr["effectiveDate"],
        "description": "Fell off a ladder at a client site", "amountCents": 80_000, "idempotencyKey": key(),
        "documents": [{"label": "Hospital receipt", "contentBase64": b64(PDF)}]})
    assert res.status_code == 200, res.text
    claim = res.json()
    assert claim["description"] == "Fell off a ladder at a client site" and claim["documents"] == 1
    stored = run(client, store.claims.get, claim["id"])
    assert stored["description"].startswith(fieldcrypt.PREFIX) and "ladder" not in stored["description"]
    assert insurance_records(client, fl)["claims"][0]["description"] == "Fell off a ladder at a client site"
    # A second document later; a file that isn't a PDF or image is refused.
    more = client.post(f"/api/protection/insurance/claims/{claim['id']}/documents", headers=fl,
                       json={"label": "Photo", "contentBase64": b64(b"\x89PNG\r\n\x1a\n" + b"0" * 32)})
    assert more.status_code == 200, more.text and len(more.json()["documents"]) == 2
    bad = client.post(f"/api/protection/insurance/claims/{claim['id']}/documents", headers=fl,
                      json={"label": "Script", "contentBase64": b64(b"<script>")})
    assert bad.status_code == 422
    other = member(client, "other@example.com")
    assert client.post(f"/api/protection/insurance/claims/{claim['id']}/documents", headers=other,
                       json={"label": "x", "contentBase64": b64(PDF)}).status_code in (403, 404)
    docs = [d for d in run(client, store.assistance_documents.find, {"claim_id": claim["id"]}) if d]
    assert len(docs) == 2 and all(fieldcrypt.is_sealed(d["data"]) and d["encrypted"] for d in docs)
    # Staff see the list and can download the plaintext (audited); the export carries the plaintext description.
    admin = ops(client, owner)
    listed = client.get(f"/api/protection/admin/claims/{claim['id']}", headers=admin).json()
    assert listed["claim"]["description"].startswith("Fell off") and len(listed["documents"]) == 2
    pdf = next(d for d in listed["documents"] if d["mime"] == "application/pdf")
    got = client.get(f"/api/protection/admin/assistance/documents/{pdf['id']}", headers=admin)
    assert got.status_code == 200 and got.content == PDF
    export = client.get("/api/protection/export", headers=fl).json()
    assert export["insurance"]["claims"][0]["description"] == "Fell off a ladder at a client site"


def test_incident_notes_are_encrypted_and_legacy_plaintext_still_reads(client):
    fl = member(client)
    made = client.post("/api/protection/cyber/incidents", headers=fl,
                       json={"kind": "phishing", "description": "Entered my password on a fake login page"}).json()
    assert made["description"] == "Entered my password on a fake login page"
    raw = run(client, store.cyber_incidents.get, made["id"])
    assert fieldcrypt.is_sealed(raw["description"])
    run(client, lambda: store.cyber_incidents.update(raw["id"], {"description": "Legacy plain note"},
                                                     expect_version=raw["version"]))
    listed = client.get("/api/protection/cyber", headers=fl).json()["incidents"]
    assert listed[0]["description"] == "Legacy plain note"
    from app import datarights, db
    raw = run(client, store.cyber_incidents.get, made["id"])
    run(client, lambda: store.cyber_incidents.update(raw["id"], {"description": fieldcrypt.seal_text("Sealed again")},
                                                     expect_version=raw["version"]))
    exported = run(client, datarights.build_export, run(client, db.find_user, "fl@example.com"))
    assert exported["records"]["cyber_incidents"][0]["description"] == "Sealed again"


def test_assistance_documents_are_stored_encrypted(client, owner, monkeypatch):
    from test_protection_assistance import applicant, ask, fund
    admin = fund(client, owner)
    fl = applicant(client, monkeypatch)
    app = ask(client, fl).json()
    doc = client.post(f"/api/protection/assistance/{app['id']}/documents", headers=fl,
                      json={"label": "Receipt", "contentBase64": b64(PDF)}).json()
    raw = run(client, store.assistance_documents.get, doc["id"])
    assert fieldcrypt.is_sealed(raw["data"]) and PDF not in str(raw["data"]).encode()
    assert client.get(f"/api/protection/admin/assistance/documents/{doc['id']}", headers=admin).content == PDF
    # A document stored before encryption (raw bytes) still downloads.
    run(client, lambda: store.assistance_documents.update(raw["id"], {"data": PDF}, expect_version=raw["version"]))
    assert client.get(f"/api/protection/admin/assistance/documents/{doc['id']}", headers=admin).content == PDF


# ------------------------------------------------------------------------------------------- partner statements (AT-10)
def _agency_policy_with_premium(client, fl, period="2026-11"):
    enr = active_policy(client, fl, "sandbox_carrier:eo", "250k")
    assert client.post(f"/api/protection/insurance/enrollments/{enr['id']}/premiums", headers=fl,
                       json={"period": period}).status_code == 200
    return enr


def test_partner_statements_match_both_ways_and_unresolved_lines_reach_reconcile(client, owner):
    fl = setup_member(client)
    enr = _agency_policy_with_premium(client, fl)
    premium, ref = enr["premiumCents"], enr["providerRef"]
    commission = premium * 1_250 // 10_000
    admin = ops(client, owner)
    csv = ("type,reference,amount_cents,period,status\n"
           f"policy,{ref},,,active\n"
           f"premium,{ref},{premium},2026-11,\n"
           f"commission,{enr['id']}:2026-11,{commission + 5},,\n"
           "policy,SIMPOL-NOT-OURS,,,active\n"
           "bogus,,,,\n")
    res = client.post("/api/protection/admin/statements", headers=admin,
                      json={"partner": "sandbox_carrier", "period": "2026-11", "format": "csv", "content": csv})
    assert res.status_code == 200, res.text
    st = res.json()
    assert st["summary"]["matched"] == 2 and st["summary"]["mismatch"] == 1 and st["summary"]["unmatched"] == 1
    assert st["summary"]["unreadable"] == 1
    kinds = {i["kind"] for i in st["issues"]}
    assert {"statement_commission_amount", "statement_policy_unknown", "statement_line_unreadable"} <= kinds
    # The same file again is the same import; a different file for the period needs `replace`.
    again = client.post("/api/protection/admin/statements", headers=admin,
                        json={"partner": "sandbox_carrier", "period": "2026-11", "format": "csv", "content": csv}).json()
    assert again["id"] == st["id"] and again["duplicate"] is True
    issues = client.get("/api/protection/admin/reconcile", headers=admin).json()["issues"]
    assert any(i.get("source") == "partner_statement" and i["kind"] == "statement_policy_unknown" for i in issues)
    # A corrected statement, as JSON lines, that leaves out the policy: the policy is now "missing from the statement".
    jsonl = "\n".join([
        f'{{"type": "premium", "reference": "{ref}", "amount_cents": {premium}, "period": "2026-11"}}',
        f'{{"type": "commission", "reference": "{enr["id"]}:2026-11", "amount": "{commission / 100:.2f}"}}',
        '{"type": "policy", "reference": "SIMPOL-NOPE", "status": "cancelled"}'])
    body = {"partner": "sandbox_carrier", "period": "2026-11", "format": "jsonl", "content": jsonl}
    assert client.post("/api/protection/admin/statements", headers=admin, json=body).status_code == 409
    fixed = client.post("/api/protection/admin/statements", headers=admin, json={**body, "replace": True}).json()
    assert {i["kind"] for i in fixed["issues"]} == {"statement_policy_unknown", "statement_policy_missing"}
    listed = client.get("/api/protection/admin/statements", headers=admin).json()
    assert [s["superseded"] for s in listed] == [False, True] and "lines" not in listed[0]
    detail = client.get(f"/api/protection/admin/statements/{fixed['id']}", headers=admin).json()
    assert len(detail["lines"]) == 3 and detail["supersedes"] == st["id"]
    issues = client.get("/api/protection/admin/reconcile", headers=admin).json()["issues"]
    assert not any(i.get("statement") == st["id"] for i in issues)
    viewer = staff_viewer(client, owner)
    assert client.post("/api/protection/admin/statements", headers=viewer, json=body).status_code == 403
    assert client.get("/api/protection/admin/statements", headers=fl).status_code == 403


def test_a_missing_premium_and_an_unknown_payout_are_reported(client, owner):
    fl = setup_member(client)
    enr = _agency_policy_with_premium(client, fl)
    admin = ops(client, owner)
    st = client.post("/api/protection/admin/statements", headers=admin, json={
        "partner": "sandbox_carrier", "period": "2026-11", "format": "jsonl",
        "content": f'{{"type": "premium", "reference": "{enr["providerRef"]}", "amount_cents": 1, "period": "2026-10"}}'}).json()
    kinds = sorted(i["kind"] for i in st["issues"])
    assert kinds == ["statement_premium_missing", "statement_premium_unknown"]
    payouts = client.post("/api/protection/admin/statements", headers=admin, json={
        "partner": "sandbox_payouts", "period": "2026-11", "format": "csv",
        "content": "type,reference,amount\npayout,SIMPAY-UNKNOWN,12.00\n"}).json()
    assert [i["kind"] for i in payouts["issues"]] == ["statement_payout_unknown"]


def staff_viewer(client, owner):
    from test_compliance_core import staff
    return staff(client, owner, "viewer@example.com", ["auditor"])


# ------------------------------------------------------------------------------------------------- staff console (§4.2)
def test_products_are_seeded_from_partners_and_staff_can_hide_edit_and_add(client, owner):
    fl = setup_member(client)
    admin = ops(client, owner)
    listed = client.get("/api/protection/admin/products", headers=admin).json()
    accident = next(p for p in listed if p["productId"] == "sandbox_broker:accident")
    assert accident["source"] == "seed" and accident["options"][0]["basePremiumCents"] == 12_00
    # Wording can change; a partner's own prices can't.
    assert client.patch(f"/api/protection/admin/products/{accident['id']}", headers=admin,
                        json={"options": [{"key": "x", "label": "x", "basePremiumCents": 1}]}).status_code == 422
    out = client.patch(f"/api/protection/admin/products/{accident['id']}", headers=admin,
                       json={"name": "Accident Plan (renamed)", "status": "hidden"})
    assert out.status_code == 200 and out.json()["status"] == "hidden"
    ids = {p["id"] for p in client.get("/api/protection/insurance/products", headers=fl).json()["products"]}
    assert "sandbox_broker:accident" not in ids and "sandbox_broker:dental" in ids
    client.patch(f"/api/protection/admin/products/{accident['id']}", headers=admin, json={"status": "active"})
    shown = client.get("/api/protection/insurance/products?category=accident", headers=fl).json()["products"]
    assert any(p["name"] == "Accident Plan (renamed)" for p in shown)
    # A staff-added product is still quoted and issued by the partner's adapter, never by AutoGig.
    made = client.post("/api/protection/admin/products", headers=admin, json={
        "partner": "sandbox_broker", "code": "pet", "category": "accident", "name": "Pet Accident Add-on",
        "options": [{"key": "basic", "label": "Basic", "limitCents": 100_000, "basePremiumCents": 500}]})
    assert made.status_code == 200, made.text
    q = quote(client, fl, "sandbox_broker:pet", "basic").json()
    assert q["premiumCents"] > 0 and q["partnerQuoteRef"].startswith("SIMQ-")
    assert client.post("/api/protection/admin/products", headers=admin, json={
        "partner": "sandbox_broker", "code": "pet", "category": "accident", "name": "Again",
        "options": [{"key": "basic", "label": "Basic", "basePremiumCents": 500}]}).status_code == 409
    assert client.post("/api/protection/admin/products", headers=admin, json={
        "partner": "sandbox_bank", "code": "x1", "category": "accident", "name": "Not insurance",
        "options": [{"key": "basic", "label": "Basic", "basePremiumCents": 500}]}).status_code == 422


def test_staff_search_enrollments_and_claims_and_claim_text_is_only_in_the_audited_detail(client, owner):
    from app.compliance import audit
    fl = setup_member(client)
    enr = active_policy(client, fl)
    claim = client.post("/api/protection/insurance/claims", headers=fl, json={
        "enrollmentId": enr["id"], "kind": "injury", "incidentDate": enr["effectiveDate"],
        "description": "Cut my hand on broken equipment", "amountCents": 10_000, "idempotencyKey": key()}).json()
    setup_member(client, "other@example.com")
    admin = ops(client, owner)
    found = client.get("/api/protection/admin/enrollments?email=fl@example.com&status=active", headers=admin).json()
    assert [e["id"] for e in found] == [enr["id"]] and found[0]["coverageState"]["covered"] is True
    assert client.get("/api/protection/admin/enrollments?email=nobody@example.com", headers=admin).json() == []
    claims = client.get("/api/protection/admin/claims?partner=sandbox_broker", headers=admin).json()
    assert [c["id"] for c in claims] == [claim["id"]] and "description" not in claims[0]
    detail = client.get(f"/api/protection/admin/claims/{claim['id']}", headers=admin).json()
    assert detail["claim"]["description"] == "Cut my hand on broken equipment" and detail["enrollment"]["id"] == enr["id"]
    assert any(e["action"] == "insurance.claim_viewed" for e in run(client, lambda: audit.query(limit=50)))


def test_manual_status_needs_a_reason_and_never_activates_without_the_insurers_reference(client, owner):
    fl = setup_member(client)
    q = quote(client, fl, "sandbox_broker:term_life", "250k").json()
    enr = enroll(client, fl, q["id"]).json()                          # manual underwriting: stays pending
    admin = ops(client, owner)
    url = f"/api/protection/admin/enrollments/{enr['id']}/status"
    assert client.post(url, headers=admin, json={"status": "active", "reason": "too short"}).status_code == 422
    no_ref = client.post(url, headers=admin, json={"status": "active", "reason": "Underwriter confirmed by phone today"})
    assert no_ref.status_code == 422 and "policy reference" in no_ref.json()["detail"]
    assert insurance_records(client, fl)["enrollments"][0]["coverageState"]["covered"] is False
    ok = client.post(url, headers=admin, json={"status": "active", "reason": "Underwriter confirmed by phone today",
                                               "providerRef": "POL-PHONE-1", "effectiveDate": enr["createdAt"][:10]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["statusSource"] == "manual_admin" and ok.json()["coverageState"]["covered"] is True
    assert ok.json()["overrideReason"] == "Underwriter confirmed by phone today"
    assert client.post(url, headers=fl, json={"status": "lapsed", "reason": "member trying it on"}).status_code == 403
    viewer = staff_viewer(client, owner)
    assert client.post(url, headers=viewer, json={"status": "lapsed", "reason": "auditors can't act here"}).status_code == 403
    lapsed = client.post(url, headers=admin, json={"status": "lapsed", "reason": "Insurer letter: lapsed for non-payment"})
    assert lapsed.json()["coverageState"]["covered"] is False


def test_manual_commission_entry_books_to_operations_and_is_audited(client, owner):
    from app.protection import ledger as pledger
    fl = setup_member(client)
    enr = _agency_policy_with_premium(client, fl)
    admin = ops(client, owner)
    expected = enr["premiumCents"] * 1_250 // 10_000
    body = {"partner": "sandbox_carrier", "reference": f"{enr['id']}:2026-11", "amountCents": expected,
            "note": "Cheque 1042 from the carrier"}
    assert client.post("/api/protection/admin/commissions", headers=admin, json={**body, "note": "x"}).status_code == 422
    out = client.post("/api/protection/admin/commissions", headers=admin, json=body).json()
    assert out["status"] == "reconciled" and out["entryNote"] == "Cheque 1042 from the carrier"
    again = client.post("/api/protection/admin/commissions", headers=admin, json=body).json()
    assert again["id"] == out["id"]
    extra = client.post("/api/protection/admin/commissions", headers=admin,
                        json={**body, "reference": "BONUS-2026", "amountCents": 5_000}).json()
    assert extra["source"] == "manual" and extra["status"] == "reconciled"
    assert run(client, pledger.balances)["operations:cash"] == expected + 5_000


# ----------------------------------------------------------------------------------------------- income-gap alerts (R2.3)
def _gap_alerts(client, headers) -> list[dict]:
    return [a for a in client.get("/api/protection/alerts", headers=headers).json() if a["kind"] == "income_gap"]


def test_income_gap_alerts_are_free_deduplicated_and_never_promise_a_payment(client, owner, monkeypatch):
    from app.protection import score
    from protection_helpers import give_income, uid
    give_income(monkeypatch, {n: 2_000_00 for n in range(2, 8)})          # six steady months, then nothing last month
    fl = member(client)
    assert client.get("/api/protection/entitlements", headers=fl).json()["plan"] == "free"
    user_id = uid(client, "fl@example.com")
    first = run(client, score.interruption_check, user_id)
    assert first and first["detail"]["kind"] == "zero" and "No verified income" in first["title"]
    assert "not a payment or a promise" in first["body"]
    assert run(client, score.interruption_check, user_id) is None               # once per month
    assert len(_gap_alerts(client, fl)) == 1


def test_a_sharp_drop_against_the_rolling_average_alerts_but_a_dip_does_not(client, monkeypatch):
    from app.protection import score
    from protection_helpers import give_income, uid
    give_income(monkeypatch, {1: 1_500_00, **{n: 2_000_00 for n in range(2, 8)}})
    fl = member(client)
    user_id = uid(client, "fl@example.com")
    assert run(client, score.interruption_check, user_id) is None               # 25% lower: an ordinary month
    give_income(monkeypatch, {1: 500_00, **{n: 2_000_00 for n in range(2, 8)}})
    alert = run(client, score.interruption_check, user_id)
    assert alert["detail"] == {"kind": "drop", "month": alert["detail"]["month"], "averageCents": 2_000_00,
                               "monthCents": 500_00, "dropPermille": 750}
    assert alert["title"].startswith("Income down 75%")
    # Someone who rarely earns isn't told their income "dropped".
    assert score.income_gap([{"month": f"m{i}", "total": t} for i, t in enumerate([0, 0, 0, 0, 900, 900, 0, 0])]) is None


def test_the_scheduled_pass_sends_income_gap_alerts(client, owner, monkeypatch):
    from protection_helpers import give_income
    give_income(monkeypatch, {n: 2_000_00 for n in range(2, 8)})
    fl = member(client)
    client.put("/api/protection/profile", headers=fl, json={"country": "US", "region": "CA"})
    admin = ops(client, owner)
    out = client.post("/api/protection/admin/run-jobs", headers=admin).json()
    assert out["alerts"]["incomeGapAlerts"] == 1
    assert client.post("/api/protection/admin/run-jobs", headers=admin).json()["alerts"]["incomeGapAlerts"] == 0


# ------------------------------------------------------------------------------------------- pay-link reminders (R7.4)
def test_pay_link_milestones_get_one_due_soon_and_one_overdue_reminder(client):
    from datetime import timedelta
    from app import payments_reminders as pr
    from conftest import bearer, signup
    token = signup(client, email="maker@example.com", role="freelancer")["token"]
    today = records.now().date()
    res = client.post("/api/pay-links", headers=bearer(token), json={
        "invoiceId": "inv-1", "number": "INV-001", "client": "Acme", "description": "Site build",
        "methods": ["debit"], "milestones": [
            {"id": "m1", "title": "Deposit", "amount": 100, "due": (today + timedelta(days=2)).isoformat()},
            {"id": "m2", "title": "Final", "amount": 400, "due": (today + timedelta(days=20)).isoformat()},
            {"id": "m3", "title": "Already paid", "amount": 50, "due": (today - timedelta(days=1)).isoformat(),
             "paidManually": True}]})
    assert res.status_code == 200, res.text
    assert run(client, pr.run_payment_reminders) == {"links": 1, "dueSoon": 1, "overdue": 0}
    assert run(client, pr.run_payment_reminders)["dueSoon"] == 0                 # once only
    later = today + timedelta(days=3)
    assert run(client, pr.run_payment_reminders, later)["overdue"] == 1          # Deposit is now late
    assert run(client, pr.run_payment_reminders, today + timedelta(days=18))["dueSoon"] == 1   # Final, 2 days out
    notes = client.get("/api/notifications", headers=bearer(token)).json()
    rows = notes if isinstance(notes, list) else notes.get("notifications") or notes.get("items") or []
    titles = [n["title"] for n in rows]
    assert "Payment overdue" in titles and "Payment due in 2 days" in titles
    assert all("Already paid" not in n["body"] for n in rows)
    assert len(run(client, pr.for_user, run(client, lambda: _uid("maker@example.com")))) == 3


async def _uid(email):
    from app import db
    return (await db.find_user(email))["id"]
