"""Marketplace accounts (app/accounts, /api/marketplace-accounts): adding a profile proves nothing; a code in the
public profile or an email the platform signed verifies it; an API connection makes it connected. One proof never
verifies two accounts."""
import base64
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from email.utils import format_datetime

import dkim
import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from conftest import bearer, run, signup
from app import datarights, db
from app.accounts import email_proof, platforms, profile_proof, store
from app.fleet import service as fleet_service
from app.orders import store as order_store

ALICE = "accounts-alice@example.com"
BOB = "accounts-bob@example.com"
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PRIVATE = _KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                             serialization.NoEncryption())
PUBLIC = base64.b64encode(_KEY.public_key().public_bytes(
    serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))
_OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_PRIVATE = _OTHER.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                     serialization.NoEncryption())


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    """Every signing domain publishes PUBLIC under selector s1, like a real DKIM key record."""
    looked_up = []

    def txt(name, timeout=5):
        looked_up.append(name)
        return b"v=DKIM1; k=rsa; p=" + PUBLIC if name.startswith(b"s1._domainkey.") else None

    monkeypatch.setattr(email_proof, "dns_txt", txt)
    return looked_up


def eml(*, sender="Upwork <donotreply@upwork.com>", to=ALICE, subject="New message from a client",
        body="Hi alice-dev, you have a new message on Upwork.", domain=b"upwork.com", key=PRIVATE,
        sent=None, signed=(b"from", b"to", b"subject", b"date"), length=False, extra=b"", signed_at=None):
    sent = sent or datetime.now(timezone.utc) - timedelta(days=2)
    message = (f"From: {sender}\r\nTo: {to}\r\nSubject: {subject}\r\nDate: {format_datetime(sent)}\r\n"
               f"Message-ID: <{sent.timestamp()}@upwork.com>\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
               f"{body}\r\n").encode()
    real_time = dkim.time
    if signed_at:      # dkimpy stamps t= with the current time: sign as if at `signed_at`
        dkim.time = SimpleNamespace(time=lambda: signed_at.timestamp())
    try:
        signature = dkim.sign(message, b"s1", domain, key, include_headers=list(signed), length=length)
    finally:
        dkim.time = real_time
    return extra + signature + message


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


@pytest.fixture
def people(client):
    return {"alice": bearer(signup(client, email=ALICE)["token"]), "bob": bearer(signup(client, email=BOB)["token"])}


def add(client, who, platform="upwork", handle="alice-dev", **extra):
    return client.post("/api/marketplace-accounts", headers=who, json={"platform": platform, "handle": handle, **extra})


def verify_email(client, who, account_id, raw):
    return client.post(f"/api/marketplace-accounts/{account_id}/verify/email", headers=who, json={"eml": b64(raw)})


# --------------------------------------------------------------------------- #
# Adding a profile
# --------------------------------------------------------------------------- #
def test_an_added_profile_is_only_self_declared(client, people):
    alice = people["alice"]
    res = add(client, alice, handle="@alice-dev")
    assert res.status_code == 201, res.text
    acc = res.json()
    assert (acc["platform"], acc["platformName"], acc["handle"], acc["level"]) == ("upwork", "Upwork", "alice-dev",
                                                                                      "self_declared")
    assert acc["verification"] is None and acc["connection"] is None
    assert acc["profileUrl"] == "https://www.upwork.com/freelancers/alice-dev"
    assert acc["methods"] == {"profileCode": False, "platformEmail": True}

    listed = client.get("/api/marketplace-accounts", headers=alice).json()
    assert [a["id"] for a in listed["accounts"]] == [acc["id"]]
    names = {p["id"]: p for p in listed["platforms"]}
    assert len(names) == 15 and names["contra"]["methods"]["profileCode"] and not names["fiverr"]["methods"]["profileCode"]

    again = add(client, alice, handle="Alice-Dev")
    assert (again.status_code, again.json()["detail"]) == (409, "You already added the Upwork profile Alice-Dev.")
    assert add(client, alice, platform="myspace").json()["detail"] == "AutoGig doesn't support that platform yet."
    assert add(client, alice, handle="bad handle!").status_code == 422
    off_site = add(client, alice, platform="fiverr", handle="alice", profileUrl="https://evil.example.com/alice")
    assert (off_site.status_code, off_site.json()["detail"]) == (422, "The profile link must be on fiverr.com.")
    assert add(client, alice, platform="fiverr", handle="alice",
               profileUrl="http://www.fiverr.com/alice").json()["detail"] == "The profile link must be an https:// link."
    by_name = add(client, alice, platform="Freelancer.com", handle="alice_dev")
    assert by_name.status_code == 201 and by_name.json()["platform"] == "freelancer"


