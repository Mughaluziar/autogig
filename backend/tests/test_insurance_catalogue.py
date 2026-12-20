"""The read-only insurance catalogue: visible to members while the Protection Center stays off, and nothing more."""
from app.config import get_settings

from conftest import bearer, signup


def member(client, email, role):
    return bearer(signup(client, email, role=role)["token"])


def test_members_can_browse_simulated_plans_while_the_center_is_off(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "protection_center", "off")
    for email, role in (("agency@example.com", "admin"), ("free@example.com", "freelancer")):
        headers = member(client, email, role)
        body = client.get("/api/insurance/catalogue", headers=headers)
        assert body.status_code == 200, body.text
        data = body.json()
        assert data["simulated"] is True and data["canEnroll"] is False
        assert data["plans"] and all(p["partnerName"] and p["fromMonthlyCents"] > 0 for p in data["plans"])
        assert "not an insurer" in data["notice"]
        # Browsing opens nothing else: the Center, quotes and enrolment stay switched off.
        assert client.get("/api/protection/insurance/products", headers=headers).status_code == 404
        assert client.post("/api/protection/insurance/quotes", headers=headers, json={}).status_code in (404, 422)


def test_catalogue_needs_a_member_session(client):
    assert client.get("/api/insurance/catalogue").status_code == 401
    assert client.get("/api/insurance/catalogue", headers=member(client, "i@example.com", "investor")).status_code == 403
