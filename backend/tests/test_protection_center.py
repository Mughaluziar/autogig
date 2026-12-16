"""Protection & Benefits Center as a whole: access gate (AT-13), member isolation (AT-7), free safety tools (AT-9),
segregated fund ledger (AT-6), reconciliation (AT-10), records export (AT-11), wallet never summed (AT-12), copy lint
(AT-14), production guard (AT-15), explainable Safety Score never used for job access (AT-16), savings, legal, cyber,
sponsored coverage guardrails, earnings verification rules and the inline journey endpoints."""
from pathlib import Path

import pytest

from conftest import run, signup
from app import records
from app.config import Settings, get_settings
from app.pool import store as pool_store
from app.protection import catalog, earnings, entitlements, ledger as pledger, store
from app.protection.ledger import LedgerRejected, line
from protection_helpers import (approve, consent, give_income, key, member, months_ago, officer, ops, steady_then_quiet,
                                uid)
from test_capital import owner  # noqa: F401  (fixture)
from test_protection_insurance import post_event, setup_member

APP = Path(__file__).resolve().parents[1] / "app"


# ------------------------------------------------------------------------------------------------------- access
def test_center_off_answers_404_everywhere_but_safety_tools_stay(client, owner, monkeypatch):
    fl = member(client)
    monkeypatch.setattr(get_settings(), "protection_center", "off")
    for path in ("/api/protection/overview", "/api/protection/insurance/products", "/api/protection/advances"):
        assert client.get(path, headers=fl).status_code == 404
    assert client.get("/api/protection/admin/dashboard", headers=owner).status_code == 404
    assert client.post("/api/safety-tools/check-link", headers=fl, json={"url": "http://upw0rk.com"}).status_code == 200
    # The session tells the navigation to hide the center, owners included.
    assert client.get("/api/auth/me", headers=owner).json()["user"]["modules"]["protection"] is False


def test_invited_mode_admits_owners_and_invited_accounts(client, owner, monkeypatch):
    fl = member(client)
    monkeypatch.setattr(get_settings(), "protection_center", "invited")
    assert client.get("/api/protection/overview", headers=fl).status_code == 403
    assert client.get("/api/protection/overview", headers=owner).status_code == 200
    assert client.get("/api/auth/me", headers=fl).json()["user"]["modules"]["protection"] is False
    assert client.get("/api/auth/me", headers=owner).json()["user"]["modules"]["protection"] is True


def test_anonymous_requests_are_refused(client):
    for path in ("/api/protection/overview", "/api/protection/admin/dashboard", "/api/safety-tools/recovery",
                 "/api/journey/verification", "/api/journey/credit"):
        assert client.get(path).status_code == 401


def test_members_cannot_touch_each_others_records(client, owner, monkeypatch):
    a = member(client, "a@example.com", level=1)
    b = member(client, "b@example.com", level=1)
    incident = client.post("/api/protection/cyber/incidents", headers=a, json={"kind": "phishing", "description": "Clicked a fake login link"}).json()
    assert client.patch(f"/api/protection/cyber/incidents/{incident['id']}", headers=b, json={"step": 1}).status_code == 404
    assert client.get("/api/protection/cyber", headers=b).json()["incidents"] == []
    assert client.post("/api/protection/assistance/nope/withdraw", headers=b).status_code == 404
    assert client.post("/api/protection/advances/agreements/nope/extend", headers=b, json={}).status_code == 404
    assert client.post(f"/api/protection/alerts/{incident['id']}/read", headers=b).status_code == 404
    assert client.get("/api/protection/admin/dashboard", headers=a).status_code == 403