def test_accounts_are_private_to_each_agency_or_freelancer(client, people):
    acc = add(client, people["alice"]).json()
    assert client.get("/api/marketplace-accounts", headers=people["bob"]).json()["accounts"] == []
    assert client.delete(f"/api/marketplace-accounts/{acc['id']}", headers=people["bob"]).status_code == 404
    freelancer = bearer(signup(client, email="accounts-free@example.com", role="freelancer")["token"])
    assert client.get("/api/marketplace-accounts", headers=freelancer).json()["accounts"] == []
    assert client.delete(f"/api/marketplace-accounts/{acc['id']}", headers=freelancer).status_code == 404
    assert client.get("/api/marketplace-accounts").status_code == 401


# --------------------------------------------------------------------------- #
# Verifying with an email the platform signed
# --------------------------------------------------------------------------- #
def test_a_signed_platform_email_verifies_the_account(client, people, dns):
    acc = add(client, people["alice"]).json()
    res = verify_email(client, people["alice"], acc["id"], eml())
    assert res.status_code == 200, res.text
    done = res.json()
    assert done["level"] == "verified" and done["verification"]["method"] == "platform_email"
    evidence = done["verification"]["evidence"]
    assert evidence["signingDomain"] == "upwork.com" and evidence["recipient"] == "a***@example.com"
    assert evidence["recipientIsYourEmail"] is True and evidence["handleSeen"] is True
    assert b"s1._domainkey.upwork.com." in dns
    # Checking the same email again for the same account is harmless.
    assert verify_email(client, people["alice"], acc["id"], eml()).status_code == 200


@pytest.mark.parametrize("raw, message", [
    (lambda: b"From: Upwork <donotreply@upwork.com>\r\nTo: a@example.com\r\n\r\nhi\r\n",
     "This email has no DKIM signature."),
    (lambda: eml().replace(b"you have a new message", b"you have a NEW message"), "signature on this email doesn't check out"),
    (lambda: eml(sender="Fiverr <noreply@fiverr.com>", domain=b"fiverr.com"), "This email isn't from Upwork. It was sent from fiverr.com"),
    (lambda: eml(domain=b"evil.example"), "signature on this email doesn't check out"),
    (lambda: eml(key=OTHER_PRIVATE), "signature on this email doesn't check out"),
    (lambda: eml(length=True) + b"Click https://evil.example to keep your account.\r\n", "signature on this email doesn't check out"),
    (lambda: eml(extra=b"From: Upwork <donotreply@upwork.com>\r\n"), "This email has more than one sender"),
    (lambda: eml(sent=datetime.now(timezone.utc) - timedelta(days=45)), "Use an email Upwork sent in the last 30 days."),
    (lambda: eml(signed=(b"from", b"to", b"subject"), signed_at=datetime.now(timezone.utc) - timedelta(days=40)),
     "Use an email Upwork sent in the last 30 days."),
    (lambda: b"\x89PNG not an email at all", "This file isn't an email message."),
])
def test_emails_that_dont_prove_the_account_are_refused(client, people, raw, message):
    acc = add(client, people["alice"]).json()
    res = verify_email(client, people["alice"], acc["id"], raw())
    assert res.status_code == 422, res.text
    assert message in res.json()["detail"]
    assert client.get("/api/marketplace-accounts", headers=people["alice"]).json()["accounts"][0]["level"] == "self_declared"


def test_a_signature_must_cover_the_sender_and_the_whole_body(monkeypatch):
    """dkimpy's own signer won't leave From unsigned, so a stand-in checker plays a signature that passes but
    doesn't sign From, then one with a body length limit."""
    fields = {"h": (b"to", b"subject", b"date"), "sig": {b"d": b"upwork.com", b"b": b"YWJj", b"t": b"1"}}

    class Passing:
        def __init__(self, raw, **kwargs):
            self.headers = [(b"DKIM-Signature", b"v=1")]

        def verify(self, idx=0, dnsfunc=None):
            self.signature_fields, self.include_headers = fields["sig"], fields["h"]
            return True

    raw = eml()
    monkeypatch.setattr(email_proof.dkim, "DKIM", Passing)
    upwork = platforms.get("upwork")
    with pytest.raises(email_proof.ProofError, match="signature on this email doesn't check out"):
        email_proof.check(raw, upwork, "alice-dev")
    fields["h"] = (b"from", b"to", b"subject", b"date")
    fields["sig"] = {**fields["sig"], b"l": b"10"}
    with pytest.raises(email_proof.ProofError, match="signature on this email doesn't check out"):
        email_proof.check(raw, upwork, "alice-dev")
    del fields["sig"][b"l"]
    assert email_proof.check(raw, upwork, "alice-dev").signing_domain == "upwork.com"


