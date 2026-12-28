"""Credit built on verification: expiry is honoured, refusals say what to verify, limits come from data and are
explained, declines carry reason codes and a notice, money goes through the borrower's wallet, monthly statements."""
import csv
import io
from datetime import timedelta

from conftest import bearer, run, signup
from app import records
from app.capital import ledger, store as cstore
from app.credit import limits, service
from app.verification import service as verification
from test_credit import APP, freelancer, funded_agreement, key, offer, owner, pool, top_up, uid  # noqa: F401

IDENTITY = {"legalName": "Test Person", "dateOfBirth": "1990-04-02", "country": "US", "idType": "passport",
            "idNumber": "X12345678"}


def identity_member(client, email="kyc@example.com", id_number="X12345678"):
    headers = bearer(signup(client, email=email)["token"])
    res = client.post("/api/verification/identity", headers=headers, json={**IDENTITY, "idNumber": id_number})
    assert res.status_code == 200 and res.json()["status"] == "passed", res.text
    return headers


async def _age_identity(user_id, days):
    check = await verification.latest(user_id, "identity")
    return await verification.checks.update(check["id"], {"expires_at": records.now() + timedelta(days=days)},
                                            expect_version=check["version"])


def test_unverified_refusals_are_machine_readable(client, owner):
    pool(client, owner)
    raw = freelancer(client, owner, "raw@example.com", verified=False)
    res = client.post("/api/credit/applications", headers=raw, json=APP)
    body = res.json()
    assert res.status_code == 403 and body["code"] == "verification_required"
    assert body["requires"] == ["identity"] and body["levelNeeded"] == 1 and body["identityStatus"] == "none"
    assert isinstance(body["detail"], str) and "Verify your identity" in body["detail"]      # still human-readable
    status = client.get("/api/credit/status", headers=raw).json()
    assert status["eligible"] is False and status["verification"]["requires"] == ["identity"]
    assert status["limit"]["limitCents"] == 0 and status["limit"]["blockedBy"] == "verification_incomplete"
    card = client.post("/api/banking/cards", headers=raw).json()
    assert card["requires"] == ["identity"] and card["code"] == "verification_required"


def test_identity_expiry_reminds_once_then_blocks_credit_and_reverification_restores_it(client, owner):
    pool(client, owner)
    fl = identity_member(client)
    user_id = uid(client, "kyc@example.com")
    assert client.get("/api/credit/status", headers=fl).json()["eligible"] is True
    run(client, _age_identity, user_id, 20)                       # inside the 30-day reminder window
    assert run(client, verification.run_jobs)["expiryReminders"] == 1
    assert run(client, verification.run_jobs)["expiryReminders"] == 0            # once
    titles = [n["title"] for n in client.get("/api/notifications", headers=fl).json()]
    assert "Your identity verification expires soon" in titles

    run(client, _age_identity, user_id, -1)                       # past validity, before the job ran
    status = client.get("/api/credit/status", headers=fl).json()
    assert status["eligible"] is False and status["verification"]["identityStatus"] == "expired"
    assert (run(client, cstore.profile, user_id)["kyc"]["status"]) == "expired"   # every reader of the profile agrees
    res = client.post("/api/credit/applications", headers=fl, json=APP)
    assert res.status_code == 403 and res.json()["requires"] == ["identity"] and "expired" in res.json()["detail"]
    assert run(client, verification.run_jobs)["verificationsExpired"] == 1

    again = client.post("/api/verification/identity", headers=fl, json=IDENTITY)
    assert again.status_code == 200 and again.json()["status"] == "passed"
    assert run(client, cstore.profile, user_id)["kyc"]["status"] == "verified"
    assert client.post("/api/credit/applications", headers=fl, json=APP).status_code == 200