# ------------------------------------------------------------------------------------------------- safety tools
def test_essential_safety_tools_are_free_on_the_basic_plan(client):
    fl = member(client)
    rights = client.get("/api/protection/entitlements", headers=fl).json()
    assert rights["plan"] == "free" and rights["benefits"]["safety_tools"] and rights["benefits"]["fraud_alerts"]
    assert rights["benefits"]["insurance_marketplace"]
    msg = client.post("/api/safety-tools/check-message", headers=fl, json={
        "text": "I overpaid you by mistake, please send the difference back in gift cards. Contact me on Telegram, urgent!"}).json()
    codes = {f["code"] for f in msg["findings"]}
    assert msg["risk"] == "high" and {"overpayment", "gift_cards_crypto", "off_platform", "urgency"} <= codes
    assert msg["stored"] is False
    assert client.post("/api/safety-tools/check-message", headers=fl, json={"text": "Can you deliver the logo by Friday?"}).json()["risk"] == "none"
    for url, code in (("https://upw0rk.com/login", "lookalike"), ("http://192.168.1.4/pay", "ip_host"),
                      ("https://bit.ly/x", "shortener"), ("https://paypal-secure-login.com", "brand_in_host"),
                      ("https://xn--pypal-4ve.com", "punycode"), ("http://upw0rk-login.com/x", "lookalike"),
                      ("https://paypa1-secure.net", "lookalike"), ("https://rnicrosoft-support.io", "lookalike")):
        found = {f["code"] for f in client.post("/api/safety-tools/check-link", headers=fl, json={"url": url}).json()["findings"]}
        assert code in found, (url, found)
    assert client.post("/api/safety-tools/check-link", headers=fl, json={"url": "https://www.upwork.com/jobs"}).json()["risk"] == "none"
    for fine in ("https://my-wire-shop.com", "https://appleseed-farm.org"):     # ordinary words near a short brand name
        found = {f["code"] for f in client.post("/api/safety-tools/check-link", headers=fl, json={"url": fine}).json()["findings"]}
        assert "lookalike" not in found, (fine, found)
    client_check = client.post("/api/safety-tools/check-client", headers=fl, json={
        "email": "ceo@gmail.com", "company": "Acme Corp", "paysOutsidePlatform": True}).json()
    assert client_check["risk"] == "high"
    assert len(client.get("/api/safety-tools/recovery", headers=fl).json()) == 5
    assert client.get("/api/safety-tools/templates", headers=fl).json()["templates"]


def test_identity_monitoring_is_a_paid_benefit_and_partner_alerts_arrive_signed(client, monkeypatch):
    fl = member(client)
    assert client.post("/api/protection/cyber/monitoring", headers=fl, json={"idempotencyKey": key()}).status_code == 402

    async def plus(user_id):
        return "plus"
    monkeypatch.setattr(entitlements, "plan_of", plus)
    res = client.post("/api/protection/cyber/monitoring", headers=fl, json={"idempotencyKey": key()})
    assert res.status_code == 428
    consent(client, fl, "disclosure:identity_monitoring", "data_sharing:sandbox_identity")
    mon = client.post("/api/protection/cyber/monitoring", headers=fl, json={"idempotencyKey": key()}).json()
    assert mon["reference"].startswith("SIMIDM-")
    for _ in range(2):
        post_event(client, "sandbox_identity", "identity.alert",
                   {"reference": mon["reference"], "severity": "high", "summary": "Your email appeared in a breach", "id": "a-1"})
    alerts = client.get("/api/protection/alerts", headers=fl).json()
    assert len(alerts) == 1 and alerts[0]["severity"] == "high"


# ------------------------------------------------------------------------------------------------------- ledger
def test_protection_ledger_keeps_funds_apart_balanced_idempotent_and_tamper_evident(client):
    from app import db

    async def tamper():                                   # edit a stored entry, wherever this run keeps them
        if not db.enabled():
            pledger._mem_journal[0]["lines"][0]["amount"] = 999
        else:
            await db._get_db()[pledger.JOURNAL].update_one({"_id": 1}, {"$set": {"lines.0.amount": 999}})

    async def go():
        with pytest.raises(LedgerRejected):
            await pledger.post("assistance", "x", [line("assistance:cash", 100), line("premiums:trust_cash", -100)], memo="cross-fund")
        with pytest.raises(LedgerRejected):
            await pledger.post("savings", "x", [line("bridge:cash", 100), line("savings:held:emergency:u", -100)], memo="lending")
        with pytest.raises(ValueError):
            await pledger.post("assistance", "x", [line("assistance:cash", 100), line("assistance:funding", -99)], memo="unbalanced")
        with pytest.raises(LedgerRejected):
            await pledger.post("assistance", "x", [line("assistance:reserved", 100), line("assistance:cash", -100)], memo="overspend",
                               check=pledger.require_non_negative("assistance:cash"))
        a = await pledger.post("assistance", "fund", [line("assistance:cash", 500), line("assistance:funding", -500)], memo="f", idem="k1")
        b = await pledger.post("assistance", "fund", [line("assistance:cash", 500), line("assistance:funding", -500)], memo="f", idem="k1")
        assert a["seq"] == b["seq"]
        await pledger.post("operations", "fund", [line("operations:cash", 50), line("operations:funding", -50)], memo="g")
        assert (await pledger.verify())["ok"]
        await tamper()
        return await pledger.verify()
    check = run(client, go)
    assert not check["ok"] and check["problems"]