def test_an_unsigned_date_is_ignored_and_the_signature_time_counts(client, people):
    acc = add(client, people["alice"]).json()
    raw = eml(signed=(b"from", b"to", b"subject"), sent=datetime.now(timezone.utc) - timedelta(days=90))
    res = verify_email(client, people["alice"], acc["id"], raw)
    assert res.status_code == 200, res.text
    sent = datetime.fromisoformat(res.json()["verification"]["evidence"]["sentAt"].replace("Z", "+00:00"))
    assert datetime.now(timezone.utc) - sent < timedelta(minutes=5)


def test_one_email_and_one_mailbox_verify_one_profile(client, people):
    alice_acc = add(client, people["alice"]).json()
    raw = eml()
    assert verify_email(client, people["alice"], alice_acc["id"], raw).status_code == 200

    bob_acc = add(client, people["bob"], handle="bob-dev").json()
    replay = verify_email(client, people["bob"], bob_acc["id"], raw)
    assert (replay.status_code, replay.json()["detail"]) == (
        422, "The signed platform email must identify this profile handle.")
    same_mailbox = verify_email(client, people["bob"], bob_acc["id"], eml(subject="Weekly summary", body="Hello"))
    assert same_mailbox.status_code == 422 and same_mailbox.json()["detail"] == (
        "The signed platform email must identify this profile handle.")
    same_mailbox = verify_email(client, people["bob"], bob_acc["id"], eml(subject="Weekly summary", body="Hi bob-dev"))
    assert same_mailbox.status_code == 422 and "addressed to your AutoGig sign-in email" in same_mailbox.json()["detail"]
    own = verify_email(client, people["bob"], bob_acc["id"], eml(to=BOB, body="Hi bob-dev"))
    assert own.status_code == 200 and own.json()["verification"]["evidence"]["recipientIsYourEmail"] is True
    # The refused attempts recorded nothing for Bob.
    bob_id = run(client, db.find_user, BOB)["id"]
    assert run(client, store.proofs.count, {"user_id": bob_id}) == 2


def test_unsigned_subject_cannot_supply_profile_handle_and_unsigned_recipient_cannot_prove_mailbox(client, people):
    acc = add(client, people["alice"]).json()
    unsigned_subject = eml(subject="alice-dev", body="A generic account notification", signed=(b"from", b"to", b"date"))
    res = verify_email(client, people["alice"], acc["id"], unsigned_subject)
    assert res.status_code == 422 and "identify this profile handle" in res.json()["detail"]
    unsigned_to = eml(signed=(b"from", b"subject", b"date"))
    res = verify_email(client, people["alice"], acc["id"], unsigned_to)
    assert res.status_code == 422 and "signed To header" in res.json()["detail"]


def test_a_new_handle_needs_verifying_again_and_frees_its_proofs(client, people):
    acc = add(client, people["alice"]).json()
    raw = eml()
    verify_email(client, people["alice"], acc["id"], raw)
    moved = client.patch(f"/api/marketplace-accounts/{acc['id']}", headers=people["alice"], json={"handle": "alice-2"})
    assert moved.status_code == 200 and moved.json()["level"] == "self_declared" and moved.json()["verification"] is None
    link = client.patch(f"/api/marketplace-accounts/{acc['id']}", headers=people["alice"],
                        json={"profileUrl": "https://www.upwork.com/freelancers/~01abc"})
    assert link.json()["profileUrl"] == "https://www.upwork.com/freelancers/~01abc"
    # Releasing a profile does not let another user adopt an email addressed to Alice.
    bob_acc = add(client, people["bob"], handle="bob-dev").json()
    reused = verify_email(client, people["bob"], bob_acc["id"], raw)
    assert reused.status_code == 422