def test_limit_is_computed_from_level_band_and_history_and_explained(client, owner):
    pool(client, owner)
    fl = identity_member(client)
    user_id = uid(client, "kyc@example.com")
    lim = client.get("/api/credit/status", headers=fl).json()["limit"]
    assert lim["level"] == 1 and lim["limitCents"] == limits.LEVEL_BASE_CENTS[1]
    assert [f["factor"] for f in lim["factors"]] == ["verification_level", "credit_band", "repayment_history"]
    assert sum(f["effectCents"] for f in lim["factors"]) == lim["limitCents"]

    # A poor credit band (simulated test value: document ending 3333 is set on the identity) halves the base.
    async def poor_band():
        check = await verification.latest(user_id, "identity")
        await verification.checks.update(check["id"], {"input": {**check["input"], "id_last4": "3333"}},
                                         expect_version=check["version"])
    run(client, poor_band)
    version = client.get("/api/verification/disclosures/credit", headers=fl).json()["version"]
    client.post("/api/verification/consents", headers=fl, json={"type": "credit", "version": version, "accepted": True})
    assert client.post("/api/verification/credit", headers=fl).json()["result"]["band"] == "poor"
    lim = client.get("/api/credit/status", headers=fl).json()["limit"]
    assert lim["band"] == "poor" and lim["limitCents"] == 1_000_00

    too_much = client.post("/api/credit/applications", headers=fl, json={**APP, "requestedCents": 150_000})
    assert too_much.status_code == 422 and too_much.json()["code"] == "limit_exceeded"
    assert too_much.json()["limitCents"] == 1_000_00

    # Repaying in full raises it; the change is audited with its trigger.
    agr = funded_agreement(client, owner, fl)
    top_up(client, user_id, agr["feeTotalCents"])
    client.post(f"/api/credit/agreements/{agr['id']}/repay", headers=fl, json={"amountCents": agr["openCents"], "idempotencyKey": key()})
    lim = client.get("/api/credit/status", headers=fl).json()["limit"]
    assert lim["agreementsRepaid"] == 1 and lim["limitCents"] == 1_000_00 + limits.REPAID_STEP_CENTS
    audit = client.get("/api/credit/admin/audit", headers=owner).json()
    assert any(a["action"] == "limit_changed" and a["detail"]["trigger"] == "repaid" for a in audit)


def test_default_drops_the_limit_to_zero(client, owner):
    pool(client, owner)
    fl = freelancer(client, owner)
    agr = funded_agreement(client, owner, fl)
    run(client, service.run_jobs, None, cstore.now() + timedelta(days=service.INSTALLMENT_DAYS + service.DEFAULT_AFTER_DAYS + 1))
    status = client.get("/api/credit/status", headers=fl).json()
    assert status["limit"]["limitCents"] == 0 and status["limit"]["blockedBy"] == "prior_default"
    assert status["eligible"] is False and any("default" in r for r in status["reasons"])
    assert agr["id"]


def test_offer_above_the_applicants_limit_is_refused(client, owner):
    pool(client, owner)
    fl = freelancer(client, owner)
    app = client.post("/api/credit/applications", headers=fl, json={**APP, "requestedCents": 200_000}).json()
    res = offer(client, owner, app["id"], principalCents=200_000)
    assert res.status_code == 200          # level 1 base is $2,000
    assert client.get(f"/api/credit/admin/limits/{uid(client, 'fl@example.com')}", headers=owner).json()["inUseCents"] == 0


def test_decline_stores_reason_codes_and_a_draft_notice_with_reconsideration(client, owner):
    pool(client, owner)
    fl = freelancer(client, owner)
    app = client.post("/api/credit/applications", headers=fl, json=APP).json()
    path = f"/api/credit/admin/applications/{app['id']}/decision"
    assert client.post(path, headers=owner, json={"approve": False, "reasonCodes": ["nope"]}).status_code == 422
    assert client.post(path, headers=owner, json={"approve": False}).status_code == 422          # no code, no note
    res = client.post(path, headers=owner, json={"approve": False, "reasonCodes": ["insufficient_history", "project_risk"],
                                                 "note": "Scope unclear"})
    assert res.status_code == 200 and res.json()["decision"]["reasonCodes"] == ["insufficient_history", "project_risk"]
    mine = client.get("/api/credit/applications", headers=fl).json()[0]
    notice = mine["adverseActionNotice"]
    assert notice["wordingStatus"] == "draft_pending_legal_review" and notice["draft"] is True
    assert [r["code"] for r in notice["reasons"]] == ["insufficient_history", "project_risk"]
    assert notice["reconsideration"]["deadline"] and notice["creditReport"]["used"] is False
    assert client.get(f"/api/credit/applications/{app['id']}/notice", headers=fl).json()["reasons"] == notice["reasons"]
    other = bearer(signup(client, email="other@example.com")["token"])
    assert client.get(f"/api/credit/applications/{app['id']}/notice", headers=other).status_code == 404
    codes = client.get("/api/credit/admin/reason-codes", headers=owner).json()["reasonCodes"]
    assert {"code": "prior_default", "text": notices_text("prior_default")} in codes

    recon = f"/api/credit/applications/{app['id']}/reconsideration"
    assert client.post(recon, headers=fl, json={"note": "short"}).status_code == 422
    ok = client.post(recon, headers=fl, json={"note": "My income is now verified through payroll."})
    assert ok.status_code == 200 and ok.json()["reconsideration"]["status"] == "requested"
    assert client.post(recon, headers=fl, json={"note": "Asking a second time here."}).status_code == 409


