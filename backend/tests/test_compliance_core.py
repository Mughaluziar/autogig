"""Compliance foundation: record store constraints, the hash-chained audit log, staff permissions, separation of duties
in approvals, the bounded and maker-checker fee configuration, and the risk scores."""
import copy

import pytest

from conftest import bearer, memory_only, run, signup
from app import records
from app.compliance import approvals, audit, finance_config, risk
from app.compliance.permissions import SYSTEM
from app.records import Unique
from test_capital import owner, uid  # noqa: F401  (owner is a fixture)


def staff(client, owner, email, roles):
    """A signed-up account holding the given staff roles (granted by the platform owner)."""
    headers = bearer(signup(client, email=email)["token"])
    res = client.post(f"/api/compliance/staff/{uid(client, email)}", headers=owner, json={"roles": list(roles)})
    assert res.status_code == 200, res.text
    return headers


# ----------------------------------------------------------------------------------------------------- record store
_things = records.collection("test_things", uniques=[
    Unique(("user_id", "slot"), "one_live_thing", "Already live.", partial={"live": True}),
    Unique(("ref",), "one_ref", "Ref taken.", partial={"ref": {"$type": "string"}})])


async def _record_store_roundtrip():
    a = await _things.insert({"user_id": "u1", "slot": "x", "live": True, "n": 3, "tags": ["a", "b"]})
    with pytest.raises(records.Conflict, match="Already live"):
        await _things.insert({"user_id": "u1", "slot": "x", "live": True})
    await _things.insert({"user_id": "u1", "slot": "x", "live": False})        # not live: outside the constraint
    await _things.insert({"user_id": "u2", "slot": "x", "live": True, "ref": None})
    await _things.insert({"user_id": "u3", "slot": "x", "live": True})         # missing ref: outside the constraint
    await _things.insert({"user_id": "u4", "slot": "y", "live": False, "ref": "r1"})
    with pytest.raises(records.Conflict, match="Ref taken"):
        await _things.insert({"user_id": "u5", "slot": "y", "live": False, "ref": "r1"})
    assert await _things.count({"live": True}) == 3
    assert [r["n"] for r in await _things.find({"tags": "b"})] == [3]           # scalar matches inside an array
    assert await _things.count({"n": {"$gte": 3, "$lt": 4}}) == 1
    assert await _things.count({"ref": {"$exists": True}}) == 2
    stale = await _things.update(a["id"], {"n": 4}, expect_version=a["version"])
    assert stale["version"] == 2 and await _things.update(a["id"], {"n": 5}, expect_version=1) is None
    closed = await _things.update(a["id"], {"live": False}, expect_version=2)
    assert closed and await _things.insert({"user_id": "u1", "slot": "x", "live": True})  # the slot is free again


def test_record_store_enforces_declared_unique_constraints_and_cas(client):
    run(client, _record_store_roundtrip)


# -------------------------------------------------------------------------------------------------------- audit log
async def _write_audit(n):
    for i in range(n):
        await audit.record(SYSTEM, "test.event", "thing", f"t{i}", user_id="u1",
                           detail={"i": i, "account_number": "000123456789", "nested": {"ssn": "123-45-6789"}})


def test_audit_log_is_hash_chained_and_redacts_identifiers(client):
    run(client, _write_audit, 5)
    result = run(client, audit.verify_chain)
    assert result == {"ok": True, "checked": 5, "lastSeq": 5, "firstBadSeq": None, "problem": None,
                      "headHash": result["headHash"]}
    entries = run(client, lambda: audit.query(user_id="u1", limit=10))
    assert [e["seq"] for e in entries] == [5, 4, 3, 2, 1]
    assert entries[0]["detail"]["account_number"] == "[redacted]" and entries[0]["detail"]["nested"]["ssn"] == "[redacted]"
    assert entries[-1]["prev_hash"] == audit.GENESIS and entries[0]["prev_hash"] == entries[1]["hash"]


@memory_only
def test_editing_or_removing_an_audit_entry_breaks_the_chain(client):
    run(client, _write_audit, 4)
    audit._mem[1]["detail"]["i"] = 99                    # edit entry #2
    bad = run(client, audit.verify_chain)
    assert not bad["ok"] and bad["firstBadSeq"] == 2 and "edited" in bad["problem"]
    audit._mem[1]["detail"]["i"] = 1
    assert run(client, audit.verify_chain)["ok"]
    del audit._mem[2]                                    # remove entry #3
    gone = run(client, audit.verify_chain)
    assert not gone["ok"] and gone["firstBadSeq"] == 4 and "missing" in gone["problem"]


# ------------------------------------------------------------------------------------------------------ permissions
def test_compliance_routes_need_a_staff_permission(client, owner):
    member = bearer(signup(client, email="member@example.com")["token"])
    for path in ("/api/compliance/overview", "/api/compliance/approvals", "/api/compliance/flags",
                 "/api/compliance/audit", "/api/compliance/config", "/api/compliance/providers"):
        assert client.get(path, headers=member).status_code == 403, path
        assert client.get(path, headers=owner).status_code == 200, path
    me = client.get("/api/auth/me", headers=member).json()["user"]
    assert me["permissions"] == [] and me["staffRoles"] == []
    assert "staff.manage" in client.get("/api/auth/me", headers=owner).json()["user"]["permissions"]


