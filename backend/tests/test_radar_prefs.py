"""Radar saved-search edits, server-side Radar preferences, and Upwork lead status following its bid."""
from conftest import bearer, signup
from test_upwork_leads import HOOK, alert, inbox  # noqa: F401  (fixture)


def _search(client, who, name="React", query="react, next.js"):
    res = client.post("/api/radar/saved-searches", headers=who, json={"name": name, "query": query})
    assert res.status_code == 200, res.text
    return res.json()["search"]


def test_saved_search_can_be_renamed_requeried_and_muted(client):
    alice = bearer(signup(client, email="alice@example.com", role="freelancer")["token"])
    first = _search(client, alice)
    other = _search(client, alice, "Python", "python")

    res = client.patch(f"/api/radar/saved-searches/{first['id']}", headers=alice,
                       json={"name": "Frontend", "query": "react native", "alertEnabled": False})
    assert res.status_code == 200, res.text
    search = res.json()["search"]
    assert search == {"id": first["id"], "name": "Frontend", "query": "react native", "alertEnabled": False}
    saved = client.get("/api/radar/saved", headers=alice).json()["searches"]
    assert next(s for s in saved if s["id"] == first["id"])["alertEnabled"] is False

    # Only the fields sent change.
    res = client.patch(f"/api/radar/saved-searches/{first['id']}", headers=alice, json={"alertEnabled": True})
    assert res.json()["search"]["name"] == "Frontend" and res.json()["search"]["alertEnabled"] is True

    assert client.patch(f"/api/radar/saved-searches/{first['id']}", headers=alice,
                        json={"query": "PYTHON"}).status_code == 409
    assert client.patch(f"/api/radar/saved-searches/{first['id']}", headers=alice, json={"name": "  "}).status_code == 422
    assert client.patch(f"/api/radar/saved-searches/{first['id']}", headers=alice, json={"bogus": 1}).status_code == 422
    assert client.patch("/api/radar/saved-searches/nope", headers=alice, json={"name": "x"}).status_code == 404
    # Another account can't edit it.
    bob = bearer(signup(client, email="bob@example.com", role="freelancer")["token"])
    assert client.patch(f"/api/radar/saved-searches/{other['id']}", headers=bob, json={"name": "x"}).status_code == 404


def test_radar_prefs_live_on_the_server_and_are_bounded(client):
    alice = bearer(signup(client, email="alice@example.com", role="freelancer")["token"])
    assert client.get("/api/radar/prefs", headers=alice).json() == {"dismissed": [], "weeklyGoal": 10}

    res = client.put("/api/radar/prefs", headers=alice, json={"dismissed": ["a", "b", "a", " "], "weeklyGoal": 12})
    assert res.status_code == 200 and res.json() == {"dismissed": ["a", "b"], "weeklyGoal": 12}
    # A field left out keeps its value.
    assert client.put("/api/radar/prefs", headers=alice, json={"weeklyGoal": 5}).json() == {"dismissed": ["a", "b"],
                                                                                           "weeklyGoal": 5}
    assert client.get("/api/radar/prefs", headers=alice).json()["dismissed"] == ["a", "b"]

    assert client.put("/api/radar/prefs", headers=alice, json={"weeklyGoal": 0}).status_code == 422
    assert client.put("/api/radar/prefs", headers=alice, json={"weeklyGoal": 51}).status_code == 422
    assert client.put("/api/radar/prefs", headers=alice, json={"dismissed": [str(i) for i in range(501)]}).status_code == 422
    assert client.put("/api/radar/prefs", headers=alice, json={"scanStreak": 3}).status_code == 422
    many = client.put("/api/radar/prefs", headers=alice, json={"dismissed": [str(i) for i in range(500)]}).json()
    assert len(many["dismissed"]) == 500

    bob = bearer(signup(client, email="bob@example.com", role="freelancer")["token"])
    assert client.get("/api/radar/prefs", headers=bob).json()["dismissed"] == []


def test_upwork_lead_status_follows_its_bid(client, inbox):  # noqa: F811
    alice, address = inbox("alice@example.com")
    client.post("/api/inbox/inbound", headers=HOOK, json=alert(address))
    leads = client.get("/api/upwork/leads", headers=alice).json()["leads"]
    lead, other = leads[0], leads[1]
    assert lead["status"] == "new"

    bid = client.post("/api/bids", headers=alice, json={"listingId": lead["id"], "stage": "Drafted"})
    assert bid.status_code in (200, 201), bid.text
    bid = bid.json()
    status = lambda lid: client.get(f"/api/upwork/leads/{lid}", headers=alice).json()["status"]  # noqa: E731
    assert status(lead["leadId"]) == "new"

    # The user sent it on upwork.com and moved the bid: the lead follows. Nothing is sent to Upwork.
    assert client.patch(f"/api/bids/{bid['id']}", headers=alice, json={"stage": "Applied"}).status_code == 200
    assert status(lead["leadId"]) == "applied"
    client.patch(f"/api/bids/{bid['id']}", headers=alice, json={"stage": "Interview"})
    assert status(lead["leadId"]) == "applied"
    client.patch(f"/api/bids/{bid['id']}", headers=alice, json={"stage": "Lost"})
    assert status(lead["leadId"]) == "closed"
    client.patch(f"/api/bids/{bid['id']}", headers=alice, json={"stage": "Won"})
    assert status(lead["leadId"]) == "won"
    # Back to a draft: the lead is open again.
    client.patch(f"/api/bids/{bid['id']}", headers=alice, json={"stage": "Drafted"})
    assert status(lead["leadId"]) == "new"

    # A bid tracked straight at Applied moves its lead too; a dismissed lead stays dismissed.
    client.patch(f"/api/upwork/leads/{other['leadId']}", headers=alice, json={"status": "dismissed"})
    sent = client.post("/api/bids", headers=alice, json={"listingId": other["id"], "stage": "Applied"})
    assert sent.status_code in (200, 201), sent.text
    assert status(other["leadId"]) == "dismissed"
