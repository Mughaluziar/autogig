"""New-device sign-in alerts (R8.2): silent on the first-ever session, one alert per new device or network, a free
fraud alert in the Protection & Benefits Center when it is on, and an email when email is set up."""
from app import db
from app.account_settings import devices
from app.config import get_settings
from conftest import bearer, run, signup
from test_account_settings import CHROME_WINDOWS, SAFARI_IPHONE, login


def _notes(client, token) -> list[dict]:
    res = client.get("/api/notifications", headers=bearer(token))
    assert res.status_code == 200, res.text
    body = res.json()
    rows = body if isinstance(body, list) else body.get("notifications") or body.get("items") or []
    return [n for n in rows if n.get("title") == "New sign-in to your account"]


def _security_alerts(client, token) -> list[dict]:
    return [a for a in client.get("/api/protection/alerts", headers=bearer(token)).json() if a["kind"] == "security"]


def test_first_session_is_silent_and_a_new_device_alerts_once(client):
    token = signup(client, role="freelancer")["token"]
    assert client.get("/api/auth/me", headers={**bearer(token), "User-Agent": CHROME_WINDOWS}).status_code == 200
    assert _notes(client, token) == []
    again = login(client)["token"]                                       # same browser: nothing new
    client.get("/api/auth/me", headers={**bearer(again), "User-Agent": CHROME_WINDOWS})
    assert _notes(client, token) == []
    phone = login(client)["token"]
    client.get("/api/auth/me", headers={**bearer(phone), "User-Agent": SAFARI_IPHONE})
    [note] = _notes(client, token)
    assert "Safari on iPhone" in note["body"] and "change your password" in note["body"]
    [alert] = _security_alerts(client, token)                              # free: this account is on the Basic plan
    assert alert["severity"] == "medium" and alert["source"] == "sign_in"
    later = login(client)["token"]
    client.get("/api/auth/me", headers={**bearer(later), "User-Agent": SAFARI_IPHONE})
    assert len(_notes(client, token)) == 1
    stored = run(client, devices.known.find, {"user_id": run(client, db.find_user, "agency@example.com")["id"]})
    assert stored and all("Safari" not in str(r) and "Chrome" not in str(r) for r in stored)


def test_no_center_alert_when_the_module_is_off_and_an_email_when_mail_is_set_up(client, monkeypatch):
    from app import email as mail
    sent = []

    async def fake_send(to, subject, html):
        sent.append((to, subject))
        return True

    monkeypatch.setattr(mail, "enabled", lambda: True)
    monkeypatch.setattr(mail, "send_email", fake_send)
    monkeypatch.setattr(db, "is_email_verified", lambda doc: True)
    token = signup(client, role="freelancer")["token"]
    client.get("/api/auth/me", headers={**bearer(token), "User-Agent": CHROME_WINDOWS})
    monkeypatch.setattr(get_settings(), "protection_center", "off")
    phone = login(client)["token"]
    client.get("/api/auth/me", headers={**bearer(phone), "User-Agent": SAFARI_IPHONE})
    assert len(_notes(client, token)) == 1
    monkeypatch.setattr(get_settings(), "protection_center", "all")
    assert _security_alerts(client, token) == []
    run(client, _drain)
    assert ("agency@example.com", "New sign-in to your AutoGig account") in sent


async def _drain():
    import asyncio
    while devices._mail_tasks:
        await asyncio.gather(*list(devices._mail_tasks))