def test_reconciliation_flags_cover_without_an_insurer_reference(client, owner):
    fl = setup_member(client)
    from test_protection_insurance import enroll, quote
    enr = enroll(client, fl, quote(client, fl).json()["id"]).json()
    run(client, _force_active, enr["id"])
    report = client.get("/api/protection/admin/reconcile", headers=ops(client, owner)).json()
    assert any(i["kind"] == "coverage_without_reference" for i in report["issues"])


async def _force_active(enrollment_id: str):
    row = await store.enrollments.get(enrollment_id)
    await store.enrollments.update(row["id"], {"status": "active"}, expect_version=row["version"])


# ------------------------------------------------------------------------------------------- overview and export
def test_overview_keeps_wallet_cards_separate_and_export_has_everything(client):
    fl = setup_member(client)
    view = client.get("/api/protection/overview", headers=fl).json()
    assert {s["id"] for s in view["sections"]} == {"insurance", "emergency", "savings", "advances", "legal", "cyber",
                                                   "retirement", "family", "career"}
    assert [w["kind"] for w in view["wallet"]] == ["coverage", "member_money", "debt", "grant"]
    assert not any("total" in k.lower() for k in view) and "never added together" in view["walletNote"]
    data = client.get("/api/protection/export", headers=fl).json()
    for section in ("consents", "insurance", "assistance", "advances", "savings", "legal", "cyber", "retirement",
                    "alerts", "ledgerEntries"):
        assert section in data


def test_safety_score_is_explainable_and_never_used_for_job_access(client):
    fl = setup_member(client)
    s = client.get("/api/protection/score", headers=fl).json()
    assert 0 <= s["score"] <= 100 and s["score"] == sum(c["points"] for c in s["components"])
    assert all(c["reason"] and c["max"] > 0 for c in s["components"]) and "Never used" in s["usedFor"]
    readers = [p for p in APP.rglob("*.py") if "protection" not in p.parts and p.name != "protection.py"
               and ("protection.score" in p.read_text() or "protection import score" in p.read_text())]
    assert readers == []                                           # nothing outside the center reads the score
    assert client.get("/api/protection/score/history", headers=fl).json()["available"] is False   # a Plus benefit


def test_disclosures_and_copy_pass_the_promise_lint(client):
    for where, text in catalog.all_copy():
        assert catalog.lint(text) == [], where
    assert catalog.lint("Guaranteed payout on every claim")
    fl = member(client)
    docs = client.get("/api/protection/disclosures", headers=fl).json()
    assert all(d["version"] and len(d["hash"]) == 64 for d in docs)


def test_production_keeps_the_center_off_unless_it_is_switched_on_explicitly():
    """A blank PROTECTION_CENTER follows SIMULATED_MODULES for local work, but never in production: a deploy that
    doesn't carry the variable must not open the module just because simulated modules are public."""
    from app.config import Settings
    assert Settings(environment="production", simulated_modules="all", protection_center="").protection_center_mode == "off"
    assert Settings(environment="test", simulated_modules="all", protection_center="").protection_center_mode == "all"
    assert Settings(environment="production", simulated_modules="all", protection_center="invited").protection_center_mode == "invited"


def test_production_refuses_live_protection_and_liquidity(client):
    base = dict(environment="production", email_verification=True, secret_key="x" * 40,
                mongodb_uri="mongodb://example.invalid:27017", cors_origins="https://app.example.com")
    Settings(_env_file=None, **base).validate_for_production()
    for override, words in ((dict(protection_live_approved=True), "PROTECTION_LIVE_APPROVED"),
                            (dict(liquidity_live_transfers=True), "LIQUIDITY_LIVE_TRANSFERS"),
                            (dict(protection_center="everyone"), "PROTECTION_CENTER"),
                            (dict(protection_center="all"), "PROTECTION_CENTER=all")):
        with pytest.raises(Exception) as exc:
            Settings(_env_file=None, **base, **override).validate_for_production()
        assert words in str(exc.value)


