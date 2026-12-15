"""Email integration: award rule, verifying an existing account, confirmation emails and templates."""
import re

import pytest

from conftest import bearer, run
from app import db, email as mail, ratelimit
from app.routers import auth as auth_routes, pool as pool_routes
from test_optional_email_verification import (PASSWORD, account_headers, login, make_account, optional, post_spec,  # noqa: F401
                                              register, settings, stored)


@pytest.fixture
def outbox(monkeypatch, settings):
    """A configured sender that records instead of delivering."""
    sent = []

    async def send(to, subject, html):
        sent.append((to, subject, html))
        return True
    monkeypatch.setattr(settings, "resend_api_key", "test-key")
    monkeypatch.setattr(settings, "public_site_url", "https://autogig.com")
    monkeypatch.setattr(mail, "send_email", send)
    return sent


def code_in(outbox, to):
    return next(re.match(r"(\d{6}) ", s).group(1) for t, s, _ in reversed(outbox) if t == to and re.match(r"\d{6} ", s))


def verified_headers(client, address, role):
    make_account(client, address, role=role)
    return bearer(login(client, address).json()["token"])


def bid_on_new_spec(client, agency, freelancer):
    spec_id = post_spec(client, agency).json()["id"]
    bid = client.post(f"/api/pool/specs/{spec_id}/bid", headers=freelancer, json={"hours": 10, "rate": 50})
    return spec_id, bid.json()["id"]


@pytest.mark.parametrize("enforced", [False, True])
def test_a_contract_cannot_be_awarded_to_an_unverified_freelancer(client, optional, monkeypatch, enforced):
    agency = verified_headers(client, "agency@example.com", "admin")
    freelancer = account_headers(client, "free@example.com", "freelancer")
    spec_id, bid_id = bid_on_new_spec(client, agency, freelancer)
    monkeypatch.setattr(optional, "email_verification_required", enforced)
    res = client.post(f"/api/pool/admin/specs/{spec_id}/award", headers=agency, json={"bidId": bid_id})
    assert res.status_code == 409 and "verified" in res.json()["detail"], res.text
    assert client.get("/api/pool/admin/contracts", headers=agency).json() == []


def test_a_contract_between_verified_accounts_is_still_awarded(client, optional):
    agency = verified_headers(client, "agency@example.com", "admin")
    freelancer = verified_headers(client, "free@example.com", "freelancer")
    spec_id, bid_id = bid_on_new_spec(client, agency, freelancer)
    assert client.post(f"/api/pool/admin/specs/{spec_id}/award", headers=agency,
                       json={"bidId": bid_id}).status_code == 200


def test_an_existing_account_verifies_and_keeps_password_and_work(client, optional, outbox):
    headers = account_headers(client, "agency@example.com", "admin")
    spec_id = post_spec(client, headers).json()["id"]
    before = stored(client, "agency@example.com")
    assert outbox == []  # nothing is sent to an address nobody has asked to prove

    asked = client.post("/api/auth/resend-verification", headers=headers)
    assert asked.status_code == 200 and asked.json()["sent"] is True and "devCode" not in asked.json()
    done = client.post("/api/auth/verify-email", headers=headers, json={"code": code_in(outbox, "agency@example.com")})
    assert done.status_code == 200 and done.json()["user"]["emailVerified"] is True

    after = stored(client, "agency@example.com")
    assert (after["id"], after["password_hash"]) == (before["id"], before["password_hash"])
    fresh = bearer(login(client, "agency@example.com").json()["token"])
    assert [s["id"] for s in client.get("/api/pool/admin/specs", headers=fresh).json()] == [spec_id]
    assert client.post("/api/banking/accounts", headers=fresh, json={}).status_code == 422
    assert [s for _, s, _ in outbox].count("Welcome to AutoGig") <= 1


def test_without_a_sender_nothing_is_issued(client, optional):
    headers = bearer(register(client).json()["token"])
    res = client.post("/api/auth/resend-verification", headers=headers)
    assert res.json() == {"ok": True, "required": False}
    assert "verify" not in stored(client)


def test_changing_and_resetting_a_password_are_confirmed_by_email(client, optional, outbox):
    headers = verified_headers(client, "old@example.com", "freelancer")
    res = client.post("/api/auth/change-password", headers=headers,
                      json={"currentPassword": PASSWORD, "newPassword": "another-long-password-9"})
    assert res.status_code == 200, res.text
    assert outbox[-1][0] == "old@example.com" and "password was changed" in outbox[-1][1]

    outbox.clear()
    ratelimit._auth_hits.clear()
    assert client.post("/api/auth/forgot-password", json={"email": "old@example.com"}).status_code == 200
    link = re.search(r'href="(https://autogig\.com/reset-password\?token=[^"]+)"', outbox[-1][2]).group(1)
    ratelimit._auth_hits.clear()
    reset = client.post("/api/auth/reset-password",
                        json={"token": link.split("token=")[1], "password": "a-third-long-password-7"})
    assert reset.status_code == 200, reset.text
    assert "password was changed" in outbox[-1][1]


TEMPLATES = [
    lambda: mail.verification_email("<b>Ann</b> Lee", "123456", 15),
    lambda: mail.signup_proof_email("abc-proof-code", 15),
    lambda: mail.welcome_email("<b>Ann</b> Lee", "freelancer"),
    lambda: mail.welcome_email("<b>Ann</b> Lee", "investor"),
    lambda: mail.reset_email("<b>Ann</b> Lee", "https://autogig.com/reset-password?token=t", 30),
    lambda: mail.password_changed_email("<b>Ann</b> Lee"),
    lambda: mail.email_change_code_email("<b>Ann</b> Lee", "123456", 15),
    lambda: mail.email_change_notice_email("<b>Ann</b> Lee", "n@example.com", True),
]


@pytest.mark.parametrize("make", TEMPLATES)
def test_every_email_is_branded_responsive_escaped_and_links_to_the_site(settings, monkeypatch, make):
    monkeypatch.setattr(settings, "public_site_url", "https://autogig.com")
    subject, html = make()
    assert subject and "AutoGig" in html and "max-width" in html and 'name="viewport"' in html
    assert "<b>Ann" not in html
    links = re.findall(r'href="([^"]+)"', html)
    assert links and all(l.startswith("https://autogig.com") for l in links), links
    text = mail.plain_text(html)
    assert not re.search(r"<(table|tr|td|div|p|a|style)\b", text) and "https://autogig.com" in text