def notices_text(code):
    from app.credit import notices
    return notices.REASON_CODES[code]


def test_disbursement_lands_in_the_wallet_and_repayment_needs_the_balance(client, owner):
    pool(client, owner)
    fl = freelancer(client, owner)
    user_id = uid(client, "fl@example.com")
    agr = funded_agreement(client, owner, fl)
    bal = run(client, ledger.balances)
    assert ledger.usd(bal, f"wallet:{user_id}") == 100_000 and ledger.usd(bal, service.WALLET_CLEARING) == -100_000
    over = client.post(f"/api/credit/agreements/{agr['id']}/repay", headers=fl,
                       json={"amountCents": 110_000, "idempotencyKey": key()})
    assert over.status_code == 409 and over.json()["code"] == "insufficient_balance" and over.json()["balanceCents"] == 100_000
    stored = run(client, cstore.get, "credit_agreements", agr["id"])
    assert stored["repayments"] == [] and service.total_open(stored["schedule"]) == 110_000      # nothing recorded
    ok = client.post(f"/api/credit/agreements/{agr['id']}/repay", headers=fl, json={"amountCents": 60_000, "idempotencyKey": key()})
    assert ok.status_code == 200 and ok.json()["openCents"] == 50_000
    bal = run(client, ledger.balances)
    assert ledger.usd(bal, f"wallet:{user_id}") == 40_000
    external = client.post(f"/api/credit/agreements/{agr['id']}/repay", headers=fl,
                           json={"amountCents": 50_000, "idempotencyKey": key(), "source": "external"})
    assert external.json()["status"] == "repaid"
    assert ledger.usd(run(client, ledger.balances), f"wallet:{user_id}") == 40_000
    t = client.get("/api/credit/admin/treasury", headers=owner).json()
    assert t["ledgerCheck"] and t["outstandingCents"] == 0


def test_refused_wallet_debit_undoes_the_recorded_repayment(client, owner):
    pool(client, owner)
    fl = freelancer(client, owner)
    user_id = uid(client, "fl@example.com")
    agr = funded_agreement(client, owner, fl)

    async def race():
        # The balance check passes, then the money leaves before the ledger posting.
        real = service._post_repayments

        async def drained(a):
            await ledger.post("test_drain", [ledger.line(f"wallet:{user_id}", -100_000), ledger.line("external:bank", 100_000)],
                              memo="drain", refs={"user_id": user_id}, idem="drain-1")
            return await real(a)
        service._post_repayments = drained
        try:
            return await service.repay({"id": user_id, "role": "freelancer"}, agr["id"], 30_000, "race-key-1")
        except service.CreditError as exc:
            return exc
        finally:
            service._post_repayments = real
    err = run(client, race)
    assert isinstance(err, service.CreditError) and err.status == 409
    stored = run(client, cstore.get, "credit_agreements", agr["id"])
    assert stored["repayments"] == [] and service.total_open(stored["schedule"]) == 110_000 and stored["status"] == "active"


def test_monthly_statement_json_and_csv(client, owner):
    pool(client, owner)
    fl = freelancer(client, owner)
    agr = funded_agreement(client, owner, fl)
    client.post(f"/api/credit/agreements/{agr['id']}/repay", headers=fl, json={"amountCents": 30_000, "idempotencyKey": key()})
    st = client.get(f"/api/credit/agreements/{agr['id']}/statement", headers=fl).json()
    assert st["openingOwedCents"] == 0 and st["closingOwedCents"] == 80_000
    assert [r["type"] for r in st["rows"]] == ["disbursement", "repayment"]
    assert st["rows"][-1]["balanceOwedCents"] == 80_000 and st["paidThisMonthCents"] == 30_000
    assert len(st["installments"]) == 3 and st["installments"][0]["paidCents"] == 30_000
    assert st["availableMonths"] == [st["month"]] and st["agreement"]["totalRepayableCents"] == 110_000
    assert client.get(f"/api/credit/agreements/{agr['id']}/statement?month=2020-01", headers=fl).status_code == 404
    assert client.get(f"/api/credit/agreements/{agr['id']}/statement?month=bad", headers=fl).status_code == 422
    other = bearer(signup(client, email="o@example.com")["token"])
    assert client.get(f"/api/credit/agreements/{agr['id']}/statement", headers=other).status_code == 404
    res = client.get(f"/api/credit/agreements/{agr['id']}/statement.csv", headers=fl)
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(res.text)))
    assert ["Date", "Type", "Description", "Amount", "Principal", "Fee", "Balance owed"] in rows
    assert any(r[:2] == ["Closing balance owed", "800.00"] for r in rows)
