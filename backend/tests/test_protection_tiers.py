"""Project protection: three tiers priced inside their fee bands, tier perils and waiting periods, configurable fees
that never reprice sold cover, claims decided through the approval queue, and disputes (appeals, payout shortfalls,
client disputes reported by the platform)."""
import copy
from datetime import timedelta
import pytest

from conftest import bearer, run, signup
from app.capital import store as cstore
from app.capital import ledger
from app.compliance import finance_config
from app.providers import outbox, registry
from app.providers.simulated import SimulatedRails
from test_capital import (_force, _seed_fund, assert_books_balance, freelancer, make_order, owner,  # noqa: F401
                          platform_reports, uid)
from test_compliance_core import staff


def quote(client, headers, order):
    res = client.get(f"/api/capital/protection/quote?orderId={order['id']}", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def buy(client, headers, order, tier="full", covered=None):
    body = {"orderId": order["id"], "acceptTerms": True, "tier": tier} | ({"coveredCents": covered} if covered else {})
    return client.post("/api/capital/coverages", headers=headers, json=body)


def claim(client, headers, cover):
    return client.post(f"/api/capital/coverages/{cover['id']}/claim", headers=headers).json()


def decide(client, headers, approval_id, approve=True, note=""):
    return client.post(f"/api/compliance/approvals/{approval_id}/decision", headers=headers,
                       json={"approve": approve, "note": note})


def open_dispute(client, headers, **body):
    return client.post("/api/capital/disputes", headers=headers, json=body)


REASON = "The client cancelled after I delivered the first milestone; the platform shows the cancellation."


def test_pending_cover_reserves_order_against_duplicate_purchase(client, owner):
    fl = freelancer(client, owner)
    order = make_order(client, "fl@example.com")
    first = buy(client, fl, order).json()
    assert first["status"] == "active"
    with pytest.raises(cstore.Conflict):
        run(client, cstore.insert, "capital_coverages", uid(client, "fl@example.com"), {
            "order_id": order["id"], "kind": "standalone", "status": "pending_premium"})
    assert buy(client, fl, order).status_code == 422


def test_cover_and_fund_wait_for_confirmed_premium_settlement(client, owner):
    fl = freelancer(client, owner)
    registry.use("payment_rails", SimulatedRails(async_mode=True))
    cover = buy(client, fl, make_order(client, "fl@example.com")).json()
    assert cover["status"] == "pending_premium"
    assert ledger.usd(run(client, ledger.balances), "protection:cash") == 0
    op = run(client, outbox.operations.find_one, {"idem_key": f"cover:{cover['id']}:premium"})
    assert op["status"] == "submitted"
    run(client, outbox.apply_event, "operation.settled", op["provider_ref"], {})
    active = client.get("/api/capital/coverages", headers=fl).json()[0]
    assert active["status"] == "active" and active["startsAt"] >= cover["startsAt"]
    assert ledger.usd(run(client, ledger.balances), "protection:cash") == cover["premiumCents"]
    run(client, outbox.apply_event, "operation.settled", op["provider_ref"], {})
    assert ledger.usd(run(client, ledger.balances), "protection:cash") == cover["premiumCents"]


def test_returned_premium_suspends_cover_without_unapproved_ledger_reversal(client, owner):
    fl = freelancer(client, owner)
    order = make_order(client, "fl@example.com")
    cover = buy(client, fl, order).json()
    before = ledger.usd(run(client, ledger.balances), "protection:cash")
    op = run(client, outbox.operations.find_one, {"idem_key": f"cover:{cover['id']}:premium"})
    run(client, outbox.apply_event, "operation.returned", op["provider_ref"], {"reason": "bank return"})
    after = client.get("/api/capital/coverages", headers=fl).json()[0]
    assert after["status"] == "payment_returned"
    assert ledger.usd(run(client, ledger.balances), "protection:cash") == before
    assert buy(client, fl, order).status_code == 422
    platform_reports(client, "fl@example.com", order, "cancelled")
    assert client.post(f"/api/capital/coverages/{cover['id']}/claim", headers=fl).status_code == 409
    assert run(client, outbox.has_returned_premium)
    freelancer_id = uid(client, "fl@example.com")
    async def queued_claim_payout():
        return await outbox.enqueue("payout", amount_cents=100, subject_type="claim", subject_id="pending-claim",
                                    user_id=freelancer_id, destination={"type": "bank_account"},
                                    idem_key="pending-claim-payout")
    queued = run(client, queued_claim_payout)
    run(client, outbox.dispatch_due)
    assert run(client, outbox.operations.get, queued["id"])["status"] == "queued"


def test_returned_premium_pauses_other_claim_payouts(client, owner):
    fl = freelancer(client, owner)
    run(client, _seed_fund, 5_000_00)
    returned_cover = buy(client, fl, make_order(client, "fl@example.com")).json()
    payable_order = make_order(client, "fl@example.com")
    payable_cover = buy(client, fl, payable_order).json()
    platform_reports(client, "fl@example.com", payable_order, "cancelled")
    opened = claim(client, fl, payable_cover)
    op = run(client, outbox.operations.find_one, {"idem_key": f"cover:{returned_cover['id']}:premium"})
    run(client, outbox.apply_event, "operation.returned", op["provider_ref"], {"reason": "bank return"})
    result = decide(client, owner, opened["approvalId"], note="Fund accounting review is required.")
    assert result.json()["status"] == "failed"
    assert client.get("/api/capital/claims", headers=fl).json()[0]["paidCents"] == 0


# ------------------------------------------------------------------------------------------------------------ tiers
def test_quote_offers_the_tiers_priced_inside_their_bands(client, owner):
    fl = freelancer(client, owner)
    q = quote(client, fl, make_order(client, "fl@example.com"))
    assert q["eligible"] and q["score"] == 30 and not q["highRisk"]
    tiers = {t["tier"]: t for t in q["tiers"]}
    assert (tiers["basic"]["available"], tiers["full"]["available"], tiers["high_risk"]["available"]) == (True, True, False)
    assert tiers["basic"]["premium_bps"] == 130 and tiers["basic"]["max_cover_cents"] == 500_00
    assert tiers["basic"]["premium_cents"] == 6_50 and tiers["basic"]["perils"] == ["cancelled"]
    assert tiers["full"]["premium_bps"] == 295 and tiers["full"]["band"] == [250, 400]
    assert tiers["high_risk"]["reason"].startswith("Offered only")
    risky = quote(client, fl, make_order(client, "fl@example.com", amount=20_000.0))
    assert risky["highRisk"] and [t["tier"] for t in risky["tiers"] if t["available"]] == ["high_risk"]
    assert next(t for t in risky["tiers"] if t["tier"] == "high_risk")["premium_bps"] == 500
    assert buy(client, fl, make_order(client, "fl@example.com", amount=20_000.0), tier="full").status_code == 422


def test_basic_covers_cancellations_but_not_refunds(client, owner):
    fl = freelancer(client, owner)
    run(client, _seed_fund, 5_000_00)
    refunded = make_order(client, "fl@example.com")
    cover = buy(client, fl, refunded, tier="basic").json()
    assert cover["tier"] == "basic" and cover["coveredCents"] == 500_00 and cover["premiumCents"] == 6_50
    platform_reports(client, "fl@example.com", refunded, "refunded")
    res = claim(client, fl, cover)
    assert res["status"] == "ineligible" and "a cancellation" in res["reason"]
    cancelled = make_order(client, "fl@example.com")
    cover2 = buy(client, fl, cancelled, tier="basic").json()
    platform_reports(client, "fl@example.com", cancelled, "cancelled")
    assert claim(client, fl, cover2)["status"] == "eligible"


def test_high_risk_cover_has_a_waiting_period(client, owner):
    fl = freelancer(client, owner)
    run(client, _seed_fund, 5_000_00)
    order = make_order(client, "fl@example.com", amount=20_000.0)
    cover = buy(client, fl, order, tier="high_risk").json()
    assert cover["waitingDays"] == 3 and cover["coveredCents"] == 1_500_00 and cover["premiumBps"] == 500
    platform_reports(client, "fl@example.com", order, "cancelled")
    early = claim(client, fl, cover)
    assert early["status"] == "ineligible" and "3-day waiting period" in early["reason"]
    order2 = make_order(client, "fl@example.com", amount=20_000.0)
    cover2 = buy(client, fl, order2, tier="high_risk").json()
    run(client, _force, "capital_coverages", cover2["id"], {"starts_at": cstore.now() - timedelta(days=4)})
    platform_reports(client, "fl@example.com", order2, "cancelled")
    assert claim(client, fl, cover2)["status"] == "eligible"


def test_a_fee_change_prices_new_cover_and_leaves_sold_cover_alone(client, owner):
    fl = freelancer(client, owner)
    finance = staff(client, owner, "finance@example.com", ["finance_admin"])
    first = buy(client, fl, make_order(client, "fl@example.com")).json()
    config = copy.deepcopy(finance_config.DEFAULT_CONFIG)
    config["protection"]["tiers"]["full"].update(min_bps=350, max_bps=350)
    made = client.post("/api/compliance/config/proposals", headers=finance,
                       json={"config": config, "reason": "Flat 3.5% on Full while partner pricing is finalised."})
    assert made.status_code == 200, made.text
    pending = client.get("/api/compliance/approvals?kind=fee_config", headers=owner).json()[0]
    assert decide(client, owner, pending["id"]).json()["status"] == "executed"
    second = buy(client, fl, make_order(client, "fl@example.com")).json()
    assert (first["premiumBps"], first["configVersion"]) == (295, 0)
    assert (second["premiumBps"], second["configVersion"], second["premiumCents"]) == (350, 1, 28_00)
    covers = {c["id"]: c for c in client.get("/api/capital/coverages", headers=fl).json()}
    assert covers[first["id"]]["premiumCents"] == 23_60
    assert client.get("/api/capital/pool", headers=fl).json()["policy"]["configVersion"] == 1


# ------------------------------------------------------------------------------------------------------------ claims
def test_claims_wait_in_the_approval_queue_and_pay_the_member(client, owner):
    fl = freelancer(client, owner)
    officer = staff(client, owner, "officer@example.com", ["compliance_officer"])
    run(client, _seed_fund, 5_000_00)
    order = make_order(client, "fl@example.com")
    cover = buy(client, fl, order).json()
    platform_reports(client, "fl@example.com", order, "cancelled")
    opened = claim(client, fl, cover)
    assert opened["status"] == "eligible" and opened["approvalId"]
    queue = client.get("/api/compliance/approvals?kind=claim_payout", headers=officer).json()
    assert queue[0]["required"] == 1 and queue[0]["context"]["loss_event"]["to"] == "cancelled"
    assert "protection.early_claim" in {f["rule"] for f in client.get("/api/compliance/flags", headers=officer).json()}
    assert decide(client, officer, opened["approvalId"]).json()["status"] == "executed"
    paid = client.get("/api/capital/claims", headers=fl).json()[0]
    assert paid["status"] == "paid" and paid["paidCents"] == 800_00 and paid["reviewedBy"] == "officer@example.com"
    ops = client.get("/api/compliance/providers", headers=owner).json()["recent"]
    assert {(o["kind"], o["subject"]["type"], o["amountCents"]) for o in ops} >= {
        ("payout", "claim", 800_00), ("collection", "coverage", cover["premiumCents"])}
    assert_books_balance(client)


def test_the_legacy_owner_claim_review_still_decides_through_the_approval(client, owner):
    fl = freelancer(client, owner)
    run(client, _seed_fund, 5_000_00)
    order = make_order(client, "fl@example.com")
    cover = buy(client, fl, order).json()
    platform_reports(client, "fl@example.com", order, "cancelled")
    opened = claim(client, fl, cover)
    res = client.post(f"/api/capital/admin/claims/{opened['id']}", headers=owner, json={"approve": True})
    assert res.json()["status"] == "paid"
    assert client.get(f"/api/compliance/approvals/{opened['approvalId']}", headers=owner).json()["status"] == "executed"


def test_large_claims_need_two_approvers(client, owner):
    fl = freelancer(client, owner)
    one = staff(client, owner, "one@example.com", ["compliance_officer"])
    two = staff(client, owner, "two@example.com", ["compliance_officer"])
    run(client, _seed_fund, 5_000_00)
    order = make_order(client, "fl@example.com", amount=2_500.0)
    cover = buy(client, fl, order).json()
    assert cover["coveredCents"] == 2_000_00
    platform_reports(client, "fl@example.com", order, "cancelled")
    opened = claim(client, fl, cover)
    assert decide(client, one, opened["approvalId"]).json()["awaitingSecond"]
    assert client.get("/api/capital/claims", headers=fl).json()[0]["status"] == "eligible"
    assert decide(client, two, opened["approvalId"]).json()["status"] == "executed"
    assert client.get("/api/capital/claims", headers=fl).json()[0]["paidCents"] == 2_000_00


# ---------------------------------------------------------------------------------------------------------- disputes
def _denied_claim(client, owner, fl, denier):
    run(client, _seed_fund, 5_000_00)
    order = make_order(client, "fl@example.com")
    cover = buy(client, fl, order).json()
    platform_reports(client, "fl@example.com", order, "cancelled")
    opened = claim(client, fl, cover)
    decide(client, denier, opened["approvalId"], approve=False, note="The cancellation looks mutual, not a loss.")
    return client.get("/api/capital/claims", headers=fl).json()[0]


def test_a_denied_claim_can_be_appealed_and_overturned_by_someone_else(client, owner):
    fl = freelancer(client, owner)
    denier = staff(client, owner, "denier@example.com", ["compliance_officer"])
    resolver = staff(client, owner, "resolver@example.com", ["compliance_officer"])
    denied = _denied_claim(client, owner, fl, denier)
    assert denied["status"] == "denied"
    assert open_dispute(client, fl, kind="claim_decision", claimId=denied["id"], reason="too short").status_code == 422
    dispute = open_dispute(client, fl, kind="claim_decision", claimId=denied["id"], reason=REASON).json()
    assert dispute["status"] == "open" and dispute["messages"][0]["author"] == "You"
    assert open_dispute(client, fl, kind="claim_decision", claimId=denied["id"], reason=REASON).status_code == 409
    url = f"/api/compliance/disputes/{dispute['id']}"
    client.post(f"{url}/messages", headers=resolver, json={"text": "Please share the platform's cancellation notice."})
    mine = client.get(f"/api/capital/disputes/{dispute['id']}", headers=fl).json()
    assert mine["status"] == "under_review" and mine["messages"][1]["author"] == "Autopilot reviewer"
    assert "resolver@example.com" not in str(mine)
    decision = {"outcome": "overturned", "note": "The platform shows a client-initiated cancellation: a covered loss."}
    assert client.post(f"{url}/resolve", headers=denier, json=decision).status_code == 403   # decided the original
    proposed = client.post(f"{url}/resolve", headers=resolver, json=decision).json()
    assert proposed["status"] == "awaiting_approval" and proposed["resolution"]["amount_cents"] == 800_00
    assert decide(client, resolver, proposed["approvalId"]).status_code == 403              # proposed it
    assert decide(client, owner, proposed["approvalId"]).json()["status"] == "executed"
    final = client.get(f"/api/capital/disputes/{dispute['id']}", headers=fl).json()
    assert final["status"] == "resolved" and final["resolution"]["outcome"] == "overturned"
    assert final["resolution"]["paidCents"] == 800_00
    assert client.get("/api/capital/claims", headers=fl).json()[0]["status"] == "paid"
    assert_books_balance(client)


def test_overturning_an_ineligible_claim_overrides_platform_evidence_and_needs_two(client, owner):
    fl = freelancer(client, owner)
    resolver = staff(client, owner, "resolver@example.com", ["compliance_officer"])
    second = staff(client, owner, "second@example.com", ["compliance_officer"])
    run(client, _seed_fund, 5_000_00)
    order = make_order(client, "fl@example.com")
    cover = buy(client, fl, order).json()
    platform_reports(client, "fl@example.com", order, "cancelled", source="email")    # not platform evidence
    ineligible = claim(client, fl, cover)
    assert ineligible["status"] == "ineligible"
    dispute = open_dispute(client, fl, kind="claim_decision", claimId=ineligible["id"], reason=REASON).json()
    proposed = client.post(f"/api/compliance/disputes/{dispute['id']}/resolve", headers=resolver, json={
        "outcome": "overturned", "note": "Platform API was down; the client's written cancellation is on file.",
        "payoutCents": 400_00}).json()
    approval = client.get(f"/api/compliance/approvals/{proposed['approvalId']}", headers=owner).json()
    assert approval["required"] == 2 and approval["risk"]["overrides_platform_evidence"]
    decide(client, owner, proposed["approvalId"])
    assert decide(client, second, proposed["approvalId"]).json()["status"] == "executed"
    assert client.get("/api/capital/claims", headers=fl).json()[0]["paidCents"] == 400_00


def test_a_short_payout_can_be_disputed_and_topped_up(client, owner):
    fl = freelancer(client, owner)
    officer = staff(client, owner, "officer@example.com", ["compliance_officer"])
    order = make_order(client, "fl@example.com")
    cover = buy(client, fl, order).json()                                   # the premium is all the fund holds
    platform_reports(client, "fl@example.com", order, "cancelled")
    opened = claim(client, fl, cover)
    decide(client, officer, opened["approvalId"])
    short = client.get("/api/capital/claims", headers=fl).json()[0]
    assert short["paidCents"] == cover["premiumCents"] and short["shortfallCents"] == 800_00 - cover["premiumCents"]
    run(client, _seed_fund, 5_000_00)
    dispute = open_dispute(client, fl, kind="payout_amount", claimId=short["id"], reason=REASON).json()
    decision = {"outcome": "overturned", "note": "The fund has been replenished; paying the remaining shortfall."}
    url = f"/api/compliance/disputes/{dispute['id']}/resolve"
    assert client.post(url, headers=officer, json=decision).status_code == 403   # approved the original payout
    resolver = staff(client, owner, "resolver@example.com", ["compliance_officer"])
    proposed = client.post(url, headers=resolver, json=decision).json()
    assert decide(client, owner, proposed["approvalId"]).json()["status"] == "executed"
    topped = client.get("/api/capital/claims", headers=fl).json()[0]
    assert topped["paidCents"] == 800_00 and topped["shortfallCents"] == 0
    assert_books_balance(client)


def test_client_disputes_reported_by_the_platform_open_and_close_on_their_own(client, owner):
    fl = freelancer(client, owner)
    order = make_order(client, "fl@example.com")
    cover = buy(client, fl, order).json()
    platform_reports(client, "fl@example.com", order, "disputed")
    client.post("/api/capital/admin/run-jobs", headers=owner)
    disputes = client.get("/api/capital/disputes", headers=fl).json()
    assert [(d["kind"], d["status"], d["coverageId"]) for d in disputes] == [("project", "awaiting_platform", cover["id"])]
    platform_reports(client, "fl@example.com", {**order, "status": "disputed"}, "completed")
    client.post("/api/capital/admin/run-jobs", headers=owner)
    closed = client.get("/api/capital/disputes", headers=fl).json()[0]
    assert closed["status"] == "resolved" and closed["resolution"]["outcome"] == "closed"


def test_members_only_see_and_change_their_own_disputes(client, owner):
    fl = freelancer(client, owner)
    denier = staff(client, owner, "denier@example.com", ["compliance_officer"])
    denied = _denied_claim(client, owner, fl, denier)
    dispute = open_dispute(client, fl, kind="claim_decision", claimId=denied["id"], reason=REASON).json()
    other = bearer(signup(client, email="other@example.com")["token"])
    assert client.get(f"/api/capital/disputes/{dispute['id']}", headers=other).status_code == 404
    assert client.post(f"/api/capital/disputes/{dispute['id']}/withdraw", headers=other).status_code == 404
    assert client.get("/api/compliance/disputes", headers=fl).status_code == 403
    assert client.post(f"/api/capital/disputes/{dispute['id']}/withdraw", headers=fl).json()["status"] == "withdrawn"
    assert open_dispute(client, fl, kind="payout_amount", claimId=denied["id"], reason=REASON).status_code == 409
    assert uid(client, "fl@example.com") not in str(client.get("/api/capital/disputes", headers=fl).json())