def test_large_or_garbled_uploads_are_refused(client, people):
    acc = add(client, people["alice"]).json()
    bad = client.post(f"/api/marketplace-accounts/{acc['id']}/verify/email", headers=people["alice"],
                      json={"eml": "not base64 !!!"})
    assert (bad.status_code, bad.json()["detail"]) == (422, "Send the .eml file's contents as base64.")
    huge = verify_email(client, people["alice"], acc["id"], b"x" * (email_proof.MAX_EML_BYTES + 1))
    assert (huge.status_code, huge.json()["detail"]) == (413, "This file is too large. Upload a single email under 1 MB.")


def test_checks_are_rate_limited(client, people):
    acc = add(client, people["alice"]).json()
    codes = [verify_email(client, people["alice"], acc["id"], b"nope").status_code for _ in range(8)]
    assert codes[:6] == [422] * 6 and codes[6] == 429


# --------------------------------------------------------------------------- #
# Verifying with a code in the public profile
# --------------------------------------------------------------------------- #
def test_a_code_in_the_public_profile_verifies_it(client, people, monkeypatch):
    acc = add(client, people["alice"], platform="contra", handle="alice").json()
    assert acc["methods"]["profileCode"] is True
    early = client.post(f"/api/marketplace-accounts/{acc['id']}/verify/profile", headers=people["alice"])
    assert (early.status_code, early.json()["detail"]) == (409, "Get a verification code first, and add it to your profile.")

    issued = client.post(f"/api/marketplace-accounts/{acc['id']}/code", headers=people["alice"]).json()
    code = issued["code"]["value"]
    assert code.startswith("AG-") and issued["code"]["where"] == "the start of your Contra bio"
    assert client.post(f"/api/marketplace-accounts/{acc['id']}/code", headers=people["alice"]).json()["code"]["value"] == code

    bio = {"text": "Designer in Lisbon."}

    async def fake(platform, handle):
        assert (platform.id, handle.lower()) == ("contra", "alice")
        return bio["text"]

    monkeypatch.setattr(profile_proof, "profile_text", fake)
    missing = client.post(f"/api/marketplace-accounts/{acc['id']}/verify/profile", headers=people["alice"])
    assert missing.status_code == 422 and missing.json()["detail"].startswith(f"The code {code} isn't on the profile yet.")
    bio["text"] = f"{code.lower()} Designer in Lisbon."
    done = client.post(f"/api/marketplace-accounts/{acc['id']}/verify/profile", headers=people["alice"]).json()
    assert done["level"] == "verified" and done["code"] is None
    assert done["verification"]["method"] == "profile_code"
    assert done["verification"]["evidence"] == {"source": "profile_page", "url": "https://contra.com/alice"}

    # Someone else can claim the same profile, but can't verify it.
    bob_acc = add(client, people["bob"], platform="contra", handle="Alice").json()
    bob_code = client.post(f"/api/marketplace-accounts/{bob_acc['id']}/code", headers=people["bob"]).json()["code"]["value"]
    bio["text"] = bob_code
    taken = client.post(f"/api/marketplace-accounts/{bob_acc['id']}/verify/profile", headers=people["bob"])
    assert (taken.status_code, taken.json()["detail"]) == (409, "This Contra profile is already verified on another AutoGig account.")


def test_platforms_that_block_profile_checks_offer_only_email(client, people):
    acc = add(client, people["alice"], platform="fiverr", handle="alice").json()
    res = client.post(f"/api/marketplace-accounts/{acc['id']}/code", headers=people["alice"])
    assert (res.status_code, res.json()["detail"]) == (
        422, "Fiverr profiles can't be checked for a code. Verify with an email Fiverr sent you instead.")


def _serve(monkeypatch, handler):
    async def send(self, request, **kwargs):
        return handler(request)
    monkeypatch.setattr(httpx.AsyncClient, "send", send)


def test_freelancer_com_profiles_are_read_from_its_public_api(monkeypatch, client):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, json={"status": "success", "result": {"users": {"7": {
            "username": "Alice_Dev", "tagline": "Python developer", "profile_description": "Code AG-ABCD-EFGH"}}}})

    _serve(monkeypatch, handler)
    text = client.portal.call(profile_proof.profile_text, platforms.get("freelancer"), "alice_dev")
    assert "AG-ABCD-EFGH" in text and "Python developer" in text
    assert seen[0].startswith("https://www.freelancer.com/api/users/0.1/users/?usernames%5B%5D=alice_dev")

    _serve(monkeypatch, lambda r: httpx.Response(200, json={"status": "success", "result": {"users": {}}}))
    with pytest.raises(profile_proof.ProfileError, match="Freelancer.com has no public profile named nobody."):
        client.portal.call(profile_proof.profile_text, platforms.get("freelancer"), "nobody")