# ------------------------------------------------------------------------------------------------------ savings
def test_savings_sweeps_only_new_verified_payments_into_a_partner_held_memo(client, monkeypatch):
    give_income(monkeypatch, {3: 1_000_00})
    fl = member(client)
    assert client.post("/api/protection/savings/link", headers=fl, json={"idempotencyKey": key()}).status_code == 428
    consent(client, fl, "disclosure:savings", "data_sharing:sandbox_bank")
    acct = client.post("/api/protection/savings/link", headers=fl, json={"idempotencyKey": key()}).json()
    assert acct["live"] and "baselineRefs" not in acct
    assert client.put("/api/protection/savings/rules", headers=fl, json={"rules": {"emergency": 4_000}}).status_code == 422
    assert client.put("/api/protection/savings/rules", headers=fl,
                      json={"rules": {"emergency": 1_000, "tax": 2_500, "long_term": 0}}).status_code == 200
    give_income(monkeypatch, {3: 1_000_00, 0: 2_000_00})            # one payment before linking, one after
    assert _sweep(client)["swept"] == 2
    assert _sweep(client)["swept"] == 0                              # never twice
    view = client.get("/api/protection/savings", headers=fl).json()
    assert view["pocketsCents"] == {"emergency": 200_00, "long_term": 0, "tax": 500_00}
    assert "not by AutoGig" in view["custody"]
    res = client.post("/api/protection/savings/transfers", headers=fl, json={"pocket": "tax", "amountCents": 600_00,
                                                                           "direction": "out", "idempotencyKey": key()})
    assert res.status_code == 422
    ok = client.post("/api/protection/savings/transfers", headers=fl, json={"pocket": "tax", "amountCents": 500_00,
                                                                          "direction": "out", "idempotencyKey": key()})
    assert ok.status_code == 200 and client.get("/api/protection/savings", headers=fl).json()["pocketsCents"]["tax"] == 0


def _sweep(client):
    from app.protection import savings
    member_id = uid(client, "fl@example.com")
    return run(client, lambda: savings.sweep(member_id))


# -------------------------------------------------------------------------------------------------- legal, career
def test_legal_consultations_follow_the_plan(client, monkeypatch):
    fl = member(client)
    consent(client, fl, "disclosure:legal_referral", "data_sharing:sandbox_legal")
    body = {"service": "contract_review", "summary": "Please review my new client contract", "idempotencyKey": key()}
    free = client.post("/api/protection/legal/requests", headers=fl, json=body).json()
    assert free["included"] is False and free["memberPriceCents"] == 149_00

    async def plus(user_id):
        return "plus"
    monkeypatch.setattr(entitlements, "plan_of", plus)
    first = client.post("/api/protection/legal/requests", headers=fl, json={**body, "idempotencyKey": key()}).json()
    second = client.post("/api/protection/legal/requests", headers=fl, json={**body, "idempotencyKey": key()}).json()
    assert first["included"] is True and second["included"] is False
    assert client.get("/api/protection/legal/templates/nda", headers=fl).json()["notice"]


def test_career_plan_reacts_to_an_income_gap(client, monkeypatch):
    give_income(monkeypatch, steady_then_quiet())
    fl = member(client)
    plan = client.get("/api/protection/career", headers=fl).json()
    assert plan["stage"] == "gap" and [s["id"] for s in plan["support"]] == ["savings", "assistance", "advance"]
    assert all(step["href"].startswith("/freelancer/") for step in plan["steps"])