def test_staff_roles_grant_exactly_their_permissions(client, owner):
    analyst = staff(client, owner, "analyst@example.com", ["compliance_analyst"])
    auditor = staff(client, owner, "auditor@example.com", ["auditor"])
    finance = staff(client, owner, "finance@example.com", ["finance_admin"])
    assert client.get("/api/compliance/me", headers=analyst).json()["permissions"] == ["compliance.review", "compliance.view"]
    assert client.get("/api/compliance/overview", headers=analyst).status_code == 200
    assert client.get("/api/compliance/audit/verify", headers=analyst).status_code == 403
    assert client.get("/api/compliance/audit/verify", headers=auditor).json()["ok"]
    assert client.post("/api/compliance/flags/x", headers=auditor, json={"action": "resolve", "note": "n"}).status_code == 403
    assert client.post("/api/compliance/config/proposals", headers=analyst, json={"config": {}, "reason": "r"}).status_code == 403
    assert client.post("/api/compliance/run-jobs", headers=finance).status_code == 200
    # Only owners manage staff, and nobody can grant an unknown role.
    signup(client, email="member2@example.com")
    target = uid(client, "member2@example.com")
    assert client.post(f"/api/compliance/staff/{target}", headers=finance, json={"roles": ["auditor"]}).status_code == 403
    assert client.post(f"/api/compliance/staff/{target}", headers=owner, json={"roles": ["god"]}).status_code == 422
    entries = client.get("/api/compliance/audit?action=staff.", headers=owner).json()["entries"]
    assert {e["detail"]["after"][0] for e in entries} == {"compliance_analyst", "auditor", "finance_admin"}


# ----------------------------------------------------------------------------------------- approvals: duties split
async def _noop_request(subject_user, requested_by, required=1, kind="claim_payout", subject="s1", risk_info=None):
    return await approvals.request(kind, subject_type="claim", subject_id=subject, subject_user_id=subject_user,
                                   summary="test", amount_cents=100, required=required, requested_by=requested_by,
                                   risk=risk_info)


def _decide(client, headers, approval_id, approve=True, note=""):
    return client.post(f"/api/compliance/approvals/{approval_id}/decision", headers=headers,
                       json={"approve": approve, "note": note})


def test_approvals_enforce_separation_of_duties(client, owner, monkeypatch):
    executed = []

    async def on_approved(approval, actor):
        executed.append(approval["id"])
    monkeypatch.setitem(approvals._HANDLERS, "claim_payout", approvals.Handler("compliance.approve", on_approved))
    officer = staff(client, owner, "officer@example.com", ["compliance_officer"])
    officer2 = staff(client, owner, "officer2@example.com", ["compliance_officer"])
    analyst = staff(client, owner, "analyst@example.com", ["compliance_analyst"])
    officer_id = uid(client, "officer@example.com")

    own = run(client, _noop_request, officer_id, SYSTEM, 1, "claim_payout", "own")
    assert _decide(client, officer, own["id"]).status_code == 403                    # own case
    assert _decide(client, analyst, own["id"]).status_code == 403                    # no approve permission

    mine = run(client, _noop_request, "someone", {"id": officer_id, "email": "officer@example.com", "kind": "staff"}, 1,
               "claim_payout", "mine")
    assert _decide(client, officer, mine["id"]).status_code == 403                   # requested it myself

    dual = run(client, _noop_request, "someone", SYSTEM, 2, "claim_payout", "dual")
    first = _decide(client, officer, dual["id"]).json()
    assert first["status"] == "pending" and first["awaitingSecond"] and not executed
    assert _decide(client, officer, dual["id"]).status_code == 409                   # counts once
    assert _decide(client, officer2, dual["id"]).json()["status"] == "executed" and executed == [dual["id"]]

    flagged = run(client, _noop_request, "someone", SYSTEM, 1, "claim_payout", "flagged",
                  {"flags": [{"rule": "kyc.failed", "severity": "high"}]})
    assert _decide(client, officer, flagged["id"]).status_code == 422                # approving over a high flag needs a note
    assert _decide(client, officer, flagged["id"], note="Checked the documents; the earlier failure was a blurry photo."
                   ).json()["status"] == "executed"
    rejected = run(client, _noop_request, "someone", SYSTEM, 1, "claim_payout", "rejected")
    assert _decide(client, officer, rejected["id"], approve=False).status_code == 422  # a rejection needs a reason
    assert _decide(client, officer, rejected["id"], approve=False, note="No loss").json()["status"] == "rejected"
    actions = [e["action"] for e in client.get("/api/compliance/audit?action=approval.", headers=owner).json()["entries"]]
    assert "approval.first_approval" in actions and "approval.executed" in actions and "approval.rejected" in actions


