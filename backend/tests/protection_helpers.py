"""Shared setup for the Protection & Benefits Center tests."""
from uuid import uuid4

from conftest import bearer, run, signup
from app import db, records
from app.capital import ledger as capital_ledger
from app.capital.ledger import line
from app.protection import earnings
from test_compliance_core import staff
from test_marketplace import ROUTING

IDENTITY = {"legalName": "Test Person", "dateOfBirth": "1990-04-02", "country": "US", "idType": "passport",
            "idNumber": "X12345678"}


def key() -> str:
    return uuid4().hex


def uid(client, email: str) -> str:
    return run(client, db.find_user, email)["id"]


def owner_headers(client) -> dict:
    return bearer(signup(client, email="owner@example.com")["token"])


def member(client, email="fl@example.com", role="freelancer", *, level: int = 0) -> dict:
    headers = bearer(signup(client, email=email, role=role)["token"])
    if level >= 1:
        # The simulated provider reserves 0000 and 1111 for failure/review cases.
        # Keep this shared success fixture unique without randomly selecting either case.
        doc_number = "X" + str(int(uuid4().hex[:8], 16)).zfill(8)[:8]
        while doc_number.endswith(("0000", "1111")):
            doc_number = "X" + str(int(uuid4().hex[:8], 16)).zfill(8)[:8]
        res = client.post("/api/verification/identity", headers=headers, json={**IDENTITY, "idNumber": doc_number})
        assert res.status_code == 200 and res.json()["status"] == "passed", res.text
    if level >= 2:
        acct = client.post("/api/banking/accounts", headers=headers, json={
            "holder": "Test Person", "routing": ROUTING, "accountNumber": "0001" + uuid4().hex[:8].translate(
                str.maketrans("abcdef", "123456")), "kind": "checking"})
        assert acct.status_code == 200, acct.text
        check = client.post(f"/api/verification/bank-accounts/{acct.json()['id']}", headers=headers, json={"method": "instant"})
        assert check.json()["status"] == "passed", check.text
    return headers


def consent(client, headers, *kinds: str) -> None:
    docs = {d["kind"]: d for d in client.get("/api/protection/disclosures", headers=headers).json()}
    for kind in kinds:
        doc_kind = "disclosure:data_sharing" if kind.startswith("data_sharing:") else kind
        res = client.post("/api/protection/consents", headers=headers, json={"kind": kind, "version": docs[doc_kind]["version"]})
        assert res.status_code == 200, res.text


def months_ago(n: int) -> str:
    now = records.now()
    y, m = now.year, now.month - n
    while m <= 0:
        m += 12
        y -= 1
    return f"{y:04d}-{m:02d}"


def give_income(monkeypatch, plan: dict[int, int]) -> None:
    """Verified marketplace orders: {months_ago: cents}. Every member gets the same history (tests use one earner)."""
    async def fake_orders(user_id: str):
        return [(months_ago(n), cents, f"order:{user_id[:6]}:{n}") for n, cents in plan.items() if cents]
    monkeypatch.setattr(earnings, "_orders", fake_orders)


def steady_then_quiet(monthly=2_000_00, quiet=2, active=12) -> dict[int, int]:
    """`active` months of income ending `quiet` months ago: the 'good record, no sales for two months' case."""
    return {n: monthly for n in range(quiet, quiet + active)}


def seed_pool(client, cents=1_000_000_00, slug="early_pay_usdc") -> None:
    """Investor capital already in a crypto pool (the pool's own accounts stay balanced: cash against capital)."""
    run(client, lambda: capital_ledger.post("test_seed", [line(f"cpool:{slug}:cash", cents), line(f"cpool:{slug}:capital", -cents)],
                                            memo="test pool capital", idem=f"test-seed:{slug}:{cents}"))


def ops(client, owner) -> dict:
    return staff(client, owner, "ops@example.com", ["benefits_admin"])


def officer(client, owner, email="officer@example.com") -> dict:
    return staff(client, owner, email, ["compliance_officer"])


def approve(client, approver, approval_id: str, note: str = "") -> dict:
    res = client.post(f"/api/compliance/approvals/{approval_id}/decision", headers=approver, json={"approve": True, "note": note})
    assert res.status_code == 200, res.text
    return res.json()


def fund_facility(client, owner, cents=100_000_00) -> dict:
    """Pool capital -> liquidity draw -> approved -> bridge:cash."""
    seed_pool(client)
    admin = ops(client, owner)
    res = client.post("/api/protection/admin/liquidity/draws", headers=admin, json={"amountCents": cents, "note": "test"})
    assert res.status_code == 200, res.text
    done = approve(client, owner, res.json()["approvalId"])
    if done["status"] != "executed":                     # two approvers from $25,000
        done = approve(client, officer(client, owner, "liquidity-officer@example.com"), res.json()["approvalId"])
    assert done["status"] == "executed", done
    return admin