# --------------------------------------------------------------------------------------------- sponsored coverage
def test_sponsored_coverage_refuses_health_type_cover_and_needs_two_approvers(client, owner, monkeypatch):
    admin = ops(client, owner)
    res = client.post("/api/protection/admin/sponsored", headers=admin, json={
        "name": "Health for all", "productId": "sandbox_broker:dental", "option": "basic", "minVerifiedCents90d": 0,
        "monthlyBudgetCents": 1_000_00})
    assert res.status_code == 422 and "MEWA" in res.json()["detail"]
    res = client.post("/api/protection/admin/sponsored", headers=admin, json={
        "name": "Occupational accident for active members", "productId": "sandbox_carrier:occ", "option": "basic",
        "minVerifiedCents90d": 1_000_00, "monthlyBudgetCents": 1_000_00})
    assert res.status_code == 200, res.text
    program = res.json()
    approve(client, owner, program["approvalId"])
    approve(client, officer(client, owner), program["approvalId"])
    give_income(monkeypatch, {0: 1_500_00})
    fl = setup_member(client, partners=("sandbox_carrier",))
    listed = client.get("/api/protection/sponsored", headers=fl).json()
    assert listed[0]["qualifies"] is True
    assert client.post(f"/api/protection/sponsored/{program['id']}/opt-in", headers=fl, json={"idempotencyKey": key()}).status_code == 428
    consent(client, fl, "disclosure:sponsored_coverage")
    enr = client.post(f"/api/protection/sponsored/{program['id']}/opt-in", headers=fl, json={"idempotencyKey": key()}).json()
    assert enr["kind"] == "sponsored" and enr["status"] == "pending_provider"
    client.post(f"/api/protection/insurance/enrollments/{enr['id']}/refresh", headers=fl)
    from app.protection import sponsored
    assert run(client, sponsored.pay_premiums)["sponsoredPremiumsPaid"] == 0      # operations has no cash yet
    client.post("/api/protection/admin/operations/fund", headers=admin, json={"amountCents": 500_00, "idempotencyKey": key()})
    assert run(client, sponsored.pay_premiums)["sponsoredPremiumsPaid"] == 1
    assert run(client, sponsored.pay_premiums)["sponsoredPremiumsPaid"] == 0      # once per month
    bal = run(client, pledger.balances)
    assert bal["operations:sponsored_premiums"] == enr["premiumCents"] and "premiums:trust_cash" not in bal


# ---------------------------------------------------------------------------------------- earnings verification
def test_pool_income_from_new_or_related_agencies_is_not_counted(client):
    fl_doc = signup(client, email="maker@studio.dev", role="freelancer")
    old_agency = signup(client, email="boss@bigagency.com")
    related = signup(client, email="partner@studio.dev")
    from app import db
    from datetime import timedelta
    old = (records.now() - timedelta(days=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
    run(client, db.update_user, "boss@bigagency.com", {"created_at": old})
    run(client, db.update_user, "partner@studio.dev", {"created_at": old})
    fid = uid(client, "maker@studio.dev")
    paid_at = records.now()
    for n, (owner_email, cents) in enumerate((("boss@bigagency.com", 1_000_00), ("partner@studio.dev", 5_000_00))):
        oid = uid(client, owner_email)
        run(client, pool_store.insert, "earnings", {"freelancer_id": fid, "owner_id": oid, "amount_cents": cents,
                                                     "status": "paid", "paid_at": paid_at, "contract_id": f"c{n}",
                                                     "milestone_id": f"m{n}"})
    new_agency = signup(client, email="fresh@newco.com")
    run(client, pool_store.insert, "earnings", {"freelancer_id": fid, "owner_id": uid(client, "fresh@newco.com"),
                                                 "amount_cents": 700_00, "status": "paid", "paid_at": paid_at,
                                                 "contract_id": "c9", "milestone_id": "m9"})
    h = run(client, earnings.history, fid)
    assert h["summary"]["currentMonthCents"] == 1_000_00
    assert h["excluded"]["poolRelatedCounterpartyCents"] == 5_000_00 and h["excluded"]["poolNewCounterpartyCents"] == 700_00
    assert fl_doc and old_agency and related and new_agency and months_ago(0) == h["months"][-1]["month"]


# ------------------------------------------------------------------------------------------------------ journey
def test_journey_endpoints_give_status_without_identity_details(client, owner, monkeypatch):
    fl = member(client, level=1)
    v = client.get("/api/journey/verification", headers=fl).json()
    assert v["level"] == 1 and v["next"]["step"] == "bank" and v["href"] == "/freelancer/verification"
    text = str(v)
    assert "Test Person" not in text and "X" + "1234" not in text and "1990" not in text
    c = client.get("/api/journey/credit", headers=fl).json()
    assert c["available"] and c["maxCents"] == 500_000 and c["eligible"]
    monkeypatch.setattr(get_settings(), "simulated_modules", "invited")
    assert client.get("/api/journey/credit", headers=fl).json() == {"available": False}
    assert client.get("/api/journey/credit", headers=owner).json() == {"available": False}   # owners review, never apply


# ---------------------------------------------------------------------------------------------------- data rights
def test_every_record_collection_is_classified_for_export_and_deletion():
    from app import datarights
    import app.main  # noqa: F401  (imports every module, so every collection is declared)
    missing = sorted(n for n in records._REGISTRY if n not in datarights.DATA_MAP and not n.startswith("test_"))
    assert not missing, missing
    for name in ("protection_journal", "protection_head"):
        assert name in datarights.DATA_MAP