def test_dual_control_off_lets_one_person_finish_but_is_recorded(client, owner, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "finance_dual_control", False)
    monkeypatch.setitem(approvals._HANDLERS, "claim_payout",
                        approvals.Handler("compliance.approve", lambda a, b: _async_none()))
    record = run(client, _noop_request, "someone", SYSTEM, 2)
    assert record["required"] == 1 and record["policy_required"] == 2 and record["dual_control"] == "off"
    assert _decide(client, owner, record["id"]).json()["status"] == "executed"


async def _async_none():
    return None


# ---------------------------------------------------------------------------------------------- fee configuration
def _proposal(**changes):
    config = copy.deepcopy(finance_config.DEFAULT_CONFIG)
    for path, value in changes.items():
        node = config
        *parents, leaf = path.split(".")
        for p in parents:
            node = node[p]
        node[leaf] = value
    return config


def test_fee_configuration_stays_inside_the_agreed_bands():
    assert finance_config.validate(finance_config.DEFAULT_CONFIG) == []
    bad = _proposal(**{"protection.tiers.basic.max_bps": 250, "protection.tiers.full.min_bps": 450,
                       "protection.tiers.high_risk.min_bps": 300, "advance.grades.A.advance_rate_bps": 9_000})
    problems = finance_config.validate(bad)
    assert any("Basic maximum fee" in p for p in problems) and any("Full minimum fee" in p for p in problems)
    assert any("High-Risk minimum fee" in p for p in problems) and any("Grade A advance rate" in p for p in problems)
    inverted = _proposal(**{"advance.grades.B.fee_bps": 200})   # B cheaper than A
    assert any("lower fee" in p for p in finance_config.validate(inverted))
    assert any("automatic-approval" in p for p in finance_config.validate(
        _proposal(**{"approvals.advance_auto_max_cents": 3_000_00})))


def test_fee_changes_need_a_second_person_and_never_reprice_existing_covers(client, owner):
    finance = staff(client, owner, "finance@example.com", ["finance_admin"])
    proposal = _proposal(**{"protection.tiers.full.min_bps": 300, "protection.tiers.full.max_bps": 300})
    assert client.post("/api/compliance/config/proposals", headers=finance,
                       json={"config": proposal, "reason": "short"}).status_code == 422
    out = client.post("/api/compliance/config/proposals", headers=finance,
                      json={"config": _proposal(**{"protection.tiers.full.min_bps": 500}),
                            "reason": "Outside the band on purpose to test the bounds."})
    assert out.status_code == 422 and out.json()["problems"]
    made = client.post("/api/compliance/config/proposals", headers=finance,
                       json={"config": proposal, "reason": "Flat 3% on the Full tier per partner term sheet v2."})
    assert made.status_code == 200, made.text
    assert client.post("/api/compliance/config/proposals", headers=finance,
                       json={"config": proposal, "reason": "A second proposal while one is open."}).status_code == 409
    pending = client.get("/api/compliance/approvals?kind=fee_config", headers=owner).json()
    assert len(pending) == 1 and pending[0]["context"]["changes"][0]["path"] == "protection.tiers.full.max_bps"
    assert _decide(client, finance, pending[0]["id"]).status_code == 403             # proposer can't approve
    assert _decide(client, owner, pending[0]["id"]).json()["status"] == "executed"
    config = client.get("/api/compliance/config", headers=owner).json()
    assert config["active"]["number"] == 1 and config["active"]["config"]["protection"]["tiers"]["full"]["max_bps"] == 300
    history = client.get("/api/compliance/config/history", headers=owner).json()
    assert history[0]["status"] == "active" and history[0]["approvedBy"]["email"] == "owner@example.com"


# ------------------------------------------------------------------------------------------------------------ scores
def test_risk_scores_explain_every_point_and_grade_terms():
    typical = risk.score_advance(order_cents=1_000_00, order_status="active", verification_level=1, repaid=0, late=0,
                                 recovered_defaults=0, repeat_client_orders=0, flags_open=[])
    assert typical["score"] == 35 and typical["grade"] == "B"
    assert sum(f["points"] for f in typical["factors"]) == typical["score"]
    proven = risk.score_advance(order_cents=1_000_00, order_status="delivered", verification_level=3, repaid=3, late=0,
                                recovered_defaults=0, repeat_client_orders=4, flags_open=[])
    assert proven["grade"] == "A" and proven["score"] == 0
    flagged = risk.score_advance(order_cents=8_000_00, order_status="active", verification_level=1, repaid=0, late=2,
                                 recovered_defaults=1, repeat_client_orders=0,
                                 flags_open=[{"id": "f", "rule": "kyc.failed", "severity": "high", "title": "t"}])
    assert flagged["grade"] == "E"
    assert risk.price_in_band(250, 400, 30) == 295 and risk.price_in_band(400, 600, 100) == 600
    assert risk.price_in_band(100, 200, 0) == 100 and risk.price_in_band(300, 300, 77) == 300
    assert risk.gate([{"severity": "critical", "title": "x"}])["blocked"]
    assert risk.gate([{"severity": "high", "title": "x"}]) == {"blocked": False, "manual_review": True, "reasons": []}