def test_a_profile_page_may_only_redirect_within_the_platform(monkeypatch, client):
    def same_site(request):
        if request.url.host == "dribbble.com":
            return httpx.Response(301, headers={"location": "https://www.dribbble.com/alice"})
        return httpx.Response(200, text="<meta name='description' content='AG-WXYZ-2345 Illustrator'>")

    _serve(monkeypatch, same_site)
    assert "AG-WXYZ-2345" in client.portal.call(profile_proof.profile_text, platforms.get("dribbble"), "alice")

    _serve(monkeypatch, lambda r: httpx.Response(302, headers={"location": "http://169.254.169.254/latest/"}))
    with pytest.raises(profile_proof.ProfileError, match="sent the profile check somewhere else"):
        client.portal.call(profile_proof.profile_text, platforms.get("dribbble"), "alice")
    _serve(monkeypatch, lambda r: httpx.Response(404))
    with pytest.raises(profile_proof.ProfileError, match="Dribbble has no public profile named alice."):
        client.portal.call(profile_proof.profile_text, platforms.get("dribbble"), "alice")


# --------------------------------------------------------------------------- #
# Connected, import, the fleet, export and deletion
# --------------------------------------------------------------------------- #
def test_an_api_connection_for_the_same_profile_makes_it_connected(client, people):
    acc = add(client, people["alice"], platform="freelancer", handle="alice_dev").json()
    alice_id = run(client, db.find_user, ALICE)["id"]
    run(client, order_store.add_account, alice_id, {
        "platform": "Freelancer.com", "label": "Freelancer.com · alice_dev", "status": "active", "handle": "Alice_Dev",
        "connection": {"kind": "platform_token"}, "external_account_id": "7"})
    run(client, order_store.add_account, alice_id, {
        "platform": "Upwork", "label": "Upwork", "status": "active", "handle": "", "connection": {"kind": "email"}})
    listed = client.get("/api/marketplace-accounts", headers=people["alice"]).json()["accounts"]
    connected = next(a for a in listed if a["id"] == acc["id"])
    assert connected["level"] == "connected" and connected["connection"]["kind"] == "api"


def test_the_browsers_accounts_move_across_unverified(client, people):
    rows = [{"platform": "Upwork", "handle": "@alice-dev", "status": "Connected"},
            {"platform": "Fiverr", "handle": "alice"}, {"platform": "MySpace", "handle": "x"},
            {"platform": "Upwork", "handle": "alice-dev"}, "junk"]
    res = client.post("/api/marketplace-accounts/import", headers=people["alice"], json={"accounts": rows})
    assert res.status_code == 201
    body = res.json()
    assert (body["imported"], body["skipped"]) == (2, 2)
    assert {(a["platform"], a["level"]) for a in body["accounts"]} == {("upwork", "self_declared"), ("fiverr", "self_declared")}
    again = client.post("/api/marketplace-accounts/import", headers=people["alice"], json={"accounts": rows})
    assert again.status_code == 200 and again.json()["imported"] == 0


def test_the_fleet_keeper_reports_unverified_accounts(client, people, monkeypatch):
    monkeypatch.setattr(fleet_service, "BACKGROUND", False)
    acc = add(client, people["alice"]).json()
    add(client, people["alice"], platform="fiverr", handle="alice")
    verify_email(client, people["alice"], acc["id"], eml())
    run_ = client.post("/api/fleet/agents/keeper/run", headers=people["alice"], json={}).json()["run"]
    texts = [s["text"] for s in run_["steps"]]
    assert "1 account not verified yet: Fiverr. Verify them in Accounts & Gigs." in texts


def test_accounts_and_proofs_are_exported_and_deleted_with_the_account(client, people):
    acc = add(client, people["alice"]).json()
    verify_email(client, people["alice"], acc["id"], eml())
    exported = client.post("/api/me/export", headers=people["alice"], json={"password": "correct-horse"}).json()["records"]
    assert [a["handle"] for a in exported["marketplace_accounts"]] == ["alice-dev"]
    assert len(exported["account_proofs"]) == 2
    doc = run(client, db.find_user, ALICE)
    plan = run(client, datarights.plan_deletion, doc)["willDelete"]
    assert (plan["marketplace_accounts"], plan["account_proofs"]) == (1, 2)
    run(client, datarights.execute_deletion, doc)
    assert run(client, store.accounts.count, {"user_id": doc["id"]}) == 0
    assert run(client, store.proofs.count, {"user_id": doc["id"]}) == 0
