"""Claim files are the member's own to download; pay-link reminders email only the owner; investing and publishing a
raise need a current identity."""
from app import db, email as mail, payments_reminders as pr, records
from app.verification import gates
from conftest import bearer, run, signup
from protection_helpers import key, member, uid
from test_capital import owner, verify  # noqa: F401  (fixture)

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


def test_a_member_downloads_only_their_own_claim_files(client):
    from app.protection import fieldcrypt
    from app.protection.store import assistance_documents
    mine, other = member(client, "a@example.com"), member(client, "b@example.com")
    owner_id = uid(client, "a@example.com")
    doc = run(client, lambda: assistance_documents.insert({
        "user_id": owner_id, "application_id": None, "claim_id": "claim-1", "label": "receipt.pdf",
        "mime": "application/pdf", "ext": "pdf", "size": len(PDF), "sha256": "x", "data": fieldcrypt.seal_bytes(PDF)}))
    url = f"/api/protection/insurance/claim-files/{doc['id']}"
    res = client.get(url, headers=mine)
    assert res.status_code == 200, res.text
    assert res.content == PDF and res.headers["content-type"] == "application/pdf"
    assert res.headers["content-disposition"].startswith("attachment;")
    assert client.get(url, headers=other).status_code == 404
    client.cookies.clear()
    assert client.get(url).status_code == 401


def _link(client, headers, due):
    res = client.post("/api/pay-links", headers=headers, json={
        "invoiceId": "inv-1", "number": "INV-001", "client": "<b>Acme</b>", "description": "Site", "methods": ["debit"],
        "milestones": [{"id": "m1", "title": "Deposit", "amount": 100, "due": due.isoformat()}]})
    assert res.status_code == 200, res.text


def test_reminders_email_the_owner_once_and_include_the_due_day(client, monkeypatch):
    sent = []

    async def fake(to, subject, html):
        sent.append((to, subject, html))
        return True
    monkeypatch.setattr(mail, "send_email", fake)
    monkeypatch.setattr(mail, "enabled", lambda: True)
    headers = bearer(signup(client, email="maker@example.com")["token"])
    today = records.now().date()
    _link(client, headers, today)
    run(client, db.update_user, "maker@example.com", {"email_verified": True})
    assert run(client, pr.run_payment_reminders)["dueSoon"] == 1
    run(client, pr.run_payment_reminders)
    assert [(to, subject) for to, subject, _ in sent] == [("maker@example.com", "AutoGig: Payment due today")]
    assert "<b>Acme</b>" not in sent[0][2] and "&lt;b&gt;Acme" in sent[0][2]


def test_reminders_without_an_email_provider_stay_in_app(client, monkeypatch):
    async def fail(*args):
        raise AssertionError("no provider is configured")
    monkeypatch.setattr(mail, "send_email", fail)
    headers = bearer(signup(client, email="quiet@example.com")["token"])
    _link(client, headers, records.now().date())
    assert run(client, pr.run_payment_reminders)["dueSoon"] == 1


def test_investing_and_raising_are_refused_by_the_identity_gate(client, owner, monkeypatch):
    """Even when the stored profile says verified, the gate decides (as it does for withdrawals)."""
    headers = bearer(signup(client, email="inv@example.com", role="investor")["token"])
    verify(client, owner, headers, "inv@example.com", roles=("investor",))
    real = gates.check

    async def lapsed(user_id, action):
        answer = await real(user_id, action)
        return {**answer, "ok": False, "requires": ["identity"], "message": f"Verify your identity to {action}."}
    monkeypatch.setattr(gates, "check", lapsed)
    body = {"amountCents": 100_00, "idempotencyKey": key(), "acceptRisk": True}
    for url in ("/api/capital/investor/deposit", "/api/marketplace/listings/nope/invest", "/api/marketplace/index/invest"):
        res = client.post(url, headers=headers, json=body)
        assert res.status_code == 403 and res.json()["code"] == "verification_required", (url, res.text)
    draft = client.post("/api/marketplace/listings", headers=headers, json={
        "kind": "project_funding", "title": "Hire two developers", "targetCents": 2_000_00, "minInvestmentCents": 50_00,
        "termMonths": 3, "uses": [{"category": "hiring", "amountCents": 2_000_00}]})
    assert draft.status_code == 200, draft.text
    res = client.post(f"/api/marketplace/listings/{draft.json()['id']}/publish", headers=headers)
    assert res.status_code == 403 and res.json()["code"] == "verification_required", res.text


def test_an_unverified_address_is_never_emailed(client, monkeypatch):
    async def fail(*args):
        raise AssertionError("address not verified")
    monkeypatch.setattr(mail, "send_email", fail)
    monkeypatch.setattr(mail, "enabled", lambda: True)
    headers = bearer(signup(client, email="unproven@example.com")["token"])
    _link(client, headers, records.now().date())
    run(client, db.update_user, "unproven@example.com", {"email_verified": False})
    assert run(client, pr.run_payment_reminders)["dueSoon"] == 1
